"""Garde des écritures de l'administration pendant un run : une écriture qui gêne une tâche en cours d'exécution est refusée (423). Une tâche en cours qu'elle ne gêne pas la laisse passer.

Une seconde session tient le verrou exclusif d'une tâche, comme l'exécution du pipeline.
"""

from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import text

from infrastructure.db.foreign_keys import foreign_keys
from interfaces.api.pipeline_guard import PERSON_MERGE
from pipeline.external_writes import hindered_tasks, task_label
from pipeline.runtime.task_locks import TASK_LOCK_CLASS, task_lock_key
from tests.integration.interfaces.conftest import _build_test_sync_engine


@contextmanager
def _running(task: str) -> Generator[None]:
    """Tient le verrou exclusif de la tâche `task` sur une autre session, le temps du bloc."""
    engine = _build_test_sync_engine()
    params = {"cls": TASK_LOCK_CLASS, "key": task_lock_key(task)}
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT pg_advisory_lock(:cls, :key)"), params)
            try:
                yield
            finally:
                conn.execute(text("SELECT pg_advisory_unlock(:cls, :key)"), params)
    finally:
        engine.dispose()


def _hindered_by_person_merge() -> tuple[str, ...]:
    engine = _build_test_sync_engine()
    try:
        with engine.connect() as conn:
            return hindered_tasks(PERSON_MERGE, foreign_keys(conn))
    finally:
        engine.dispose()


def test_une_fusion_de_personnes_attend_la_fin_d_une_tache_de_la_phase_des_personnes(auth_client):
    task = next(t for t in _hindered_by_person_merge() if t.startswith("persons."))

    with _running(task):
        response = auth_client.post("/api/persons/1/merge", json={"source_id": 2})

    assert response.status_code == 423
    assert task_label(task) in response.json()["detail"]


def test_une_fusion_de_personnes_passe_pendant_le_moissonnage(auth_client):
    """La fusion de deux personnes inconnues arrive jusqu'au service, qui les cherche."""
    assert "harvest.hal" not in _hindered_by_person_merge()

    with _running("harvest.hal"):
        response = auth_client.post("/api/persons/999998/merge", json={"source_id": 999999})

    assert response.status_code == 404
