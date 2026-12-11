"""Adresses brutes des publications d'un périmètre (une personne, ou les membres d'un laboratoire), lues dans les sources des classements sur la famille « publications »."""

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import Connection, text

from domain.structures.relations import StructureRelationType
from domain.types import JsonValue
from infrastructure.read_models._common import page_count
from infrastructure.read_models.addresses.models import (
    ScopedAddressesResponse,
    ScopedAddressOut,
    ScopedAddressStructure,
    ScopedAddressStructureSeries,
    ScopedAddressSummary,
    ScopedAddressYear,
)
from infrastructure.read_models.sql_fragments import EFFECTIVE_HR_PERIODS
from infrastructure.sql_fragments import fwci, is_ranking_record, is_raw_address


@dataclass(frozen=True, slots=True)
class AddressScope:
    """Périmètre des contributions : requête SQL qui renvoie leurs identifiants (colonne `id`), éventuellement en double, et ses paramètres."""

    contributions: str
    binds: dict[str, JsonValue] = field(default_factory=dict)


def person_scope(person_id: int) -> AddressScope:
    """Renvoie le périmètre des contributions de la personne."""
    return AddressScope(
        "SELECT id FROM contributions WHERE person_id = :scope_person_id",
        {"scope_person_id": person_id},
    )


_SOURCE_ADDRESS_JOINS = """
    JOIN source_contributions sc ON sc.id = m.source_contribution_id
    JOIN source_records sr ON sr.id = sc.source_record_id
    JOIN source_contribution_addresses sca
      ON sca.source_contribution_id = m.source_contribution_id
    JOIN addresses a ON a.id = sca.address_id
"""
"""Adresses `a` de la contribution source alignée `m`, avec son enregistrement source `sr`."""

_RANKING_RAW_ADDRESS = f"{is_raw_address('a')} AND {is_ranking_record('sr', 'p')}"
"""Adresse `a` brute, issue d'un enregistrement source `sr` d'une source lue par les classements, sur une publication `p` de la famille « publications »."""

_ADDRESS_ROWS = f"""
    JOIN contributions g ON g.id = sg.id
    JOIN publications p ON p.id = g.publication_id
    JOIN aligned_source_contributions m ON m.contribution_id = g.id
    {_SOURCE_ADDRESS_JOINS}
    WHERE {_RANKING_RAW_ADDRESS}
"""
"""Adresses brutes des contributions sources des contributions `sg` du périmètre (`_RANKING_RAW_ADDRESS`)."""

_RETAINED_LINK = "ast.is_confirmed IS DISTINCT FROM FALSE"
"""Rattachement `ast` d'une adresse à une structure, hors rattachements rejetés."""

_LAB_STRUCTURES = f"""
    SELECT CAST(:scope_structure_id AS integer) AS id
    UNION
    SELECT child_id FROM structure_relations
    WHERE parent_id = :scope_structure_id
      AND relation_type = '{StructureRelationType.INTEGRATED.value}'
"""
"""La structure `:scope_structure_id` et les structures intégrées à la structure."""

_LAB_PERIODS = f"""
    SELECT hp.person_id, hp.start_date, hp.end_date
    FROM {EFFECTIVE_HR_PERIODS} hp
    WHERE hp.structure_id = :scope_structure_id
"""
"""Périodes de présence des personnes dans la structure `:scope_structure_id`."""

_LAB_RAW_ADDRESSES = f"""
    SELECT DISTINCT a.id
    FROM address_structures ast
    JOIN addresses a ON a.id = ast.address_id
    WHERE {_RETAINED_LINK} AND {is_raw_address("a")}
      AND ast.structure_id IN ({_LAB_STRUCTURES})
"""
"""Adresses brutes rattachées à la structure `:scope_structure_id` ou à une structure intégrée à la structure (`_LAB_STRUCTURES`)."""

_PUBLICATION_LAST_DAY = """
    CAST(p.publication_date
         + ('1 ' || p.publication_date_precision::text)::interval
         - interval '1 day' AS date)
"""
"""Dernier jour de la date de publication de `p` : une date à l'année ou au mois vaut jusqu'au dernier jour de l'année ou du mois."""

