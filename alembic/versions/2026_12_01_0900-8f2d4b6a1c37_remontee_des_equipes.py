"""Structures des contributions : remontée d'une équipe à la structure qui l'intègre

Revision ID: 8f2d4b6a1c37
Revises: 5c1e8a3f7d40
Create Date: 2026-12-01 09:00:00.000000

`contribution_structures` relie aussi une contribution à la structure qui intègre l'une de ses structures (relation `integrated`), si la relation est valide à la date de publication et si cette structure est dans le périmètre de moissonnage. La vue et ses dépendantes sont recréées.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "8f2d4b6a1c37"
down_revision: str | Sequence[str] | None = "5c1e8a3f7d40"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_DROP = """
    DROP MATERIALIZED VIEW publications.publication_rors;
    DROP MATERIALIZED VIEW publications.publication_structures;
    DROP MATERIALIZED VIEW publications.contribution_structures;
"""

_DIRECT = """
    SELECT DISTINCT m.contribution_id, scs.structure_id
    FROM sources.source_contribution_structures scs
    JOIN publications.aligned_source_contributions m ON m.source_contribution_id = scs.source_contribution_id
    JOIN publications.contributions g ON g.id = m.contribution_id
    JOIN persons.persons pe ON pe.id = g.person_id
    WHERE pe.exclusion IS NULL
"""

_WITH_INTEGRATING = """
    WITH direct AS (
        SELECT DISTINCT m.contribution_id, scs.structure_id, g.publication_id
        FROM sources.source_contribution_structures scs
        JOIN publications.aligned_source_contributions m ON m.source_contribution_id = scs.source_contribution_id
        JOIN publications.contributions g ON g.id = m.contribution_id
        JOIN persons.persons pe ON pe.id = g.person_id
        WHERE pe.exclusion IS NULL
    )
    SELECT contribution_id, structure_id FROM direct
    UNION
    SELECT d.contribution_id, r.parent_id
    FROM direct d
    JOIN structures.structure_relations r
        ON r.child_id = d.structure_id AND r.relation_type = 'integrated'
    JOIN publications.publications p ON p.id = d.publication_id
    WHERE daterange(r.start_date, r.end_date, '[]') @> p.publication_date
      AND r.parent_id IN (
          SELECT ps.structure_id FROM structures.perimeter_structures ps
          WHERE ps.perimeter_id = (
              SELECT id FROM structures.perimeters
              WHERE code = (SELECT value #>> '{}' FROM ops.config WHERE key = 'perimeter_extraction')
          )
      )
"""

_CONTRIBUTION_STRUCTURES = """
    CREATE MATERIALIZED VIEW publications.contribution_structures AS
    {select}
    WITH DATA;

    CREATE UNIQUE INDEX contribution_structures_pkey
        ON publications.contribution_structures (contribution_id, structure_id);
    CREATE INDEX idx_contribution_structures_structure_id
        ON publications.contribution_structures (structure_id);
"""

_DEPENDENTS = """
    CREATE MATERIALIZED VIEW publications.publication_structures AS
    SELECT DISTINCT g.publication_id, gs.structure_id
    FROM publications.contributions g
    JOIN publications.contribution_structures gs ON gs.contribution_id = g.id
    WHERE public.is_author_role(g.roles)
    WITH DATA;

    CREATE UNIQUE INDEX publication_structures_publication_structure
        ON publications.publication_structures (publication_id, structure_id);
    CREATE INDEX idx_publication_structures_structure
        ON publications.publication_structures (structure_id);

    CREATE MATERIALIZED VIEW publications.publication_rors AS
    WITH RECURSIVE cited AS (
        SELECT c.publication_id, r.ror_id
        FROM publications.contributions c
        JOIN publications.aligned_source_contributions m ON m.contribution_id = c.id
        JOIN sources.source_contribution_rors r
            ON r.source_contribution_id = m.source_contribution_id
        LEFT JOIN persons.persons pe ON pe.id = c.person_id
        WHERE public.is_author_role(c.roles)
          AND pe.exclusion IS DISTINCT FROM 'not_a_person'
        UNION
        SELECT ps.publication_id, s.ror_id
        FROM publications.publication_structures ps
        JOIN structures.structures s ON s.id = ps.structure_id
        WHERE s.ror_id IS NOT NULL
    ),
    lineage AS (
        SELECT publication_id, ror_id, true AS cited FROM cited
        UNION
        SELECT l.publication_id, rr.parent_ror_id, false
        FROM lineage l
        JOIN ref.ror_relations rr ON rr.child_ror_id = l.ror_id
    )
    SELECT publication_id, ror_id, bool_or(cited) AS cited
    FROM lineage
    GROUP BY publication_id, ror_id
    WITH DATA;

    CREATE UNIQUE INDEX publication_rors_pkey
        ON publications.publication_rors (publication_id, ror_id);
    CREATE INDEX idx_publication_rors_ror ON publications.publication_rors (ror_id);
"""


def upgrade() -> None:
    op.execute(_DROP)
    op.execute(_CONTRIBUTION_STRUCTURES.format(select=_WITH_INTEGRATING))
    op.execute(_DEPENDENTS)


def downgrade() -> None:
    op.execute(_DROP)
    op.execute(_CONTRIBUTION_STRUCTURES.format(select=_DIRECT))
    op.execute(_DEPENDENTS)
