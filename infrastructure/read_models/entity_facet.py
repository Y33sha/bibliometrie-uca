"""Facette d'entité à forte cardinalité (éditeur, revue, auteur, sujet).

`entity_facet_rows` renvoie les entités les plus représentées parmi les publications satisfaisant une clause de l'appelant, avec leur décompte. La liste des publications et le tableau de bord l'utilisent. `entity_name_clause` borne les options au terme cherché, quelle que soit la population décomptée.
"""

from collections.abc import Mapping
from typing import NamedTuple

from sqlalchemy import Connection, text

from infrastructure.read_models._common import EntityFacetItem, EntityKind
from infrastructure.read_models.filters import OWN_RORS_SQL
from infrastructure.sql_fragments import has_author_role


class EntitySql(NamedTuple):
    """Fragments SQL d'un type d'entité (valeurs figées, aucune injection)."""

    table: str
    """Table de l'entité avec son alias, pour lire un libellé par identifiant."""
    id: str
    label: str
    join: str
    """Jointure depuis `publications p` vers l'entité."""
    id_type: str = "integer"
    """Type SQL de l'identifiant, pour lire un libellé à partir de l'identifiant reçu en texte."""
    publication_count: str = "COUNT(*)"
    """Décompte des publications par entité. `COUNT(*)` suffit quand la jointure renvoie une ligne par couple publication–entité."""


ENTITY_SQL: dict[EntityKind, EntitySql] = {
    "serial": EntitySql(
        table="serials j",
        id="j.id",
        label="j.title",
        join="JOIN serials j ON j.id = p.serial_id",
    ),
    "publisher": EntitySql(
        table="publishers pub",
        id="pub.id",
        label="pub.name",
        join="JOIN publishers pub ON pub.id = p.publisher_id",
    ),
    "person": EntitySql(
        table="persons pe",
        id="pe.id",
        label="pe.first_name || ' ' || pe.last_name",
        join=(
            f"JOIN contributions au ON au.publication_id = p.id AND {has_author_role('au')} "
            "JOIN persons pe ON pe.id = au.person_id AND pe.exclusion IS NULL"
        ),
    ),
    "subject": EntitySql(
        table="subject_labels sl",
        id="sl.label_normalized",
        label="sl.label",
        join=(
            "JOIN publication_subjects ps ON ps.publication_id = p.id "
            "JOIN subjects s ON s.id = ps.subject_id "
            "JOIN subject_labels sl ON sl.label_normalized = s.label_normalized"
        ),
        id_type="text",
        publication_count="COUNT(DISTINCT p.id)",
    ),
    "partner": EntitySql(
        table="ror_organizations ro",
        id="ro.ror_id",
        label="ro.name",
        join=(
            "JOIN publication_rors pr ON pr.publication_id = p.id "
            f"AND pr.ror_id NOT IN ({OWN_RORS_SQL}) "
            "JOIN ror_organizations ro ON ro.ror_id = pr.ror_id"
        ),
        id_type="text",
    ),
}
"""Organisation des coauteurs : ROR des auteurs, ancêtres compris (`publication_rors`), hors ROR propres aux structures `:own_structure_ids`. Auteur : personne non exclue, rattachée à une contribution. Sujet : regroupé par libellé normalisé, tous vocabulaires confondus. `publication_subjects` a une ligne par source pour un même couple publication–sujet."""


def entity_name_clause(label_sql: str, search: str) -> tuple[str, dict[str, object]]:
    """Renvoie la condition à ajouter au WHERE pour restreindre une facette d'entité aux noms contenant le terme cherché.

    Le fragment est vide pour un terme de moins de deux caractères.
    """
    term = search.strip()
    if len(term) < 2:
        return "", {}
    return f" AND unaccent({label_sql}) ILIKE unaccent(:q)", {"q": f"%{term}%"}


def entity_facet_rows(
    conn: Connection,
    *,
    kind: EntityKind,
    where_sql: str,
    binds: Mapping[str, object],
    search: str,
    limit: int,
    own_structure_ids: list[int],
) -> list[EntityFacetItem]:
    """Renvoie les entités `kind` les plus représentées parmi les publications `p` satisfaisant `where_sql`.

    Le décompte porte sur les publications distinctes. Un terme de recherche d'au moins deux caractères filtre les entités par nom. Les organisations des coauteurs excluent les ROR propres aux structures `own_structure_ids`.
    """
    sql = ENTITY_SQL[kind]
    name_filter, name_binds = entity_name_clause(sql.label, search)
    params: dict[str, object] = {
        **binds,
        **name_binds,
        "lim": limit,
        "own_structure_ids": own_structure_ids,
    }
    conn.execute(text("SET LOCAL jit = off"))
    rows = conn.execute(
        text(f"""
            SELECT {sql.id} AS id, {sql.label} AS label, {sql.publication_count} AS n
            FROM publications p
            {sql.join}
            WHERE {where_sql}{name_filter}
            GROUP BY {sql.id}, {sql.label}
            ORDER BY n DESC, label
            LIMIT :lim
        """),
        params,
    ).all()
    return [EntityFacetItem(id=r.id, label=r.label, count=r.n) for r in rows]
