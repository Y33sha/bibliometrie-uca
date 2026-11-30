"""Lectures d'administration des personnes : contributions par forme de nom, files de triage des formes, des identifiants et des attributions suspectes."""

from collections import defaultdict

from sqlalchemy import Connection, Row, bindparam, text

from domain.persons.identifiers import AttributionStatus, PersonIdentifierType
from domain.persons.name_forms import CANONICAL_NAME_FORM_SOURCE
from domain.persons.name_matching import names_compatible
from domain.persons.suspect_attributions import SuspectReason
from infrastructure.db.source_record_identifiers import source_record_doi_sql
from infrastructure.read_models.persons.models import (
    AmbiguousFormPersonOut,
    AmbiguousNameFormOut,
    AmbiguousNameFormsResponse,
    CurationPersonOut,
    DistinctPersonOut,
    IdentifierConflictPairOut,
    IdentifierConflictsResponse,
    IdentifierRef,
    NameDuplicatePairOut,
    NameDuplicatesResponse,
    NameFormContributionRef,
    NameFormContributionsResponse,
    OtherPersonOut,
    OverlapCountsOut,
    SharingPersonOut,
    SuspectAttributionsResponse,
    SuspectGroupOut,
    SuspectPublicationOut,
)
from infrastructure.read_models.sql_fragments import (
    EFFECTIVE_HR_PERIODS,
    current_unit,
    name_form_holder,
    other_name_form_holders,
)
from infrastructure.sql_fragments import (
    CONTRIBUTIONS_AND_SOURCES,
    has_author_role,
    identifier_neutralized,
    is_laboratory,
    pending_name_form,
)

# ── File de triage : attributions suspectes ──────────────────────

_SUSPECT_ATTRIBUTIONS_SQL = """
    SELECT sc.person_id, sc.reason::text AS reason, sc.cluster, g.id AS contribution_id,
           p.id AS publication_id, p.title, p.publication_year,
           coalesce(s.title, p.container_title) AS container_title, p.doi,
           g.resolution_mode::text AS resolution_mode,
           ARRAY(
               SELECT DISTINCT coalesce(st.acronym, st.name)
               FROM aligned_source_contributions gm
               JOIN source_contribution_addresses sca ON sca.source_contribution_id = gm.source_contribution_id
               JOIN address_structures ast ON ast.address_id = sca.address_id
               JOIN structures st ON st.id = ast.structure_id
               WHERE gm.contribution_id = g.id
               ORDER BY 1
           ) AS address_structures
    FROM suspect_contributions sc
    JOIN contributions g
      ON g.id = sc.contribution_id AND g.person_id = sc.person_id
     AND g.resolution_mode::text <> 'manual'
    JOIN publications p ON p.id = g.publication_id
    LEFT JOIN serials s ON s.id = p.serial_id
    ORDER BY p.publication_year DESC NULLS LAST, p.title
"""
"""Attributions suspectes en attente : contribution toujours rattachée à la personne signalée, hors épinglage."""

_HR_UNITS_SQL = f"""
    SELECT hp.person_id,
           array_agg(DISTINCT coalesce(st.acronym, st.name, hp.unit_label) ORDER BY coalesce(st.acronym, st.name, hp.unit_label)) AS units
    FROM {EFFECTIVE_HR_PERIODS} hp
    LEFT JOIN structures st ON st.id = hp.structure_id
    WHERE hp.person_id = ANY(:ids)
    GROUP BY hp.person_id
"""
"""Unités des périodes RH de chaque personne."""


_SuspectKey = tuple[int, str, int | None]
"""Groupe d'attributions suspectes : personne, motif, cluster."""


def _suspect_groups(conn: Connection) -> list[tuple[_SuspectKey, list[Row[tuple[object, ...]]]]]:
    """Renvoie les attributions suspectes en attente, groupées par (personne, motif, cluster), des plus grands groupes aux plus petits."""
    groups: dict[_SuspectKey, list[Row[tuple[object, ...]]]] = defaultdict(list)
    for r in conn.execute(text(_SUSPECT_ATTRIBUTIONS_SQL)):
        groups[(r.person_id, r.reason, r.cluster)].append(r)
    return sorted(groups.items(), key=lambda g: (-len(g[1]), g[0][0], g[0][2] or 0))


# ── File de triage : formes de nom ambiguës ──────────────────────

