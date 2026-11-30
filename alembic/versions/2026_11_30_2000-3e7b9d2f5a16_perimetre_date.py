"""Périmètre daté : intervalles de `perimeter_structures`, héritières, appartenance à la date de publication

Revision ID: 3e7b9d2f5a16
Revises: 9b3e5f1a7c28
Create Date: 2026-11-30 20:00:00.000000

`perimeter_structures` a une ligne par intervalle de validité (`validity`). La vue `structure_heirs` donne les héritières de chaque structure. `source_contribution_structures` rattache à son héritière une structure fermée à la date de publication. Elle retient la structure si elle est dans le périmètre à la date de publication, ramenée dans la validité de la structure. La vue et ses dépendantes sont recréées.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "3e7b9d2f5a16"
down_revision: str | Sequence[str] | None = "9b3e5f1a7c28"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_DROP = """
    DROP MATERIALIZED VIEW publications.publication_rors;
    DROP MATERIALIZED VIEW publications.publication_structures;
    DROP MATERIALIZED VIEW publications.contribution_structures;
    DROP MATERIALIZED VIEW sources.source_contribution_structures;
"""

_HAL_CTES = """
    hal_match AS (
        SELECT hs.hal_structure_id, s.id AS structure_id
        FROM ref.hal_structures hs
        JOIN structures.structures s ON s.ror_id = hs.ror_id
        UNION
        SELECT hal_structure_id, structure_id
        FROM ref.hal_structures
        WHERE structure_id IS NOT NULL
    ),
    hal_ancestors AS (
        SELECT child_id, parent_id AS ancestor_id, 1 AS depth
        FROM ref.hal_structure_relations
        UNION
        SELECT a.child_id, r.parent_id, a.depth + 1
        FROM hal_ancestors a
        JOIN ref.hal_structure_relations r ON r.child_id = a.ancestor_id
        WHERE a.depth < 10
    ),
    hal_direct AS (
        SELECT DISTINCT sah.source_contribution_id,
            COALESCE(al.hal_structure_id, sah.hal_structure_id) AS hal_structure_id
        FROM sources.source_contribution_hal_structures sah
        LEFT JOIN ref.hal_structure_aliases al ON al.alias_id = sah.hal_structure_id
    ),
    hal_lowest AS (
        SELECT source_contribution_id, hal_structure_id FROM hal_direct
        EXCEPT
        SELECT d.source_contribution_id, a.ancestor_id
        FROM hal_direct d
        JOIN hal_ancestors a ON a.child_id = d.hal_structure_id
    ),
    hal_walk AS (
        SELECT hal_structure_id AS origin_id, hal_structure_id, 0 AS depth
        FROM ref.hal_structures
        UNION
        SELECT w.origin_id, r.parent_id, w.depth + 1
        FROM hal_walk w
        JOIN ref.hal_structure_relations r ON r.child_id = w.hal_structure_id
        WHERE w.depth < 10
          AND NOT EXISTS (SELECT 1 FROM hal_match m WHERE m.hal_structure_id = w.hal_structure_id)
    ),
    hal_reach AS (
        SELECT DISTINCT w.origin_id, m.structure_id
        FROM hal_walk w
        JOIN hal_match m ON m.hal_structure_id = w.hal_structure_id
        WHERE m.structure_id IN (SELECT structure_id FROM {candidates})
    )
