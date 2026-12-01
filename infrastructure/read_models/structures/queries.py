"""Lectures des routes `/api/structures/*` : structures et formes de nom."""

from collections.abc import Iterator
from typing import Literal

from sqlalchemy import Connection, Row, text

from domain.structures.ror import ROR_TYPE_LABELS_FR, RorType
from infrastructure.read_models._common import FacetOption
from infrastructure.read_models.addresses.models import (
    ScopedAddressesResponse,
    ScopedAddressSummary,
)
from infrastructure.read_models.addresses.scoped import (
    has_scoped_addresses,
    lab_members_scope,
    scoped_address_summary,
    scoped_addresses,
)
from infrastructure.read_models.csv_export import csv_chunks, fetch_export_rows
from infrastructure.read_models.filters import (
    OWN_RORS_SQL,
    assemble_where,
    person_exclusion_clause,
    person_laboratory_clause,
)
from infrastructure.read_models.sql_fragments import structure_option_label
from infrastructure.read_models.structures.models import (
    FiliationLinkOut,
    NameFormOut,
    RelatedStructureOut,
    StructureDeletionImpact,
    StructureDetailResponse,
    StructureFilters,
    StructureListItem,
    StructureListResponse,
    StructureOut,
    StructurePartner,
    StructurePartnerFilters,
    StructurePartnersFacetsResponse,
    StructurePartnersResponse,
    StructuresFacetsResponse,
    StructureSort,
)
from infrastructure.read_models.subjects.models import SubjectFrequency
from infrastructure.read_models.subjects.queries import entity_subjects
from infrastructure.sql_fragments import has_author_role

_PARTNER_LINKS = f"""
    WITH links AS (
        SELECT pr.publication_id, pr.ror_id, p.publication_year
        FROM publication_structures ps
        JOIN publications p ON p.id = ps.publication_id
        JOIN publication_rors pr ON pr.publication_id = ps.publication_id
        WHERE ps.structure_id = :structure_id
          AND pr.ror_id NOT IN ({OWN_RORS_SQL})
    )
"""
"""Liens publication–ROR des publications de la structure `:structure_id`, hors ses ROR propres (`OWN_RORS_SQL`)."""


def _ror_type_label(value: str) -> str:
    try:
        return ROR_TYPE_LABELS_FR[RorType(value)]
    except ValueError:
        return value


_PARTNER_YEAR = "(CAST(:years AS integer[]) = '{}' OR l.publication_year = ANY(:years))"
_PARTNER_COUNTRY = "(CAST(:countries AS text[]) = '{}' OR ro.country_code = ANY(:countries))"
_PARTNER_TYPE = (
    "(CAST(:types AS text[]) = '{}' OR CAST(ro.types AS text[]) && CAST(:types AS text[]))"
)


def _partner_binds(structure_id: int, filters: StructurePartnerFilters) -> dict[str, object]:
    """Renvoie les paramètres des liens publication–ROR de la structure (`_PARTNER_LINKS`) et des filtres des organisations des coauteurs."""
    return {
        "structure_id": structure_id,
        "own_structure_ids": [structure_id],
        "years": filters.years,
        "countries": filters.countries,
        "types": filters.types,
    }


AUTHOR_SOURCE_CONTRIBUTION = f"""
    a.in_perimeter = TRUE
    AND {has_author_role("a")}
    AND EXISTS (
        SELECT 1 FROM contribution_structures aus
        WHERE aus.contribution_id = a.id AND aus.structure_id = :structure_id
    )
"""
"""Contribution de la structure `:structure_id` : dans le périmètre, rattachée à la structure par `contribution_structures`, au rôle d'auteur. S'applique à l'alias `a` de `contributions`."""

AUTHORED_PUBLICATION = f"""
    EXISTS (
        SELECT 1 FROM contributions a
        WHERE a.publication_id = p.id AND {AUTHOR_SOURCE_CONTRIBUTION}
    )
"""
"""Publication `p` signée par la structure. La forme `EXISTS` compte chaque publication une fois, là où une jointure la dupliquerait par auteur de la structure."""


StructureFacet = Literal["types", "tutelles", "perimeters"]


