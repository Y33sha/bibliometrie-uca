"""Tâche `affiliations.mark_addresses_given_to_all_authors` : marque des enregistrements sources qui donnent leurs adresses brutes à tous leurs auteurs."""

import logging

from sqlalchemy import text

from pipeline.transformation.structures.address_attribution import (
    mark_addresses_given_to_all_authors,
)
from tests.integration.helpers.addresses import insert_address
from tests.integration.helpers.sources import (
    insert_source_contribution,
    insert_source_contribution_address,
    insert_source_record,
)

LOGGER = logging.getLogger(__name__)


def _record(conn, source_id: str, addresses_by_author: list[list[int]]) -> int:
    """Insère un enregistrement source dont chaque auteur reçoit les adresses données."""
    record_id = insert_source_record(conn, source="openalex", source_id=source_id)
    for position, address_ids in enumerate(addresses_by_author):
        contribution_id = insert_source_contribution(
            conn, record_id, source="openalex", author_position=position
        )
        for address_id in address_ids:
            insert_source_contribution_address(conn, contribution_id, address_id=address_id)
    return record_id


def _marked(conn) -> dict[str, bool]:
    rows = conn.execute(
        text("SELECT source_id, addresses_given_to_all_authors FROM source_records")
    ).all()
    return {r.source_id: r.addresses_given_to_all_authors for r in rows}


def test_adresses_brutes_donnees_a_tous_les_auteurs(sa_sync_conn):
    raw = [insert_address(sa_sync_conn, f"Laboratoire {n}, Ville {n}") for n in range(4)]
    _record(sa_sync_conn, "W1", [raw] * 4)
    _record(sa_sync_conn, "W2", [[a] for a in raw])

    metrics = mark_addresses_given_to_all_authors(sa_sync_conn, LOGGER)

    assert metrics.updated == 1
    assert _marked(sa_sync_conn) == {"W1": True, "W2": False}


def test_seules_les_adresses_brutes_comptent(sa_sync_conn):
    """Un libellé HAL ou un nom seul du même laboratoire, ajouté par chaque auteur, laisse l'enregistrement source sans marque."""
    raw = [insert_address(sa_sync_conn, f"Laboratoire {n}, Ville {n}") for n in range(3)]
    label = insert_address(sa_sync_conn, "Laboratoire 0", origin="name_only")
    _record(sa_sync_conn, "W1", [[*raw, label]] * 4)

    mark_addresses_given_to_all_authors(sa_sync_conn, LOGGER)

    assert _marked(sa_sync_conn) == {"W1": False}


def test_marque_retiree(sa_sync_conn):
    raw = [insert_address(sa_sync_conn, f"Laboratoire {n}, Ville {n}") for n in range(4)]
    record_id = _record(sa_sync_conn, "W1", [[a] for a in raw])
    sa_sync_conn.execute(
        text("UPDATE source_records SET addresses_given_to_all_authors = true WHERE id = :id"),
        {"id": record_id},
    )

    metrics = mark_addresses_given_to_all_authors(sa_sync_conn, LOGGER)

    assert metrics.updated == 1
    assert _marked(sa_sync_conn) == {"W1": False}