_IN_PRESENCE = f"""
    p.publication_date >= hp.start_date
    AND (hp.end_date IS NULL OR {_PUBLICATION_LAST_DAY} <= hp.end_date)
"""
"""Publication `p` parue pendant la période de présence `hp`, du premier jour au dernier jour de sa date de publication (`_PUBLICATION_LAST_DAY`). Python : `PresencePeriod.covers`."""


def laboratory_structure_ids(conn: Connection, structure_id: int) -> list[int]:
    """Renvoie la structure et les structures intégrées à la structure (`_LAB_STRUCTURES`)."""
    return list(
        conn.execute(
            text(f"SELECT id FROM ({_LAB_STRUCTURES}) s ORDER BY id"),
            {"scope_structure_id": structure_id},
        ).scalars()
    )


def lab_members_scope(structure_id: int) -> AddressScope:
    """Renvoie le périmètre des contributions des personnes à période de présence dans la structure. Une contribution compte quand sa publication paraît pendant une période de présence (`_IN_PRESENCE`). Hors des périodes de présence, elle compte quand une de ses adresses brutes (`_RANKING_RAW_ADDRESS`) est rattachée à la structure ou à une structure intégrée à la structure (`_LAB_RAW_ADDRESSES`)."""
    return AddressScope(
        # `LATERAL` et `OFFSET 0` : une recherche indexée des contributions par membre, plutôt qu'un parcours de toutes les contributions.
        # Deux branches réunies par `UNION` : un seul `EXISTS ... OR EXISTS ...` coûte trois fois plus cher sur les grands laboratoires.
        f"""WITH lab_periods AS MATERIALIZED ({_LAB_PERIODS}),
        lab_addresses AS MATERIALIZED ({_LAB_RAW_ADDRESSES})
        SELECT member.id
        FROM (SELECT DISTINCT person_id FROM lab_periods) lm
        CROSS JOIN LATERAL (
            SELECT g.id
            FROM contributions g
            JOIN publications p ON p.id = g.publication_id
            WHERE g.person_id = lm.person_id
              AND EXISTS (
                  SELECT 1 FROM lab_periods hp
                  WHERE hp.person_id = g.person_id AND {_IN_PRESENCE}
              )
            OFFSET 0
        ) member
        UNION
        SELECT g.id
        FROM lab_addresses la
        JOIN source_contribution_addresses sca ON sca.address_id = la.id
        JOIN aligned_source_contributions m ON m.source_contribution_id = sca.source_contribution_id
        JOIN contributions g ON g.id = m.contribution_id
        JOIN publications p ON p.id = g.publication_id
        JOIN source_contributions sc ON sc.id = m.source_contribution_id
        JOIN source_records sr ON sr.id = sc.source_record_id
        WHERE g.person_id IN (SELECT person_id FROM lab_periods)
          AND {is_ranking_record("sr", "p")}""",
        {"scope_structure_id": structure_id},
    )


def lab_persons_scope(structure_id: int) -> AddressScope:
    """Renvoie le périmètre de toutes les contributions des personnes à période de présence dans la structure (`_LAB_PERIODS`)."""
    return AddressScope(
        f"""SELECT g.id FROM contributions g
        WHERE g.person_id IN (SELECT person_id FROM ({_LAB_PERIODS}) hp)""",
        {"scope_structure_id": structure_id},
    )


def lab_member_ids(
    conn: Connection, structure_id: int, *, first_day: date, last_day: date
) -> set[int]:
    """Renvoie les personnes à période de présence dans la structure (`_LAB_PERIODS`) entre `first_day` et `last_day`."""
    return set(
        conn.execute(
            text(f"""
                SELECT DISTINCT person_id FROM ({_LAB_PERIODS}) hp
                WHERE (hp.start_date IS NULL OR hp.start_date <= :last_day)
                  AND (hp.end_date IS NULL OR hp.end_date >= :first_day)
            """),
            {"scope_structure_id": structure_id, "first_day": first_day, "last_day": last_day},
        ).scalars()
    )


