"""Tâche de la phase `publishing` : type de chaque publication en série, recalculé à chaque run d'après ses indices (`decide_serial_type`, `domain/serials/type_decision.py`).

Un type saisi à la main reste en l'état. Une revue jamais cherchée dans OpenAlex garde son type jusqu'à sa recherche : son type OpenAlex manque encore. Seuls les types changés s'écrivent. La correction des métadonnées, phase suivante, requalifie les documents des revues retypées.
"""

import logging
from collections import defaultdict
from typing import NamedTuple

from sqlalchemy import Connection, text

from domain.serials.containers import SerialDocument
from domain.serials.serial import ManualField, SerialType
from domain.serials.serial_lists import DOAJ
from domain.serials.type_decision import SerialFacts, TypeEvidence, decide_serial_type
from infrastructure.sql_fragments import has_active_issn, in_serial_list
from pipeline.runtime.observability.log_format import quantity
from pipeline.runtime.observability.metrics import PhaseMetrics
from pipeline.transformation.publishing.serials.serial_label import serial_label
from pipeline.transformation.publishing.serials.store import SerialStore

LABEL = "Typage des publications en série"
"""Libellé de la tâche dans le journal de la phase."""

_SERIALS = text(f"""
    SELECT s.id, s.title, s.serial_type::text AS serial_type, s.openalex_type,
           {has_active_issn("s.id")} AS has_issn,
           {in_serial_list("s.id", DOAJ)} AS in_doaj
    FROM serials s
    WHERE s.openalex_checked_at IS NOT NULL
      AND NOT '{ManualField.SERIAL_TYPE.value}' = ANY(s.manual_fields)
    ORDER BY s.id
""")
"""Revues à type calculé, déjà cherchées dans OpenAlex."""

_DOCUMENTS = text("""
    SELECT serial_id, id, publication_id, source::text AS source, raw_doc_type
    FROM source_records
    WHERE serial_id IS NOT NULL
""")

_VOLUMES = text("SELECT serial_id, proceedings FROM monographs WHERE serial_id IS NOT NULL")


class SerialTyping(NamedTuple):
    """Type actuel d'une revue et ses indices."""

    serial_id: int
    serial_type: SerialType
    facts: SerialFacts


def find_serial_typings(conn: Connection) -> list[SerialTyping]:
    """Renvoie les revues à type calculé, déjà cherchées dans OpenAlex, avec leur type actuel et leurs indices."""
    documents: dict[int, list[SerialDocument]] = defaultdict(list)
    for r in conn.execute(_DOCUMENTS):
        documents[r.serial_id].append(
            SerialDocument(r.id, r.publication_id, r.source, r.raw_doc_type)
        )
    volumes: dict[int, list[bool]] = defaultdict(list)
    for r in conn.execute(_VOLUMES):
        volumes[r.serial_id].append(r.proceedings)
    return [
        SerialTyping(
            r.id,
            SerialType(r.serial_type),
            SerialFacts(
                title=r.title,
                has_issn=r.has_issn,
                openalex_type=r.openalex_type,
                documents=tuple(documents.get(r.id, ())),
                in_doaj=r.in_doaj,
                volumes=tuple(volumes.get(r.id, ())),
            ),
        )
        for r in conn.execute(_SERIALS)
    ]


def run_type_serials(conn: Connection, logger: logging.Logger) -> PhaseMetrics:
    """Recalcule le type de chaque revue à type calculé, écrit les types changés, et journalise chacun avec son indice."""
    typings = find_serial_typings(conn)
    changes: dict[int, tuple[SerialType, SerialType, TypeEvidence]] = {}
    for typing in typings:
        new_type, evidence = decide_serial_type(typing.facts)
        if new_type != typing.serial_type:
            changes[typing.serial_id] = (typing.serial_type, new_type, evidence)
    metrics = PhaseMetrics()
    metrics.add(seen=len(typings))
    if not changes:
        return metrics
    store = SerialStore(conn)
    summaries = store.describe_serials(list(changes))
    for serial_id, (old_type, new_type, evidence) in changes.items():
        store.set_serial_type(serial_id, new_type)
        # Ligne de détail : le terminal la masque, le journal la garde.
        logger.info(
            "Revue retypée (%s) : %s, %s → %s",
            evidence,
            serial_label(summaries[serial_id]),
            old_type,
            new_type,
            extra={"detail": True},
        )
    metrics.add(updated=len(changes))
    metrics.report = quantity(len(changes), "revue retypée", "revues retypées")
    return metrics
