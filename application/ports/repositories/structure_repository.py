"""Port StructureRepository : accès aux structures, à leurs relations et à leurs formes de nom."""

from datetime import date, datetime
from typing import Protocol, TypedDict

from application.ports.model import Model
from domain.structures.filiations import FiliationType
from domain.structures.relations import StructureRelationType
from domain.structures.structure import StructureType
from domain.types import JsonValue


class StructureCreate(Model):
    """Champs d'une structure à créer."""

    code: str
    name: str
    acronym: str | None = None
    type: StructureType
    ror_id: str | None = None
    rnsr_ids: list[str] | None = None
    hal_collection: str | None = None
    api_ids: dict[str, str | list[str]] | None = None
    """Une valeur seule (`str`) devient une liste à l'écriture (`StructureApiIds`)."""
    start_date: date | None = None
    end_date: date | None = None
    """Fin d'activité : une structure à date de fin passée est fermée."""


class RelationCreate(Model):
    """Relation à créer entre une structure (`child_id`) et sa structure parente (`parent_id`)."""

    parent_id: int
    child_id: int
    relation_type: StructureRelationType = StructureRelationType.PRINCIPAL_SUPERVISOR
    start_date: date | None = None
    end_date: date | None = None


class RelationUpdate(Model):
    """Champs modifiables d'une relation. Seuls les champs fournis sont écrits. `null` efface une date et vaut champ non fourni sur le type."""

    relation_type: StructureRelationType | None = None
    start_date: date | None = None
    end_date: date | None = None


class FiliationCreate(Model):
    """Filiation à créer entre une structure d'origine et une structure issue."""

    origin_id: int
    successor_id: int
    filiation_type: FiliationType = FiliationType.MERGER
    effective_date: date


class NameFormCreate(Model):
    """Champs d'une forme de nom de structure à créer."""

    structure_id: int
    form_text: str
    is_word_boundary: bool = False
    is_excluding: bool = False
    requires_context_of: list[int] | None = None


class StructureUpdate(Model):
    """Champs modifiables d'une structure. Seuls les champs fournis sont écrits. `null` efface un champ facultatif."""

    name: str | None = None
    acronym: str | None = None
    type: StructureType | None = None
    ror_id: str | None = None
    rnsr_ids: list[str] | None = None
    hal_collection: str | None = None
    api_ids: dict[str, str | list[str]] | None = None
    start_date: date | None = None
    end_date: date | None = None


class NameFormUpdate(Model):
    """Champs modifiables d'une forme de nom de structure. Seuls les champs fournis sont écrits."""

    form_text: str | None = None
    is_word_boundary: bool | None = None
    is_excluding: bool | None = None
    requires_context_of: list[int] | None = None
    """`null` efface la valeur."""


class StructureColumns(TypedDict, total=False):
    """Colonnes de `structures` à écrire. Le ROR et la collection HAL sont déjà normalisés."""

    name: str
    structure_type: StructureType
    acronym: str | None
    ror_id: str | None
    rnsr_ids: list[str] | None
    hal_collection: str | None
    api_ids: dict[str, str | list[str]] | None
    """Validé et normalisé par le repository (`StructureApiIds`)."""
    start_date: date | None
    end_date: date | None


class StructureRow(TypedDict):
    """Structure écrite, renvoyée par la création et la mise à jour."""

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


class StructureValidity(TypedDict):
    """Période de validité d'une structure."""

    start_date: date | None
    end_date: date | None


class StructureNameFormUpdateFields(TypedDict, total=False):
    """Champs d'une forme de nom à écrire, `form_text` déjà normalisé."""

    form_text: str
    is_word_boundary: bool
    is_excluding: bool
    requires_context_of: list[int] | None


class StructureRelationColumns(TypedDict, total=False):
    """Colonnes de `structure_relations` à écrire."""

    relation_type: StructureRelationType
    start_date: date | None
    end_date: date | None


class StructureRelationRow(TypedDict):
    """Relation renvoyée par la création, la mise à jour et la suppression."""

    id: int
    parent_id: int
    child_id: int
    relation_type: str
    start_date: date | None
    end_date: date | None


class StructureFiliationRow(TypedDict):
    """Filiation renvoyée par la création et la suppression."""

    id: int
    origin_id: int
    successor_id: int
    filiation_type: str
    effective_date: date