@dataclass(frozen=True, slots=True)
class PresencePeriod:
    """Période de présence d'une personne dans une structure. Une fin absente est une borne ouverte."""

    start: date
    end: date | None

    def covers(self, first_day: date, last_day: date) -> bool:
        """Vrai quand la période couvre une publication parue du premier au dernier jour de sa date de publication. SQL : `_IN_PRESENCE`."""
        return self.start <= first_day and (self.end is None or last_day <= self.end)


def lab_periods(conn: Connection, structure_id: int) -> dict[int, list[PresencePeriod]]:
    """Renvoie, par personne, ses périodes de présence dans la structure (`_LAB_PERIODS`) avec une date de début, par date de début."""
    periods: dict[int, list[PresencePeriod]] = {}
    for person_id, start, end in conn.execute(
        text(f"""
            SELECT DISTINCT person_id, start_date, end_date FROM ({_LAB_PERIODS}) hp
            WHERE start_date IS NOT NULL
            ORDER BY person_id, start_date, end_date
        """),
        {"scope_structure_id": structure_id},
    ):
        periods.setdefault(person_id, []).append(PresencePeriod(start, end))
    return periods


@dataclass(frozen=True, slots=True)
class LabPublications:
    """Publications dont une adresse brute est rattachée à un laboratoire."""

    total: int
    with_hr_contributor: int
    """Publications avec au moins un contributeur présent dans le SI RH."""


def lab_publications(
    conn: Connection, structure_id: int, *, first_year: int, last_year: int
) -> LabPublications:
    """Compte les publications parues de `first_year` à `last_year` dont une adresse brute d'un auteur quelconque, issue d'une source lue par les classements, est rattachée à la structure ou à une structure intégrée à la structure (`_LAB_RAW_ADDRESSES`). Seules comptent les publications de la famille « publications »."""
    row = conn.execute(
        text(f"""
            WITH lab_addresses AS MATERIALIZED ({_LAB_RAW_ADDRESSES}),
            lab_publications AS (
                SELECT DISTINCT p.id
                FROM lab_addresses la
                JOIN source_contribution_addresses sca ON sca.address_id = la.id
                JOIN source_contributions sc ON sc.id = sca.source_contribution_id
                JOIN source_records sr ON sr.id = sc.source_record_id
                JOIN publications p ON p.id = sr.publication_id
                WHERE {is_ranking_record("sr", "p")}
                  AND p.publication_year BETWEEN :first_year AND :last_year
            )
            SELECT count(*) AS total,
                   count(*) FILTER (WHERE EXISTS (
                       SELECT 1 FROM contributions g
                       JOIN hr_records hr ON hr.person_id = g.person_id
                       WHERE g.publication_id = lp.id
                   )) AS with_hr_contributor
            FROM lab_publications lp
        """),
        {"scope_structure_id": structure_id, "first_year": first_year, "last_year": last_year},
    ).one()
    return LabPublications(total=row.total, with_hr_contributor=row.with_hr_contributor)


_PUBLICATION_ADDRESS_ROWS = f"""
    FROM source_records psr
    JOIN source_contributions psc ON psc.source_record_id = psr.id
    JOIN source_contribution_addresses psca ON psca.source_contribution_id = psc.id
    JOIN addresses pa ON pa.id = psca.address_id
    WHERE psr.publication_id = p.id AND {is_raw_address("pa")} AND {is_ranking_record("psr", "p")}
"""
"""Adresses brutes `pa` de toutes les contributions sources de la publication `p`, issues des sources lues par les classements, sur les publications de la famille « publications »."""


