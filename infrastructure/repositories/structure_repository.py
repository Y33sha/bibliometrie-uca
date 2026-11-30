"""Repository PostgreSQL des structures, de leurs relations, de leurs filiations et de leurs formes de nom."""

from datetime import date
from typing import cast

from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import Connection, Text, bindparam, cast as sql_cast, delete, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from application.ports.repositories.structure_repository import (
    StructureColumns,
    StructureFiliationRow,
    StructureNameFormDeletedRow,
    StructureNameFormRow,
    StructureNameFormUpdateFields,
    StructureRelationColumns,
    StructureRelationRow,
    StructureRepository,
    StructureRow,
    StructureValidity,
)
from domain.errors import NotFoundError, ValidationError
from domain.structures.filiations import FiliationType
from domain.types import JsonValue
from infrastructure.db.tables import (
    structure_filiations,
    structure_name_forms,
    structure_relations,
    structures,
)
from infrastructure.jsonb_models.structure import StructureApiIds

_RELATION_COLUMNS = (
    structure_relations.c.id,
    structure_relations.c.parent_id,
    structure_relations.c.child_id,
    sql_cast(structure_relations.c.relation_type, Text).label("relation_type"),
    structure_relations.c.start_date,
    structure_relations.c.end_date,
)
"""Colonnes de `structure_relations` renvoyées par l'insertion, la mise à jour et la suppression (`StructureRelationRow`)."""

_FILIATION_COLUMNS = (
    structure_filiations.c.id,
    structure_filiations.c.origin_id,
    structure_filiations.c.successor_id,
    sql_cast(structure_filiations.c.filiation_type, Text).label("filiation_type"),
    structure_filiations.c.effective_date,
)
"""Colonnes de `structure_filiations` renvoyées par l'insertion et la suppression (`StructureFiliationRow`)."""

_NAME_FORM_COLUMNS = (
    structure_name_forms.c.id,
    structure_name_forms.c.structure_id,
    structure_name_forms.c.form_text,
    structure_name_forms.c.created_at,
    structure_name_forms.c.is_word_boundary,
    structure_name_forms.c.requires_context_of,
    structure_name_forms.c.is_excluding,
)
"""Colonnes de `structure_name_forms` renvoyées par create / update / get (RETURNING ou SELECT)."""


_STRUCTURE_COLUMNS = (
    structures.c.id,
    structures.c.code,
    structures.c.name,
    structures.c.acronym,
    sql_cast(structures.c.structure_type, Text).label("type"),
    structures.c.ror_id,
    structures.c.rnsr_ids,
    structures.c.hal_collection,
    structures.c.api_ids,
    structures.c.start_date,
    structures.c.end_date,
)
"""Colonnes de `structures` renvoyées par l'insertion et la mise à jour (`StructureRow`)."""


def _normalize_api_ids(raw: dict[str, str | list[str]] | None) -> dict[str, list[str]] | None:
    """Renvoie la forme normalisée de `api_ids` (`StructureApiIds`), ou `None` pour une entrée vide. Lève `ValidationError` si le schéma est violé.

    La validation se fait dans le repository : toute écriture passe par lui, y compris celle des scripts hors couche application.
    """
    if not raw:
        return None
    try:
        return StructureApiIds(**raw).to_dict() or None
    except PydanticValidationError as e:
        raise ValidationError(f"api_ids invalide : {e}") from e


def _values(columns: StructureColumns) -> dict[str, object]:
    """Renvoie les valeurs SQL des colonnes fournies, `api_ids` validé et normalisé."""
    values: dict[str, object] = dict(columns)
    if "api_ids" in columns:
        values["api_ids"] = _normalize_api_ids(columns["api_ids"])
    return values