"""

_BRANCHES = """
    SELECT saa.source_contribution_id, ast.structure_id, 'address'::public.perimeter_evidence AS evidence
    FROM sources.source_contribution_addresses saa
    JOIN structures.addresses a ON a.id = saa.address_id
    JOIN structures.address_structures ast ON ast.address_id = saa.address_id
    WHERE ast.is_confirmed IS DISTINCT FROM false
      AND a.is_concatenated IS NOT TRUE
      AND ast.structure_id IN (SELECT structure_id FROM {candidates})
    UNION
    SELECT sar.source_contribution_id, s.id, 'ror'::public.perimeter_evidence
    FROM sources.source_contribution_rors sar
    JOIN structures.structures s ON s.ror_id = sar.ror_id
    WHERE s.id IN (SELECT structure_id FROM {candidates})
      AND sar.address_id IS NULL
      AND NOT EXISTS (
          SELECT 1 FROM sources.source_contribution_addresses saa
          WHERE saa.source_contribution_id = sar.source_contribution_id
      )
    UNION
    SELECT l.source_contribution_id, r.structure_id, 'hal_structure'::public.perimeter_evidence
    FROM hal_lowest l
    JOIN hal_reach r ON r.origin_id = l.hal_structure_id
    UNION
    SELECT sa.id, s.id, 'thesis_institution'::public.perimeter_evidence
    FROM sources.source_records sp
    JOIN sources.source_contributions sa ON sa.source_record_id = sp.id
    JOIN structures.structures s ON (s.api_ids -> 'theses') ? (sp.source_extras ->> 'etablissement_ppn')
    WHERE sp.source = 'theses'
      AND s.id IN (SELECT structure_id FROM {candidates})
    UNION
    SELECT sa.id, ist.structure_id, 'thesis_partner'::public.perimeter_evidence
    FROM sources.source_records sp
    CROSS JOIN LATERAL jsonb_array_elements(sp.source_extras -> 'partenaires') partner(value)
    JOIN structures.idref_structures ist ON ist.idref_ppn = partner.value ->> 'ppn'
    JOIN sources.source_contributions sa
        ON sa.source_record_id = sp.id AND sa.roles && ARRAY['author'::text]
    WHERE sp.source = 'theses'
      AND ist.is_confirmed IS DISTINCT FROM false
      AND (ist.matched_form_id IS NOT NULL OR ist.is_confirmed)
      AND ist.structure_id IN (SELECT structure_id FROM {candidates})
    UNION
    SELECT sa.id, s.id, 'patent_applicant'::public.perimeter_evidence
    FROM sources.source_records sp
    CROSS JOIN LATERAL jsonb_array_elements_text(sp.source_extras -> 'patent_applicant_forms') form(value)
    JOIN structures.structures s ON (s.api_ids -> 'ops') ? form.value
    JOIN sources.source_contributions sa ON sa.source_record_id = sp.id
    WHERE sp.source = 'ops'
      AND s.id IN (SELECT structure_id FROM {candidates})
