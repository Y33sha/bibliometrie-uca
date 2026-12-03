"""Phase `harvest_by_person` : moissonnage des sources par les identifiants des personnes à fiche RH, vers `staging`.

Une tâche par source, en parallèle, sur les années du run (`--years`).

Le profil de chaque source liste les types d'identifiant de personne acceptés (`domain/sources/registry.py`).
"""

from __future__ import annotations

from domain.sources.registry import PERSON_SEARCHED_SOURCES, Source, source_label
from pipeline.graph import Block, Phase, Task, TaskRun
from pipeline.ingestion.adapters import adapter
from pipeline.ingestion.common.harvester import HarvestWindow, assemble_harvest, run_harvest
from pipeline.runtime.context import PhaseContext
from pipeline.runtime.observability.metrics import PhaseMetrics


def _search(source: str) -> TaskRun:
    """Renvoie l'exécution de l'interrogation de `source` par les identifiants des personnes."""

    def run(ctx: PhaseContext) -> PhaseMetrics:
        window = HarvestWindow(years=ctx.options.years)
        harvester = adapter(Source(source)).person_harvester
        assert harvester is not None, f"{source} : source cherchée par personne sans moissonneur"
        return run_harvest(ctx, source, harvester, window)

    return run


_CHILDREN = tuple(
    Task(
        str(source),
        summary=f"Interroge {source_label(source)} sur les identifiants des personnes présentes dans le SI RH.",
        reads=(
            "config",
            "contributions",
            "hr_periods",
            "hr_records",
            "person_identifiers",
            "persons",
            "publications",
            "staging",
            "structures",
        ),
        writes=("staging", "staging_normalization_queue"),
        # Identifiants des personnes présentes dans le SI RH et publications qui composent les lots, posés par les phases suivantes.
        previous_runs=(
            "contributions",
            "person_identifiers",
            "persons",
            "publications",
            "staging",
            "structures",
        ),
        network=source,
        parallel_group="sources",
        run=_search(source),
        label=source_label(source),
        threshold=5,
        when=lambda ctx, source=source: source in ctx.options.sources,
    )
    for source in PERSON_SEARCHED_SOURCES
)


PHASE = Phase(
    "harvest_by_person",
    "Moissonnage par personne",
    _CHILDREN,
    Block.HARVESTING,
    when=lambda ctx: ctx.options.policy.harvest_by_person,
    assemble=assemble_harvest,
    total_line=True,
)
