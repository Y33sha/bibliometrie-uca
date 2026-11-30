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
