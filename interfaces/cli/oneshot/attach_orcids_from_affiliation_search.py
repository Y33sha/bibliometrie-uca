# STATUS: oneshot (2026-12-01)
"""Rattache aux personnes sans ORCID les ORCID trouvés par une recherche d'affiliation dans l'API publique d'ORCID, au statut `pending`.

La recherche réunit trois requêtes : ROR de l'établissement dans les affiliations, nom de l'établissement dans les affiliations, domaine des emails publics. Un ORCID est rattaché quand :

- il est absent de `person_identifiers` ;
- sa forme « prénom nom » ou « nom prénom » est la forme « prénom nom » d'une seule personne retenue, quel que soit le découpage entre prénom et nom ;
- cette personne a seulement des ORCID rejetés, ou aucun, et reçoit un seul ORCID de la recherche.

L'origine `manual` soustrait l'attribution à la purge des attributions automatiques sans contribution source à l'appui (`delete_unsupported_identifier_attributions`). Le dry-run écrit dans une transaction annulée.

Usage :
    uv run python -m interfaces.cli.oneshot.attach_orcids_from_affiliation_search --ror https://ror.org/01a8ajp46 --name "Université Clermont Auvergne" --email-domain uca.fr [--dry-run]
"""

from __future__ import annotations

import argparse
import os
import time
from collections import defaultdict
from dataclasses import dataclass

import httpx2
from sqlalchemy import Connection, text

from domain.normalize import normalize_text
from domain.persons.identifiers import AttributionStatus, IdentifierOrigin
from domain.persons.name_forms import contributor_name_forms, name_form
from infrastructure.db.engine import get_sync_engine
from infrastructure.observability.log import setup_logger
from pipeline.http.polite_pool import default_user_agent

log = setup_logger("attach_orcids_from_affiliation_search", os.path.dirname(__file__))

_SEARCH_URL = "https://pub.orcid.org/v3.0/expanded-search/"
_PAGE_SIZE = 1000
"""Taille maximale d'une page de l'API de recherche."""


@dataclass(frozen=True, slots=True)
class OrcidRecord:
    """Fiche ORCID renvoyée par la recherche."""

    orcid: str
    given_names: str
    family_names: str


def search_orcids(client: httpx2.Client, query: str) -> list[OrcidRecord]:
    """Renvoie les fiches ORCID qui répondent à une requête de l'API de recherche, page après page."""
    records: list[OrcidRecord] = []
    start = 0
    while True:
        response = client.get(_SEARCH_URL, params={"q": query, "rows": _PAGE_SIZE, "start": start})
        response.raise_for_status()
        page = response.json().get("expanded-result") or []
        records += [
            OrcidRecord(r["orcid-id"], r.get("given-names") or "", r.get("family-names") or "")
            for r in page
        ]
        if len(page) < _PAGE_SIZE:
            return records
        start += _PAGE_SIZE
        time.sleep(0.5)


def plan_attachments(
    records: list[OrcidRecord],
    persons_by_name: dict[str, set[int]],
    persons_with_orcid: set[int],
    known_orcids: set[str],
) -> list[tuple[int, str]]:
    """Renvoie les couples (personne, ORCID) à rattacher.

    Args:
        persons_by_name: personnes retenues, par forme « prénom nom » normalisée.
        persons_with_orcid: personnes à ORCID non rejeté.
        known_orcids: ORCID présents dans `person_identifiers`, quel que soit leur statut.
    """
    orcids_by_person: dict[int, set[str]] = defaultdict(set)
    for record in records:
        if record.orcid in known_orcids:
            continue
        forms = contributor_name_forms(
            normalize_text(record.family_names), normalize_text(record.given_names)
        )
        persons = set().union(*(persons_by_name.get(form, set()) for form in forms))
        if len(persons) != 1:
            continue
        person_id = next(iter(persons))
        if person_id not in persons_with_orcid:
            orcids_by_person[person_id].add(record.orcid)
    return sorted(
        (person_id, next(iter(orcids)))
        for person_id, orcids in orcids_by_person.items()
        if len(orcids) == 1
    )


def load_persons_by_name(conn: Connection) -> dict[str, set[int]]:
    """Renvoie les personnes retenues (sans motif d'exclusion), par forme « prénom nom » normalisée."""
    persons_by_name: dict[str, set[int]] = defaultdict(set)
    for r in conn.execute(
        text(
            "SELECT id, last_name_normalized, first_name_normalized FROM persons "
            "WHERE exclusion IS NULL"
        )
    ):
        persons_by_name[name_form(r.last_name_normalized, r.first_name_normalized)].add(r.id)
    return persons_by_name


def attach(conn: Connection, attachments: list[tuple[int, str]]) -> int:
    """Insère les ORCID au statut `pending`, d'origine `manual`. Renvoie le nombre d'attributions insérées."""
    return conn.execute(
        text(
            "INSERT INTO person_identifiers (person_id, id_type, id_value, source, status) "
            "VALUES (:pid, 'orcid', :v, :src, :st) ON CONFLICT (id_type, id_value) DO NOTHING"
        ),
        [
            {
                "pid": person_id,
                "v": orcid,
                "src": IdentifierOrigin.MANUAL.value,
                "st": AttributionStatus.PENDING.value,
            }
            for person_id, orcid in attachments
        ],
    ).rowcount


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ror", required=True, help="ROR de l'établissement, en URL")
    parser.add_argument(
        "--name", required=True, help="Nom de l'établissement dans les affiliations"
    )
    parser.add_argument(
        "--email-domain", required=True, help="Domaine des emails publics, sous-domaines compris"
    )
    parser.add_argument("--dry-run", action="store_true", help="Écrit dans une transaction annulée")
    args = parser.parse_args()

    queries = [
        f'ror-org-id:"{args.ror}"',
        f'affiliation-org-name:"{args.name}"',
        f"email:*{args.email_domain}",
    ]
    records: dict[str, OrcidRecord] = {}
    headers = {"User-Agent": default_user_agent(), "Accept": "application/json"}
    with httpx2.Client(headers=headers, timeout=60) as client:
        for query in queries:
            found = search_orcids(client, query)
            log.info("%s : %d fiches", query, len(found))
            records |= {r.orcid: r for r in found}
    log.info("Fiches ORCID distinctes : %d", len(records))

    with get_sync_engine().begin() as conn:
        known_orcids = set(
            conn.execute(
                text("SELECT id_value FROM person_identifiers WHERE id_type = 'orcid'")
            ).scalars()
        )
        persons_with_orcid = set(
            conn.execute(
                text(
                    "SELECT person_id FROM person_identifiers "
                    "WHERE id_type = 'orcid' AND status <> :rejected"
                ),
                {"rejected": AttributionStatus.REJECTED.value},
            ).scalars()
        )
        attachments = plan_attachments(
            list(records.values()), load_persons_by_name(conn), persons_with_orcid, known_orcids
        )
        log.info("ORCID à rattacher : %d", len(attachments))
        for person_id, orcid in attachments:
            record = records[orcid]
            log.info(
                "  %s %s %s → personne %d",
                orcid,
                record.given_names,
                record.family_names,
                person_id,
            )
        inserted = attach(conn, attachments)
        log.info("Attributions insérées : %d", inserted)
        if args.dry_run:
            conn.rollback()
            log.info("Dry-run : transaction annulée.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
