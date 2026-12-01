"""Contexte d'exécution des tâches du pipeline.

Le contexte regroupe les dépendances communes à toutes les tâches et les options du run, et recueille la durée des tâches.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field

from sqlalchemy import Connection

from domain.sources.registry import DEFAULT_SOURCES
from pipeline.runtime.config import YearRange
from pipeline.runtime.modes import MODES, ModePolicy
from pipeline.runtime.task_locks import no_task_lock

# Fabrique de transaction gérée en context-manager : commit en sortie de bloc si succès, rollback sur exception. Une phase ouvre une transaction par tâche.
OpenTransaction = Callable[[], AbstractContextManager[Connection]]

# Contrôle des identifiants d'accès : motif d'absence des identifiants d'une source, ou `None` s'ils sont utilisables.
CredentialsMissing = Callable[[str], str | None]

# Débit consenti à une source, en requêtes par seconde, ou `None` sans plafond.
RequestBudget = Callable[[str], float | None]

# Verrou d'une tâche, désignée par son nom qualifié, tenu pendant son exécution (`pipeline.runtime.lock.RunLock.hold_task`).
HoldTask = Callable[[str], AbstractContextManager[None]]


@dataclass(frozen=True, slots=True)
class RunOptions:
    """Options d'un run, posées par la ligne de commande.

    Toutes les phases reçoivent les mêmes options et lisent celles qui les concernent.
    """

    mode: str = "full"
    sources: frozenset[str] = DEFAULT_SOURCES
    """Sources interrogées par le run (`--sources`), par défaut toutes hors sources sur option."""
    years: YearRange | None = None
    """Années du run (`--years`). `None` : de la première année configurée à l'année courante."""
    rebuild_publications: bool = False
    rebuild_author_grouping: bool = False
    rebuild_persons: bool = False
    rebuild_subjects: bool = False
    raw_store: bool = False

    @property
    def policy(self) -> ModePolicy:
        """Politique du mode du run (`MODES`)."""
        return MODES[self.mode]


@dataclass(frozen=True, slots=True)
class PhaseContext:
    """Dépendances d'exécution d'une phase."""

    open_tx: OpenTransaction
    logger: logging.Logger
    options: RunOptions
    maintain: Callable[[str], None]
    """Lance `VACUUM` et `ANALYZE` sur une table, hors transaction."""
    credentials_missing: CredentialsMissing
    request_budget: RequestBudget
    hold_task: HoldTask = no_task_lock
    phase: str | None = None
    """Phase en cours, qui qualifie le nom de ses tâches (`qualified_task_name`). `None` pour une tâche de l'orchestrateur."""
    task_durations: dict[str, float] = field(default_factory=dict)
    """Durée en secondes de chaque tâche exécutée, par nom de tâche, écrite par l'exécuteur des tâches (`execute_tasks`)."""
