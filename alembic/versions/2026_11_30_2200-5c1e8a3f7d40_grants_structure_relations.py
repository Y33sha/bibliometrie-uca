"""Droit de l'API sur la mise à jour des relations entre structures

Revision ID: 5c1e8a3f7d40
Revises: 3e7b9d2f5a16
Create Date: 2026-11-30 22:00:00.000000

Migration sans ordre propre. `alembic/env.py` réapplique `grants.sql` après toute migration jouée, donc chaque base reçoit le droit `UPDATE` de l'API sur `structure_relations`. L'administration modifie le type et les dates d'une relation.
"""

from collections.abc import Sequence

revision: str = "5c1e8a3f7d40"
down_revision: str | Sequence[str] | None = "3e7b9d2f5a16"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
