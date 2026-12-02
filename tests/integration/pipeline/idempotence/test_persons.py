"""Idempotence de la phase `persons` (arbitrage des identifiants, rattachement des contributions, formes de nom, purge)."""

import logging

from sqlalchemy import text

from infrastructure.repositories import person_repository
from pipeline.transformation.persons.contribution_resolution import resolve_contributions
from pipeline.transformation.persons.identifier_arbitration import arbitrate_identifier_conflicts
from pipeline.transformation.persons.metrics import IDENTIFIED_KEY
from pipeline.transformation.persons.populate_person_name_forms import populate
from pipeline.transformation.persons.purge import purge
from tests.integration.helpers.alignment import align_unaligned, recompose_contribution_attributes
from tests.integration.helpers.persons import insert_person_identifier
from tests.integration.helpers.publications import insert_publication
from tests.integration.helpers.sources import insert_source_contribution, insert_source_record

_EVE_ORCID = "0000-0001-9999-0001"


def _setup(conn) -> dict[str, int]:
    """Insère deux publications HAL du périmètre. Eve Leroy (compte HAL 900001, ORCID) signe les deux, Frank Moreau (compte HAL 900002) la première, Grace Petit (sans identifiant) la seconde. Les trois personnes existent, Eve et Frank avec leur compte HAL. Renvoie les personnes par prénom."""
    repo = person_repository(conn)
    persons = {
        "eve": repo.create("Leroy", "Eve"),
        "frank": repo.create("Moreau", "Frank"),
        "grace": repo.create("Petit", "Grace"),
    }
    for name, account in (("eve", "900001"), ("frank", "900002")):
        insert_person_identifier(
            conn, persons[name], id_type="hal_person_id", id_value=account, status="confirmed"
        )

    eve = ("Eve Leroy", {"orcid": _EVE_ORCID, "hal_person_id": 900001})
    frank = ("Frank Moreau", {"hal_person_id": 900002})
    grace = ("Grace Petit", None)
    for index, authors in enumerate(((eve, frank), (eve, grace))):
        publication = insert_publication(conn, f"Test {index}")
        source_record = insert_source_record(conn, publication, source_id=f"hal-9000000{index}")
        for position, (raw, identifiers) in enumerate(authors):
            insert_source_contribution(
                conn,
                source_record,
                author_position=position,
                raw_author_name=raw,
                author_name_normalized=raw.lower(),
                identifiers=identifiers,
                in_perimeter=True,
            )
    align_unaligned(conn)
    recompose_contribution_attributes(conn)
    return persons


def _run(conn) -> None:
    arbitrate_identifier_conflicts(conn)
    resolve_contributions(conn, logging.getLogger("test"))
    populate(conn)
    purge(conn)


def _state(conn) -> dict[str, object]:
    counts: dict[str, object] = {
        table: conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
        for table in ("persons", "person_name_forms", "person_identifiers")
    }
    counts["groups"] = sorted(
        tuple(r)
        for r in conn.execute(
            text("SELECT id, person_id, resolution_mode::text FROM contributions")
        )
    )
    return counts


def test_deux_executions_donnent_le_meme_etat(sa_sync_conn):
    _setup(sa_sync_conn)

    _run(sa_sync_conn)
    first = _state(sa_sync_conn)
    _run(sa_sync_conn)

    assert _state(sa_sync_conn) == first


def _identified(counts: dict[str, int]) -> int:
    return sum(count for key, count in counts.items() if key.startswith(f"{IDENTIFIED_KEY}:"))


def test_une_contribution_redecidee_vers_sa_personne_ne_compte_pas_comme_identifiee(
    sa_sync_conn,
):
    _setup(sa_sync_conn)
    arbitrate_identifier_conflicts(sa_sync_conn)
    first = resolve_contributions(sa_sync_conn, logging.getLogger("test"))
    again = resolve_contributions(sa_sync_conn, logging.getLogger("test"), rebuild=True)

    assert _identified(first) == 4
    assert sum(count for key, count in again.items() if key.startswith("match:")) == 4
    assert _identified(again) == 0


def test_les_contributions_d_un_meme_compte_hal_vont_a_la_meme_personne(sa_sync_conn):
    persons = _setup(sa_sync_conn)

    _run(sa_sync_conn)

    attached = sa_sync_conn.execute(
        text("SELECT person_id, count(*) FROM contributions GROUP BY person_id")
    ).all()
    assert dict(attached) == {persons["eve"]: 2, persons["frank"]: 1, persons["grace"]: 1}


def test_l_orcid_des_contributions_sources_est_attribue(sa_sync_conn):
    persons = _setup(sa_sync_conn)

    _run(sa_sync_conn)

    owner = sa_sync_conn.execute(
        text("SELECT person_id FROM person_identifiers WHERE id_type = 'orcid' AND id_value = :v"),
        {"v": _EVE_ORCID},
    ).scalar_one()
    assert owner == persons["eve"]
