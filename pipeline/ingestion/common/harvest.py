"""Phase `harvest` : moissonnage des sources vers `staging`, une tâche par source, en parallèle.

La phase s'arrête en échec si le périmètre de moissonnage (`perimeter_extraction`) est vide. La policy du mode (`modes.py`) fixe les sources et la fenêtre :

- les années `--years`, par défaut de la première année configurée à l'année courante ;
- en mode incrémental (quotidien), parmi ces années, les documents modifiés depuis le dernier moissonnage quotidien réussi, à défaut depuis 30 jours.

Une source dont le périmètre d'interrogation manque est sautée avec un signal (`run_harvest`).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, timedelta

from domain.dates import date_to_french, today
from domain.sources.registry import HARVESTED_SOURCES, Source, source_label
from infrastructure.observability.phase_executions import get_last_daily_harvest_date
from pipeline.graph import Block, Phase, Task, TaskRun
from pipeline.ingestion.adapters import adapter
from pipeline.ingestion.common.harvester import HarvestWindow, run_harvest
from pipeline.runtime.context import PhaseContext
from pipeline.runtime.observability.log_format import BRANCH
from pipeline.runtime.observability.metrics import PhaseMetrics
from pipeline.runtime.observability.signals import assemble_by_source
from pipeline.transformation.structures.perimeter import check_extraction_perimeter


def _source_summary(metrics: PhaseMetrics) -> dict[str, float | None]:
    """Renvoie la ligne « par source » de la table d'observabilité de la phase."""
    return {
        "found": metrics.total,
        "new": metrics.new,
        "updated": metrics.updated,
        "unchanged": metrics.unchanged,
        "errors": metrics.errors,
        "duration_s": metrics.duration_s,
    }


def _effective_sources(ctx: PhaseContext) -> frozenset[str]:
    """Renvoie les sources moissonnées par le run : celles interrogées, restreintes par le mode."""
    return ctx.options.sources & ctx.options.policy.harvest_sources


def _since_last_daily() -> tuple[date, str]:
    """Renvoie, pour le mode quotidien, la date de départ des modifications à moissonner, avec son origine.

    Cette date est celle du dernier moissonnage quotidien réussi, à défaut celle d'il y a 30 jours.
    """
    last = get_last_daily_harvest_date()
    if last is not None:
        return last, "dernier moissonnage quotidien réussi"
    return today() - timedelta(days=30), "aucun moissonnage quotidien réussi, repli sur 30 jours"


def _harvest(source: str) -> TaskRun:
    """Renvoie l'exécution du moissonnage de `source`, sur la fenêtre fixée par le mode."""

    def run(ctx: PhaseContext) -> PhaseMetrics:
        options = ctx.options
        since = None
        if options.policy.incremental:
            last_daily, origin = _since_last_daily()
            ctx.logger.info(
                "%sMode incrémental : enregistrements %s modifiés depuis le %s (%s)",
                BRANCH,
                source_label(source),
                date_to_french(last_daily),
                origin,
            )
            since = last_daily.isoformat()
        window = HarvestWindow(years=options.years, since=since)
        harvester = adapter(Source(source)).harvester
        assert harvester is not None, f"{source} : source moissonnée sans moissonneur"
        return run_harvest(ctx, source, harvester, window)

    return run


_CHILDREN = tuple(
    Task(
        str(source),
        summary=f"Interroge {source_label(source)} sur les structures du périmètre.",
        reads=(
            "config",
            "structures",
            "perimeters",
            "perimeter_structures",
            "staging",
            "pipeline_phase_executions",
        ),
        writes=("staging", "staging_normalization_queue"),
        previous_runs=("staging", "pipeline_phase_executions"),
        network=source,
        parallel_group="sources",
        run=_harvest(source),
        label=source_label(source),
        threshold=5,
        when=lambda ctx, source=source: source in _effective_sources(ctx),
    )
    for source in HARVESTED_SOURCES
)
"""Chaque tâche lit et écrit seulement les lignes de `staging` de sa source : les tâches s'exécutent en parallèle, dans un ordre indifférent."""


def assemble(by_task: Mapping[str, PhaseMetrics]) -> PhaseMetrics:
    """Renvoie la somme des métriques des sources, avec la table des sources moissonnées."""
    return assemble_by_source(by_task, _source_summary)


PHASE = Phase(
    "harvest",
    "Moissonnage par affiliation",
    _CHILDREN,
    Block.HARVESTING,
    check=check_extraction_perimeter,
    assemble=assemble,
    total_line=True,
)
