"""Types de structure : plateforme, UAR, fédération, centre international, institut, service

Revision ID: 4d8a2c6e1f93
Revises: 7c3f1a9e5b24
Create Date: 2026-11-30 12:00:00.000000

Ajoute les types `plateforme`, `uar`, `federation`, `cir`, `institut` et `service`. Convertit le type `admin` en `institut`, dans `structures` et dans la clé `laboratory_types`.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "4d8a2c6e1f93"
down_revision: str | Sequence[str] | None = "7c3f1a9e5b24"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TYPES = (
    "universite",
    "chu",
    "ecole",
    "onr",
    "labo",
    "equipe",
    "plateforme",
    "uar",
    "federation",
    "cir",
    "institut",
    "service",
    "site",
    "autre",
)

_PREVIOUS_TYPES = ("universite", "chu", "ecole", "labo", "equipe", "site", "autre", "onr", "admin")


def _recreate(types: Sequence[str], mapping: dict[str, str]) -> None:
    """Recrée le type `structure_type` avec `types`, et convertit les valeurs de `mapping`."""
    values = ", ".join(f"'{t}'" for t in types)
    cases = " ".join(f"WHEN '{old}' THEN '{new}'" for old, new in mapping.items())
    op.execute(f"""
        ALTER TYPE public.structure_type RENAME TO structure_type_previous;
        CREATE TYPE public.structure_type AS ENUM ({values});
        ALTER TABLE structures.structures
            ALTER COLUMN structure_type TYPE public.structure_type
            USING (CASE structure_type::text {cases} ELSE structure_type::text END)::public.structure_type;
        DROP TYPE public.structure_type_previous;
    """)
    for old, new in mapping.items():
        op.execute(f"""
            UPDATE ops.config
            SET value = (
                SELECT jsonb_agg(converted ORDER BY converted::public.structure_type)
                FROM (
                    SELECT DISTINCT CASE t WHEN '{old}' THEN '{new}' ELSE t END AS converted
                    FROM jsonb_array_elements_text(value) AS element(t)
                ) AS types
            )
            WHERE key = 'laboratory_types' AND value ? '{old}'
        """)


def upgrade() -> None:
    _recreate(_TYPES, {"admin": "institut"})


def downgrade() -> None:
    _recreate(
        _PREVIOUS_TYPES,
        {
            "institut": "admin",
            "service": "admin",
            "plateforme": "autre",
            "uar": "autre",
            "federation": "autre",
            "cir": "autre",
        },
    )
