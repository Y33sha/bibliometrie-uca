"""Vue `contribution_structures` : remontée d'une équipe à la structure qui l'intègre."""

from sqlalchemy import text

from domain.structures.relations import StructureRelationType
from tests.integration.helpers.contributions import insert_contribution
from tests.integration.helpers.persons import insert_person
from tests.integration.helpers.publications import insert_publication
from tests.integration.helpers.structures import (
    add_contribution_structure,
    add_to_perimeter,
    insert_relation,
    insert_structure,
    refresh_structure_matviews,
)


def _structures_of(conn, contribution_id: int) -> set[int]:
    return set(
        conn.execute(
            text("SELECT structure_id FROM contribution_structures WHERE contribution_id = :c"),
            {"c": contribution_id},
        ).scalars()
    )


def test_equipe_remonte_a_la_structure_qui_l_integre(sa_sync_conn):
    """Une contribution de l'équipe compte aussi pour le laboratoire, si l'intégration couvre la date de publication."""
    conn = sa_sync_conn
    lab = insert_structure(conn, "CS_LAB")
    team = insert_structure(conn, "CS_TEAM", structure_type="equipe")
    relation = insert_relation(
        conn, lab, child_id=team, relation_type=StructureRelationType.INTEGRATED
    )
    conn.execute(
        text("UPDATE structure_relations SET start_date = '2027-01-01' WHERE id = :id"),
        {"id": relation},
    )
    person = insert_person(conn)
    before = insert_contribution(
        conn, insert_publication(conn, publication_year=2026), person_id=person
    )
    after = insert_contribution(
        conn, insert_publication(conn, publication_year=2027), person_id=person
    )
    for contribution in (before, after):
        add_contribution_structure(conn, contribution, team)
    add_to_perimeter(conn, lab, code="alliance_uca", name="test extraction perimeter")
    refresh_structure_matviews(conn)

    assert _structures_of(conn, before) == {team}
    assert _structures_of(conn, after) == {team, lab}
