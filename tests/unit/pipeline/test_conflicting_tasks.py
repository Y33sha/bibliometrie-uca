"""Tâches gênées par une écriture extérieure au pipeline (`pipeline.graph.conflicting_tasks`), et relevé des écritures des tâches lu par l'API (`pipeline.task_writes`)."""

from pipeline.external_writes import TASKS
from pipeline.graph import Writes, conflicting_tasks
from pipeline.public import (
    CountryRecompute,
    PerimeterStructures,
    PublicationCountRecompute,
    PublicationPerimeterRecompute,
    PublicationRecompute,
    SerialRecompute,
    SourceContributionPerimeterRecompute,
)
from pipeline.task_writes import TASK_WRITES_FILE, render

_TASKS = {
    "persons.resolve": ("contributions.person_id", "contribution_resolution_queue"),
    "persons.name_forms": ("person_name_forms.status",),
    "finalize.counters": ("persons.publication_count",),
    "publications.reconcile": ("publications",),
    "suspects.detect": ("suspect_contributions.contribution_id",),
}

_FOREIGN_KEYS = (
    ("contributions.person_id", "persons", False),
    ("contributions.publication_id", "publications", True),
    ("suspect_contributions.contribution_id", "contributions", False),
)


def _hindered(*writes: str) -> tuple[str, ...]:
    return conflicting_tasks(_TASKS, writes, _FOREIGN_KEYS)


def test_meme_colonne_ecrite():
    assert _hindered("contributions.person_id") == ("persons.resolve",)


def test_autre_colonne_de_la_meme_table_sans_conflit():
    assert _hindered("person_name_forms.created_at") == ()


def test_table_entiere_ecrite():
    assert _hindered("person_name_forms") == ("persons.name_forms",)


def test_files_d_attente_et_redirections_ecrites_sans_conflit():
    assert _hindered("contribution_resolution_queue", "merge_redirects") == ()


def test_suppression_de_lignes_et_colonne_de_la_table():
    """Supprimer une personne gêne la tâche qui met à jour une colonne de personnes."""
    assert "finalize.counters" in _hindered("persons.id")


def test_suppression_et_cle_etrangere_ecrite():
    """Supprimer une personne gêne la tâche qui écrit une colonne qui la référence."""
    assert _hindered("persons.id") == ("persons.resolve", "finalize.counters")


def test_suppression_en_cascade():
    """Supprimer une publication supprime ses contributions, écrites par le rattachement aux personnes et référencées par les contributions suspectes."""
    assert _hindered("publications.id") == (
        "persons.resolve",
        "publications.reconcile",
        "suspects.detect",
    )


def test_le_releve_des_ecritures_des_taches_est_a_jour():
    assert TASK_WRITES_FILE.read_text() == render(), "uv run python -m pipeline.task_writes"


def test_les_recalculs_rejouent_des_taches_du_pipeline():
    recomputes = (
        CountryRecompute,
        PerimeterStructures,
        PublicationCountRecompute,
        PublicationPerimeterRecompute,
        PublicationRecompute,
        SerialRecompute,
        SourceContributionPerimeterRecompute,
    )
    replayed = {
        task
        for recompute in recomputes
        for writes in vars(recompute).values()
        if isinstance(writes, Writes)
        for task in writes.tasks
    }
    assert replayed
    assert replayed <= TASKS.keys()


def test_union_des_ecritures():
    writes = Writes(("persons.id",), ("a.b",)) | Writes(("persons.id", "x"), ("c.d",))
    assert writes == Writes(("persons.id", "x"), ("a.b", "c.d"))
