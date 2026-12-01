# STATUS: maintenance
"""Réhydrate `staging.raw_data` depuis le raw store, pour normaliser de nouveau une source.

Opération inverse de `StagingStore.clear_payload` (`pipeline/ingestion/common/staging.py`), qui archive le payload au raw store et vide `staging.raw_data`. Une source normalisée garde son payload brut seulement dans le raw store ; ce script le remet en base pour rejouer la normalisation.

Pour chaque source demandée, le script parcourt les clés du raw store (`data/raw_store/{source}/{source_id}.json.gz`), lit chaque payload et réhydrate la ligne `(source, source_id)` : `raw_data` reçoit le payload, `raw_hash` son empreinte (`change_detection_hash`, celle du moissonnage), et la ligne entre en file de normalisation.

Modes :

- par défaut, seules les lignes `staging` présentes sont mises à jour ; une clé du store sans ligne est comptée comme orpheline et signalée ;
- `--full` réinsère aussi les orphelines, par exemple après un `TRUNCATE staging`. Le `source_id` est la clé du store, et le DOI se relit dans le payload par l'adaptateur de la source. La provenance (`entry_mode`) et le marqueur de troncature (`authors_truncated`), absents du payload, reprennent leur défaut et se recalculent au moissonnage suivant.

La normalisation se lance ensuite, avec les phases qui la suivent :
    run_pipeline --from normalize --sources <sources>

`--resync-contributions` vide l'empreinte du bloc auteurs des enregistrements sources réhydratés : leur normalisation resynchronise leurs contributions sources, même à bloc auteurs inchangé. Sert à appliquer une règle de normalisation des auteurs modifiée.

`--doi-prefix` limite une source à identifiant natif DOI (crossref, datacite) aux DOI d'un préfixe. `--id-prefix` limite toute source aux identifiants d'un préfixe. `--doc-type` limite toute source aux enregistrements sources en base d'un type de document. `--ids-file` limite toute source aux identifiants listés dans un fichier, un par ligne. La normalisation traite ensuite seulement ces lignes.

Usage :
    uv run python -m interfaces.cli.maintenance.rehydrate_staging_from_raw_store \
        --sources hal,openalex [--full] [--resync-contributions] [--dry-run]
    uv run python -m interfaces.cli.maintenance.rehydrate_staging_from_raw_store \
        --sources crossref --doi-prefix 10.70675
    uv run python -m interfaces.cli.maintenance.rehydrate_staging_from_raw_store \
        --sources scanr --id-prefix nnt
    uv run python -m interfaces.cli.maintenance.rehydrate_staging_from_raw_store \
        --sources hal --doc-type patent
    uv run python -m interfaces.cli.maintenance.rehydrate_staging_from_raw_store \
        --sources openalex --ids-file works.txt --resync-contributions
"""

from __future__ import annotations

import argparse
import json
import os
from collections.abc import Iterable, Iterator, Mapping

from sqlalchemy import Connection, bindparam, text

from domain.documents.doc_types import DocType
from domain.sources.registry import Source
from infrastructure.db.engine import get_sync_engine
from infrastructure.db.jsonb import Jsonb
from infrastructure.db.queues import Queue, enqueue_sql
from infrastructure.observability.log import setup_logger
from infrastructure.raw_store import RawStore, UnreadablePayloadError, get_raw_store
from pipeline.ingestion.common.change_detection import change_detection_hash
from pipeline.ingestion.common.source_contribution_store import (
    mark_source_contributions_to_resync,
)
from pipeline.ingestion.payload_readers import payload_reader

log = setup_logger("rehydrate_staging_from_raw_store", os.path.dirname(__file__))

from domain.types import JsonValue

_COMMIT_BATCH = 500

_REHYDRATE_UPDATE_SQL = text(
    f"""
    WITH rehydrated AS (
        UPDATE staging
        SET raw_data = :raw_data, raw_hash = :raw_hash
        WHERE source = :source AND source_id = :source_id
        RETURNING id
    ),
    marked AS ({enqueue_sql(Queue.STAGING_NORMALIZATION, "SELECT id FROM rehydrated")})
    SELECT count(*) FROM rehydrated
    """  # noqa: S608 — nom de file venu du code
).bindparams(bindparam("raw_data", type_=Jsonb))

