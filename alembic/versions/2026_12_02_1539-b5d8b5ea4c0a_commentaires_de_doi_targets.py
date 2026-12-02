"""Commentaires de doi_targets

Revision ID: b5d8b5ea4c0a
Revises: 9a36205c1d94
Create Date: 2026-12-02 15:39:49.838664

Les commentaires de la table nomment les trois cas de DOI à cible : version, copie de repository, pièce de dataset.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "b5d8b5ea4c0a"
down_revision: str | Sequence[str] | None = "9a36205c1d94"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "sources.doi_targets"


def _comment(table: str, doi: str, target_doi: str) -> None:
    op.execute(f"COMMENT ON TABLE {_TABLE} IS '{table}'")
    op.execute(f"COMMENT ON COLUMN {_TABLE}.doi IS '{doi}'")
    op.execute(f"COMMENT ON COLUMN {_TABLE}.target_doi IS '{target_doi}'")


def upgrade() -> None:
    _comment(
        "Cible d''un DOI, réécrite par la tâche `doi_targets`. La cible tient lieu du DOI pour la réconciliation et la consolidation.",
        "DOI d''une version, d''une copie de repository ou d''une pièce de dataset.",
        "DOI de la publication, présent en base : concept, version publiée ou dataset parent.",
    )


def downgrade() -> None:
    _comment(
        "Cible du DOI d''une forme secondaire, réécrite par la correction par DOI partagé. La cible tient lieu du DOI pour la réconciliation et la consolidation.",
        "DOI d''une version, d''une variante ou d''une pièce de dataset.",
        "DOI de l''œuvre principale, présent en base.",
    )
