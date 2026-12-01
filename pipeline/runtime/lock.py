"""Verrous consultatifs PostgreSQL : une seule exécution du pipeline à la fois sur une base, et une tâche à la fois face aux écritures de l'administration.

Deux `run_pipeline` en parallèle sur la même base déclenchent des interblocages Postgres et laissent des états incohérents. Le verrou est pris dans la base, donc il vaut quel que soit le poste ou le conteneur de l'exécution.

Le verrou tient à une session : la fermeture de sa connexion le libère, y compris quand le processus est tué ou son conteneur arrêté. La connexion détentrice sert seulement aux verrous et reste ouverte pendant toute l'exécution.

`application_name` contient le nom de machine et l'identifiant de processus : une exécution refusée nomme l'exécution détentrice du verrou.

Chaque tâche tient en plus son propre verrou exclusif pendant son exécution (`RunLock.hold_task`). Une écriture de l'administration prend, dans sa transaction, le verrou partagé des tâches dont elle écrit les données (`hold_tasks_shared`). Elle échoue si l'une de ces tâches s'exécute. Une tâche attend, pour démarrer, la fin des transactions de l'administration qui tiennent son verrou partagé.
"""

from __future__ import annotations

import logging
import os
import socket
import threading
import time
import zlib
from collections.abc import Generator, Sequence
from contextlib import contextmanager

from sqlalchemy import Connection, TextClause, text

from infrastructure.db.engine import get_sync_engine

log = logging.getLogger(__name__)

PIPELINE_LOCK_KEY = 8_014_552_301_774_233_001
"""Clé du verrou, tirée au hasard, propre à ce verrou parmi les verrous consultatifs du projet."""

TASK_LOCK_CLASS = 1_473_920_581
"""Premier entier de la clé du verrou d'une tâche, tiré au hasard. Le second est l'empreinte du nom de la tâche (`task_lock_key`)."""

_TASK_LOCK_POLL_S = 0.2
"""Délai entre deux tentatives de prise du verrou d'une tâche."""

_TRY_TASK_LOCK = text("SELECT pg_try_advisory_lock(:cls, :key)")

_TASK_UNLOCK = text("SELECT pg_advisory_unlock(:cls, :key)")

_HOLD_TASKS_SHARED = text("""
    SELECT t.name
    FROM unnest(CAST(:names AS text[]), CAST(:keys AS integer[])) AS t(name, key)
    WHERE NOT pg_try_advisory_xact_lock_shared(:cls, t.key)
""")

_HOLDER_SQL = text("""
    SELECT a.application_name AS holder,
           to_char(a.backend_start, 'DD/MM/YYYY HH24:MI:SS') AS started_at
    FROM pg_locks AS l
    JOIN pg_stat_activity AS a USING (pid)
    WHERE l.locktype = 'advisory'
      AND l.granted
      AND l.database = (SELECT oid FROM pg_database WHERE datname = current_database())
      AND (l.classid::bigint << 32) | (l.objid::bigint & 4294967295) = :key
    LIMIT 1
""")
"""`pg_locks` couvre tout le cluster, un verrou consultatif une seule base : le filtre sur `database` retient la base courante."""


class PipelineAlreadyRunningError(RuntimeError):
    """Levée quand une autre exécution du pipeline détient le verrou."""


_APPLICATION_NAME_BYTES = 63
"""Longueur maximale d'`application_name` : PostgreSQL tronque au-delà."""


def _identity() -> str:
    """Renvoie `run_pipeline[<pid>]@<machine>` pour `application_name`, tronqué à la longueur acceptée par PostgreSQL.

    L'identifiant de processus précède le nom de machine : un nom de machine long est tronqué, l'identifiant reste.
    """
    identity = f"run_pipeline[{os.getpid()}]@{socket.gethostname()}"
    return identity.encode()[:_APPLICATION_NAME_BYTES].decode(errors="ignore")


def _holder(conn: Connection) -> str:
    """Décrit l'exécution qui détient le verrou, pour le message de refus."""
    row = conn.execute(_HOLDER_SQL, {"key": PIPELINE_LOCK_KEY}).one_or_none()
    if row is None or not row.holder:
        return "une autre exécution"
    return f"{row.holder}, démarrée le {row.started_at}"


def task_lock_key(task: str) -> int:
    """Renvoie l'empreinte du nom qualifié d'une tâche (`publishing.attach_serials`), second entier de la clé de son verrou. Deux noms de même empreinte font seulement attendre l'une des tâches pour l'autre."""
    return int.from_bytes(zlib.crc32(task.encode()).to_bytes(4, "big"), "big", signed=True)


class RunLock:
    """Verrous des tâches de l'exécution en cours, tenus par la connexion du verrou du pipeline. Les tâches exécutées en parallèle partagent la connexion, un mutex à l'appui."""

    def __init__(self, conn: Connection) -> None:
        self._conn = conn
        self._mutex = threading.Lock()

    def _execute(self, statement: TextClause, key: int) -> bool:
        with self._mutex:
            return bool(
                self._conn.execute(statement, {"cls": TASK_LOCK_CLASS, "key": key}).scalar_one()
            )

    @contextmanager
    def hold_task(self, task: str) -> Generator[None]:
        """Tient le verrou exclusif de la tâche `task` pendant le bloc. La prise attend la fin des transactions qui tiennent son verrou partagé."""
        key = task_lock_key(task)
        while not self._execute(_TRY_TASK_LOCK, key):
            time.sleep(_TASK_LOCK_POLL_S)
        try:
            yield
        finally:
            self._execute(_TASK_UNLOCK, key)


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


@contextmanager
def pipeline_lock() -> Generator[RunLock]:
    """Prend le verrou pour la durée du bloc, ou lève `PipelineAlreadyRunningError`. Renvoie les verrous des tâches, tenus par la même connexion.

    La sortie du bloc libère le verrou, comme la fin de la session détentrice : processus tué, conteneur arrêté.
    """
    with get_sync_engine().connect() as conn:
        conn.execute(
            text("SELECT set_config('application_name', :name, false)"), {"name": _identity()}
        )
        acquired: bool = conn.execute(
            text("SELECT pg_try_advisory_lock(:key)"), {"key": PIPELINE_LOCK_KEY}
        ).scalar_one()
        if not acquired:
            raise PipelineAlreadyRunningError(f"Pipeline déjà en cours : {_holder(conn)}.")
        log.debug("Verrou pipeline acquis (%s)", _identity())
        try:
            yield RunLock(conn)
        finally:
            conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": PIPELINE_LOCK_KEY})
