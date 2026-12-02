"""Verrous du pipeline : une seule exécution à la fois sur une base, et une tâche à la fois face aux écritures de l'administration.

Les verrous sont dans PostgreSQL : les tests ouvrent deux sessions, comme deux exécutions lancées depuis deux conteneurs, ou une exécution et l'API.
"""

import os
import socket

import pytest
from sqlalchemy import create_engine, text

from pipeline.runtime.lock import (
    PIPELINE_LOCK_KEY,
    PipelineAlreadyRunningError,
    _holder,
    _identity,
    pipeline_lock,
)
from pipeline.runtime.task_locks import TASK_LOCK_CLASS, hold_tasks_shared, task_lock_key
from tests.integration.helpers.db import database_url


def test_une_seconde_execution_est_refusee(sa_engine_pipeline) -> None:  # noqa: ARG001 — installe l'engine
    with pipeline_lock():
        with pytest.raises(PipelineAlreadyRunningError):
            with pipeline_lock():
                pytest.fail("le verrou a été accordé deux fois")


def test_le_refus_nomme_l_execution_qui_occupe_la_place(sa_engine_pipeline) -> None:  # noqa: ARG001
    """Le message contient de quoi identifier l'exécution en cours, et donc l'arrêter."""
    with pipeline_lock():
        with pytest.raises(PipelineAlreadyRunningError) as refus:
            with pipeline_lock():
                pass

    message = str(refus.value)
    assert _identity() in message
    assert str(os.getpid()) in message


def test_un_nom_de_machine_long_garde_l_identifiant_de_processus(monkeypatch) -> None:
    """PostgreSQL tronque `application_name` : la valeur tient en 63 octets et garde l'identifiant de processus."""
    monkeypatch.setattr(socket, "gethostname", lambda: "runner-" + "x" * 80)
    identite = _identity()
    assert str(os.getpid()) in identite
    assert len(identite.encode()) <= 63


def test_la_sortie_du_bloc_rend_le_verrou(sa_engine_pipeline) -> None:  # noqa: ARG001
    with pipeline_lock():
        pass

    with pipeline_lock():
        pass


def test_une_execution_interrompue_rend_le_verrou(sa_engine_pipeline) -> None:  # noqa: ARG001
    """Une exception dans le bloc libère le verrou."""
    with pytest.raises(RuntimeError):
        with pipeline_lock():
            raise RuntimeError("phase en échec")

    with pipeline_lock():
        pass


def test_une_tache_en_cours_refuse_son_verrou_partage(sa_engine_pipeline) -> None:
    with pipeline_lock() as run_lock, run_lock.hold_task("persons.resolve_persons"):
        with sa_engine_pipeline.connect() as admin:
            occupees = hold_tasks_shared(
                admin, ["persons.resolve_persons", "finalize.publication_counts"]
            )
            admin.rollback()

    assert occupees == ["persons.resolve_persons"]


def test_la_fin_de_la_tache_rend_son_verrou_partage(sa_engine_pipeline) -> None:
    with pipeline_lock() as run_lock:
        with run_lock.hold_task("persons.resolve_persons"):
            pass
        with sa_engine_pipeline.connect() as admin:
            assert hold_tasks_shared(admin, ["persons.resolve_persons"]) == []
            admin.rollback()


def test_une_transaction_qui_tient_le_verrou_partage_retarde_la_tache(sa_engine_pipeline) -> None:
    """La tâche démarre seulement à la fin de la transaction de l'administration."""
    key = task_lock_key("persons.resolve_persons")
    with sa_engine_pipeline.connect() as admin, sa_engine_pipeline.connect() as pipeline:
        assert hold_tasks_shared(admin, ["persons.resolve_persons"]) == []
        prise = text("SELECT pg_try_advisory_lock(:cls, :key)")
        params = {"cls": TASK_LOCK_CLASS, "key": key}
        assert pipeline.execute(prise, params).scalar_one() is False
        admin.commit()
        assert pipeline.execute(prise, params).scalar_one() is True
        pipeline.execute(text("SELECT pg_advisory_unlock(:cls, :key)"), params)


def test_une_autre_base_du_cluster_ne_passe_pas_pour_le_detenteur(sa_engine_pipeline) -> None:
    """`pg_locks` couvre tout le cluster : le détenteur se cherche dans la base courante seule."""
    ailleurs = create_engine(database_url().set(database="postgres"))
    try:
        with ailleurs.connect() as conn:
            conn.execute(
                text("SELECT set_config('application_name', :nom, false)"),
                {"nom": "exécution sur une autre base"},
            )
            conn.execute(text("SELECT pg_advisory_lock(:cle)"), {"cle": PIPELINE_LOCK_KEY})
            try:
                with sa_engine_pipeline.connect() as local:
                    assert _holder(local) == "une autre exécution"
            finally:
                conn.execute(text("SELECT pg_advisory_unlock(:cle)"), {"cle": PIPELINE_LOCK_KEY})
    finally:
        ailleurs.dispose()
