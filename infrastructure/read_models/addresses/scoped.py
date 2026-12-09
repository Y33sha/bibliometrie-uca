"""Adresses brutes des publications d'un périmètre (une personne, ou les membres d'un laboratoire pendant leur présence), lues dans les sources des classements sur la famille « publications »."""

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field

from sqlalchemy import Connection, text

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


def lab_members_scope(structure_id: int) -> AddressScope:
    """Renvoie le périmètre des contributions des personnes à période de présence dans la structure, sur les publications parues pendant la période. Une date à l'année ou au mois vaut jusqu'au dernier jour de l'année ou du mois : une publication de l'année du départ, datée à l'année, est exclue."""
    return AddressScope(
        # `LATERAL` et `OFFSET 0` : une recherche indexée des contributions par membre, plutôt qu'un parcours de toutes les contributions.
        f"""SELECT member.id
        FROM {EFFECTIVE_HR_PERIODS} hp
        CROSS JOIN LATERAL (
            SELECT g.id
            FROM contributions g
            JOIN publications p ON p.id = g.publication_id
            WHERE g.person_id = hp.person_id
              AND p.publication_date >= hp.start_date
              AND (hp.end_date IS NULL
                   OR p.publication_date
                      + ('1 ' || p.publication_date_precision::text)::interval
                      - interval '1 day' <= hp.end_date)
            OFFSET 0
        ) member
        WHERE hp.structure_id = :scope_structure_id""",
        {"scope_structure_id": structure_id},
    )


_ADDRESS_ROWS = f"""
    JOIN contributions g ON g.id = sg.id
    JOIN publications p ON p.id = g.publication_id
    JOIN aligned_source_contributions m ON m.contribution_id = g.id
    JOIN source_contributions sc ON sc.id = m.source_contribution_id
    JOIN source_records sr ON sr.id = sc.source_record_id
    JOIN source_contribution_addresses sca
      ON sca.source_contribution_id = m.source_contribution_id
    JOIN addresses a ON a.id = sca.address_id
    WHERE {is_raw_address("a")} AND {is_ranking_record("sr", "p")}
"""
"""Adresses brutes des contributions sources des contributions `sg` du périmètre, issues des sources lues par les classements, sur les publications de la famille « publications »."""


_PUBLICATION_ADDRESS_ROWS = f"""
    FROM source_records psr
    JOIN source_contributions psc ON psc.source_record_id = psr.id
    JOIN source_contribution_addresses psca ON psca.source_contribution_id = psc.id
    JOIN addresses pa ON pa.id = psca.address_id
    WHERE psr.publication_id = p.id AND {is_raw_address("pa")} AND {is_ranking_record("psr", "p")}
"""
"""Adresses brutes `pa` de toutes les contributions sources de la publication `p`, issues des sources lues par les classements, sur les publications de la famille « publications »."""


_RETAINED_LINK = "ast.is_confirmed IS DISTINCT FROM FALSE"
"""Rattachement `ast` d'une adresse à une structure, hors rattachements rejetés."""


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
    last_name: str
    first_name: str
    publication_id: int
    doi: str | None
    title: str
    year: int
    doc_type: str
    serial: str | None
    publisher: str | None
    fwci: float | None
    addresses: list[str]
    """Textes distincts des adresses brutes, dans l'ordre alphabétique."""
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
                       array_agg(DISTINCT a.raw_text ORDER BY a.raw_text) AS addresses{mention_columns}
                FROM scope_contributions sg
                {_ADDRESS_ROWS}
                  AND p.publication_year BETWEEN :first_year AND :last_year
                GROUP BY g.id
            )
            SELECT sig.*, p.id AS publication_id, p.doi, p.title, p.publication_year,
                   p.doc_type::text AS doc_type, {fwci()} AS fwci,
                   j.title AS serial, pub.name AS publisher, pe.last_name, pe.first_name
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
            last_name=r.last_name,
            first_name=r.first_name,
            publication_id=r.publication_id,
            doi=r.doi,
            title=r.title,
            year=r.publication_year,
            doc_type=r.doc_type,
            serial=r.serial,
            publisher=r.publisher,
            fwci=r.fwci,
            addresses=list(r.addresses),
            mentions={name: getattr(r, f"mention_{i}") for i, name in enumerate(names)},
            publication_mentions={
                name: getattr(r, f"publication_mention_{i}")
                for i, name in enumerate(publication_names)
            },
        )
        for r in rows
    ]