_AMBIGUOUS_FORMS_SQL = f"""
    SELECT pnf.name_form
    FROM person_name_forms pnf
    JOIN persons p ON p.id = pnf.person_id
    WHERE {name_form_holder("pnf", "p")}
    GROUP BY pnf.name_form
    HAVING count(*) >= 2 AND bool_or({pending_name_form("pnf")})
"""
"""Formes d'au moins deux personnes au sens de `name_form_holder`, dont au moins une à confirmer (`pending_name_form`)."""


# ── Conflits d'identifiant (file de triage) ──────────────────────

_ID_TYPES_ARRAY_SQL = "ARRAY[" + ", ".join(f"'{t.value}'" for t in PersonIdentifierType) + "]"
"""Liste SQL des types d'identifiant à examiner, dérivée du vocabulaire `PersonIdentifierType`."""

_IDENTIFIER_CONFLICT_PAIRS = f"""
    WITH pending AS (
        SELECT DISTINCT id_type::text AS id_type, id_value
        FROM person_identifiers
        WHERE status = '{AttributionStatus.PENDING.value}'
    ),
    pending_identities AS MATERIALIZED (
        SELECT ci.id, k.k, p.id_type, p.id_value
        FROM contributor_information ci
        CROSS JOIN unnest({_ID_TYPES_ARRAY_SQL}) k(k)
        JOIN pending p ON p.id_type = k.k AND p.id_value = ci.identifiers ->> k.k
    ),
    -- Personnes porteuses : une contribution source de l'un de leurs contributions a l'identifiant et ne le neutralise pas.
    bearers AS (
        SELECT DISTINCT g.person_id, p.id_type, p.id_value
        FROM {CONTRIBUTIONS_AND_SOURCES}
        JOIN pending_identities p ON p.id = ci.id
        WHERE g.person_id IS NOT NULL
          AND NOT {identifier_neutralized("p.k")}
    ),
    person_identifier_keys AS (
        SELECT b.* FROM bearers b
        JOIN persons pe ON pe.id = b.person_id AND pe.exclusion IS NULL
    ),
    pairs AS (
        SELECT k1.id_type, k1.id_value, k1.person_id AS id_a, k2.person_id AS id_b
        FROM person_identifier_keys k1
        JOIN person_identifier_keys k2
          ON k1.id_type = k2.id_type AND k1.id_value = k2.id_value AND k1.person_id < k2.person_id
    )
    SELECT id_a, id_b,
           json_agg(DISTINCT jsonb_build_object('id_type', id_type, 'id_value', id_value)) AS shared
    FROM pairs
    WHERE NOT EXISTS (
        SELECT 1 FROM distinct_persons dp
        WHERE dp.person_id_a = id_a AND dp.person_id_b = id_b
    )
    GROUP BY id_a, id_b
"""
"""Paires de personnes non exclues au même identifiant brut, hors identifiants neutralisés par la contribution source et hors paires déjà distinctes. Seules comptent les valeurs à attribution `pending`."""


def _curation_persons(conn: Connection, ids: list[int]) -> dict[int, CurationPersonOut]:
    """Renvoie la fiche allégée de chaque personne (nom, fiche RH, nombre de publications, laboratoires), pour les files de triage."""
    if not ids:
        return {}
    rows = conn.execute(
        text(f"""
            SELECT p.id, p.first_name, p.last_name,
                   EXISTS(SELECT 1 FROM hr_records rh WHERE rh.person_id = p.id) AS has_rh,
                   (SELECT count(*) FROM contributions a
                    WHERE a.person_id = p.id AND {has_author_role("a")}) AS contribution_count,
                   COALESCE((
                       SELECT array_agg(DISTINCT COALESCE(s.acronym, s.name)
                                        ORDER BY COALESCE(s.acronym, s.name))
                       FROM structures s
                       WHERE {is_laboratory("s")} AND s.id IN (
                           SELECT scs.structure_id FROM source_contribution_structures scs
                           JOIN aligned_source_contributions m
                             ON m.source_contribution_id = scs.source_contribution_id
                           JOIN contributions g ON g.id = m.contribution_id
                           WHERE g.person_id = p.id
                       )
                   ), ARRAY[]::text[]) AS labs
            FROM persons p WHERE p.id = ANY(:ids)
        """).bindparams(bindparam("ids")),
        {"ids": ids},
    ).all()
    return {
        r.id: CurationPersonOut(
            person_id=r.id,
            first_name=r.first_name,
            last_name=r.last_name,
            has_rh=r.has_rh,
            contribution_count=r.contribution_count,
            labs=list(r.labs or []),
        )
        for r in rows
    }


