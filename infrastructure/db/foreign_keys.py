"""Clés étrangères du schéma, lues dans le catalogue de PostgreSQL."""

from typing import NamedTuple

from sqlalchemy import Connection, text

_FOREIGN_KEYS = text("""
    SELECT referencing.relname || '.' || a.attname AS column_name,
           referenced.relname AS referenced_table,
           c.confdeltype = 'c' AS cascade
    FROM pg_constraint c
    JOIN pg_class referencing ON referencing.oid = c.conrelid
    JOIN pg_class referenced ON referenced.oid = c.confrelid
    JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY(c.conkey)
    WHERE c.contype = 'f'
    ORDER BY 1, 2
""")


class ForeignKey(NamedTuple):
    """Colonne d'une clé étrangère."""

    column: str
    """Colonne référençante : `table.colonne`, sans schéma."""
    referenced_table: str
    """Table référencée, sans schéma."""
    cascade: bool
    """La suppression d'une ligne référencée supprime les lignes qui la référencent (`ON DELETE CASCADE`)."""


def foreign_keys(conn: Connection) -> tuple[ForeignKey, ...]:
    """Renvoie les colonnes des clés étrangères de la base."""
    return tuple(ForeignKey(*row) for row in conn.execute(_FOREIGN_KEYS))