def _structure_where(
    filters: StructureFilters, *, skip: StructureFacet | None = None
) -> tuple[str, dict[str, object]]:
    """Renvoie la clause WHERE sur l'alias `s` de `structures`, sans le filtre de la facette `skip`."""
    parts: list[str] = []
    binds: dict[str, object] = {}
    if filters.search:
        parts.append(
            "(unaccent(s.name) ILIKE unaccent(:search)"
            " OR s.acronym ILIKE :search OR s.code ILIKE :search)"
        )
        binds["search"] = f"%{filters.search}%"
    if skip != "types" and filters.types:
        parts.append("s.structure_type::text = ANY(:types)")
        binds["types"] = filters.types
    if skip != "tutelles" and filters.tutelle_ids:
        parts.append(
            "EXISTS (SELECT 1 FROM structure_relations sr"
            " WHERE sr.child_id = s.id AND sr.parent_id = ANY(:tutelle_ids))"
        )
        binds["tutelle_ids"] = filters.tutelle_ids
    if skip != "perimeters" and (filters.perimeter_ids or filters.perimeter_none):
        alternatives: list[str] = []
        if filters.perimeter_ids:
            alternatives.append(
                "EXISTS (SELECT 1 FROM perimeter_structures ps"
                " WHERE ps.structure_id = s.id AND ps.perimeter_id = ANY(:perimeter_ids))"
            )
            binds["perimeter_ids"] = filters.perimeter_ids
        if filters.perimeter_none:
            alternatives.append(_OUTSIDE_PERIMETERS)
        parts.append(f"({' OR '.join(alternatives)})")
    return (" AND ".join(parts) if parts else "TRUE"), binds


_OUTSIDE_PERIMETERS = (
    "NOT EXISTS (SELECT 1 FROM perimeter_structures ps WHERE ps.structure_id = s.id)"
)

_TUTELLE_LABELS = """(
    SELECT string_agg(COALESCE(sp.acronym, sp.name), ', ' ORDER BY COALESCE(sp.acronym, sp.name))
    FROM structure_relations sr
    JOIN structures sp ON sp.id = sr.parent_id
    WHERE sr.child_id = s.id
)"""
"""Libellés des tutelles de `s`, dans l'ordre alphabétique, joints par des virgules."""

_STRUCTURE_SORT: dict[str, str] = {
    "acronym_asc": "lower(COALESCE(s.acronym, s.name)) ASC, s.id",
    "acronym_desc": "lower(COALESCE(s.acronym, s.name)) DESC, s.id",
    "name_asc": "lower(s.name) ASC, s.id",
    "name_desc": "lower(s.name) DESC, s.id",
    "tutelles_asc": f"lower(COALESCE({_TUTELLE_LABELS}, '')) ASC, s.id",
    "tutelles_desc": f"lower(COALESCE({_TUTELLE_LABELS}, '')) DESC, s.id",
}

_STRUCTURE_LIST_COLUMNS = """
    s.id, s.code, s.name, s.acronym, s.structure_type::text AS type,
    s.ror_id, s.hal_collection, s.end_date,
    ARRAY(
        SELECT DISTINCT ps.perimeter_id FROM perimeter_structures ps
        WHERE ps.structure_id = s.id ORDER BY ps.perimeter_id
    ) AS perimeter_ids,
    (SELECT json_agg(json_build_object(
         'id', sp.id, 'code', sp.code, 'name', sp.name, 'acronym', sp.acronym,
         'type', sp.structure_type::text,
         'relation_id', sr.id, 'relation_type', sr.relation_type::text,
         'start_date', sr.start_date, 'end_date', sr.end_date
     ) ORDER BY sp.name)
     FROM structure_relations sr
     JOIN structures sp ON sp.id = sr.parent_id
     WHERE sr.child_id = s.id
    ) AS tutelles
"""


def _list_item_from_row(r: Row[tuple[object, ...]]) -> StructureListItem:
    return StructureListItem(
        id=r.id,
        code=r.code,
        name=r.name,
        acronym=r.acronym,
        type=r.type,
        ror_id=r.ror_id,
        hal_collection=r.hal_collection,
        end_date=r.end_date,
        perimeter_ids=list(r.perimeter_ids),
        tutelles=[RelatedStructureOut.model_validate(x) for x in (r.tutelles or [])],
    )