def publication_addresses(
    conn: Connection, publication_ids: Collection[int], *, containing: str
) -> dict[int, list[str]]:
    """Renvoie, par publication, les textes distincts des adresses brutes de tous ses auteurs (`_PUBLICATION_ADDRESS_ROWS`) qui contiennent `containing`, à la casse près."""
    pattern = "%" + containing.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    addresses: dict[int, list[str]] = {}
    for publication_id, raw_text in conn.execute(
        text(f"""
            SELECT p.id, pa.raw_text
            FROM publications p
            CROSS JOIN LATERAL (
                SELECT DISTINCT pa.raw_text {_PUBLICATION_ADDRESS_ROWS}
                  AND pa.raw_text ILIKE :pattern
            ) pa
            WHERE p.id = ANY(:ids)
            ORDER BY p.id, pa.raw_text
        """),
        {"ids": list(publication_ids), "pattern": pattern},
    ):
        addresses.setdefault(publication_id, []).append(raw_text)
    return addresses


def _linked_to(address: str, bind: str) -> str:
    """Renvoie la condition vraie quand l'adresse aliasée `address` est rattachée à une des structures du paramètre `bind`, hors rattachements rejetés."""
    return f"""EXISTS (
        SELECT 1 FROM address_structures ast
        WHERE ast.address_id = {address}.id AND {_RETAINED_LINK}
          AND ast.structure_id = ANY(:{bind})
    )"""


def _scope_cte(scope: AddressScope) -> str:
    """Renvoie la clause `WITH` de la CTE `scope_contributions` : contributions du périmètre, dédoublonnées. Elles sont calculées d'abord (`MATERIALIZED`) : le planificateur sous-estime leur nombre."""
    return f"""
        WITH scope_contributions AS MATERIALIZED (
            SELECT DISTINCT id FROM ({scope.contributions}) scope
        )"""


def _cte(scope: AddressScope) -> str:
    """Renvoie les CTE `scope_contributions` (`_scope_cte`) et `scoped_address_publications` : triplets (publication, adresse brute, année) des adresses du périmètre (`_ADDRESS_ROWS`)."""
    return f"""
        {_scope_cte(scope)},
        scoped_address_publications AS (
            SELECT DISTINCT g.publication_id, sca.address_id, p.publication_year
            FROM scope_contributions sg
            {_ADDRESS_ROWS}
        )
    """


def has_scoped_addresses(conn: Connection, scope: AddressScope) -> bool:
    """Renvoie vrai quand le périmètre a au moins une adresse brute (`_ADDRESS_ROWS`). La requête s'arrête à la première adresse trouvée."""
    return bool(
        conn.execute(
            text(f"SELECT EXISTS (SELECT 1 FROM ({scope.contributions}) sg {_ADDRESS_ROWS})"),
            scope.binds,
        ).scalar_one()
    )


def scoped_addresses(
    conn: Connection, scope: AddressScope, *, page: int, per_page: int
) -> ScopedAddressesResponse:
    """Renvoie les adresses brutes des publications du périmètre, les plus fréquentes d'abord, avec leurs structures hors rattachements rejetés."""
    cte = _cte(scope)
    total = conn.execute(
        text(f"{cte} SELECT COUNT(DISTINCT address_id) FROM scoped_address_publications"),
        scope.binds,
    ).scalar_one()
    # Une page au-delà de la dernière ramène sur la dernière, plutôt que sur une liste vide.
    page = min(page, page_count(total, per_page) or 1)
    rows = conn.execute(
        text(f"""
            {cte}
            SELECT a.id, a.raw_text, COUNT(DISTINCT sap.publication_id) AS publication_count,
                   (SELECT jsonb_agg(jsonb_build_object(
                        'id', s.id, 'acronym', s.acronym, 'name', s.name))
                    FROM address_structures ast
                    JOIN structures s ON s.id = ast.structure_id
                    WHERE ast.address_id = a.id
                      AND {_RETAINED_LINK}
                   ) AS structures
            FROM scoped_address_publications sap
            JOIN addresses a ON a.id = sap.address_id
            GROUP BY a.id
            ORDER BY publication_count DESC, a.raw_text
            LIMIT :pg_limit OFFSET :pg_offset
        """),
        {**scope.binds, "pg_limit": per_page, "pg_offset": (page - 1) * per_page},
    ).all()
    return ScopedAddressesResponse(
        total=total,
        page=page,
        per_page=per_page,
        addresses=[
            ScopedAddressOut(
                id=r.id,
                raw_text=r.raw_text,
                publication_count=r.publication_count,
                structures=(
                    [
                        ScopedAddressStructure(id=s["id"], acronym=s["acronym"], name=s["name"])
                        for s in r.structures
                    ]
                    if r.structures
                    else None
                ),
            )
            for r in rows
        ],
    )


