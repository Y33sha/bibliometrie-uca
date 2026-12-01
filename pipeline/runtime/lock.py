"""Verrous consultatifs PostgreSQL : une seule exécution du pipeline à la fois sur une base, et une tâche à la fois face aux écritures de l'administration.

Deux `run_pipeline` en parallèle sur la même base déclenchent des interblocages Postgres et laissent des états incohérents. Le verrou est pris dans la base, donc il vaut quel que soit le poste ou le conteneur de l'exécution.

Le verrou tient à une session : la fermeture de sa connexion le libère, y compris quand le processus est tué ou son conteneur arrêté. La connexion détentrice sert seulement aux verrous et reste ouverte pendant toute l'exécution.

`application_name` contient le nom de machine et l'identifiant de processus : une exécution refusée nomme l'exécution détentrice du verrou.

La même connexion tient le verrou de chaque tâche pendant son exécution (`RunLock.hold_task`, `pipeline.runtime.task_locks`).
"""

from __future__ import annotations

import logging
import os
import socket
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import Connection, TextClause, text

from infrastructure.db.engine import get_sync_engine
from pipeline.runtime.task_locks import TASK_LOCK_CLASS, task_lock_key

log = logging.getLogger(__name__)

PIPELINE_LOCK_KEY = 8_014_552_301_774_233_001
"""Clé du verrou, tirée au hasard, propre à ce verrou parmi les verrous consultatifs du projet."""

_TASK_LOCK_POLL_S = 0.2
"""Délai entre deux tentatives de prise du verrou d'une tâche."""

_TRY_TASK_LOCK = text("SELECT pg_try_advisory_lock(:cls, :key)")

_TASK_UNLOCK = text("SELECT pg_advisory_unlock(:cls, :key)")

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
