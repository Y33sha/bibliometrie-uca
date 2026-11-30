"""Accès aux personnes, partagés par plusieurs tâches de la phase `persons`."""

from collections import defaultdict
from collections.abc import Collection, Sequence

from sqlalchemy import Connection, Row, text

from domain.persons.contribution_matching import TIE_BREAK_REASONS
from domain.persons.identifiers import HUMAN_ATTRIBUTION_STATUSES, AttributionStatus
from domain.persons.name_forms import CANONICAL_NAME_FORM_SOURCE
from domain.persons.source_contribution_matching import IdentifiedPerson, Namesake
from domain.persons.tie_break import (
    LABORATORY_CLUE_TYPES,
    TIE_BREAK_HAL_STRUCTURE_TYPES,
    ContributionContext,
)
from infrastructure.sql_fragments import (
    FINAL_HEIRS_CTE,
    REJECTED_PAIRS,
    active_name_form,
    final_heir,
    in_clause,
)


def fetch_namesakes(conn: Connection) -> list[Namesake]:
    """Renvoie les personnes non exclues, avec leur nom et prénom saisis et la présence d'une fiche RH, pour le rattachement par initiales compatibles."""
    rows = conn.execute(
        text("""
            SELECT p.id, p.last_name, COALESCE(p.first_name, '') AS first_name,
                   EXISTS (SELECT 1 FROM hr_records h WHERE h.person_id = p.id) AS hr_record
            FROM persons p
            WHERE p.exclusion IS NULL
            ORDER BY p.id
        """)
    ).all()
    return [Namesake(r.id, r.last_name, r.first_name, hr_record=r.hr_record) for r in rows]


def fetch_identifier_to_person_map(conn: Connection, id_type: str) -> dict[str, IdentifiedPerson]:
    """Renvoie la personne de chaque valeur d'un type d'identifiant, avec son nom normalisé et le statut de l'attribution, attributions rejetées exclues. Le nom corrobore le rattachement par identifiant (`decide_match_by_identifier`)."""
    rows = conn.execute(
        text(f"""
            SELECT pi.id_value, pi.person_id,
                   p.last_name_normalized AS ln, p.first_name_normalized AS fn,
                   pi.status::text IN {in_clause(HUMAN_ATTRIBUTION_STATUSES)} AS human_attribution
            FROM person_identifiers pi
            JOIN persons p ON p.id = pi.person_id
            WHERE pi.id_type = :id_type
              AND pi.status != '{AttributionStatus.REJECTED.value}'
        """),
        {"id_type": id_type},
    ).all()
    return {
        r.id_value: IdentifiedPerson(r.person_id, r.ln or "", r.fn or "", r.human_attribution)
        for r in rows
    }


def fetch_name_form_map(conn: Connection) -> dict[str, list[int]]:
    """Renvoie les personnes de chaque forme de nom active, par `person_id` croissant. Une forme rejetée pour une personne est écartée ; une forme tirée du nom de la personne reste active."""
    rows = conn.execute(
        text(f"""
            SELECT name_form,
                   array_agg(person_id ORDER BY person_id) AS person_ids
            FROM person_name_forms
            WHERE {active_name_form("person_name_forms")}
            GROUP BY name_form
        """)
    ).all()
    return {r.name_form: r.person_ids for r in rows}


def fetch_name_form_status_map(conn: Connection) -> dict[tuple[str, int], str]:
    """Renvoie le verdict de chaque couple (forme de nom, personne). Le verdict corrobore (`confirmed`) ou refuse (`rejected`) un rattachement par identifiant sans comparer les noms. Une forme tirée du nom de la personne corrobore ; sinon, le statut de la forme décide. Les formes `pending` hors du nom de la personne sont omises."""
    rows = conn.execute(
        text(f"""
            SELECT name_form, person_id,
                   CASE WHEN '{CANONICAL_NAME_FORM_SOURCE}' = ANY(sources)
                        THEN '{AttributionStatus.CONFIRMED.value}'
                        WHEN status = '{AttributionStatus.REJECTED.value}'
                        THEN '{AttributionStatus.REJECTED.value}'
                        ELSE '{AttributionStatus.CONFIRMED.value}' END AS status
            FROM person_name_forms
            WHERE status = '{AttributionStatus.REJECTED.value}'
               OR status = '{AttributionStatus.CONFIRMED.value}'
               OR '{CANONICAL_NAME_FORM_SOURCE}' = ANY(sources)
        """)
    ).all()
    return {(r.name_form, r.person_id): r.status for r in rows}