# ── Doublons par nom (file de triage) ────────────────────────────

_DUP_WHERE = """
    WHERE p1.exclusion IS NULL AND p2.exclusion IS NULL
    AND NOT EXISTS (
        SELECT 1 FROM distinct_persons dp
        WHERE dp.person_id_a = LEAST(p1.id, p2.id) AND dp.person_id_b = GREATEST(p1.id, p2.id)
    )
    AND NOT (
        EXISTS (SELECT 1 FROM hr_records WHERE person_id = p1.id)
        AND EXISTS (SELECT 1 FROM hr_records WHERE person_id = p2.id)
    )
"""
"""Paires candidates : requêtes larges, resserrées par `names_compatible` (comparaison des mots du nom). Les personnes exclues, les paires distinctes et les paires de deux fiches RH sont écartées."""

PERSON_DUP_QUERIES = [
    f"""SELECT p1.id AS id_a, p2.id AS id_b,
               p1.last_name_normalized AS ln1, p1.first_name_normalized AS fn1,
               p2.last_name_normalized AS ln2, p2.first_name_normalized AS fn2
        FROM persons p1
        JOIN persons p2 ON p1.id < p2.id
          AND p1.last_name_normalized = p2.last_name_normalized
          AND p1.last_name_normalized <> ''
          AND LEFT(p1.first_name_normalized, 1) = LEFT(p2.first_name_normalized, 1)
          AND (LENGTH(p1.first_name_normalized) = 1 OR LENGTH(p2.first_name_normalized) = 1)
          AND LENGTH(p1.first_name_normalized) >= 1
          AND LENGTH(p2.first_name_normalized) >= 1
        {_DUP_WHERE}
        ORDER BY p1.id, p2.id""",
    f"""SELECT p1.id AS id_a, p2.id AS id_b,
               p1.last_name_normalized AS ln1, p1.first_name_normalized AS fn1,
               p2.last_name_normalized AS ln2, p2.first_name_normalized AS fn2
        FROM persons p1
        JOIN persons p2 ON p1.id < p2.id
          -- Un nom qui en prolonge un autre en partage le premier mot : l'égalité permet la jointure par hachage.
          AND SPLIT_PART(REPLACE(p1.last_name_normalized, '-', ' '), ' ', 1)
            = SPLIT_PART(REPLACE(p2.last_name_normalized, '-', ' '), ' ', 1)
          AND REPLACE(p1.last_name_normalized, '-', ' ') <> REPLACE(p2.last_name_normalized, '-', ' ')
          AND p1.last_name_normalized <> ''
          AND p2.last_name_normalized <> ''
          AND (
              REPLACE(p2.last_name_normalized, '-', ' ') LIKE REPLACE(p1.last_name_normalized, '-', ' ') || ' %%'
              OR REPLACE(p1.last_name_normalized, '-', ' ') LIKE REPLACE(p2.last_name_normalized, '-', ' ') || ' %%'
          )
          AND LENGTH(p1.first_name_normalized) >= 1
          AND LENGTH(p2.first_name_normalized) >= 1
          AND LEFT(p1.first_name_normalized, 1) = LEFT(p2.first_name_normalized, 1)
          AND (
              p1.first_name_normalized = p2.first_name_normalized
              OR LENGTH(p1.first_name_normalized) = 1
              OR LENGTH(p2.first_name_normalized) = 1
              OR p1.first_name_normalized LIKE p2.first_name_normalized || ' %%'
              OR p2.first_name_normalized LIKE p1.first_name_normalized || ' %%'
          )
        {_DUP_WHERE}
        ORDER BY p1.id, p2.id""",
    # Noms de famille identiques hors espaces et tirets (« Le Roy », « Leroy »).
    f"""SELECT p1.id AS id_a, p2.id AS id_b,
               p1.last_name_normalized AS ln1, p1.first_name_normalized AS fn1,
               p2.last_name_normalized AS ln2, p2.first_name_normalized AS fn2
        FROM persons p1
        JOIN persons p2 ON p1.id < p2.id
          AND TRANSLATE(p1.last_name_normalized, ' -', '') = TRANSLATE(p2.last_name_normalized, ' -', '')
          AND p1.last_name_normalized <> p2.last_name_normalized
          AND p1.last_name_normalized <> ''
          AND LEFT(p1.first_name_normalized, 1) = LEFT(p2.first_name_normalized, 1)
        {_DUP_WHERE}
        ORDER BY p1.id, p2.id""",
    f"""SELECT p1.id AS id_a, p2.id AS id_b,
               p1.last_name_normalized AS ln1, p1.first_name_normalized AS fn1,
               p2.last_name_normalized AS ln2, p2.first_name_normalized AS fn2
        FROM persons p1
        JOIN persons p2 ON p1.id < p2.id
          AND p1.last_name_normalized = p2.first_name_normalized
          AND p1.first_name_normalized = p2.last_name_normalized
          AND p1.last_name_normalized <> ''
          AND p1.first_name_normalized <> ''
          AND p1.last_name_normalized <> p1.first_name_normalized
        {_DUP_WHERE}
        ORDER BY p1.id, p2.id""",
    f"""SELECT p1.id AS id_a, p2.id AS id_b,
               p1.last_name_normalized AS ln1, p1.first_name_normalized AS fn1,
               p2.last_name_normalized AS ln2, p2.first_name_normalized AS fn2
        FROM persons p1
        JOIN persons p2 ON p1.id < p2.id
          AND p1.last_name_normalized = p2.last_name_normalized
          AND p1.last_name_normalized <> ''
          AND LENGTH(p1.first_name_normalized) > 1
          AND LENGTH(p2.first_name_normalized) > 1
          AND LEFT(p1.first_name_normalized, 1) = LEFT(p2.first_name_normalized, 1)
          AND (
              p1.first_name_normalized = p2.first_name_normalized
              OR p1.first_name_normalized LIKE p2.first_name_normalized || ' %%'
              OR p2.first_name_normalized LIKE p1.first_name_normalized || ' %%'
          )
        {_DUP_WHERE}
        ORDER BY p1.id, p2.id""",
]


