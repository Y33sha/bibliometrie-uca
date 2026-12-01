"""Type OpenAlex des revues

`serials` gagne `openalex_type`, le type de la source OpenAlex de la revue, lu par le typage des revues. Les revues sont toutes à chercher de nouveau dans OpenAlex au run suivant, pour remplir cette colonne.

Aucune règle du pipeline ne pose le type `media`. Une revue de type `media` reçoit donc le marqueur de saisie à la main de son type.

Revision ID: a49cc9015f70
Revises: 8bb9491dce79
Create Date: 2026-12-01 16:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a49cc9015f70"
down_revision: str | Sequence[str] | None = "8bb9491dce79"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "serials",
        sa.Column(
            "openalex_type",
            sa.Text(),
            comment="Type de la source OpenAlex de la revue (`journal`, `conference`, `book series`…). NULL : revue absente d'OpenAlex ou jamais cherchée.",
        ),
        schema="publishing",
    )
    op.execute("UPDATE publishing.serials SET openalex_checked_at = NULL")
    op.execute("""
        UPDATE publishing.serials
        SET manual_fields = array_append(manual_fields, 'serial_type')
        WHERE serial_type = 'media' AND NOT 'serial_type' = ANY(manual_fields)
    """)


def downgrade() -> None:
    op.drop_column("serials", "openalex_type", schema="publishing")
