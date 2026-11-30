"""Tests d'intégration de `refresh_perimeter_structures`.

La table matérialisée `perimeter_structures` reproduit la clôture récursive des racines `perimeters.root_structure_ids` par les relations qui étendent un périmètre, et le refresh est idempotent.
"""

import pytest
from sqlalchemy import text

from domain.structures.relations import PERIMETER_RELATION_TYPES, StructureRelationType
from pipeline.transformation.structures.perimeter import refresh_perimeter_structures
from tests.integration.helpers.structures import (
    insert_perimeter,
    insert_relation,
    insert_structure,
    insert_tutelle,
)


def _closure(conn, perimeter_id: int) -> set[int]:
    rows = conn.execute(
        text("SELECT structure_id FROM perimeter_structures WHERE perimeter_id = :p"),
        {"p": perimeter_id},
    ).all()
    return {r.structure_id for r in rows}


def _validities(conn, perimeter_id: int, structure_id: int) -> list[tuple[str | None, str | None]]:
    """Intervalles de la structure dans le périmètre : (premier jour, lendemain du dernier jour), `None` pour une borne ouverte."""
    rows = conn.execute(
        text("""
            SELECT lower(validity)::text AS lo, upper(validity)::text AS hi
            FROM perimeter_structures WHERE perimeter_id = :p AND structure_id = :s
            ORDER BY lower(validity) NULLS FIRST
        """),
        {"p": perimeter_id, "s": structure_id},
    ).all()
    return [(r.lo, r.hi) for r in rows]


def _set_dates(conn, table: str, row_id: int, start: str | None, end: str | None) -> None:
    conn.execute(
        text(f"UPDATE {table} SET start_date = :s, end_date = :e WHERE id = :id"),  # noqa: S608 — table choisie par le test
        {"s": start, "e": end, "id": row_id},
    )


def test_closure_descends_transitively(sa_sync_conn):
    conn = sa_sync_conn
    root = insert_structure(conn, "ps_test_root", structure_type="universite")
    child = insert_structure(conn, "ps_test_child")
    grandchild = insert_structure(conn, "ps_test_grandchild")
    unrelated = insert_structure(conn, "ps_test_unrelated")
    insert_tutelle(conn, root, child_id=child)
    insert_tutelle(conn, child, child_id=grandchild)
    perim = insert_perimeter(conn, "ps_test_perim", root_structure_ids=[root])

    refresh_perimeter_structures(conn)

    # Racine et descendants, transitivement ; pas la structure sans tutelle.
    closure = _closure(conn, perim)
    assert closure == {root, child, grandchild}
    assert unrelated not in closure


def test_refresh_idempotent(sa_sync_conn):
    conn = sa_sync_conn
    root = insert_structure(conn, "ps_test_root2", structure_type="universite")
    child = insert_structure(conn, "ps_test_child2")
    insert_tutelle(conn, root, child_id=child)
    perim = insert_perimeter(conn, "ps_test_perim2", root_structure_ids=[root])

    refresh_perimeter_structures(conn)
    first = _closure(conn, perim)
    refresh_perimeter_structures(conn)
    second = _closure(conn, perim)

    assert first == second == {root, child}


@pytest.mark.parametrize("relation_type", list(StructureRelationType))
def test_only_perimeter_relation_types_descend(sa_sync_conn, relation_type):
    """Une tutelle associée, un établissement participant ou hébergeur, une participation laissent la structure hors du périmètre."""
    conn = sa_sync_conn
    root = insert_structure(conn, "ps_test_root3", structure_type="universite")
    child = insert_structure(conn, "ps_test_child3")
    insert_relation(conn, root, child_id=child, relation_type=relation_type)
    perim = insert_perimeter(conn, "ps_test_perim3", root_structure_ids=[root])

    refresh_perimeter_structures(conn)

    assert (child in _closure(conn, perim)) == (relation_type in PERIMETER_RELATION_TYPES)


def test_validity_intersects_the_path(sa_sync_conn):
    """L'intervalle d'une descendante croise la validité des structures et des relations du chemin."""
    conn = sa_sync_conn
    root = insert_structure(conn, "ps_test_root4", structure_type="universite")
    lab = insert_structure(conn, "ps_test_lab4")
    team = insert_structure(conn, "ps_test_team4")
    _set_dates(
        conn, "structure_relations", insert_tutelle(conn, root, child_id=lab), "2027-01-01", None
    )
    _set_dates(conn, "structures", team, None, "2030-12-31")
    insert_relation(conn, lab, child_id=team, relation_type=StructureRelationType.INTEGRATED)
    perim = insert_perimeter(conn, "ps_test_perim4", root_structure_ids=[root])

    refresh_perimeter_structures(conn)

    assert _validities(conn, perim, root) == [(None, None)]
    assert _validities(conn, perim, lab) == [("2027-01-01", None)]
    assert _validities(conn, perim, team) == [("2027-01-01", "2031-01-01")]


def test_validities_of_several_paths_are_merged(sa_sync_conn):
    """Deux chemins aux intervalles contigus donnent un seul intervalle ; deux chemins disjoints, deux intervalles."""
    conn = sa_sync_conn
    root = insert_structure(conn, "ps_test_root5", structure_type="universite")
    institute = insert_structure(conn, "ps_test_institute5", structure_type="institut")
    lab = insert_structure(conn, "ps_test_lab5")
    other = insert_structure(conn, "ps_test_other5")
    insert_relation(conn, root, child_id=institute, relation_type=StructureRelationType.MEMBER)
    _set_dates(
        conn, "structure_relations", insert_tutelle(conn, root, child_id=lab), None, "2020-12-31"
    )
    _set_dates(
        conn,
        "structure_relations",
        insert_relation(conn, institute, child_id=lab, relation_type=StructureRelationType.MEMBER),
        "2021-01-01",
        None,
    )
    _set_dates(
        conn, "structure_relations", insert_tutelle(conn, root, child_id=other), None, "2015-12-31"
    )
    _set_dates(
        conn,
        "structure_relations",
        insert_relation(
            conn, institute, child_id=other, relation_type=StructureRelationType.MEMBER
        ),
        "2020-01-01",
        None,
    )
    perim = insert_perimeter(conn, "ps_test_perim5", root_structure_ids=[root])

    refresh_perimeter_structures(conn)

    assert _validities(conn, perim, lab) == [(None, None)]
    assert _validities(conn, perim, other) == [(None, "2016-01-01"), ("2020-01-01", None)]
