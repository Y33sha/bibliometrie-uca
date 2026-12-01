"""Commentaire de persons.hr_records

Revision ID: 7b3e9d1f2a65
Revises: 4d8a2c6e9f13
Create Date: 2026-12-01 11:00:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "7b3e9d1f2a65"
down_revision: str | Sequence[str] | None = "4d8a2c6e9f13"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UPGRADE_COMMENT = (
    "Fiche d'une personne présente dans le SI RH. La fiche empêche la suppression de la personne."
)
_DOWNGRADE_COMMENT = (
    "Fiche du référentiel RH d'une personne. La fiche empêche la suppression de la personne."
)


def upgrade() -> None:
    op.create_table_comment(
        "hr_records", _UPGRADE_COMMENT, existing_comment=_DOWNGRADE_COMMENT, schema="persons"
    )


def downgrade() -> None:
    op.create_table_comment(
        "hr_records", _DOWNGRADE_COMMENT, existing_comment=_UPGRADE_COMMENT, schema="persons"
    )
