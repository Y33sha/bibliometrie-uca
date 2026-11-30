"""Service des structures : écritures sur les structures, leurs relations, leurs filiations et leurs formes de nom.

Le repository valide `api_ids` à chaque écriture.
"""

from collections.abc import Set
from datetime import date

from application.audit_log import emit_event
from application.ports.pipeline.perimeter_structures import PerimeterStructures
from application.ports.repositories.perimeter_repository import PerimeterRepository
from application.ports.repositories.structure_repository import (
    FiliationCreate,
    NameFormCreate,
    NameFormUpdate,
    RelationCreate,
    RelationUpdate,
    StructureColumns,
    StructureCreate,
    StructureFiliationRow,
    StructureNameFormRow,
    StructureNameFormUpdateFields,
    StructureRelationColumns,
    StructureRelationRow,
    StructureRepository,
    StructureRow,
    StructureUpdate,
)
from domain.dates import check_period
from domain.errors import ConflictError, NotFoundError, ValidationError
from domain.identifiers import NormalizedIdentifier
from domain.normalize import normalize_text
from domain.structures.filiations import filiation_dates
from domain.structures.identifiers import HalCollection, RorId
from domain.structures.name_forms import is_short_form
from domain.structures.relations import check_can_create_relation
from domain.types import JsonValue


def _normalized(identifier: type[NormalizedIdentifier], raw: str | None, field: str) -> str | None:
    """Renvoie la forme normalisée d'un identifiant saisi, `None` pour une saisie vide.

    Raises:
        ValidationError: saisie invalide. Le message nomme le champ `field`.
    """
    if not raw or not raw.strip():
        return None
    parsed = identifier.try_parse(raw)
    if parsed is None:
        raise ValidationError(f"{field} invalide : {raw!r}")
    return parsed.value


def _columns(data: StructureCreate | StructureUpdate, provided: Set[str]) -> StructureColumns:
    """Renvoie les colonnes à écrire pour les champs `provided` de `data`. Un nom ou un type nul vaut champ non fourni.

    Raises:
        ValidationError: ROR ou collection HAL invalide.
    """
    columns = StructureColumns()
    if "name" in provided and data.name is not None:
        columns["name"] = data.name
    if "type" in provided and data.type is not None:
        columns["structure_type"] = data.type
    if "acronym" in provided:
        columns["acronym"] = data.acronym
    if "ror_id" in provided:
        columns["ror_id"] = _normalized(RorId, data.ror_id, "ror_id")
    if "rnsr_ids" in provided:
        columns["rnsr_ids"] = [i.strip() for i in data.rnsr_ids or () if i.strip()] or None
    if "hal_collection" in provided:
        columns["hal_collection"] = _normalized(
            HalCollection, data.hal_collection, "hal_collection"
        )
    if "api_ids" in provided:
        columns["api_ids"] = data.api_ids
    if "start_date" in provided:
        columns["start_date"] = data.start_date
    if "end_date" in provided:
        columns["end_date"] = data.end_date
    return columns


def _iso(value: date | None) -> str | None:
    return value.isoformat() if value else None


def _relation_payload(row: StructureRelationRow) -> dict[str, JsonValue]:
    """Renvoie la relation pour le journal d'audit."""
    return {
        "relation_id": row["id"],
        "parent_id": row["parent_id"],
        "child_id": row["child_id"],
        "relation_type": row["relation_type"],
        "start_date": _iso(row["start_date"]),
        "end_date": _iso(row["end_date"]),
    }


def _filiation_payload(row: StructureFiliationRow) -> dict[str, JsonValue]:
    """Renvoie la filiation pour le journal d'audit."""
    return {
        "filiation_id": row["id"],
        "origin_id": row["origin_id"],
        "successor_id": row["successor_id"],
        "filiation_type": row["filiation_type"],
        "effective_date": _iso(row["effective_date"]),
    }


