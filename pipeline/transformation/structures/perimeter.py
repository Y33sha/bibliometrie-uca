"""Périmètres : structures de chaque périmètre, matérialisées dans `perimeter_structures`, et contrôle du périmètre d'extraction vide.

La table se recalcule avant toute phase du pipeline, et après chaque édition d'un périmètre, d'une structure ou d'une relation par l'administration (`PerimeterStructures`)."""

from sqlalchemy import Connection, text

from domain.structures.relations import PERIMETER_RELATION_TYPES
from infrastructure.read_models.perimeters.queries import (
    get_extraction_structure_ids,
    get_persons_structure_ids_list,
)
from infrastructure.sql_fragments import in_clause
from pipeline.graph import Writes
from pipeline.runtime.context import PhaseContext


class EmptyExtractionPerimeterError(RuntimeError):
    """Erreur du périmètre d'extraction sans structure. Les phases dépendantes de ce périmètre s'arrêtent en échec."""

    def __init__(self) -> None:
        super().__init__(
            "Le périmètre d'extraction est vide : la clé `perimeter_extraction` est absente de "
            "`config`, ou désigne un périmètre sans structure."
        )


def check_extraction_perimeter(ctx: PhaseContext) -> None:
    """Lève `EmptyExtractionPerimeterError` si le périmètre d'extraction ne contient aucune structure."""
    with ctx.open_tx() as conn:
        if not get_extraction_structure_ids(conn):
            raise EmptyExtractionPerimeterError()


def refresh_perimeter_structures(conn: Connection) -> None:
    """Recalcule `perimeter_structures` : pour chaque périmètre, ses structures racines et leurs descendantes par les relations de `PERIMETER_RELATION_TYPES`, directement ou non, avec leurs intervalles de validité. Un intervalle est l'intersection des validités des structures et des relations du chemin ; les intervalles d'une structure qui se chevauchent sont réunis. Seules comptent les structures existantes. L'appelant commite."""
    conn.execute(text("DELETE FROM perimeter_structures"))
    conn.execute(
        text(f"""
            INSERT INTO perimeter_structures (perimeter_id, structure_id, validity)
            WITH RECURSIVE descendants AS (
                SELECT p.id AS perimeter_id, s.id AS structure_id,
                       daterange(s.start_date, s.end_date, '[]') AS validity
                FROM perimeters p
                CROSS JOIN LATERAL unnest(p.root_structure_ids) AS root(structure_id)
                JOIN structures s ON s.id = root.structure_id
                UNION
                SELECT d.perimeter_id, sr.child_id, step.validity
                FROM descendants d
                JOIN structure_relations sr ON sr.parent_id = d.structure_id
                JOIN structures c ON c.id = sr.child_id
                CROSS JOIN LATERAL (
                    SELECT d.validity
                        * daterange(sr.start_date, sr.end_date, '[]')
                        * daterange(c.start_date, c.end_date, '[]') AS validity
                ) step
                WHERE sr.relation_type::text IN {in_clause(PERIMETER_RELATION_TYPES)}
                  AND NOT isempty(step.validity)
            )
            SELECT d.perimeter_id, d.structure_id, merged.validity
            FROM (
                SELECT perimeter_id, structure_id, range_agg(validity) AS validities
                FROM descendants
                GROUP BY perimeter_id, structure_id
            ) d
            CROSS JOIN LATERAL unnest(d.validities) AS merged(validity)
        """)
    )


class PerimeterStructures:
    """Structures des périmètres, pour l'API : recalcul et lecture."""

    REFRESH_WRITES = Writes(tasks=("perimeter_structures",))
    """Écritures de `refresh` : celles de la tâche de l'orchestrateur."""

    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def refresh(self) -> None:
        refresh_perimeter_structures(self._conn)

    def persons_structure_ids(self) -> list[int]:
        return get_persons_structure_ids_list(self._conn)
