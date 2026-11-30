"""Relations datées et typées, filiations et validité des structures

Revision ID: 9b3e5f1a7c28
Revises: 4d8a2c6e1f93
Create Date: 2026-11-30 16:00:00.000000

`structure_relations` relie une structure à sa structure parente, avec un type de relation et une période de validité. Un rattachement à une structure de type `institut` y prend le type `member`, les autres le type `principal_supervisor`. `structure_filiations` relie une structure d'origine à une structure issue, à une date d'effet. `structures` reçoit une période de validité, et une liste de numéros RNSR (`rnsr_ids`).
"""

from collections.abc import Sequence

from alembic import op

revision: str = "9b3e5f1a7c28"
down_revision: str | Sequence[str] | None = "4d8a2c6e1f93"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        CREATE TYPE public.structure_relation_type AS ENUM (
            'principal_supervisor', 'associate_supervisor', 'participant', 'host',
            'integrated', 'participating', 'member', 'grouping'
        );
        CREATE TYPE public.structure_filiation_type AS ENUM (
            'succession', 'integration', 'merger', 'spin_off', 'split'
        );

        ALTER TABLE structures.structures
            ADD COLUMN start_date date,
            ADD COLUMN end_date date,
            ADD CONSTRAINT structures_validity CHECK (start_date <= end_date);
        ALTER TABLE structures.structures
            ALTER COLUMN rnsr_id TYPE text[]
            USING CASE WHEN rnsr_id IS NULL THEN NULL ELSE ARRAY[rnsr_id] END;
        ALTER TABLE structures.structures RENAME COLUMN rnsr_id TO rnsr_ids;
        COMMENT ON COLUMN structures.structures.start_date IS
            'Début de validité de la structure. Vide : depuis toujours.';
        COMMENT ON COLUMN structures.structures.end_date IS
            'Fin d''activité de la structure. Vide : structure ouverte.';
        COMMENT ON COLUMN structures.structures.rnsr_ids IS
            'Numéros RNSR de la structure : un par période de contrat quand un renouvellement en change.';

        ALTER TABLE structures.structure_parents RENAME TO structure_relations;
        ALTER SEQUENCE structures.structure_parents_id_seq RENAME TO structure_relations_id_seq;
        ALTER TABLE structures.structure_relations
            RENAME CONSTRAINT structure_parents_pkey TO structure_relations_pkey;
        ALTER TABLE structures.structure_relations
            RENAME CONSTRAINT structure_parents_no_self_reference TO structure_relations_no_self_reference;
        ALTER TABLE structures.structure_relations
            RENAME CONSTRAINT structure_parents_child_id_fkey TO structure_relations_child_id_fkey;
        ALTER TABLE structures.structure_relations
            RENAME CONSTRAINT structure_parents_parent_id_fkey TO structure_relations_parent_id_fkey;
        ALTER INDEX structures.idx_struct_tut_child RENAME TO ix_structure_relations_child_id;
        ALTER INDEX structures.idx_struct_tut_parent RENAME TO ix_structure_relations_parent_id;

        ALTER TABLE structures.structure_relations
            ADD COLUMN relation_type public.structure_relation_type NOT NULL
                DEFAULT 'principal_supervisor',
            ADD COLUMN start_date date,
            ADD COLUMN end_date date,
            ADD CONSTRAINT structure_relations_validity CHECK (start_date <= end_date);
        ALTER TABLE structures.structure_relations ALTER COLUMN relation_type DROP DEFAULT;
        UPDATE structures.structure_relations r SET relation_type = 'member'
        FROM structures.structures p
        WHERE p.id = r.parent_id AND p.structure_type = 'institut';
        ALTER TABLE structures.structure_relations
            DROP CONSTRAINT structure_parents_parent_id_child_id_key;
        ALTER TABLE structures.structure_relations
            ADD CONSTRAINT structure_relations_key
            UNIQUE NULLS NOT DISTINCT (parent_id, child_id, relation_type, start_date);
        COMMENT ON TABLE structures.structure_relations IS
            'Relation d''une structure (child_id) à sa structure parente (parent_id) : tutelle, participation, intégration, regroupement. Les types suivent le cadre de référence des structures de la recherche (RNeST).';
        COMMENT ON COLUMN structures.structure_relations.start_date IS
            'Début de validité de la relation. Vide : depuis toujours.';
        COMMENT ON COLUMN structures.structure_relations.end_date IS
            'Fin de validité de la relation. Vide : relation en cours.';

        CREATE TABLE structures.structure_filiations (
            id serial PRIMARY KEY,
            origin_id integer NOT NULL
                REFERENCES structures.structures(id) ON DELETE CASCADE,
            successor_id integer NOT NULL
                REFERENCES structures.structures(id) ON DELETE CASCADE,
            filiation_type public.structure_filiation_type NOT NULL,
            effective_date date NOT NULL,
            created_at timestamp with time zone DEFAULT now(),
            CONSTRAINT structure_filiations_key UNIQUE (origin_id, successor_id),
            CONSTRAINT structure_filiations_no_self_reference CHECK (origin_id <> successor_id)
        );
        CREATE INDEX ix_structure_filiations_successor_id
            ON structures.structure_filiations (successor_id);
        COMMENT ON TABLE structures.structure_filiations IS
            'Filiation d''une structure d''origine à une structure issue, à une date d''effet : succession, intégration, fusion, essaimage, éclatement. Les types suivent le cadre de référence des structures de la recherche (RNeST).';
    """)


def downgrade() -> None:
    op.execute("""
        DROP TABLE structures.structure_filiations;

        ALTER TABLE structures.structure_relations DROP CONSTRAINT structure_relations_key;
        DELETE FROM structures.structure_relations r
        USING structures.structure_relations kept
        WHERE kept.parent_id = r.parent_id AND kept.child_id = r.child_id AND kept.id < r.id;
        ALTER TABLE structures.structure_relations
            ADD CONSTRAINT structure_parents_parent_id_child_id_key UNIQUE (parent_id, child_id);
        ALTER TABLE structures.structure_relations
            DROP CONSTRAINT structure_relations_validity,
            DROP COLUMN end_date,
            DROP COLUMN start_date,
            DROP COLUMN relation_type;
        COMMENT ON TABLE structures.structure_relations IS NULL;
        ALTER INDEX structures.ix_structure_relations_parent_id RENAME TO idx_struct_tut_parent;
        ALTER INDEX structures.ix_structure_relations_child_id RENAME TO idx_struct_tut_child;
        ALTER TABLE structures.structure_relations
            RENAME CONSTRAINT structure_relations_parent_id_fkey TO structure_parents_parent_id_fkey;
        ALTER TABLE structures.structure_relations
            RENAME CONSTRAINT structure_relations_child_id_fkey TO structure_parents_child_id_fkey;
        ALTER TABLE structures.structure_relations
            RENAME CONSTRAINT structure_relations_no_self_reference TO structure_parents_no_self_reference;
        ALTER TABLE structures.structure_relations
            RENAME CONSTRAINT structure_relations_pkey TO structure_parents_pkey;
        ALTER SEQUENCE structures.structure_relations_id_seq RENAME TO structure_parents_id_seq;
        ALTER TABLE structures.structure_relations RENAME TO structure_parents;

        ALTER TABLE structures.structures RENAME COLUMN rnsr_ids TO rnsr_id;
        ALTER TABLE structures.structures
            ALTER COLUMN rnsr_id TYPE text USING rnsr_id[1];
        COMMENT ON COLUMN structures.structures.rnsr_id IS NULL;
        ALTER TABLE structures.structures
            DROP CONSTRAINT structures_validity,
            DROP COLUMN end_date,
            DROP COLUMN start_date;

        DROP TYPE public.structure_filiation_type;
        DROP TYPE public.structure_relation_type;
    """)
