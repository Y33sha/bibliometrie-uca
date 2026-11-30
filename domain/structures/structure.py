"""Types des structures de recherche et d'enseignement : laboratoire, école doctorale, université, hôpital…"""

from enum import StrEnum


class StructureType(StrEnum):
    """Type de structure. Reflet du type PostgreSQL `structure_type`."""

    UNIVERSITE = "universite"
    CHU = "chu"
    ECOLE = "ecole"
    ONR = "onr"
    """Organisme national de recherche."""
    LABO = "labo"
    """Unité de recherche : UMR ou UR."""
    EQUIPE = "equipe"
    PLATEFORME = "plateforme"
    UAR = "uar"
    """Unité d'appui et de recherche."""
    FEDERATION = "federation"
    """Fédération de recherche."""
    CIR = "cir"
    """Centre international de recherche."""
    INSTITUT = "institut"
    """Institut d'un établissement ou d'un organisme, qui regroupe des laboratoires."""
    SERVICE = "service"
    """Service d'un établissement : direction des systèmes d'information, bibliothèque universitaire."""
    SITE = "site"
    AUTRE = "autre"

    @property
    def is_affiliation(self) -> bool:
        """Vrai si un rattachement à une structure de ce type est une affiliation. Les formes de nom d'un site sont celles d'un lieu (commune, campus, code postal), qui sert de contexte à la reconnaissance d'autres structures (`requires_context_of`)."""
        return self is not StructureType.SITE
