"""Tests de l'enchaînement de la phase `harvest_by_person` selon le mode."""

import pytest

from pipeline.ingestion.common import harvest_by_person
from pipeline.phases import PHASES
from pipeline.runtime.observability.metrics import PhaseMetrics
from pipeline.task_runner import run_phase

_PHASE = next(phase for phase in PHASES if phase.name == "harvest_by_person")


@pytest.fixture
def interrogees(monkeypatch) -> list[str]:
    """Sources interrogées par la phase, sans réseau."""
    sources: list[str] = []

    def run_harvest(_ctx, source, _harvester, _window) -> PhaseMetrics:
        sources.append(source)
        return PhaseMetrics()

    monkeypatch.setattr(harvest_by_person, "run_harvest", run_harvest)
    return sources


def test_mode_daily_saute_la_phase(contexte, interrogees):
    run_phase(_PHASE, contexte(mode="daily", sources={"openalex"}))
    assert interrogees == []


def test_mode_full_moissonne_les_sources_demandees(contexte, interrogees):
    run_phase(_PHASE, contexte(mode="full", sources={"openalex"}))
    assert interrogees == ["openalex"]


def test_table_des_sources_moissonnees(contexte, monkeypatch):
    monkeypatch.setattr(
        harvest_by_person,
        "run_harvest",
        lambda _ctx, _source, _harvester, _window: PhaseMetrics(new=2, updated=1, unchanged=4),
    )
    metrics = run_phase(_PHASE, contexte(mode="full", sources={"openalex"}))
    [row] = metrics.details["table"]["rows"]
    assert (row["key"], row["found"], row["new"], row["updated"], row["unchanged"]) == (
        "openalex",
        7,
        2,
        1,
        4,
    )
