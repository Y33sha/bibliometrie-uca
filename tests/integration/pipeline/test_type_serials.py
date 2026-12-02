"""Typage des publications en série (`type_serials`) : indices lus en base, types recalculés, types saisis à la main et revues jamais cherchées dans OpenAlex laissés en l'état."""

import logging

import pytest
from sqlalchemy import text

from domain.serials.containers import SerialDocument
from pipeline.transformation.publishing.serials.type_serials import (
    find_serial_typings,
    run_type_serials,
)
from tests.integration.helpers.publications import insert_publication
from tests.integration.helpers.serials import insert_monograph, insert_serial, insert_serial_issn
from tests.integration.helpers.sources import insert_source_record

_LOG = logging.getLogger("test_type_serials")


@pytest.fixture
def conn(sa_sync_conn):
    return sa_sync_conn


def _searched(conn, title: str, **columns) -> int:
    """Revue déjà cherchée dans OpenAlex."""
    return insert_serial(
        conn, title, openalex_checked_at=conn.execute(text("SELECT now()")).scalar_one(), **columns
    )


def _type(conn, serial_id: int) -> str:
    return conn.execute(
        text("SELECT serial_type::text FROM serials WHERE id = :id"), {"id": serial_id}
    ).scalar_one()


def _typing(conn, serial_id: int):
    return next(t for t in find_serial_typings(conn) if t.serial_id == serial_id)


def test_indices_lus_en_base(conn):
    """Le type brut est celui de la source, avant correction ; l'unité de décompte est la publication du run précédent."""
    serial_id = _searched(conn, "Revue", openalex_type="book series", is_in_doaj=True)
    insert_serial_issn(conn, serial_id, issn="1234-5679", status="active")
    publication_id = insert_publication(conn)
    record_id = insert_source_record(
        conn,
        source="crossref",
        source_id="10.1/a",
        doc_type="conference_paper",
        raw_doc_type="book-chapter",
        serial_id=serial_id,
        publication_id=publication_id,
        corrections={"doc_type": {"raw": "book_chapter", "corrected_by": "X"}},
    )
    insert_monograph(conn, "Volume", serial_id=serial_id, proceedings=True)

    facts = _typing(conn, serial_id).facts

    assert facts.has_issn is True
    assert facts.openalex_type == "book series"
    assert facts.in_doaj is True
    assert facts.documents == (
        SerialDocument(record_id, publication_id, "crossref", "book-chapter"),
    )
    assert facts.volumes == (True,)


def test_type_recalcule_et_ecrit(conn):
    """Cas réel : E3S Web of Conferences, typée revue par l'ancien type par défaut."""
    serial_id = _searched(
        conn, "E3S web of conferences", serial_type="journal", openalex_type="conference"
    )

    metrics = run_type_serials(conn, _LOG)

    assert _type(conn, serial_id) == "proceedings"
    assert metrics.updated >= 1


def test_type_saisi_a_la_main_reste(conn):
    serial_id = _searched(conn, "Nature", serial_type="media", openalex_type="journal")
    conn.execute(
        text("UPDATE serials SET manual_fields = ARRAY['serial_type'] WHERE id = :id"),
        {"id": serial_id},
    )

    run_type_serials(conn, _LOG)

    assert _type(conn, serial_id) == "media"
    assert serial_id not in {t.serial_id for t in find_serial_typings(conn)}


def test_revue_jamais_cherchee_dans_openalex_garde_son_type(conn):
    serial_id = insert_serial(conn, "Revue", serial_type="journal")

    run_type_serials(conn, _LOG)

    assert _type(conn, serial_id) == "journal"
