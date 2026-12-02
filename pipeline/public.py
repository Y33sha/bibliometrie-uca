"""Interface publique du pipeline : seul module du pipeline que l'API importe.

Elle exporte l'ordre des phases, les recalculs ciblés et la garde des écritures concurrentes d'un run. `application/` déclare chaque recalcul comme port, et `interfaces/api/deps.py` le remplit depuis ce module. Chaque recalcul déclare ses écritures (`Writes`).
"""

from pipeline.external_writes import hold_hindered_tasks, task_label
from pipeline.graph import Writes
from pipeline.transformation.countries.refresh_source_record_countries import CountryRecompute
from pipeline.transformation.publications.publication_perimeter import (
    PublicationPerimeterRecompute,
)
from pipeline.transformation.publications.publication_recompute import PublicationRecompute
from pipeline.transformation.publishing.publication_counts import PublicationCountRecompute
from pipeline.transformation.publishing.serials.serial_merge import SerialRecompute
from pipeline.transformation.structures.perimeter import PerimeterStructures
from pipeline.transformation.structures.perimeter_evidence import (
    SourceContributionPerimeterRecompute,
)

PHASE_ORDER: tuple[str, ...] = (
    "harvest",
    "harvest_by_person",
    "fetch_missing",
    "fetch_stale",
    "fetch_truncated",
    "normalize",
    "structures",
    "dois",
    "publishing",
    "affiliations",
    "countries",
    "metadata_correction",
    "publications",
    "relations",
    "subjects",
    "author_grouping",
    "persons",
    "suspect_attributions",
    "finalize",
    "open_access",
)
"""Noms des phases, dans l'ordre d'exécution de `pipeline.phases.PHASES`."""

__all__ = [
    "PHASE_ORDER",
    "Writes",
    "hold_hindered_tasks",
    "task_label",
    "CountryRecompute",
    "SourceContributionPerimeterRecompute",
    "SerialRecompute",
    "PerimeterStructures",
    "PublicationCountRecompute",
    "PublicationPerimeterRecompute",
    "PublicationRecompute",
]