"""

_EXTRACTION_PERIMETER_ID = """(
    SELECT id FROM structures.perimeters
    WHERE code = (SELECT value #>> '{}' FROM ops.config WHERE key = 'perimeter_extraction')
)"""

_INDEXES = """
    CREATE UNIQUE INDEX source_contribution_structures_pkey
        ON sources.source_contribution_structures (source_contribution_id, structure_id, evidence);
    CREATE INDEX idx_source_contribution_structures_structure_id
        ON sources.source_contribution_structures (structure_id);
"""

_DATED_SOURCE_CONTRIBUTION_STRUCTURES = (
    """
    CREATE MATERIALIZED VIEW sources.source_contribution_structures AS
    WITH RECURSIVE perimeter AS (
        SELECT ps.structure_id, ps.validity
        FROM structures.perimeter_structures ps
        WHERE ps.perimeter_id = """
    + _EXTRACTION_PERIMETER_ID
    + """
    ),
    heirs AS MATERIALIZED (
        SELECT h.structure_id, h.heir_id, h.depth, s.end_date
        FROM structures.structure_heirs h
        JOIN structures.structures s ON s.id = h.heir_id
    ),
    candidates AS (
        SELECT structure_id FROM perimeter
        UNION
        SELECT structure_id FROM heirs WHERE heir_id IN (SELECT structure_id FROM perimeter)
    ),
    timeless AS (
        SELECT p.structure_id
        FROM perimeter p
        JOIN structures.structures s ON s.id = p.structure_id
        WHERE s.start_date IS NULL AND s.end_date IS NULL
        GROUP BY p.structure_id
        HAVING bool_and(p.validity = '(,)'::daterange)
    ),"""
    + _HAL_CTES.format(candidates="candidates")
    + """,
    recognized AS ("""
    + _BRANCHES.format(candidates="candidates")
    + """
    ),
    resolved AS (
        SELECT r.source_contribution_id, r.evidence, dated.publication_date,
            COALESCE(heir.heir_id, r.structure_id) AS structure_id
        FROM recognized r
        JOIN structures.structures s ON s.id = r.structure_id
        -- `OFFSET 0` : une recherche indexée de la date de chaque contribution source datée, plutôt qu'un parcours de toutes les contributions sources.
        CROSS JOIN LATERAL (
            SELECT sr.publication_date
            FROM sources.source_contributions sc
            JOIN sources.source_records sr ON sr.id = sc.source_record_id
            WHERE sc.id = r.source_contribution_id
            OFFSET 0
        ) dated
        LEFT JOIN LATERAL (
            SELECT h.heir_id
            FROM heirs h
            WHERE h.structure_id = r.structure_id AND dated.publication_date > s.end_date
            ORDER BY (h.end_date IS NULL OR dated.publication_date <= h.end_date) DESC,
                CASE WHEN h.end_date IS NULL OR dated.publication_date <= h.end_date
                    THEN h.depth ELSE -h.depth END
            LIMIT 1
        ) heir ON true
        WHERE r.structure_id NOT IN (SELECT structure_id FROM timeless)
    )
    SELECT r.source_contribution_id, r.structure_id, r.evidence
    FROM recognized r
    WHERE r.structure_id IN (SELECT structure_id FROM timeless)
    UNION
    SELECT r.source_contribution_id, r.structure_id, r.evidence
    FROM resolved r
    JOIN structures.structures s ON s.id = r.structure_id
    WHERE EXISTS (
        SELECT 1 FROM perimeter p
        WHERE p.structure_id = r.structure_id
          AND (r.publication_date IS NULL
               OR p.validity @> LEAST(GREATEST(r.publication_date, s.start_date), s.end_date))
    )
    WITH DATA;
"""
    + _INDEXES
)

_UNDATED_SOURCE_CONTRIBUTION_STRUCTURES = (
    """
    CREATE MATERIALIZED VIEW sources.source_contribution_structures AS
    WITH RECURSIVE perimeter AS (
        SELECT ps.structure_id
        FROM structures.perimeter_structures ps
        WHERE ps.perimeter_id = """
    + _EXTRACTION_PERIMETER_ID
    + """
    ),"""
    + _HAL_CTES.format(candidates="perimeter")
    + _BRANCHES.format(candidates="perimeter")
    + """
    WITH DATA;
"""
    + _INDEXES
)

_DEPENDENTS = """
    CREATE MATERIALIZED VIEW publications.contribution_structures AS
    SELECT DISTINCT m.contribution_id, scs.structure_id
    FROM sources.source_contribution_structures scs
    JOIN publications.aligned_source_contributions m ON m.source_contribution_id = scs.source_contribution_id
    JOIN publications.contributions g ON g.id = m.contribution_id
    JOIN persons.persons pe ON pe.id = g.person_id
    WHERE pe.exclusion IS NULL
    WITH DATA;

    CREATE UNIQUE INDEX contribution_structures_pkey
        ON publications.contribution_structures (contribution_id, structure_id);
    CREATE INDEX idx_contribution_structures_structure_id
        ON publications.contribution_structures (structure_id);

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

_STRUCTURE_HEIRS = """
    CREATE VIEW structures.structure_heirs AS
    WITH RECURSIVE direct AS (
        SELECT origin_id, min(successor_id) AS heir_id
        FROM structures.structure_filiations
        WHERE filiation_type IN ('succession', 'integration', 'merger')
        GROUP BY origin_id
        HAVING count(*) = 1
    ),
    chain AS (
        SELECT origin_id AS structure_id, heir_id, 1 AS depth FROM direct
        UNION ALL
        SELECT c.structure_id, d.heir_id, c.depth + 1
        FROM chain c
        JOIN direct d ON d.origin_id = c.heir_id
        WHERE c.depth < 20
    )
    SELECT structure_id, heir_id, depth FROM chain;
    COMMENT ON VIEW structures.structure_heirs IS
        'Héritières de chaque structure, de proche en proche (depth) : structures issues d''une succession, d''une intégration ou d''une fusion. Une structure à plusieurs structures issues de ces types est sans héritière.';
"""


def upgrade() -> None:
    op.execute(_DROP)
    op.execute("""
        ALTER TABLE structures.perimeter_structures
            ADD COLUMN validity daterange NOT NULL DEFAULT '(,)';
        ALTER TABLE structures.perimeter_structures DROP CONSTRAINT perimeter_structures_pkey;
        ALTER TABLE structures.perimeter_structures
            ADD CONSTRAINT perimeter_structures_pkey PRIMARY KEY (perimeter_id, structure_id, validity);
        COMMENT ON COLUMN structures.perimeter_structures.validity IS
            'Intervalle de validité de la structure dans le périmètre : intersection des validités des structures et des relations du chemin depuis une racine.';
    """)
    op.execute(_STRUCTURE_HEIRS)
    op.execute(_DATED_SOURCE_CONTRIBUTION_STRUCTURES)
    op.execute(_DEPENDENTS)


def downgrade() -> None:
    op.execute(_DROP)
    op.execute("DROP VIEW structures.structure_heirs")
    op.execute("""
        DELETE FROM structures.perimeter_structures ps
        USING structures.perimeter_structures kept
        WHERE kept.perimeter_id = ps.perimeter_id AND kept.structure_id = ps.structure_id
          AND kept.validity < ps.validity;
        ALTER TABLE structures.perimeter_structures DROP CONSTRAINT perimeter_structures_pkey;
        ALTER TABLE structures.perimeter_structures DROP COLUMN validity;
        ALTER TABLE structures.perimeter_structures
            ADD CONSTRAINT perimeter_structures_pkey PRIMARY KEY (perimeter_id, structure_id);
    """)
    op.execute(_UNDATED_SOURCE_CONTRIBUTION_STRUCTURES)
    op.execute(_DEPENDENTS)