def scoped_address_summary(conn: Connection, scope: AddressScope) -> ScopedAddressSummary:
    """Compte, par année, les publications avec adresse du périmètre, puis, par structure, celles dont une adresse brute est rattachée à la structure. Les publications sans année sont ignorées."""
    # Un seul parcours du périmètre : `GROUPING SETS` compte les publications par année (`is_total`), puis par année et par structure. La jointure externe garde dans les totaux les publications sans structure reconnue.
    rows = conn.execute(
        text(f"""
            {_cte(scope)}
            SELECT GROUPING(s.id) = 1 AS is_total, s.id, s.acronym, s.name,
                   sap.publication_year, COUNT(DISTINCT sap.publication_id) AS publications
            FROM scoped_address_publications sap
            LEFT JOIN address_structures ast
              ON ast.address_id = sap.address_id AND {_RETAINED_LINK}
            LEFT JOIN structures s ON s.id = ast.structure_id
            WHERE sap.publication_year IS NOT NULL
            GROUP BY GROUPING SETS (
                (sap.publication_year),
                (sap.publication_year, s.id, s.acronym, s.name)
            )
        """),
        scope.binds,
    ).all()
    counts = {r.publication_year: r.publications for r in rows if r.is_total}
    years = list(range(min(counts), max(counts) + 1)) if counts else []
    structures: dict[int, ScopedAddressStructureSeries] = {}
    for r in rows:
        if r.is_total or r.id is None:
            continue
        series = structures.get(r.id)
        if series is None:
            series = structures[r.id] = ScopedAddressStructureSeries(
                id=r.id, acronym=r.acronym, name=r.name, publications=[0] * len(years)
            )
        series.publications[r.publication_year - years[0]] = r.publications
    return ScopedAddressSummary(
        years=[
            ScopedAddressYear(year=y, publications_with_address=counts.get(y, 0)) for y in years
        ],
        structures=sorted(structures.values(), key=lambda s: (-sum(s.publications), s.name)),
    )


@dataclass(frozen=True, slots=True)
class ContributionSignature:
    """Contribution du périmètre, avec sa personne, sa publication et ses adresses brutes."""

    contribution_id: int
    person_id: int
    last_name: str
    first_name: str
    publication_id: int
    doi: str | None
    title: str
    year: int
    publication_date: date
    """Premier jour de la date de publication, à l'année, au mois ou au jour."""
    publication_last_day: date
    """Dernier jour de la date de publication (`_PUBLICATION_LAST_DAY`)."""
    doc_type: str
    serial: str | None
    publisher: str | None
    fwci: float | None
    addresses: list[str]
    """Textes distincts des adresses brutes, dans l'ordre alphabétique."""
    structures: list[str]
    """Acronymes, ou noms, des structures rattachées aux adresses, hors rattachements rejetés, dans l'ordre alphabétique."""
    mentions: dict[str, bool]
    """Pour chaque nom du paramètre `mentions` de `scoped_signatures`, vrai quand une adresse de la contribution est rattachée à une des structures associées."""
    publication_mentions: dict[str, bool]
    """Pour chaque nom du paramètre `publication_mentions` de `scoped_signatures`, vrai quand une adresse de la publication est rattachée à une des structures associées."""


