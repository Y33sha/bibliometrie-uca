"""Règle IDENTIFIANT_D_UN_AUTRE_DOCUMENT

Revision ID: 9a36205c1d94
Revises: 7ddb367f5792
Create Date: 2026-12-02 14:24:56.183650

La tâche `remove_misplaced_identifiers` retire l'identifiant cité par un enregistrement source quand son émetteur décrit un autre document. Elle juge aussi les ouvrages, les volumes d'actes, les numéros de revue et les avis face à leur contenu. Les retraits et les ajouts de ces cas prennent le nom de sa règle : la tâche les recalcule au passage suivant du pipeline.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "9a36205c1d94"
down_revision: str | Sequence[str] | None = "7ddb367f5792"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_RULE = "IDENTIFIANT_D_UN_AUTRE_DOCUMENT"
_REMOVAL_CASES = (
    "IDENTIFIANT_D_UNE_AUTRE_OEUVRE",
    "OUVRAGE_VS_CHAPITRE",
    "CHAPITRES_TITRES_DIFFERENTS",
    "ACTES_VS_COMMUNICATION",
    "NUMERO_VS_ARTICLE",
    "AVIS_VS_ARTICLE",
)
_ADDITION_CASE = "AVIS_VS_ARTICLE"


def upgrade() -> None:
    cases = ", ".join(f"'{case}'" for case in _REMOVAL_CASES)
    op.execute(
        f"UPDATE sources.source_record_identifiers SET removed_by = '{_RULE}'"
        f" WHERE removed_by IN ({cases})"
    )
    op.execute(
        f"UPDATE sources.source_record_identifiers SET added_by = '{_RULE}'"
        f" WHERE added_by = '{_ADDITION_CASE}'"
    )


def downgrade() -> None:
    op.execute(
        f"UPDATE sources.source_record_identifiers SET added_by = '{_ADDITION_CASE}'"
        f" WHERE added_by = '{_RULE}'"
    )
    op.execute(
        f"UPDATE sources.source_record_identifiers SET removed_by = 'IDENTIFIANT_D_UNE_AUTRE_OEUVRE'"
        f" WHERE removed_by = '{_RULE}'"
    )
