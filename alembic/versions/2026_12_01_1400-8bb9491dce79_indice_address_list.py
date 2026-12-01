"""Indice address_list : adresses concaténées et adresses données à tous les auteurs

Revision ID: 8bb9491dce79
Revises: 5f787c1435c4
Create Date: 2026-12-01 14:00:00.000000

`source_contribution_structures` donne l'indice `address_list` à toutes les contributions sources d'un enregistrement source, pour les structures du périmètre de ses adresses concaténées. Un enregistrement source marqué `addresses_given_to_all_authors`, dont les adresses brutes du périmètre sont minoritaires, donne aussi `address_list` pour ses adresses brutes. Ses contributions sources perdent alors l'indice `address`. `contribution_structures` écarte `address_list`. `publication_structures` reçoit directement les structures `address_list`, et les structures qui les intègrent, comme `contribution_structures` pour les structures des contributions. La vue et ses dépendantes sont recréées.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "8bb9491dce79"
down_revision: str | Sequence[str] | None = "5f787c1435c4"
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
        WHERE m.structure_id IN (SELECT structure_id FROM candidates)
    )"""

# Enregistrements sources marqués dont les adresses brutes du périmètre sont minoritaires, et adresses de l'indice `address_list` : adresses concaténées, adresses brutes de ces enregistrements sources.
_ADDRESS_LIST_CTES = """
    address_list_records AS (
        SELECT ra.source_record_id
        FROM (
            SELECT DISTINCT sc.source_record_id, saa.address_id,
                EXISTS (
                    SELECT 1 FROM structures.address_structures ast
                    WHERE ast.address_id = saa.address_id
                      AND ast.is_confirmed IS DISTINCT FROM false
                      AND ast.structure_id IN (SELECT structure_id FROM candidates)
                ) AS in_perimeter
            FROM sources.source_records sr
            JOIN sources.source_contributions sc ON sc.source_record_id = sr.id
            JOIN sources.source_contribution_addresses saa ON saa.source_contribution_id = sc.id
            JOIN structures.addresses a ON a.id = saa.address_id AND a.origin = 'raw'
            WHERE sr.addresses_given_to_all_authors
        ) ra
        GROUP BY ra.source_record_id
        HAVING 2 * count(*) FILTER (WHERE ra.in_perimeter) < count(*)
    ),
    address_list_addresses AS (
        SELECT sc.source_record_id, saa.address_id
        FROM structures.addresses a
        JOIN sources.source_contribution_addresses saa ON saa.address_id = a.id
        JOIN sources.source_contributions sc ON sc.id = saa.source_contribution_id
        WHERE a.is_concatenated
        UNION
        SELECT sc.source_record_id, saa.address_id
        FROM address_list_records r
        JOIN sources.source_contributions sc ON sc.source_record_id = r.source_record_id
        JOIN sources.source_contribution_addresses saa ON saa.source_contribution_id = sc.id
        JOIN structures.addresses a ON a.id = saa.address_id AND a.origin = 'raw'
    ),"""

_ADDRESS_BRANCH_BEFORE = """
    SELECT saa.source_contribution_id, ast.structure_id, 'address'::public.perimeter_evidence AS evidence
    FROM sources.source_contribution_addresses saa
    JOIN structures.addresses a ON a.id = saa.address_id
    JOIN structures.address_structures ast ON ast.address_id = saa.address_id
    WHERE ast.is_confirmed IS DISTINCT FROM false
      AND a.is_concatenated IS NOT TRUE
      AND ast.structure_id IN (SELECT structure_id FROM candidates)"""

_ADDRESS_BRANCHES_AFTER = """
    SELECT saa.source_contribution_id, ast.structure_id, 'address'::public.perimeter_evidence AS evidence
    FROM sources.source_contribution_addresses saa
    JOIN structures.addresses a ON a.id = saa.address_id
    JOIN structures.address_structures ast ON ast.address_id = saa.address_id
    WHERE ast.is_confirmed IS DISTINCT FROM false
      AND a.is_concatenated IS NOT TRUE
      AND ast.structure_id IN (SELECT structure_id FROM candidates)
      AND saa.source_contribution_id NOT IN (
          SELECT sc.id FROM sources.source_contributions sc
          WHERE sc.source_record_id IN (SELECT source_record_id FROM address_list_records)
      )
    UNION
    SELECT sa.id, ast.structure_id, 'address_list'::public.perimeter_evidence
    FROM address_list_addresses l
    JOIN structures.address_structures ast ON ast.address_id = l.address_id
    JOIN sources.source_contributions sa ON sa.source_record_id = l.source_record_id
    WHERE ast.is_confirmed IS DISTINCT FROM false
      AND ast.structure_id IN (SELECT structure_id FROM candidates)"""