def scoped_signatures(
    conn: Connection,
    scope: AddressScope,
    *,
    first_year: int,
    last_year: int,
    mentions: Mapping[str, Collection[int]],
    publication_mentions: Mapping[str, Collection[int]],
) -> list[ContributionSignature]:
    """Renvoie les contributions du périmètre qui ont au moins une adresse brute (`_ADDRESS_ROWS`), sur les publications parues de `first_year` à `last_year`.

    `mentions` et `publication_mentions` associent un nom à des identifiants de structures. Une contribution mentionne un nom de `mentions` quand une de ses adresses est rattachée à une de ses structures. Sa publication mentionne un nom de `publication_mentions` quand une adresse d'un auteur quelconque de la publication (`_PUBLICATION_ADDRESS_ROWS`) est rattachée à une de ses structures. Les rattachements rejetés sont exclus. Tri par année décroissante, titre, nom et prénom.
    """
    names = list(mentions)
    publication_names = list(publication_mentions)
    mention_columns = "".join(
        f",\n bool_or({_linked_to('a', f'mention_{i}')}) AS mention_{i}" for i in range(len(names))
    )
    publication_mention_columns = "".join(
        f",\n EXISTS (SELECT 1 {_PUBLICATION_ADDRESS_ROWS}"
        f" AND {_linked_to('pa', f'publication_mention_{i}')}) AS publication_mention_{i}"
        for i in range(len(publication_names))
    )
    binds = {
        **{f"mention_{i}": list(mentions[name]) for i, name in enumerate(names)},
        **{
            f"publication_mention_{i}": list(publication_mentions[name])
            for i, name in enumerate(publication_names)
        },
    }
    rows = conn.execute(
        text(f"""
            {_scope_cte(scope)},
            signatures AS (
                SELECT g.id AS contribution_id,
                       array_agg(DISTINCT a.id) AS address_ids,
                       array_agg(DISTINCT a.raw_text ORDER BY a.raw_text) AS addresses{mention_columns}
                FROM scope_contributions sg
                {_ADDRESS_ROWS}
                  AND p.publication_year BETWEEN :first_year AND :last_year
                GROUP BY g.id
            )
            SELECT sig.*, p.id AS publication_id, p.doi, p.title, p.publication_year,
                   p.publication_date, {_PUBLICATION_LAST_DAY} AS publication_last_day,
                   ARRAY(
                       SELECT DISTINCT coalesce(s.acronym, s.name)
                       FROM address_structures ast
                       JOIN structures s ON s.id = ast.structure_id
                       WHERE ast.address_id = ANY(sig.address_ids) AND {_RETAINED_LINK}
                       ORDER BY 1
                   ) AS structures,
                   p.doc_type::text AS doc_type, {fwci()} AS fwci,
                   j.title AS serial, pub.name AS publisher, pe.id AS person_id,
                   pe.last_name, pe.first_name
                   {publication_mention_columns}
            FROM signatures sig
            JOIN contributions g ON g.id = sig.contribution_id
            JOIN publications p ON p.id = g.publication_id
            JOIN persons pe ON pe.id = g.person_id
            LEFT JOIN serials j ON j.id = p.serial_id
            LEFT JOIN publishers pub ON pub.id = p.publisher_id
            ORDER BY p.publication_year DESC, p.title, pe.last_name, pe.first_name, g.id
        """),
        {**scope.binds, **binds, "first_year": first_year, "last_year": last_year},
    ).all()
    return [
        ContributionSignature(
            contribution_id=r.contribution_id,
            person_id=r.person_id,
            last_name=r.last_name,
            first_name=r.first_name,
            publication_id=r.publication_id,
            doi=r.doi,
            title=r.title,
            year=r.publication_year,
            publication_date=r.publication_date,
            publication_last_day=r.publication_last_day,
            doc_type=r.doc_type,
            serial=r.serial,
            publisher=r.publisher,
            fwci=r.fwci,
            addresses=list(r.addresses),
            structures=list(r.structures),
            mentions={name: getattr(r, f"mention_{i}") for i, name in enumerate(names)},
            publication_mentions={
                name: getattr(r, f"publication_mention_{i}")
                for i, name in enumerate(publication_names)
            },
        )
        for r in rows
    ]
