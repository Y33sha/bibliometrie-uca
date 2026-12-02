"""Router des paramètres clé-valeur du pipeline. Sert `/api/config/*`.

La table `config` contient les réglages d'exploitation : années couvertes, choix des périmètres par phase, types de structure affichés. La définition des périmètres eux-mêmes appartient au router `perimeters.py`.
"""

from typing import cast

from fastapi import APIRouter, Depends

from application.services.config import ConfigService
from domain.users import SessionUser
from infrastructure.read_models.config.models import (
    ConfigItem,
)
from infrastructure.read_models.config.queries import ConfigQueries, config_item
from infrastructure.read_models.perimeters.models import (
    InstitutionOut,
)
from infrastructure.read_models.perimeters.queries import PerimetersQueries
from interfaces.api.deps import (
    config_queries,
    config_service,
    perimeters_queries,
    session_user,
)
from interfaces.api.models import ConfigValueUpdate
from interfaces.api.pipeline_guard import CONFIG, guarded

router = APIRouter(prefix="/api/config", tags=["config"])


@router.get("", response_model=list[ConfigItem])
def list_config(
    user: SessionUser | None = Depends(session_user),
    queries: ConfigQueries = Depends(config_queries),
) -> list[ConfigItem]:
    """Liste les paramètres applicatifs (clé, valeur JSON, description), triés par clé.

    Sans le rôle admin, la lecture se restreint à la liste blanche `PUBLIC_CONFIG_KEYS`.
    """
    return queries.list_config(public_only=user is None or not user.is_admin)


@router.get("/institution", response_model=InstitutionOut)
def institution(queries: PerimetersQueries = Depends(perimeters_queries)) -> InstitutionOut:
    """Renvoie l'établissement servi par l'instance : nom et structures racines du périmètre des personnes, titre de l'application."""
    return queries.institution()


@router.put("/{key}", response_model=ConfigItem, dependencies=guarded(CONFIG))
def update_config(
    key: str,
    body: ConfigValueUpdate,
    config: ConfigService = Depends(config_service),
) -> ConfigItem:
    """Met à jour la valeur d'un paramètre applicatif.

    L'écriture exige une session : le middleware garde toutes les méthodes autres que `GET`. Les clés sont déclarées dans les migrations : la route modifie une clé existante, et une clé inconnue renvoie 404.
    """
    row = config.update_config_value(key, body.value)
    return config_item(cast(str, row["key"]), row["value"], cast("str | None", row["description"]))