_OTHER_BRANCHES = """
    UNION
    SELECT sar.source_contribution_id, s.id, 'ror'::public.perimeter_evidence
    FROM sources.source_contribution_rors sar
    JOIN structures.structures s ON s.ror_id = sar.ror_id
    WHERE s.id IN (SELECT structure_id FROM candidates)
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
      AND s.id IN (SELECT structure_id FROM candidates)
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
      AND ist.structure_id IN (SELECT structure_id FROM candidates)
    UNION
    SELECT sa.id, s.id, 'patent_applicant'::public.perimeter_evidence
    FROM sources.source_records sp
    CROSS JOIN LATERAL jsonb_array_elements_text(sp.source_extras -> 'patent_applicant_forms') form(value)
    JOIN structures.structures s ON (s.api_ids -> 'ops') ? form.value
    JOIN sources.source_contributions sa ON sa.source_record_id = sp.id
    WHERE sp.source = 'ops'
      AND s.id IN (SELECT structure_id FROM candidates)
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


def _source_contribution_structures(address_list_ctes: str, address_branches: str) -> str:
    """Renvoie la création de `source_contribution_structures`, avec ses CTE et ses branches d'adresse."""
    return (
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
        + address_list_ctes
        + _HAL_CTES
        + """,
    recognized AS ("""
        + address_branches
        + _OTHER_BRANCHES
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


_EXTRACTION_STRUCTURES = (
    """(
        SELECT ps.structure_id FROM structures.perimeter_structures ps
        WHERE ps.perimeter_id = """
    + _EXTRACTION_PERIMETER_ID
    + """
    )"""
)


def _integrating(direct: str, key: str) -> str:
    """Renvoie la sélection (`key`, structure) des structures qui intègrent une structure de `direct` (relation `integrated`), à la date de publication, dans le périmètre de moissonnage."""
    return (
        f"""
    SELECT d.{key}, r.parent_id
    FROM {direct} d
    JOIN structures.structure_relations r
        ON r.child_id = d.structure_id AND r.relation_type = 'integrated'
    JOIN publications.publications p ON p.id = d.publication_id
    WHERE daterange(r.start_date, r.end_date, '[]') @> p.publication_date
      AND r.parent_id IN """
        + _EXTRACTION_STRUCTURES
    )


def _publication_structures(address_list: bool) -> str:
    """Renvoie la requête de `publication_structures` : structures des contributions d'auteur, et, avec `address_list`, structures des listes d'adresses avec celles qui les intègrent."""
    by_contributions = """
    SELECT DISTINCT g.publication_id, gs.structure_id
    FROM publications.contributions g
    JOIN publications.contribution_structures gs ON gs.contribution_id = g.id
    WHERE public.is_author_role(g.roles)"""
    if not address_list:
        return by_contributions
    return (
        """
    WITH address_lists AS (
        SELECT DISTINCT sr.publication_id, scs.structure_id
        FROM sources.source_contribution_structures scs
        JOIN sources.source_contributions sc ON sc.id = scs.source_contribution_id
        JOIN sources.source_records sr ON sr.id = sc.source_record_id
        WHERE scs.evidence = 'address_list' AND sr.publication_id IS NOT NULL
    )"""
        + by_contributions
        + """
    UNION
    SELECT publication_id, structure_id FROM address_lists
    UNION"""
        + _integrating("address_lists", "publication_id")
    )


def _dependents(address_list: bool) -> str:
    """Renvoie la création de `contribution_structures`, `publication_structures` et `publication_rors`. Avec `address_list`, `contribution_structures` écarte l'indice `address_list`, et `publication_structures` reçoit ses structures."""
    contribution_filter = "\n          AND scs.evidence <> 'address_list'" if address_list else ""
    return (
        """
    CREATE MATERIALIZED VIEW publications.contribution_structures AS
    WITH direct AS (
        SELECT DISTINCT m.contribution_id, scs.structure_id, g.publication_id
        FROM sources.source_contribution_structures scs
        JOIN publications.aligned_source_contributions m ON m.source_contribution_id = scs.source_contribution_id
        JOIN publications.contributions g ON g.id = m.contribution_id
        JOIN persons.persons pe ON pe.id = g.person_id
        WHERE pe.exclusion IS NULL"""
        + contribution_filter
        + """
    )
    SELECT contribution_id, structure_id FROM direct
    UNION"""
        + _integrating("direct", "contribution_id")
        + """
    WITH DATA;

    CREATE UNIQUE INDEX contribution_structures_pkey
        ON publications.contribution_structures (contribution_id, structure_id);
    CREATE INDEX idx_contribution_structures_structure_id
        ON publications.contribution_structures (structure_id);

    CREATE MATERIALIZED VIEW publications.publication_structures AS"""
        + _publication_structures(address_list)
        + """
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
    )


def upgrade() -> None:
    # La valeur ajoutée s'emploie seulement après la validation de la transaction qui l'ajoute.
    with op.get_context().autocommit_block():
        op.execute(
            "ALTER TYPE public.perimeter_evidence ADD VALUE IF NOT EXISTS 'address_list'"
            " AFTER 'patent_applicant'"
        )
    op.execute(_DROP)
    op.execute(_source_contribution_structures(_ADDRESS_LIST_CTES, _ADDRESS_BRANCHES_AFTER))
    op.execute(_dependents(address_list=True))


def downgrade() -> None:
    # PostgreSQL ne retire pas une valeur d'enum : `address_list` reste dans `perimeter_evidence`.
    op.execute(
        "UPDATE sources.source_contributions"
        " SET perimeter_evidence = array_remove(perimeter_evidence, 'address_list')"
        " WHERE 'address_list' = ANY(perimeter_evidence)"
    )
    op.execute(
        "UPDATE publications.publications"
        " SET perimeter_evidence = array_remove(perimeter_evidence, 'address_list')"
        " WHERE 'address_list' = ANY(perimeter_evidence)"
    )
    op.execute(_DROP)
    op.execute(_source_contribution_structures("", _ADDRESS_BRANCH_BEFORE))
    op.execute(_dependents(address_list=False))
