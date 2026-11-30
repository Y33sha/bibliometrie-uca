"""Relations entre structures (`structure_relations`) : types, d'après le cadre de référence des structures de la recherche (RNeST), et refus des cycles."""

from enum import StrEnum

from domain.errors import ValidationError


class StructureRelationType(StrEnum):
    """Type d'une relation entre une structure et sa structure parente. Reflet du type PostgreSQL `structure_relation_type`."""

    PRINCIPAL_SUPERVISOR = "principal_supervisor"
    """Tutelle principale : l'établissement signe la convention de l'entité et pilote sa stratégie scientifique."""
    ASSOCIATE_SUPERVISOR = "associate_supervisor"
    """Tutelle associée : l'établissement signe la convention et pilote une partie de l'entité."""
    PARTICIPANT = "participant"
    """Établissement apportant des moyens à l'entité, sans signer sa convention."""
    HOST = "host"
    """Établissement hébergeur de l'entité."""
    INTEGRATED = "integrated"
    """Composante d'une seule entité : équipe ou plateforme d'un laboratoire."""
    PARTICIPATING = "participating"
    """Entité contribuant à une autre entité, avec ses propres tutelles : laboratoire dans une fédération."""
    MEMBER = "member"
    """Entité regroupée dans une structure intermédiaire (institut), ou structure intermédiaire rattachée à un établissement."""
    GROUPING = "grouping"
    """Établissement regroupé dans un autre établissement : établissement-composante."""


PERIMETER_RELATION_TYPES: frozenset[StructureRelationType] = frozenset(
    {
        StructureRelationType.PRINCIPAL_SUPERVISOR,
        StructureRelationType.INTEGRATED,
        StructureRelationType.MEMBER,
        StructureRelationType.GROUPING,
    }
)
"""Types de relation qui étendent un périmètre de la structure parente à la structure."""


def check_can_create_relation(
    *,
    parent_id: int,
    child_id: int,
    ancestors_of_parent: frozenset[int],
) -> None:
    """Vérifie que la relation `parent_id → child_id` peut être créée.

    Args:
        ancestors_of_parent: ancêtres stricts de `parent_id`, toutes relations confondues.

    Raises:
        ValidationError: la relation relie une structure à elle-même ou ferme un cycle.
    """
    if parent_id == child_id:
        raise ValidationError(
            f"Auto-référence interdite dans structure_relations : parent_id == child_id ({parent_id})"
        )
    if child_id in ancestors_of_parent:
        raise ValidationError(
            f"Cycle détecté : la structure {child_id} est déjà un ancêtre "
            f"de la structure {parent_id} ; impossible de poser la relation "
            f"parent={parent_id} → child={child_id}."
        )