_TIE_BREAK_MODES = in_clause(TIE_BREAK_REASONS)

_CONTEXTS_SQL = f"""
    WITH {FINAL_HEIRS_CTE}
    SELECT g.id, g.person_id, g.publication_id, p.serial_id, p.publication_year,
           ARRAY(
               SELECT o.person_id FROM contributions o
               WHERE o.publication_id = g.publication_id AND o.id <> g.id AND o.person_id IS NOT NULL
                 AND o.resolution_mode::text NOT IN {_TIE_BREAK_MODES}
           ) AS persons,
           ARRAY(
               SELECT DISTINCT {final_heir("scs.structure_id")}
               FROM aligned_source_contributions gm
               JOIN source_contribution_structures scs ON scs.source_contribution_id = gm.source_contribution_id
               JOIN structures s ON s.id = scs.structure_id
               WHERE gm.contribution_id = g.id AND s.structure_type::text IN {in_clause(LABORATORY_CLUE_TYPES)}
           ) AS laboratories,
           ARRAY(
               SELECT DISTINCT sch.hal_structure_id
               FROM aligned_source_contributions gm
               JOIN source_contribution_hal_structures sch ON sch.source_contribution_id = gm.source_contribution_id
               JOIN hal_structures h ON h.hal_structure_id = sch.hal_structure_id
               WHERE gm.contribution_id = g.id AND h.structure_type IN {in_clause(TIE_BREAK_HAL_STRUCTURE_TYPES)}
           ) AS hal_structures
    FROM contributions g
    JOIN publications p ON p.id = g.publication_id
    WHERE {{where}}
"""
"""Contexte de chaque contribution retenue par `where` (`ContributionContext`). Les rattachements par départage sont absents des personnes de la publication. Un laboratoire compte pour sa dernière héritière."""


def _context(row: Row[tuple[object, ...]]) -> ContributionContext:
    return ContributionContext(
        row.publication_id,
        frozenset(row.persons),
        frozenset(row.laboratories),
        frozenset(row.hal_structures),
        row.serial_id,
        row.publication_year,
    )


def fetch_contribution_contexts(
    conn: Connection, contribution_ids: Sequence[int]
) -> dict[int, ContributionContext]:
    """Renvoie le contexte de chaque contribution, pour le départage d'une forme de nom ambiguë."""
    rows = conn.execute(
        text(_CONTEXTS_SQL.format(where="g.id = ANY(:ids)")), {"ids": list(contribution_ids)}
    )
    return {r.id: _context(r) for r in rows}


def fetch_person_profiles(
    conn: Connection, person_ids: Collection[int]
) -> dict[int, list[ContributionContext]]:
    """Renvoie les contextes des contributions de chaque personne, hors rattachement par départage."""
    rows = conn.execute(
        text(
            _CONTEXTS_SQL.format(
                where=f"g.person_id = ANY(:ids) AND g.resolution_mode::text NOT IN {_TIE_BREAK_MODES}"
            )
        ),
        {"ids": list(person_ids)},
    )
    profiles: dict[int, list[ContributionContext]] = defaultdict(list)
    for r in rows:
        profiles[r.person_id].append(_context(r))
    return profiles


def fetch_rejected_person_ids_by_publication(conn: Connection) -> dict[int, frozenset[int]]:
    """Renvoie les personnes rejetées pour chaque publication, écartées des candidats par la décision (`decide_contribution`). Une publication est rejetée pour une personne dès qu'un de ses enregistrements sources l'est."""
    rows = conn.execute(
        text(f"""
            SELECT publication_id, array_agg(DISTINCT person_id) AS person_ids
            FROM ({REJECTED_PAIRS}) rp
            WHERE publication_id IS NOT NULL
            GROUP BY publication_id
        """)
    ).all()
    return {r.publication_id: frozenset(r.person_ids) for r in rows}
