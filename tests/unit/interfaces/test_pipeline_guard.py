"""Garde des écritures de l'administration pendant un run du pipeline (`interfaces.api.pipeline_guard`).

Règle : **toute route d'écriture déclare les données qu'elle écrit**, sauf l'ouverture et la fermeture de session. Une route d'écriture ajoutée sans garde fait échouer ce test.
"""

from fastapi.routing import APIRoute

from interfaces.api import pipeline_guard
from interfaces.api.app import app
from interfaces.api.pipeline_guard import PipelineGuard
from pipeline.external_writes import TASKS
from pipeline.public import CountryRecompute, SourceContributionPerimeterRecompute, Writes
from tests.helpers.api_routes import api_routes
from tests.helpers.schema import exists_in_schema

WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

WITHOUT_GUARD = frozenset({("POST", "/api/auth/login"), ("POST", "/api/auth/logout")})
"""Ouverture et fermeture de session : sans écriture lue par le pipeline."""

GUARD_IN_ROUTE = frozenset({("PUT", "/api/serials/{serial_id}")})
"""Routes qui choisissent leur garde d'après la requête (`hold_pipeline` dans le corps de la route)."""

BACKGROUND_WRITES = (CountryRecompute.REFRESH_WRITES, SourceContributionPerimeterRecompute.WRITES)
"""Écritures des tâches de fond de l'API (`deps._run_detached`)."""


def _write_routes() -> dict[tuple[str, str], APIRoute]:
    return {
        (method, route.path): route
        for route in api_routes(app.routes)
        for method in route.methods & WRITE_METHODS
    }


def _guarded(route: APIRoute) -> bool:
    return any(isinstance(d.call, PipelineGuard) for d in route.dependant.dependencies)


def test_chaque_route_d_ecriture_a_sa_garde():
    unguarded = sorted(
        key
        for key, route in _write_routes().items()
        if not _guarded(route) and key not in WITHOUT_GUARD | GUARD_IN_ROUTE
    )
    assert unguarded == []


def test_les_exceptions_designent_des_routes_d_ecriture():
    assert WITHOUT_GUARD | GUARD_IN_ROUTE <= _write_routes().keys()


def test_les_donnees_declarees_existent():
    """Une donnée déclarée existe dans le schéma, une tâche rejouée dans le pipeline."""
    declared = [
        *(value for value in vars(pipeline_guard).values() if isinstance(value, Writes)),
        *BACKGROUND_WRITES,
    ]
    assert sorted({item for w in declared for item in w.data if not exists_in_schema(item)}) == []
    assert sorted({task for w in declared for task in w.tasks if task not in TASKS}) == []
