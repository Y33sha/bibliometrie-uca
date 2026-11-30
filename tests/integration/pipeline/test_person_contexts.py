"""Contexte d'une contribution pour le départage d'une forme de nom ambiguë : laboratoires comptés pour leur dernière héritière."""

from sqlalchemy import text

from pipeline.transformation.persons.store import fetch_contribution_contexts
from tests.integration.helpers.contributions import insert_contribution
from tests.integration.helpers.persons import insert_person
from tests.integration.helpers.publications import insert_publication
from tests.integration.helpers.structures import add_contribution_structure, insert_structure


def test_laboratoire_compte_pour_sa_derniere_heritiere(sa_sync_conn):
    """Un laboratoire fusionné, puis l'unité issue de la fusion intégrée à une autre : la contribution compte pour la dernière."""
    old = insert_structure(sa_sync_conn, "CTX_OLD")
    merged = insert_structure(sa_sync_conn, "CTX_MERGED")
    host = insert_structure(sa_sync_conn, "CTX_HOST")
    sa_sync_conn.execute(
        text("""
            INSERT INTO structure_filiations (origin_id, successor_id, filiation_type, effective_date)
            VALUES (:old, :merged, 'merger', '2027-01-01'), (:merged, :host, 'integration', '2030-01-01')
        """),
        {"old": old, "merged": merged, "host": host},
    )
    contribution = insert_contribution(
        sa_sync_conn, insert_publication(sa_sync_conn), person_id=insert_person(sa_sync_conn)
    )
    add_contribution_structure(sa_sync_conn, contribution, old)

    assert fetch_contribution_contexts(sa_sync_conn, [contribution])[contribution].laboratories == {
        host
    }