_OVERLAP_DIMENSIONS: dict[str, str] = {
    "coauthors": """
        SELECT a1.person_id AS person, a2.person_id AS val
        FROM contributions a1
        JOIN contributions a2 ON a2.publication_id = a1.publication_id AND a2.person_id <> a1.person_id
        WHERE a1.person_id = ANY(:ids) AND a2.person_id IS NOT NULL
    """,
    "shared_publications": """
        SELECT a.person_id AS person, a.publication_id AS val
        FROM contributions a WHERE a.person_id = ANY(:ids)
    """,
    "labs": f"""
        SELECT a.person_id AS person, aus.structure_id AS val
        FROM contributions a
        JOIN contribution_structures aus ON aus.contribution_id = a.id
        JOIN structures s ON s.id = aus.structure_id AND {is_laboratory("s")}
        WHERE a.person_id = ANY(:ids)
    """,
    "serials": """
        SELECT a.person_id AS person, p.serial_id AS val
        FROM contributions a
        JOIN publications p ON p.id = a.publication_id
        WHERE a.person_id = ANY(:ids) AND p.serial_id IS NOT NULL
    """,
}
"""Recouvrements de réseau entre deux personnes : chaque dimension renvoie (person_id, valeur) au grain des contributions. Des réseaux disjoints signalent un homonyme, des réseaux communs un doublon. Les sujets sont écartés : un même domaine ne fait pas une même personne."""


def _overlap_sets(conn: Connection, sql: str, ids: list[int]) -> dict[int, set[int]]:
    out: dict[int, set[int]] = defaultdict(set)
    for r in conn.execute(text(sql).bindparams(bindparam("ids")), {"ids": ids}):
        out[r.person].add(r.val)
    return out


def _joined(last_name: str) -> str:
    """Renvoie le nom de famille sans espaces ni tirets."""
    return last_name.replace(" ", "").replace("-", "")


def _name_duplicate_candidates(conn: Connection) -> list[tuple[int, int]]:
    """Renvoie les paires de personnes aux noms compatibles, sans recouvrements de réseau. Étape la moins coûteuse, suffisante pour le badge.

    Les noms se comparent tels quels, puis avec des noms de famille sans espaces ni tirets : « Le Roy » et « Leroy » sont compatibles.
    """
    seen: set[tuple[int, int]] = set()
    candidates: list[tuple[int, int]] = []
    for sql in PERSON_DUP_QUERIES:
        for r in conn.execute(text(sql)):
            key = (r.id_a, r.id_b)
            if key in seen:
                continue
            seen.add(key)
            ln1, fn1, ln2, fn2 = r.ln1 or "", r.fn1 or "", r.ln2 or "", r.fn2 or ""
            if names_compatible(ln1, fn1, ln2, fn2) or names_compatible(
                _joined(ln1), fn1, _joined(ln2), fn2
            ):
                candidates.append((r.id_a, r.id_b))
    return candidates