class StructureService:
    """Écritures sur les structures, leurs relations, leurs filiations et leurs formes de nom.

    Un changement de dates de validité, de relation ou de filiation, ou une suppression de structure, recalcule les structures des périmètres (`PerimeterStructures`).
    """

    def __init__(
        self,
        *,
        structures: StructureRepository,
        perimeters: PerimeterRepository,
        perimeter_structures: PerimeterStructures,
    ) -> None:
        self._structures = structures
        self._perimeters = perimeters
        self._perimeter_structures = perimeter_structures

    # ── Structures ──

    def create_structure(self, create: StructureCreate) -> StructureRow:
        """Crée une structure et renvoie la ligne écrite.

        Raises:
            ValidationError: `ror_id` ou `hal_collection` mal formé, `api_ids` non conforme, début postérieur à la fin.
        """
        check_period(create.start_date, create.end_date)
        row = self._structures.add(create.code, _columns(create, set(StructureCreate.model_fields)))
        emit_event(
            "structure.created",
            "structure",
            row["id"],
            {"code": create.code, "name": create.name, "type": create.type},
        )
        return row

    def update_structure(self, structure_id: int, update: StructureUpdate) -> StructureRow:
        """Écrit les champs fournis de la structure et renvoie la ligne écrite. `null` efface un champ facultatif, et vaut champ non fourni sur le nom ou le type. Un changement des dates de validité recalcule les structures des périmètres.

        Raises:
            NotFoundError: structure introuvable.
            ValidationError: aucun champ fourni, valeur invalide, début postérieur à la fin.
        """
        columns = _columns(update, update.model_fields_set)
        if not columns:
            raise ValidationError("Aucun champ à mettre à jour")
        dated = "start_date" in columns or "end_date" in columns
        if dated:
            validity = self._structures.get_validity(structure_id)
            if validity is None:
                raise NotFoundError(f"Structure {structure_id} introuvable")
            check_period(
                columns.get("start_date", validity["start_date"]),
                columns.get("end_date", validity["end_date"]),
            )
        row = self._structures.update(structure_id, columns)
        if row is None:
            raise NotFoundError(f"Structure {structure_id} introuvable")
        if dated:
            self._perimeter_structures.refresh()
        emit_event(
            "structure.updated",
            "structure",
            structure_id,
            {"fields": sorted(columns)},
        )
        return row

    def delete_structure(self, structure_id: int) -> None:
        """Supprime une structure. Lève `NotFoundError` si elle n'existe pas.

        La base supprime en cascade ses formes de nom, ses relations, ses filiations et ses liens adresse-structure, confirmés compris (`ON DELETE CASCADE`). La structure est retirée des racines de tout périmètre, puis les structures des périmètres sont recalculées.
        """
        snapshot = self._structures.delete_structure(structure_id)
        if snapshot is None:
            raise NotFoundError(f"Structure {structure_id} introuvable")
        self._perimeters.remove_structure_from_all_perimeters(structure_id)
        self._perimeter_structures.refresh()
        # L'instantané contient les lignes supprimées en cascade. Une suppression par erreur reste donc réparable à la main.
        emit_event("structure.deleted", "structure", structure_id, snapshot)

    # ── Relations (structure_relations) ──

    def create_relation(self, create: RelationCreate) -> StructureRelationRow:
        """Crée une relation, puis recalcule les structures des périmètres. Renvoie la ligne insérée.

        Raises:
            ValidationError: structure reliée à elle-même, cycle (l'enfant est déjà un ancêtre du parent), début postérieur à la fin.
            ConflictError: relation déjà présente (même parent, enfant, type et date de début).
        """
        check_can_create_relation(
            parent_id=create.parent_id,
            child_id=create.child_id,
            ancestors_of_parent=self._structures.get_ancestor_ids(create.parent_id),
        )
        check_period(create.start_date, create.end_date)
        row = self._structures.create_relation(
            parent_id=create.parent_id,
            child_id=create.child_id,
            columns=StructureRelationColumns(
                relation_type=create.relation_type,
                start_date=create.start_date,
                end_date=create.end_date,
            ),
        )
        if row is None:
            raise ConflictError("Relation déjà présente")
        self._perimeter_structures.refresh()
        emit_event(
            "structure_relation.created", "structure", create.child_id, _relation_payload(row)
        )
        return row

    def update_relation(self, relation_id: int, update: RelationUpdate) -> StructureRelationRow:
        """Écrit le type ou les dates fournis de la relation, puis recalcule les structures des périmètres. `null` efface une date et vaut champ non fourni sur le type.

        Raises:
            NotFoundError: relation introuvable.
            ValidationError: aucun champ fourni, début postérieur à la fin.
        """
        provided = update.model_fields_set
        columns = StructureRelationColumns()
        if "relation_type" in provided and update.relation_type is not None:
            columns["relation_type"] = update.relation_type
        if "start_date" in provided:
            columns["start_date"] = update.start_date
        if "end_date" in provided:
            columns["end_date"] = update.end_date
        if not columns:
            raise ValidationError("Aucun champ à mettre à jour")
        current = self._structures.find_relation(relation_id)
        if current is None:
            raise NotFoundError(f"Relation {relation_id} introuvable")
        check_period(
            columns.get("start_date", current["start_date"]),
            columns.get("end_date", current["end_date"]),
        )
        row = self._structures.update_relation(relation_id, columns)
        if row is None:
            raise NotFoundError(f"Relation {relation_id} introuvable")
        self._perimeter_structures.refresh()
        emit_event(
            "structure_relation.updated", "structure", row["child_id"], _relation_payload(row)
        )
        return row

    def delete_relation(self, relation_id: int) -> None:
        """Supprime une relation, puis recalcule les structures des périmètres. Lève `NotFoundError` si elle n'existe pas."""
        row = self._structures.delete_relation(relation_id)
        if not row:
            raise NotFoundError(f"Relation {relation_id} introuvable")
        self._perimeter_structures.refresh()
        emit_event(
            "structure_relation.deleted", "structure", row["child_id"], _relation_payload(row)
        )

    # ── Filiations (structure_filiations) ──

    def create_filiation(self, create: FiliationCreate) -> StructureFiliationRow:
        """Crée une filiation et écrit les dates de validité imposées aux deux structures (`filiation_dates`), puis recalcule les structures des périmètres. Renvoie la ligne insérée.

        Raises:
            NotFoundError: structure introuvable.
            ValidationError: structure issue d'elle-même, date de validité en place différente de la date imposée, période inversée.
            ConflictError: structures déjà reliées par une filiation.
        """
        origin = self._structures.get_validity(create.origin_id)
        successor = self._structures.get_validity(create.successor_id)
        if origin is None or successor is None:
            raise NotFoundError("Structure introuvable")
        dates = filiation_dates(
            create.filiation_type,
            create.effective_date,
            origin_id=create.origin_id,
            successor_id=create.successor_id,
            origin_end=origin["end_date"],
            successor_start=successor["start_date"],
        )
        if dates.origin_end is not None:
            check_period(origin["start_date"], dates.origin_end)
            self._structures.update(create.origin_id, StructureColumns(end_date=dates.origin_end))
        if dates.successor_start is not None:
            check_period(dates.successor_start, successor["end_date"])
            self._structures.update(
                create.successor_id, StructureColumns(start_date=dates.successor_start)
            )
        row = self._structures.create_filiation(
            origin_id=create.origin_id,
            successor_id=create.successor_id,
            filiation_type=create.filiation_type,
            effective_date=create.effective_date,
        )
        if row is None:
            raise ConflictError("Ces deux structures sont déjà reliées par une filiation")
        self._perimeter_structures.refresh()
        emit_event(
            "structure_filiation.created", "structure", create.successor_id, _filiation_payload(row)
        )
        return row

    def delete_filiation(self, filiation_id: int) -> None:
        """Supprime une filiation. Les dates de validité des deux structures restent en place. Lève `NotFoundError` si la filiation n'existe pas."""
        row = self._structures.delete_filiation(filiation_id)
        if not row:
            raise NotFoundError(f"Filiation {filiation_id} introuvable")
        emit_event(
            "structure_filiation.deleted", "structure", row["successor_id"], _filiation_payload(row)
        )

    # ── Formes de nom (structure_name_forms) ──

    def create_name_form(self, create: NameFormCreate) -> StructureNameFormRow:
        """Crée une forme de nom et renvoie la ligne insérée."""
        form_text_normalized = normalize_text(create.form_text)
        row = self._structures.create_name_form(
            structure_id=create.structure_id,
            form_text_normalized=form_text_normalized,
            # Une forme courte impose la frontière de mot. Une contrainte CHECK garantit l'invariant.
            is_word_boundary=create.is_word_boundary or is_short_form(form_text_normalized),
            is_excluding=create.is_excluding,
            requires_context_of=create.requires_context_of,
        )
        emit_event(
            "structure_name_form.created",
            "structure",
            create.structure_id,
            {"form_id": row["id"], "form_text": row["form_text"]},
        )
        return row

    def update_name_form(self, form_id: int, update: NameFormUpdate) -> StructureNameFormRow:
        """Met à jour une forme de nom et renvoie la ligne modifiée. `null` efface `requires_context_of`, et vaut champ non fourni sur un autre champ.

        Raises:
            NotFoundError: forme introuvable.
            ValidationError: aucun champ fourni.
        """
        existing = self._structures.find_name_form(form_id)
        if existing is None:
            raise NotFoundError(f"Forme {form_id} introuvable")

        provided = update.model_fields_set
        update_fields: StructureNameFormUpdateFields = {}
        if "form_text" in provided and update.form_text is not None:
            update_fields["form_text"] = normalize_text(update.form_text)
        if "is_word_boundary" in provided and update.is_word_boundary is not None:
            update_fields["is_word_boundary"] = update.is_word_boundary
        if "is_excluding" in provided and update.is_excluding is not None:
            update_fields["is_excluding"] = update.is_excluding
        if "requires_context_of" in provided:
            update_fields["requires_context_of"] = update.requires_context_of or None

        if not update_fields:
            raise ValidationError("Aucun champ à mettre à jour")

        # Une forme courte impose la frontière de mot. Une contrainte CHECK garantit l'invariant.
        # Texte effectif : le nouveau s'il est fourni, sinon celui déjà en base.
        effective_form_text = update_fields.get("form_text", existing["form_text"])
        if is_short_form(effective_form_text):
            update_fields["is_word_boundary"] = True

        row = self._structures.update_name_form_fields(form_id, update_fields)
        emit_event(
            "structure_name_form.updated",
            "structure",
            existing["structure_id"],
            {"form_id": form_id, "fields": sorted(update_fields)},
        )
        return row

    def delete_name_form(self, form_id: int) -> None:
        """Supprime une forme de nom. Lève `NotFoundError` si elle n'existe pas."""
        row = self._structures.delete_name_form(form_id)
        if not row:
            raise NotFoundError(f"Forme {form_id} introuvable")
        emit_event(
            "structure_name_form.deleted",
            "structure",
            row["structure_id"],
            {"form_id": form_id, "form_text": row["form_text"]},
        )
