"""Verrous consultatifs PostgreSQL des tâches du pipeline, partagés entre l'exécution et les écritures de l'administration.

Une tâche tient le verrou exclusif de sa clé pendant son exécution (`pipeline.runtime.lock.RunLock.hold_task`). Une écriture de l'administration prend, dans sa transaction, le verrou partagé des tâches dont elle écrit les données (`hold_tasks_shared`). Elle échoue si l'une de ces tâches s'exécute. Une tâche attend, pour démarrer, la fin des transactions de l'administration qui tiennent son verrou partagé.
"""

import zlib
from collections.abc import Generator, Sequence
from contextlib import contextmanager

from sqlalchemy import Connection, text

TASK_LOCK_CLASS = 1_473_920_581
"""Premier entier de la clé du verrou d'une tâche, tiré au hasard. Le second est l'empreinte du nom de la tâche (`task_lock_key`)."""

_HOLD_TASKS_SHARED = text("""
    SELECT t.name
    FROM unnest(CAST(:names AS text[]), CAST(:keys AS integer[])) AS t(name, key)
    WHERE NOT pg_try_advisory_xact_lock_shared(:cls, t.key)
""")


def task_lock_key(task: str) -> int:
    """Renvoie l'empreinte du nom qualifié d'une tâche (`publishing.attach_serials`), second entier de la clé de son verrou. Deux noms de même empreinte font seulement attendre l'une des tâches pour l'autre."""
    return int.from_bytes(zlib.crc32(task.encode()).to_bytes(4, "big"), "big", signed=True)


@contextmanager
def no_task_lock(task: str) -> Generator[None]:  # noqa: ARG001
    """Exécute la tâche sans verrou : exécution hors de `pipeline_lock`, tests."""
    yield


def hold_tasks_shared(conn: Connection, tasks: Sequence[str]) -> list[str]:
    """Prend, pour la transaction de `conn`, le verrou partagé de chaque tâche de `tasks`, sans attendre. Renvoie les tâches en cours d'exécution, dont le verrou reste à prendre.

    Tant que la transaction tient ces verrous, aucune de ces tâches ne démarre. Les verrous se libèrent à la fin de la transaction.
    """
    if not tasks:
        return []
    rows = conn.execute(
        _HOLD_TASKS_SHARED,
        {"names": list(tasks), "keys": [task_lock_key(t) for t in tasks], "cls": TASK_LOCK_CLASS},
    )
    return list(rows.scalars())