_REHYDRATE_UPSERT_SQL = text(
    f"""
    WITH rehydrated AS (
        INSERT INTO staging (source, source_id, doi, raw_data, raw_hash)
        VALUES (:source, :source_id, :doi, :raw_data, :raw_hash)
        ON CONFLICT (source, source_id) DO UPDATE SET
            raw_data = EXCLUDED.raw_data,
            raw_hash = EXCLUDED.raw_hash
        RETURNING id, (xmax = 0) AS inserted
    ),
    marked AS ({enqueue_sql(Queue.STAGING_NORMALIZATION, "SELECT id FROM rehydrated")})
    SELECT inserted FROM rehydrated
    """  # noqa: S608 — nom de file venu du code
).bindparams(bindparam("raw_data", type_=Jsonb))


def rehydrate_staging_row(
    conn: Connection, source: str, source_id: str, raw_data: Mapping[str, JsonValue]
) -> bool:
    """Remet un payload archivé dans une ligne `staging` existante, avec son empreinte (`change_detection_hash`), et met la ligne en file de normalisation. Renvoie faux si la ligne est absente (clé orpheline du raw store)."""
    rehydrated: int = conn.execute(
        _REHYDRATE_UPDATE_SQL,
        {
            "raw_data": raw_data,
            "raw_hash": change_detection_hash(source, raw_data),
            "source": source,
            "source_id": source_id,
        },
    ).scalar_one()
    return rehydrated > 0


def rehydrate_or_create_staging_row(
    conn: Connection,
    source: str,
    source_id: str,
    doi: str | None,
    raw_data: Mapping[str, JsonValue],
) -> bool:
    """Réhydrate une ligne `staging`, en la créant si elle manque (après un `TRUNCATE staging`, où tout est orphelin).

    Réinsère les clés orphelines et écrase les lignes existantes. Le DOI se pose seulement à l'insertion : une ligne existante garde le sien. Renvoie vrai pour une ligne insérée, faux pour une ligne mise à jour.
    """
    return bool(
        conn.execute(
            _REHYDRATE_UPSERT_SQL,
            {
                "raw_data": raw_data,
                "raw_hash": change_detection_hash(source, raw_data),
                "source": source,
                "source_id": source_id,
                "doi": doi,
            },
        ).scalar_one()
    )


def _doi_for(source: str, raw_data: Mapping[str, JsonValue]) -> str | None:
    """Renvoie le DOI à poser en staging pour un payload réhydraté, lu par l'adaptateur de la source."""
    identity = payload_reader(Source(source)).identify(raw_data)
    return identity.doi if identity else None


_DOI_NATIVE_SOURCES = frozenset({"crossref", "datacite"})
"""Sources dont l'identifiant natif est le DOI : leur clé d'archive commence par un préfixe de DOI."""


def source_ids_of_type(conn: Connection, source: str, doc_type: str) -> set[str]:
    """Renvoie les identifiants des enregistrements sources de `source` au type de document `doc_type`."""
    return set(
        conn.execute(
            text(
                "SELECT source_id FROM source_records WHERE source = :source AND doc_type = :doc_type"
            ),
            {"source": source, "doc_type": doc_type},
        ).scalars()
    )


def _listed_ids(path: str) -> set[str]:
    """Renvoie les identifiants source d'un fichier, un par ligne. Les lignes vides sont ignorées."""
    with open(path) as f:
        return {line.strip() for line in f if line.strip()}


def _parse_sources(raw: str) -> list[str]:
    sources = [s.strip() for s in raw.split(",") if s.strip()]
    unknown = [s for s in sources if s not in Source]
    if unknown:
        valides = ", ".join(sorted(Source))
        raise SystemExit(f"Source(s) inconnue(s) : {', '.join(unknown)}. Valides : {valides}")
    if not sources:
        raise SystemExit("Aucune source fournie.")
    return sources


