"""Cas de retrait IDENTIFIANT_D_UNE_AUTRE_OEUVRE

Revision ID: 7ddb367f5792
Revises: a49cc9015f70
Create Date: 2026-12-02 13:21:48.702610

La tâche `remove_misplaced_identifiers` retire l'identifiant HAL, le DOI ou le NNT cité par un enregistrement source quand son émetteur décrit une autre œuvre. Le cas inscrit dans `source_record_identifiers.removed_by` prend un nom valable pour tous ces types d'identifiants.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "7ddb367f5792"
down_revision: str | Sequence[str] | None = "a49cc9015f70"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "UPDATE sources.source_record_identifiers SET removed_by = 'IDENTIFIANT_D_UNE_AUTRE_OEUVRE'"
        " WHERE removed_by = 'DOI_D_UNE_AUTRE_OEUVRE'"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE sources.source_record_identifiers SET removed_by = 'DOI_D_UNE_AUTRE_OEUVRE'"
        " WHERE removed_by = 'IDENTIFIANT_D_UNE_AUTRE_OEUVRE'"
    )
