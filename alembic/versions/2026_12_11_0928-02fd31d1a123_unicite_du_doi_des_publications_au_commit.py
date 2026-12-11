"""Unicité du DOI des publications vérifiée au commit

Revision ID: 02fd31d1a123
Revises: b5d8b5ea4c0a
Create Date: 2026-12-11 09:28:00.097332

La contrainte `publications_doi_key` devient `DEFERRABLE INITIALLY DEFERRED` : un DOI passe d'une publication à une autre dans une transaction, dans n'importe quel ordre d'écriture.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "02fd31d1a123"
down_revision: str | Sequence[str] | None = "b5d8b5ea4c0a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "publications.publications"
_CONSTRAINT = "publications_doi_key"


def _recreate(clause: str) -> None:
    op.execute(f"ALTER TABLE {_TABLE} DROP CONSTRAINT {_CONSTRAINT}")
    op.execute(f"ALTER TABLE {_TABLE} ADD CONSTRAINT {_CONSTRAINT} UNIQUE (doi){clause}")


def upgrade() -> None:
    _recreate(" DEFERRABLE INITIALLY DEFERRED")


def downgrade() -> None:
    _recreate("")
