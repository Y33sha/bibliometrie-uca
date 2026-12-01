"""Colonne source_records.addresses_given_to_all_authors

Revision ID: 5f787c1435c4
Revises: 7b3e9d1f2a65
Create Date: 2026-12-01 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "5f787c1435c4"
down_revision: str | Sequence[str] | None = "7b3e9d1f2a65"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COMMENT = (
    "Vrai si l'enregistrement source donne chacune de ses adresses brutes à tous ses auteurs, "
    "sans attribution. La phase affiliations le pose."
)


def upgrade() -> None:
    op.add_column(
        "source_records",
        sa.Column(
            "addresses_given_to_all_authors",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
            comment=_COMMENT,
        ),
        schema="sources",
    )


def downgrade() -> None:
    op.drop_column("source_records", "addresses_given_to_all_authors", schema="sources")