class PgStructureRepository(StructureRepository):
    """Accès PostgreSQL sync aux structures, à leurs relations et à leurs formes de nom."""

    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    # ── structures ─────────────────────────────────────────────────

    def add(self, code: str, columns: StructureColumns) -> StructureRow:
        row = self._conn.execute(
            structures.insert().values(code=code, **_values(columns)).returning(*_STRUCTURE_COLUMNS)
        ).one()
        return cast(StructureRow, dict(row._mapping))

    def update(self, structure_id: int, columns: StructureColumns) -> StructureRow | None:
        row = self._conn.execute(
            update(structures)
            .where(structures.c.id == structure_id)
            .values(**_values(columns))
            .returning(*_STRUCTURE_COLUMNS)
        ).first()
        return cast(StructureRow, dict(row._mapping)) if row else None

    def delete_structure(self, structure_id: int) -> dict[str, JsonValue] | None:
        snapshot = self._conn.execute(
            text("""
                SELECT jsonb_build_object(
                    'structure', to_jsonb(s),
                    'name_forms', COALESCE(
                        (SELECT jsonb_agg(to_jsonb(f) - 'structure_id' ORDER BY f.id)
                         FROM structure_name_forms f WHERE f.structure_id = s.id),
                        '[]'::jsonb),
                    'parent_relations', COALESCE(
                        (SELECT jsonb_agg(to_jsonb(r) ORDER BY r.id)
                         FROM structure_relations r WHERE r.child_id = s.id),
                        '[]'::jsonb),
                    'child_relations', COALESCE(
                        (SELECT jsonb_agg(to_jsonb(r) ORDER BY r.id)
                         FROM structure_relations r WHERE r.parent_id = s.id),
                        '[]'::jsonb),
                    'filiations', COALESCE(
                        (SELECT jsonb_agg(to_jsonb(f) ORDER BY f.id)
                         FROM structure_filiations f WHERE s.id IN (f.origin_id, f.successor_id)),
                        '[]'::jsonb),
                    'confirmed_address_ids', ARRAY(
                        SELECT address_id FROM address_structures
                        WHERE structure_id = s.id AND is_confirmed),
                    'rejected_address_ids', ARRAY(
                        SELECT address_id FROM address_structures
                        WHERE structure_id = s.id AND NOT is_confirmed),
                    'manual_address_ids', ARRAY(
                        SELECT address_id FROM address_structures
                        WHERE structure_id = s.id AND matched_form_id IS NULL),
                    'perimeter_codes', ARRAY(
                        SELECT code FROM perimeters WHERE s.id = ANY(root_structure_ids))
                )
                FROM structures s WHERE s.id = :id
            """),
            {"id": structure_id},
        ).scalar()
        if snapshot is None:
            return None
        self._conn.execute(delete(structures).where(structures.c.id == structure_id))
        return cast(dict[str, JsonValue], snapshot)

    def get_validity(self, structure_id: int) -> StructureValidity | None:
        row = self._conn.execute(
            select(structures.c.start_date, structures.c.end_date).where(
                structures.c.id == structure_id
            )
        ).first()
        return cast(StructureValidity, dict(row._mapping)) if row else None

    # ── structure_relations ───────────────────────────────────────

    def get_ancestor_ids(self, structure_id: int) -> frozenset[int]:
        # Remontée récursive `child → parent` à travers `structure_relations`. Le résultat est sans `structure_id` lui-même.
        stmt = text(
            """
            WITH RECURSIVE ancestors(id) AS (
                SELECT parent_id FROM structure_relations
                WHERE child_id = :sid
                UNION
                SELECT sr.parent_id FROM structure_relations sr
                JOIN ancestors a ON a.id = sr.child_id
            )
            SELECT id FROM ancestors
            """
        ).bindparams(bindparam("sid", structure_id))
        result = self._conn.execute(stmt)
        return frozenset(row[0] for row in result)

    def create_relation(
        self,
        *,
        parent_id: int,
        child_id: int,
        columns: StructureRelationColumns,
    ) -> StructureRelationRow | None:
        stmt = (
            pg_insert(structure_relations)
            .values(parent_id=parent_id, child_id=child_id, **columns)
            .on_conflict_do_nothing(constraint="structure_relations_key")
            .returning(*_RELATION_COLUMNS)
        )
        row = self._conn.execute(stmt).first()
        return cast(StructureRelationRow, dict(row._mapping)) if row else None

    def find_relation(self, relation_id: int) -> StructureRelationRow | None:
        row = self._conn.execute(
            select(*_RELATION_COLUMNS).where(structure_relations.c.id == relation_id)
        ).first()
        return cast(StructureRelationRow, dict(row._mapping)) if row else None

    def update_relation(
        self, relation_id: int, columns: StructureRelationColumns
    ) -> StructureRelationRow | None:
        stmt = (
            update(structure_relations)
            .where(structure_relations.c.id == relation_id)
            .values(**columns)
            .returning(*_RELATION_COLUMNS)
        )
        row = self._conn.execute(stmt).first()
        return cast(StructureRelationRow, dict(row._mapping)) if row else None

    def delete_relation(self, relation_id: int) -> StructureRelationRow | None:
        stmt = (
            delete(structure_relations)
            .where(structure_relations.c.id == relation_id)
            .returning(*_RELATION_COLUMNS)
        )
        row = self._conn.execute(stmt).first()
        return cast(StructureRelationRow, dict(row._mapping)) if row else None

    # ── structure_filiations ──────────────────────────────────────

    def create_filiation(
        self,
        *,
        origin_id: int,
        successor_id: int,
        filiation_type: FiliationType,
        effective_date: date,
    ) -> StructureFiliationRow | None:
        stmt = (
            pg_insert(structure_filiations)
            .values(
                origin_id=origin_id,
                successor_id=successor_id,
                filiation_type=filiation_type,
                effective_date=effective_date,
            )
            .on_conflict_do_nothing(constraint="structure_filiations_key")
            .returning(*_FILIATION_COLUMNS)
        )
        row = self._conn.execute(stmt).first()
        return cast(StructureFiliationRow, dict(row._mapping)) if row else None

    def delete_filiation(self, filiation_id: int) -> StructureFiliationRow | None:
        stmt = (
            delete(structure_filiations)
            .where(structure_filiations.c.id == filiation_id)
            .returning(*_FILIATION_COLUMNS)
        )
        row = self._conn.execute(stmt).first()
        return cast(StructureFiliationRow, dict(row._mapping)) if row else None

    # ── structure_name_forms ───────────────────────────────────────

    def find_name_form(self, form_id: int) -> StructureNameFormRow | None:
        result = self._conn.execute(
            select(*_NAME_FORM_COLUMNS).where(structure_name_forms.c.id == form_id)
        )
        row = result.first()
        return cast(StructureNameFormRow, dict(row._mapping)) if row else None

    def create_name_form(
        self,
        *,
        structure_id: int,
        form_text_normalized: str,
        is_word_boundary: bool,
        is_excluding: bool,
        requires_context_of: list[int] | None,
    ) -> StructureNameFormRow:
        stmt = (
            structure_name_forms.insert()
            .values(
                structure_id=structure_id,
                form_text=form_text_normalized,
                is_word_boundary=is_word_boundary,
                is_excluding=is_excluding,
                requires_context_of=requires_context_of or None,
            )
            .returning(*_NAME_FORM_COLUMNS)
        )
        result = self._conn.execute(stmt)
        return cast(StructureNameFormRow, dict(result.one()._mapping))

    def update_name_form_fields(
        self, form_id: int, fields: StructureNameFormUpdateFields
    ) -> StructureNameFormRow:
        stmt = (
            update(structure_name_forms)
            .where(structure_name_forms.c.id == form_id)
            .values(**fields)
            .returning(*_NAME_FORM_COLUMNS)
        )
        row = self._conn.execute(stmt).one_or_none()
        if row is None:
            raise NotFoundError(f"Forme {form_id} introuvable")
        return cast(StructureNameFormRow, dict(row._mapping))

    def delete_name_form(self, form_id: int) -> StructureNameFormDeletedRow | None:
        stmt = (
            delete(structure_name_forms)
            .where(structure_name_forms.c.id == form_id)
            .returning(
                structure_name_forms.c.structure_id,
                structure_name_forms.c.form_text,
            )
        )
        result = self._conn.execute(stmt)
        row = result.first()
        return cast(StructureNameFormDeletedRow, dict(row._mapping)) if row else None