class StructureNameFormRow(TypedDict):
    """Forme de nom de structure, renvoyée par la création et la mise à jour."""

    id: int
    structure_id: int
    form_text: str
    created_at: datetime | None
    is_word_boundary: bool
    requires_context_of: list[int] | None
    is_excluding: bool


class StructureNameFormDeletedRow(TypedDict):
    """Forme de nom supprimée : sa structure et son texte, pour l'audit."""

    structure_id: int
    form_text: str


class StructureRepository(Protocol):
    """Accès aux structures, à leurs relations et à leurs formes de nom."""

    # ── structures ────────────────────────────────────────────────

    def add(self, code: str, columns: StructureColumns) -> StructureRow:
        """Insère une structure et renvoie la ligne écrite. `columns` contient au moins le nom et le type. Lève `ValidationError` si `api_ids` est invalide."""
        ...

    def update(self, structure_id: int, columns: StructureColumns) -> StructureRow | None:
        """Écrit les colonnes fournies et renvoie la ligne écrite, ou `None` si la structure est introuvable. Le code reste. Lève `ValidationError` si `api_ids` est invalide."""
        ...

    def delete_structure(self, structure_id: int) -> dict[str, JsonValue] | None:
        """Supprime la structure et renvoie son instantané, ou `None` si la structure est introuvable.

        L'instantané, pris avant la suppression, contient la ligne `structures`, les formes de nom, les relations (`parent_relations`, `child_relations`) et les filiations. Il contient aussi les liens adresse-structure confirmés, rejetés ou manuels (listes d'`address_id`), et les périmètres ayant la structure pour racine.
        """
        ...

    def get_validity(self, structure_id: int) -> StructureValidity | None:
        """Renvoie la période de validité de la structure, ou `None` si la structure est introuvable."""
        ...

    # ── structure_relations ───────────────────────────────────────

    def get_ancestor_ids(self, structure_id: int) -> frozenset[int]:
        """Renvoie les ancêtres de la structure dans le graphe des relations, tous types confondus, sans la structure elle-même."""
        ...

    def create_relation(
        self,
        *,
        parent_id: int,
        child_id: int,
        columns: StructureRelationColumns,
    ) -> StructureRelationRow | None:
        """Crée une relation et renvoie la ligne, ou `None` si elle existe déjà (même parent, enfant, type et date de début)."""
        ...

    def find_relation(self, relation_id: int) -> StructureRelationRow | None:
        """Charge une relation, pour édition."""
        ...

    def update_relation(
        self, relation_id: int, columns: StructureRelationColumns
    ) -> StructureRelationRow | None:
        """Écrit les colonnes fournies et renvoie la ligne écrite, ou `None` si la relation est introuvable."""
        ...

    def delete_relation(self, relation_id: int) -> StructureRelationRow | None: ...

    # ── structure_filiations ──────────────────────────────────────

    def create_filiation(
        self,
        *,
        origin_id: int,
        successor_id: int,
        filiation_type: FiliationType,
        effective_date: date,
    ) -> StructureFiliationRow | None:
        """Crée une filiation et renvoie la ligne, ou `None` si les deux structures sont déjà reliées."""
        ...

    def delete_filiation(self, filiation_id: int) -> StructureFiliationRow | None: ...

    # ── structure_name_forms ───────────────────────────────────────

    def find_name_form(self, form_id: int) -> StructureNameFormRow | None:
        """Charge une forme de nom de structure, pour édition. La lecture pour l'API est `StructuresQueries.get_name_form`."""
        ...

    def create_name_form(
        self,
        *,
        structure_id: int,
        form_text_normalized: str,
        is_word_boundary: bool,
        is_excluding: bool,
        requires_context_of: list[int] | None,
    ) -> StructureNameFormRow: ...

    def update_name_form_fields(
        self,
        form_id: int,
        fields: StructureNameFormUpdateFields,
    ) -> StructureNameFormRow:
        """Écrit les champs donnés (`StructureNameFormUpdateFields`) et renvoie la ligne. Lève `NotFoundError` si la forme est introuvable."""
        ...

    def delete_name_form(self, form_id: int) -> StructureNameFormDeletedRow | None: ...