def _name_duplicate_pairs(conn: Connection) -> list[tuple[int, int, dict[str, int]]]:
    """Renvoie les paires candidates enrichies de leurs recouvrements de réseau, triées par force décroissante (doublons évidents d'abord, homonymes en fin de file)."""
    candidates = _name_duplicate_candidates(conn)
    if not candidates:
        return []

    ids = sorted({pid for pair in candidates for pid in pair})
    sets = {dim: _overlap_sets(conn, sql, ids) for dim, sql in _OVERLAP_DIMENSIONS.items()}

    pairs: list[tuple[int, int, dict[str, int]]] = []
    for id_a, id_b in candidates:
        overlaps = {
            dim: len(sets[dim].get(id_a, set()) & sets[dim].get(id_b, set()))
            for dim in _OVERLAP_DIMENSIONS
        }
        pairs.append((id_a, id_b, overlaps))

    pairs.sort(
        key=lambda t: (
            t[2]["coauthors"] + t[2]["shared_publications"],
            t[2]["labs"],
            t[2]["serials"],
        ),
        reverse=True,
    )
    return pairs


class PersonAdminQueries:
    _conn: Connection

    def name_form_contributions(
        self, person_id: int, name_form: str
    ) -> NameFormContributionsResponse:
        """Renvoie les contributions sources de la personne sous une forme de nom donnée, et les autres personnes ayant cette forme non rejetée."""
        auth_rows = self._conn.execute(
            text(f"""
                SELECT sc.source, sr.publication_id, sr.title, sr.publication_year,
                       {source_record_doi_sql("sr")} AS doi
                FROM {CONTRIBUTIONS_AND_SOURCES}
                JOIN source_records sr ON sr.id = sc.source_record_id
                WHERE g.person_id = :pid AND ci.author_name_normalized = :nf
                ORDER BY sr.publication_date DESC, sr.title
            """),
            {"pid": person_id, "nf": name_form},
        ).all()

        other_rows = self._conn.execute(
            text(f"""
                SELECT p.id AS person_id, p.first_name, p.last_name,
                       {current_unit("p")} AS current_unit,
                       EXISTS(SELECT 1 FROM hr_records rh WHERE rh.person_id = p.id) AS has_rh
                FROM persons p
                WHERE p.id IN ({other_name_form_holders(":nf", ":pid")})
                ORDER BY p.last_name, p.first_name
            """),
            {"nf": name_form, "pid": person_id},
        ).all()
        return NameFormContributionsResponse(
            contributions=[
                NameFormContributionRef(
                    source=r.source,
                    publication_id=r.publication_id,
                    title=r.title,
                    publication_year=r.publication_year,
                    doi=r.doi,
                )
                for r in auth_rows
            ],
            other_persons=[
                OtherPersonOut(
                    person_id=r.person_id,
                    first_name=r.first_name,
                    last_name=r.last_name,
                    current_unit=r.current_unit,
                    has_rh=r.has_rh,
                )
                for r in other_rows
            ],
        )

    def ambiguous_name_forms_count(self) -> int:
        """Renvoie le nombre de formes de nom ambiguës restant à trancher (badge de l'onglet)."""
        row = self._conn.execute(
            text(f"SELECT count(*) AS total FROM ({_AMBIGUOUS_FORMS_SQL}) t")
        ).one()
        return int(row.total)

    def ambiguous_name_forms(self, *, page: int, per_page: int) -> AmbiguousNameFormsResponse:
        """Renvoie les formes de nom ambiguës paginées, avec les personnes ayant chaque forme au sens de `name_form_holder`.

        Chaque personne a son statut pour la forme, et le drapeau `compatible` : son nom est compatible avec la forme. Compatible, la personne est un homonyme ou un doublon ; incompatible, une erreur d'attribution. Une forme dérivée du nom de la personne a le drapeau `canonical` et le statut `confirmed`.
        """
        total = self.ambiguous_name_forms_count()
        offset = (page - 1) * per_page
        form_rows = self._conn.execute(
            text(f"{_AMBIGUOUS_FORMS_SQL} ORDER BY name_form LIMIT :lim OFFSET :off"),
            {"lim": per_page, "off": offset},
        ).all()
        forms = [r.name_form for r in form_rows]

        persons_by_form: dict[str, list[AmbiguousFormPersonOut]] = {f: [] for f in forms}
        if forms:
            rows = self._conn.execute(
                text(f"""
                    SELECT pnf.name_form, pnf.person_id, pnf.status::text AS status,
                           ('{CANONICAL_NAME_FORM_SOURCE}' = ANY(pnf.sources)) AS canonical,
                           p.first_name, p.last_name,
                           p.last_name_normalized AS ln, p.first_name_normalized AS fn,
                           EXISTS(SELECT 1 FROM hr_records rh WHERE rh.person_id = p.id) AS has_rh
                    FROM person_name_forms pnf
                    JOIN persons p ON p.id = pnf.person_id
                    WHERE pnf.name_form = ANY(:forms) AND {name_form_holder("pnf", "p")}
                    ORDER BY pnf.name_form, p.last_name, p.first_name
                """).bindparams(bindparam("forms")),
                {"forms": forms},
            ).all()
            for r in rows:
                persons_by_form[r.name_form].append(
                    AmbiguousFormPersonOut(
                        person_id=r.person_id,
                        first_name=r.first_name,
                        last_name=r.last_name,
                        status=AttributionStatus.CONFIRMED if r.canonical else r.status,
                        canonical=r.canonical,
                        has_rh=r.has_rh,
                        compatible=names_compatible(r.name_form, "", r.ln or "", r.fn or ""),
                    )
                )

        return AmbiguousNameFormsResponse(
            total=total,
            page=page,
            per_page=per_page,
            forms=[AmbiguousNameFormOut(name_form=f, persons=persons_by_form[f]) for f in forms],
        )

    def identifier_conflicts_count(self) -> int:
        """Renvoie le nombre de paires de personnes au même identifiant brut en attente de validation (badge de l'onglet)."""
        row = self._conn.execute(
            text(f"SELECT count(*) AS total FROM ({_IDENTIFIER_CONFLICT_PAIRS}) sub")
        ).one()
        return int(row.total)

    def identifier_conflicts(self, *, page: int, per_page: int) -> IdentifierConflictsResponse:
        """Renvoie les paires de personnes au même identifiant brut en attente de validation, paginées, avec vue allégée des deux personnes et l'identifiant partagé en évidence. L'administration distingue doublon et erreur d'attribution."""
        # Les paires sont peu nombreuses : une seule exécution de la requête donne le total et la page.
        all_rows = self._conn.execute(
            text(f"{_IDENTIFIER_CONFLICT_PAIRS} ORDER BY id_a, id_b")
        ).all()
        total = len(all_rows)
        offset = (page - 1) * per_page
        rows = all_rows[offset : offset + per_page]
        ids = sorted({r.id_a for r in rows} | {r.id_b for r in rows})
        persons = _curation_persons(self._conn, ids)
        pairs = [
            IdentifierConflictPairOut(
                person_a=persons[r.id_a],
                person_b=persons[r.id_b],
                shared_identifiers=[
                    IdentifierRef(id_type=s["id_type"], id_value=s["id_value"]) for s in r.shared
                ],
            )
            for r in rows
            if r.id_a in persons and r.id_b in persons
        ]
        return IdentifierConflictsResponse(total=total, page=page, per_page=per_page, pairs=pairs)

    def name_duplicates_count(self) -> int:
        """Renvoie le nombre de paires candidates par nom (badge de l'onglet)."""
        return len(_name_duplicate_candidates(self._conn))

    def name_duplicates(self, *, page: int, per_page: int) -> NameDuplicatesResponse:
        """Renvoie les paires candidates par nom, paginées, avec vue allégée des deux personnes, recouvrements de réseau chiffrés et pastille de force. L'administration décide de la fusion ou de la distinction."""
        pairs = _name_duplicate_pairs(self._conn)
        total = len(pairs)
        offset = (page - 1) * per_page
        page_pairs = pairs[offset : offset + per_page]

        persons = _curation_persons(
            self._conn, sorted({pid for id_a, id_b, _ in page_pairs for pid in (id_a, id_b)})
        )
        items = [
            NameDuplicatePairOut(
                person_a=persons[id_a],
                person_b=persons[id_b],
                overlaps=OverlapCountsOut(
                    coauthors=overlaps["coauthors"],
                    shared_publications=overlaps["shared_publications"],
                    labs=overlaps["labs"],
                    serials=overlaps["serials"],
                ),
            )
            for id_a, id_b, overlaps in page_pairs
            if id_a in persons and id_b in persons
        ]
        return NameDuplicatesResponse(total=total, page=page, per_page=per_page, pairs=items)

    def suspect_attributions_count(self) -> int:
        """Renvoie le nombre de groupes d'attributions suspectes en attente (badge de l'onglet)."""
        return len(_suspect_groups(self._conn))

    def suspect_attributions(self, *, page: int, per_page: int) -> SuspectAttributionsResponse:
        """Renvoie les groupes d'attributions suspectes en attente, paginés, avec la vue allégée de la personne et ses publications suspectes. L'administration rejette ou confirme chaque groupe."""
        groups = _suspect_groups(self._conn)
        offset = (page - 1) * per_page
        page_groups = groups[offset : offset + per_page]
        person_ids = sorted({key[0] for key, _ in page_groups})
        persons = _curation_persons(self._conn, person_ids)
        hr_units = {
            r.person_id: list(r.units)
            for r in self._conn.execute(text(_HR_UNITS_SQL), {"ids": person_ids})
        }
        items = [
            SuspectGroupOut(
                person=persons[person_id],
                hr_units=hr_units.get(person_id, []),
                reason=SuspectReason(reason),
                cluster=cluster,
                publications=[
                    SuspectPublicationOut(
                        contribution_id=r.contribution_id,
                        publication_id=r.publication_id,
                        title=r.title,
                        publication_year=r.publication_year,
                        container_title=r.container_title,
                        doi=r.doi,
                        resolution_mode=r.resolution_mode,
                        address_structures=list(r.address_structures),
                    )
                    for r in rows
                ],
            )
            for (person_id, reason, cluster), rows in page_groups
            if person_id in persons
        ]
        return SuspectAttributionsResponse(
            total=len(groups), page=page, per_page=per_page, groups=items
        )

    def distinct_persons(self, person_id: int) -> list[DistinctPersonOut]:
        """Renvoie les personnes déclarées distinctes de `person_id` (`distinct_persons`)."""
        rows = self._conn.execute(
            text("""
                SELECT p.id AS person_id, p.first_name, p.last_name,
                       EXISTS(SELECT 1 FROM hr_records rh WHERE rh.person_id = p.id) AS has_rh
                FROM distinct_persons dp
                JOIN persons p
                  ON p.id = CASE WHEN dp.person_id_a = :id THEN dp.person_id_b ELSE dp.person_id_a END
                WHERE :id IN (dp.person_id_a, dp.person_id_b)
                ORDER BY p.last_name, p.first_name
            """),
            {"id": person_id},
        ).all()
        return [
            DistinctPersonOut(
                person_id=r.person_id,
                first_name=r.first_name,
                last_name=r.last_name,
                has_rh=r.has_rh,
            )
            for r in rows
        ]

    def persons_sharing_name_form(self, person_id: int) -> list[SharingPersonOut]:
        """Renvoie les autres personnes ayant au moins une forme de nom non rejetée de `person_id`, au sens de `other_name_form_holders`.

        Ce sont les candidates à l'absorption (fusion vers `person_id`). `shared_forms` liste les formes en commun.
        """
        rows = self._conn.execute(
            text(f"""
                SELECT p2.id AS person_id, p2.first_name, p2.last_name,
                       EXISTS(SELECT 1 FROM hr_records rh WHERE rh.person_id = p2.id) AS has_rh,
                       array_agg(DISTINCT pnf1.name_form ORDER BY pnf1.name_form) AS shared_forms
                FROM person_name_forms pnf1
                JOIN LATERAL ({other_name_form_holders("pnf1.name_form", "pnf1.person_id")}) holders ON TRUE
                JOIN persons p2 ON p2.id = holders.person_id
                WHERE pnf1.person_id = :id AND pnf1.status <> 'rejected'
                GROUP BY p2.id, p2.first_name, p2.last_name
                ORDER BY p2.last_name, p2.first_name
            """),
            {"id": person_id},
        ).all()
        return [
            SharingPersonOut(
                person_id=r.person_id,
                first_name=r.first_name,
                last_name=r.last_name,
                has_rh=r.has_rh,
                shared_forms=list(r.shared_forms or []),
            )
            for r in rows
        ]