def _rehydrate_source(
    conn: Connection,
    store: RawStore,
    source: str,
    source_ids: Iterable[str],
    *,
    full: bool,
    resync_contributions: bool,
) -> None:
    """Réhydrate les lignes `source_ids` de `source`, avec un commit tous les `_COMMIT_BATCH` payloads, et journalise le bilan.

    Avec `full`, une clé sans ligne recrée sa ligne. Avec `resync_contributions`, chaque commit vide l'empreinte du bloc auteurs des enregistrements sources réhydratés depuis le précédent.
    """
    inserted = 0
    updated = 0
    orphans = 0
    unreadable = 0
    seen = 0
    marked = 0
    # Lignes réhydratées depuis le dernier commit.
    rehydrated: list[str] = []

    def commit() -> None:
        nonlocal marked
        if resync_contributions and rehydrated:
            marked += mark_source_contributions_to_resync(conn, source, rehydrated)
        conn.commit()
        rehydrated.clear()

    for source_id in source_ids:
        try:
            raw_data = json.loads(store.get(source, source_id))
        except UnreadablePayloadError, ValueError:
            unreadable += 1
            log.warning(
                "%s/%s : payload illisible au raw store (ligne staging inchangée)",
                source,
                source_id,
            )
            continue
        if full:
            doi = _doi_for(source, raw_data)
            if rehydrate_or_create_staging_row(conn, source, source_id, doi, raw_data):
                inserted += 1
            else:
                updated += 1
            rehydrated.append(source_id)
        elif rehydrate_staging_row(conn, source, source_id, raw_data):
            updated += 1
            rehydrated.append(source_id)
        else:
            orphans += 1
            log.warning("%s/%s : aucune ligne staging (orpheline, ignorée)", source, source_id)

        seen += 1
        if seen % _COMMIT_BATCH == 0:
            commit()
            log.info("%s : %d traités...", source, seen)

    commit()
    if resync_contributions:
        log.info("%s : %d enregistrements sources à resynchroniser", source, marked)
    if full:
        log.info(
            "%s : %d insérés, %d mis à jour, tous en file de normalisation, %d illisibles",
            source,
            inserted,
            updated,
            unreadable,
        )
    else:
        log.info(
            "%s : %d mis à jour et en file de normalisation, %d orphelins ignorés, %d illisibles",
            source,
            updated,
            orphans,
            unreadable,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sources",
        required=True,
        help="Sources à réhydrater, séparées par des virgules (ex: hal,openalex).",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="Réinsère aussi les clés orphelines (après un TRUNCATE staging).",
    )
    parser.add_argument(
        "--resync-contributions",
        action="store_true",
        help="Vide l'empreinte du bloc auteurs des enregistrements sources réhydratés : leur "
        "normalisation resynchronise leurs contributions sources.",
    )
    parser.add_argument(
        "--doi-prefix",
        help="Limite la réhydratation aux DOI de ce préfixe (ex: 10.70675). Sources crossref et datacite seulement.",
    )
    parser.add_argument(
        "--id-prefix",
        help="Limite la réhydratation aux identifiants source de ce préfixe (ex: nnt pour les thèses scanR).",
    )
    parser.add_argument(
        "--doc-type",
        choices=sorted(DocType),
        help="Limite la réhydratation aux enregistrements sources en base de ce type de document (ex: patent).",
    )
    parser.add_argument(
        "--ids-file",
        help="Limite la réhydratation aux identifiants source listés dans ce fichier, un par ligne.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Compte les clés présentes au raw store sans rien écrire.",
    )
    args = parser.parse_args()
    sources = _parse_sources(args.sources)
    if args.doi_prefix and not set(sources) <= _DOI_NATIVE_SOURCES:
        raise SystemExit("--doi-prefix s'applique seulement aux sources crossref et datacite.")
    if args.doi_prefix and args.id_prefix:
        raise SystemExit("--doi-prefix et --id-prefix s'excluent.")

    store = get_raw_store()
    engine = get_sync_engine()
    prefix = f"{args.doi_prefix}/" if args.doi_prefix else args.id_prefix or ""
    selected: dict[str, set[str]] = {}
    if args.doc_type:
        with engine.connect() as conn:
            selected = {s: source_ids_of_type(conn, s, args.doc_type) for s in sources}
    listed = _listed_ids(args.ids_file) if args.ids_file else None

    def keys(source: str) -> Iterator[str]:
        ids = selected.get(source)
        return (
            k
            for k in store.iter_keys(source)
            if k.startswith(prefix)
            and (ids is None or k in ids)
            and (listed is None or k in listed)
        )

    if args.dry_run:
        for source in sources:
            n = sum(1 for _ in keys(source))
            log.info("%s : %d payloads au raw store", source, n)
        log.info("Dry-run, rien écrit.")
        return

    with engine.connect() as conn:
        for source in sources:
            _rehydrate_source(
                conn,
                store,
                source,
                keys(source),
                full=args.full,
                resync_contributions=args.resync_contributions,
            )

    log.info(
        "Terminé. Relancer le pipeline depuis la normalisation : "
        "run_pipeline --from normalize --sources %s",
        ",".join(sources),
    )


if __name__ == "__main__":
    main()
