"""SQL de la fusion de deux éditeurs : une étape par donnée de l'éditeur (`MERGE_STEPS`).

Les revues homonymes des deux éditeurs sont fusionnées d'abord, par la fusion des revues."""

from sqlalchemy import Connection

from domain.merge import MergedEntity
from domain.publishers.publisher import PublisherType
from infrastructure.repositories.merge_steps import (
    MergeStep,
    fill_empty,
    fill_empty_unique,
    merge_into,
    merge_writes,
    transfer,
    untouched,
)

MERGE_STEPS: dict[str, MergeStep] = {
    "serials": transfer("serials", "publisher_id"),
    "monographs": transfer("monographs", "publisher_id"),
    "source_records": transfer("source_records", "publisher_id"),
    "publications": transfer("publications", "publisher_id"),
    "apc_payments": transfer("apc_payments", "publisher_id"),
    "doi_prefixes": transfer("doi_prefixes", "publisher_id"),
    "name_forms": transfer("publisher_name_forms", "publisher_id"),
    "name": untouched("publishers", "name", "name_normalized"),
    "created_at": untouched("publishers", "created_at"),
    "openalex_id": fill_empty_unique("publishers", "openalex_id"),
    "country": fill_empty("publishers", "country"),
    "publisher_type": fill_empty("publishers", "publisher_type", empty=PublisherType.UNKNOWN.value),
    "publication_count": untouched("publishers", "publication_count"),
}

MERGE_WRITES = merge_writes("publishers", MERGE_STEPS)
"""Données écrites par la fusion de deux éditeurs, hors fusion des revues homonymes."""


def merge_publisher_into(conn: Connection, target_id: int, source_id: int) -> None:
    """Applique chaque étape de `MERGE_STEPS`, supprime l'éditeur absorbé et enregistre sa redirection."""
    merge_into(conn, MergedEntity.PUBLISHER, "publishers", MERGE_STEPS, target_id, source_id)
