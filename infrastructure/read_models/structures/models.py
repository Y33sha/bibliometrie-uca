"""Modèles de réponse : lectures sur les structures.

`StructureOut` et `NameFormOut` composent aussi la réponse des écritures sur les structures.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal

from application.ports.model import Model
from infrastructure.read_models._common import (
    FacetOption,
    PaginatedResponse,
)

StructureSort = Literal[
    "acronym_asc",
    "acronym_desc",
    "name_asc",
    "name_desc",
    "tutelles_asc",
    "tutelles_desc",
]


@dataclass(frozen=True, slots=True)
class StructureFilters:
    """Filtres de la liste des structures, de ses facettes et de son export.

    `perimeter_ids` et `perimeter_none` se combinent en OU.
    """

    search: str = ""
    types: list[str] = field(default_factory=list)
    tutelle_ids: list[int] = field(default_factory=list)
    perimeter_ids: list[int] = field(default_factory=list)
    """Périmètres des structures retenues, sous-structures comprises."""
    perimeter_none: bool = False
    """Retient les structures hors de tout périmètre."""


class StructureListItem(Model):
    """Ligne résumée d'une structure, dans la liste paginée et dans le référentiel complet."""

    id: int
    code: str
    name: str
    acronym: str | None
    type: str
    ror_id: str | None
    hal_collection: str | None
    end_date: date | None
    """Fin d'activité : une structure à date de fin passée est fermée."""
    perimeter_ids: list[int]
    """Périmètres qui contiennent la structure, directement ou par une tutelle ; vide hors de tout périmètre."""
    tutelles: list[RelatedStructureOut] | None
    """Tutelles de la structure."""


class StructureListResponse(PaginatedResponse):
    structures: list[StructureListItem]


class StructuresFacetsResponse(Model):
    """Facettes de la liste des structures. Chaque décompte écarte le filtre de sa propre facette."""

    types: list[FacetOption]
    """Options sans libellé, résolu par le client."""
    tutelles: list[FacetOption]
    perimeters: list[FacetOption]
    """Options terminées par l'option `none`, hors de tout périmètre."""


class StructureOut(Model):
    """Structure complète, renvoyée par GET, POST et PUT sur `/api/structures`."""

    id: int
    code: str
    name: str
    acronym: str | None
    type: str
    ror_id: str | None
    rnsr_ids: list[str] | None
    hal_collection: str | None
    api_ids: dict[str, list[str]] | None
    start_date: date | None
    end_date: date | None
    """Fin d'activité : une structure à date de fin passée est fermée."""


class RelatedStructureOut(Model):
    """Structure reliée par une relation (`structure_relations`) : structure parente ou structure fille."""

    id: int
    code: str
    name: str
    acronym: str | None
    type: str
    relation_id: int
    relation_type: str
    start_date: date | None
    end_date: date | None


class FiliationLinkOut(Model):
    """Structure reliée par une filiation (`structure_filiations`) : prédécesseur ou successeur."""

    id: int
    code: str
    name: str
    acronym: str | None
    type: str
    filiation_id: int
    filiation_type: str
    effective_date: date


class StructureRelationOut(Model):
    """Relation écrite, renvoyée par POST et PUT sur `/api/structures/relations`."""

    id: int
    parent_id: int
    child_id: int
    relation_type: str
    start_date: date | None
    end_date: date | None


class StructureFiliationOut(Model):
    """Filiation écrite, renvoyée par POST sur `/api/structures/filiations`."""

    id: int
    origin_id: int
    successor_id: int
    filiation_type: str
    effective_date: date


class NameFormOut(Model):
    """Forme de nom d'une structure."""

    id: int
    structure_id: int
    form_text: str
    is_word_boundary: bool
    is_excluding: bool
    requires_context_of: list[int] | None
    created_at: datetime | None = None


class StructureDetailResponse(Model):
    """Détail complet renvoyé par GET /api/structures/{id}."""

    structure: StructureOut
    parents: list[RelatedStructureOut]
    children: list[RelatedStructureOut]
    predecessors: list[FiliationLinkOut]
    successors: list[FiliationLinkOut]
    forms: list[NameFormOut]
    theses_count: int
    members_count: int
    """Personnes retenues à période de présence actuelle dans la structure."""
    has_partners: bool
    """La structure a au moins une organisation des coauteurs (`get_structure_partners`)."""
    has_addresses: bool
    """Les contributions des membres (`lab_members_scope`) ont au moins une adresse brute (`get_structure_addresses`)."""


class StructurePartner(Model):
    """Organisation des coauteurs d'une structure : un ROR des auteurs de ses publications."""

    ror_id: str
    name: str | None
    """Nom du référentiel ROR ; absent quand le ROR est plus récent que le référentiel importé."""
    country_code: str | None
    country_name: str | None
    types: list[str]
    publications: int
    """Nombre de copublications."""


@dataclass(frozen=True, slots=True)
class StructurePartnerFilters:
    """Filtres des organisations des coauteurs d'une structure et de leurs facettes. Une liste vide ne filtre pas."""

    years: list[int] = field(default_factory=list)
    """Années de publication des copublications."""
    countries: list[str] = field(default_factory=list)
    """Codes pays, en minuscules."""
    types: list[str] = field(default_factory=list)
    """Types d'organisation ROR."""


class StructurePartnersResponse(PaginatedResponse):
    """Organisations des coauteurs d'une structure, les plus fréquentes en tête."""

    partners: list[StructurePartner]


class StructurePartnersFacetsResponse(Model):
    """Facettes des organisations des coauteurs d'une structure. Chaque décompte écarte le filtre de sa propre facette."""

    years: list[FacetOption]
    """Années des copublications, chacune avec son nombre de publications."""
    countries: list[FacetOption]
    """Pays, chacun avec son nombre d'organisations."""
    types: list[FacetOption]
    """Types d'organisation ROR, chacun avec son nombre d'organisations."""


class StructureDeletionImpact(Model):
    """Données supprimées avec une structure."""

    name_forms: int
    relations: int
    filiations: int
    confirmed_links: int
    rejected_links: int
    perimeter_codes: list[str]