def _related_from_row(row: Row[tuple[object, ...]]) -> RelatedStructureOut:
    return RelatedStructureOut.model_validate(row._mapping)


def _filiation_link_from_row(row: Row[tuple[object, ...]]) -> FiliationLinkOut:
    return FiliationLinkOut.model_validate(row._mapping)


def _name_form_from_row(row: Row[tuple[object, ...]]) -> NameFormOut:
    return NameFormOut(
        id=row.id,
        structure_id=row.structure_id,
        form_text=row.form_text,
        is_word_boundary=row.is_word_boundary,
        is_excluding=row.is_excluding,
        requires_context_of=list(row.requires_context_of) if row.requires_context_of else None,
        created_at=row.created_at,
    )


class StructuresQueries:
    """Lectures sur les structures."""

    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def list_all_structures(self) -> list[StructureListItem]:
        """Renvoie toutes les structures, triées par nom, pour les sélecteurs de structure."""
        rows = self._conn.execute(
            text(f"SELECT {_STRUCTURE_LIST_COLUMNS} FROM structures s ORDER BY lower(s.name), s.id")
        ).all()
        return [_list_item_from_row(r) for r in rows]

    def list_structures(
        self, *, filters: StructureFilters, sort: StructureSort, page: int, per_page: int
    ) -> StructureListResponse:
        """Renvoie une page de la liste des structures sous les filtres, au tri demandé."""
        where, binds = _structure_where(filters)
        total = self._conn.execute(
            text(f"SELECT COUNT(*) FROM structures s WHERE {where}"), binds
        ).scalar_one()
        rows = self._conn.execute(
            text(f"""
                SELECT {_STRUCTURE_LIST_COLUMNS}
                FROM structures s
                WHERE {where}
                ORDER BY {_STRUCTURE_SORT[sort]}
                LIMIT :pg_limit OFFSET :pg_offset
            """),
            {**binds, "pg_limit": per_page, "pg_offset": (page - 1) * per_page},
        ).all()
        return StructureListResponse(
            total=total,
            page=page,
            per_page=per_page,
            structures=[_list_item_from_row(r) for r in rows],
        )

    def structures_facets(self, *, filters: StructureFilters) -> StructuresFacetsResponse:
        """Renvoie les décomptes par option des facettes de la liste des structures."""
        where, binds = _structure_where(filters, skip="types")
        type_rows = self._conn.execute(
            text(f"""
                SELECT s.structure_type::text AS value, COUNT(*) AS n
                FROM structures s
                WHERE {where}
                GROUP BY s.structure_type
                ORDER BY s.structure_type
            """),
            binds,
        ).all()

        where, binds = _structure_where(filters, skip="tutelles")
        tutelle_rows = self._conn.execute(
            text(f"""
                SELECT sp.id AS value, {structure_option_label("sp")} AS label, COUNT(*) AS n
                FROM structures s
                JOIN structure_relations sr ON sr.child_id = s.id
                JOIN structures sp ON sp.id = sr.parent_id
                WHERE {where}
                GROUP BY sp.id, label
                ORDER BY n DESC, label
            """),
            binds,
        ).all()

        where, binds = _structure_where(filters, skip="perimeters")
        perimeter_rows = self._conn.execute(
            text(f"""
                SELECT pe.id AS value, pe.name AS label,
                       COUNT(DISTINCT s.id) AS n
                FROM perimeters pe
                LEFT JOIN perimeter_structures ps ON ps.perimeter_id = pe.id
                LEFT JOIN structures s ON s.id = ps.structure_id AND {where}
                GROUP BY pe.id, pe.name
                ORDER BY pe.id
            """),
            binds,
        ).all()
        outside = self._conn.execute(
            text(f"SELECT COUNT(*) FROM structures s WHERE {where} AND {_OUTSIDE_PERIMETERS}"),
            binds,
        ).scalar_one()

        return StructuresFacetsResponse(
            types=[FacetOption(value=r.value, count=r.n) for r in type_rows],
            tutelles=[
                FacetOption(value=str(r.value), label=r.label, count=r.n) for r in tutelle_rows
            ],
            perimeters=[
                *(
                    FacetOption(value=str(r.value), label=r.label, count=r.n)
                    for r in perimeter_rows
                ),
                FacetOption(value="none", label="Hors périmètre", count=outside),
            ],
        )

    def export_structures_csv(
        self, *, filters: StructureFilters, sort: StructureSort
    ) -> Iterator[str]:
        """Renvoie l'export CSV de la liste des structures, aux filtres et au tri de la liste.

        La requête s'exécute à l'appel. Le parcours qui suit lit des lignes en mémoire.
        """
        where, binds = _structure_where(filters)
        rows, truncated = fetch_export_rows(
            self._conn,
            f"""
                SELECT s.structure_type::text AS type, s.acronym, s.name,
                       {_TUTELLE_LABELS} AS tutelles, s.ror_id, s.hal_collection
                FROM structures s
                WHERE {where}
                ORDER BY {_STRUCTURE_SORT[sort]}
            """,
            binds,
            name="structures",
        )
        return csv_chunks(
            ["Type", "Acronyme", "Nom", "Tutelles", "ROR", "Collection HAL"],
            (
                [
                    r.type,
                    r.acronym or "",
                    r.name,
                    r.tutelles or "",
                    f"https://ror.org/{r.ror_id}" if r.ror_id else "",
                    r.hal_collection or "",
                ]
                for r in rows
            ),
            truncated=truncated,
        )

    def get_structure_detail(self, structure_id: int) -> StructureDetailResponse | None:
        """Renvoie la structure, ses structures parentes et filles, ses prédécesseurs et successeurs, et ses formes de nom, ou `None` si la structure est absente."""
        struct_row = self._conn.execute(
            text("""
                SELECT id, code, name, acronym, structure_type::text AS type,
                       ror_id, rnsr_ids, hal_collection, api_ids, start_date, end_date
                FROM structures WHERE id = :id
            """),
            {"id": structure_id},
        ).one_or_none()
        if not struct_row:
            return None

        def related(own: str, other: str) -> list[RelatedStructureOut]:
            rows = self._conn.execute(
                text(f"""
                    SELECT sr.id AS relation_id, sr.relation_type::text AS relation_type,
                           sr.start_date, sr.end_date,
                           s.id, s.code, s.name, s.acronym, s.structure_type::text AS type
                    FROM structure_relations sr
                    JOIN structures s ON s.id = sr.{other}
                    WHERE sr.{own} = :id
                    ORDER BY s.name, sr.start_date NULLS FIRST
                """),  # noqa: S608 — colonnes choisies parmi deux constantes
                {"id": structure_id},
            ).all()
            return [_related_from_row(r) for r in rows]

        def filiated(own: str, other: str) -> list[FiliationLinkOut]:
            rows = self._conn.execute(
                text(f"""
                    SELECT f.id AS filiation_id, f.filiation_type::text AS filiation_type,
                           f.effective_date,
                           s.id, s.code, s.name, s.acronym, s.structure_type::text AS type
                    FROM structure_filiations f
                    JOIN structures s ON s.id = f.{other}
                    WHERE f.{own} = :id
                    ORDER BY f.effective_date, s.name
                """),  # noqa: S608 — colonnes choisies parmi deux constantes
                {"id": structure_id},
            ).all()
            return [_filiation_link_from_row(r) for r in rows]

        form_rows = self._conn.execute(
            text("""
                SELECT * FROM structure_name_forms
                WHERE structure_id = :id
                ORDER BY form_text
            """),
            {"id": structure_id},
        ).all()

        theses_row = self._conn.execute(
            text(f"""
                SELECT COUNT(*) AS n
                FROM publications p
                JOIN contributions a ON a.publication_id = p.id
                JOIN contribution_structures aus ON aus.contribution_id = a.id
                WHERE p.doc_type IN ('thesis', 'ongoing_thesis')
                  AND aus.structure_id = :id
                  AND {has_author_role("a")}
            """),
            {"id": structure_id},
        ).one()

        # Mêmes filtres que la sélection par défaut de l'onglet Personnes : personnes retenues, à période de présence actuelle dans la structure.
        members_where, members_binds = assemble_where(
            [person_exclusion_clause([None]), person_laboratory_clause([structure_id])]
        )
        members_count = self._conn.execute(
            text(f"SELECT COUNT(*) FROM persons p WHERE {members_where}"), members_binds
        ).scalar_one()
        has_partners = self._conn.execute(
            text(f"{_PARTNER_LINKS} SELECT EXISTS (SELECT 1 FROM links)"),  # noqa: S608
            _partner_binds(structure_id, StructurePartnerFilters()),
        ).scalar_one()

        return StructureDetailResponse(
            structure=StructureOut.model_validate(struct_row._mapping),
            parents=related("child_id", "parent_id"),
            children=related("parent_id", "child_id"),
            predecessors=filiated("successor_id", "origin_id"),
            successors=filiated("origin_id", "successor_id"),
            forms=[_name_form_from_row(r) for r in form_rows],
            theses_count=theses_row.n,
            members_count=members_count,
            has_partners=has_partners,
            has_addresses=has_scoped_addresses(self._conn, lab_members_scope(structure_id)),
        )

    def get_structure_addresses(
        self, structure_id: int, *, page: int, per_page: int
    ) -> ScopedAddressesResponse:
        """Renvoie les adresses brutes des publications des membres de la structure pendant leur présence (`scoped_addresses`)."""
        return scoped_addresses(
            self._conn, lab_members_scope(structure_id), page=page, per_page=per_page
        )

    def get_structure_address_summary(self, structure_id: int) -> ScopedAddressSummary:
        """Compte, par année et par structure, les publications avec adresse des membres de la structure pendant leur présence (`scoped_address_summary`)."""
        return scoped_address_summary(self._conn, lab_members_scope(structure_id))

    def get_structure_subjects(self, structure_id: int, *, limit: int) -> list[SubjectFrequency]:
        """Renvoie les sujets des publications d'une structure, les plus fréquents d'abord."""
        return entity_subjects(
            self._conn,
            "EXISTS (SELECT 1 FROM contributions a "
            "JOIN contribution_structures aus ON aus.contribution_id = a.id "
            "WHERE a.publication_id = p.id AND aus.structure_id = :structure_id "
            f"AND {has_author_role('a')})",
            {"structure_id": structure_id},
            limit=limit,
        )

    def get_structure_partners(
        self,
        structure_id: int,
        *,
        filters: StructurePartnerFilters,
        page: int,
        per_page: int,
    ) -> StructurePartnersResponse:
        """Renvoie les organisations des coauteurs de la structure, les plus fréquentes en tête."""
        binds = {
            **_partner_binds(structure_id, filters),
            "lim": per_page,
            "off": (page - 1) * per_page,
        }
        rows = self._conn.execute(
            text(f"""{_PARTNER_LINKS}
                SELECT l.ror_id, ro.name, ro.country_code, c.name AS country_name,
                       COALESCE(CAST(ro.types AS text[]), '{{}}') AS types,
                       COUNT(DISTINCT l.publication_id) AS n, COUNT(*) OVER () AS total
                FROM links l
                LEFT JOIN ror_organizations ro ON ro.ror_id = l.ror_id
                LEFT JOIN countries c ON c.code = ro.country_code
                WHERE {_PARTNER_YEAR} AND {_PARTNER_COUNTRY} AND {_PARTNER_TYPE}
                GROUP BY l.ror_id, ro.name, ro.country_code, c.name, ro.types
                ORDER BY n DESC, ro.name NULLS LAST, l.ror_id
                LIMIT :lim OFFSET :off
            """),  # noqa: S608 — fragments du module, sans entrée externe
            binds,
        ).all()
        return StructurePartnersResponse(
            total=rows[0].total if rows else 0,
            page=page,
            per_page=per_page,
            partners=[
                StructurePartner(
                    ror_id=r.ror_id,
                    name=r.name,
                    country_code=r.country_code,
                    country_name=r.country_name,
                    types=list(r.types),
                    publications=r.n,
                )
                for r in rows
            ],
        )

    def get_structure_partners_facets(
        self, structure_id: int, *, filters: StructurePartnerFilters
    ) -> StructurePartnersFacetsResponse:
        """Renvoie les facettes des organisations des coauteurs de la structure. Chaque décompte écarte le filtre de sa propre facette."""
        binds = _partner_binds(structure_id, filters)
        countries_rows = self._conn.execute(
            text(f"""{_PARTNER_LINKS}
                SELECT ro.country_code AS value, COALESCE(c.name, ro.country_code) AS label,
                       COUNT(DISTINCT l.ror_id) AS n
                FROM links l
                JOIN ror_organizations ro ON ro.ror_id = l.ror_id
                LEFT JOIN countries c ON c.code = ro.country_code
                WHERE ro.country_code IS NOT NULL AND {_PARTNER_YEAR} AND {_PARTNER_TYPE}
                GROUP BY ro.country_code, c.name
                ORDER BY n DESC, label
            """),  # noqa: S608
            binds,
        ).all()
        types_rows = self._conn.execute(
            text(f"""{_PARTNER_LINKS}
                SELECT t AS value, COUNT(DISTINCT l.ror_id) AS n
                FROM links l
                JOIN ror_organizations ro ON ro.ror_id = l.ror_id
                CROSS JOIN LATERAL unnest(CAST(ro.types AS text[])) AS t
                WHERE {_PARTNER_YEAR} AND {_PARTNER_COUNTRY}
                GROUP BY t
                ORDER BY n DESC, t
            """),  # noqa: S608
            binds,
        ).all()
        years_rows = self._conn.execute(
            text(f"""{_PARTNER_LINKS}
                SELECT CAST(l.publication_year AS text) AS value,
                       COUNT(DISTINCT l.publication_id) AS n
                FROM links l
                LEFT JOIN ror_organizations ro ON ro.ror_id = l.ror_id
                WHERE l.publication_year IS NOT NULL AND {_PARTNER_COUNTRY} AND {_PARTNER_TYPE}
                GROUP BY l.publication_year
                ORDER BY l.publication_year DESC
            """),  # noqa: S608
            binds,
        ).all()
        return StructurePartnersFacetsResponse(
            years=[FacetOption(value=r.value, count=r.n) for r in years_rows],
            countries=[
                FacetOption(value=r.value, label=r.label, count=r.n) for r in countries_rows
            ],
            types=[
                FacetOption(value=r.value, label=_ror_type_label(r.value), count=r.n)
                for r in types_rows
            ],
        )

    def get_name_form(self, form_id: int) -> NameFormOut | None:
        """Renvoie la forme de nom d'identifiant `form_id`, ou `None` si elle est absente."""
        row = self._conn.execute(
            text("SELECT * FROM structure_name_forms WHERE id = :id"),
            {"id": form_id},
        ).one_or_none()
        return _name_form_from_row(row) if row else None

    def get_deletion_impact(self, structure_id: int) -> StructureDeletionImpact | None:
        """Renvoie les données supprimées avec la structure, ou `None` si la structure est absente.

        Ces données sont ses formes de nom, ses relations, ses filiations, ses liens adresse-structure confirmés ou rejetés, et les périmètres dont la structure est une racine.
        """
        row = self._conn.execute(
            text("""
                SELECT
                    (SELECT count(*) FROM structure_name_forms WHERE structure_id = s.id)
                        AS name_forms,
                    (SELECT count(*) FROM structure_relations
                     WHERE s.id IN (parent_id, child_id)) AS relations,
                    (SELECT count(*) FROM structure_filiations
                     WHERE s.id IN (origin_id, successor_id)) AS filiations,
                    (SELECT count(*) FROM address_structures
                     WHERE structure_id = s.id AND is_confirmed) AS confirmed_links,
                    (SELECT count(*) FROM address_structures
                     WHERE structure_id = s.id AND NOT is_confirmed) AS rejected_links,
                    ARRAY(SELECT code FROM perimeters
                          WHERE s.id = ANY(root_structure_ids) ORDER BY code) AS perimeter_codes
                FROM structures s WHERE s.id = :id
            """),
            {"id": structure_id},
        ).one_or_none()
        return StructureDeletionImpact.model_validate(row._mapping) if row else None
