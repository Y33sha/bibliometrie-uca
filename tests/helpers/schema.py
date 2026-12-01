"""Tables, colonnes et vues du snapshot du schéma (`infrastructure/db/schema.sql`), pour vérifier les données déclarées par les tâches du pipeline et par les écritures de l'API."""

import re
from functools import cache
from pathlib import Path

SCHEMA = Path(__file__).resolve().parents[2] / "infrastructure" / "db" / "schema.sql"


@cache
def schema() -> tuple[dict[str, frozenset[str]], frozenset[str]]:
    """Renvoie les colonnes de chaque table du snapshot du schéma, et les noms des vues."""
    columns: dict[str, set[str]] = {}
    views: set[str] = set()
    current: set[str] | None = None
    for line in SCHEMA.read_text(encoding="utf-8").splitlines():
        if table := re.match(r"CREATE TABLE \w+\.(\w+) \($", line):
            current = columns.setdefault(table.group(1), set())
        elif view := re.match(r"CREATE (?:MATERIALIZED )?VIEW \w+\.(\w+) AS", line):
            views.add(view.group(1))
        elif current is not None:
            if line.startswith(")"):
                current = None
            elif not line.lstrip().startswith("CONSTRAINT"):
                current.add(line.split()[0].strip('"'))
    return {t: frozenset(c) for t, c in columns.items()}, frozenset(views)


def exists_in_schema(item: str) -> bool:
    """Indique si une donnée déclarée existe : table, vue, ou colonne `table.colonne`. `table.id` désigne l'existence des lignes, même sans colonne `id`."""
    columns, views = schema()
    table, _, column = item.partition(".")
    if not column:
        return item in views or item in columns
    return table in columns and column in {*columns[table], "id"}
