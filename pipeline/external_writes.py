"""Écritures extérieures au pipeline pendant un run : tâches qu'elles gênent, et verrous partagés de ces tâches.

Une écriture de l'administration déclare ses données (`Writes`). Elle prend, dans sa transaction, le verrou partagé des tâches qui écrivent ces données (`conflicting_tasks`), et échoue si l'une d'elles s'exécute. Une tâche attend pour démarrer la fin des transactions qui tiennent son verrou partagé (`pipeline.runtime.lock`).

Les écritures des tâches viennent du relevé `pipeline/task_writes.json` (`pipeline.task_writes`) : l'API ne charge pas les phases.
"""

import json
from functools import cache
from pathlib import Path
from typing import TypedDict

from sqlalchemy import Connection

from infrastructure.db.foreign_keys import ForeignKey, foreign_keys
from pipeline.graph import Writes, conflicting_tasks
from pipeline.runtime.task_locks import hold_tasks_shared


class _TaskEntry(TypedDict):
    label: str
    writes: list[str]


_DOCUMENT: dict[str, _TaskEntry] = json.loads(
    Path(__file__).with_name("task_writes.json").read_text()
)

TASKS: dict[str, tuple[str, ...]] = {
    name: tuple(entry["writes"]) for name, entry in _DOCUMENT.items()
}
"""Écritures déclarées de chaque tâche du pipeline, par nom qualifié."""

_FOREIGN_KEYS: list[tuple[ForeignKey, ...]] = []
"""Clés étrangères de la base, lues à la première écriture."""


def written_data(writes: Writes) -> tuple[str, ...]:
    """Renvoie les données de `writes`, celles de ses tâches comprises."""
    return (*writes.data, *(item for name in writes.tasks for item in TASKS[name]))


@cache
def hindered_tasks(writes: Writes, keys: tuple[ForeignKey, ...]) -> tuple[str, ...]:
    """Renvoie les noms qualifiés des tâches gênées par `writes` (`conflicting_tasks`)."""
    return conflicting_tasks(TASKS, written_data(writes), keys)


def hold_hindered_tasks(conn: Connection, writes: Writes) -> list[str]:
    """Prend, dans la transaction de `conn`, le verrou partagé des tâches gênées par `writes`. Renvoie celles qui s'exécutent : la transaction doit alors s'annuler."""
    if not _FOREIGN_KEYS:
        _FOREIGN_KEYS.append(foreign_keys(conn))
    return hold_tasks_shared(conn, hindered_tasks(writes, _FOREIGN_KEYS[0]))


def task_label(task: str) -> str:
    """Renvoie le libellé de la phase de la tâche `task`, ou le résumé d'une tâche de l'orchestrateur."""
    return _DOCUMENT[task]["label"]
