"""Fragments SQL et constructeurs de filtres pour les requêtes de lecture.

Chaque `*_clause(...)` renvoie un `WhereClause | None`, à assembler par `assemble_where(...)`. Les fragments emploient les paramètres nommés `:nom` de SQLAlchemy.
"""

from dataclasses import dataclass

from domain.contributions.author_positions import AuthorPosition
from domain.normalize import normalize_text
from domain.persons.identifiers import AttributionStatus
from domain.persons.person import PersonExclusion
from domain.publications.hal_deposit import HalDepositStatus
from domain.publications.oa_status import (
    ACCESS_LEVELS,
    OA_CLOSED_STATUSES,
    OA_OPEN_STATUSES,
    OaStatus,
)
from domain.source_records.impact import CitationTop
from domain.sources.registry import PROFILES, Source
from infrastructure.read_models.publications.models import (
    BELOW_CITATION_TOPS,
    DOI_AGENCY_SOURCES,
    NO_DOI,
    NO_LICENSE,
    OTHER_AUTHOR_POSITION,
    OTHER_DOI_AGENCY,
    SOURCE_FILTER_VALUES,
)
from infrastructure.read_models.sql_fragments import (
    EFFECTIVE_HR_PERIODS,
    current_hr_period,
    current_laboratory_label,
)
from infrastructure.sql_fragments import (
    has_author_position,
    has_author_role,
    in_clause,
    is_laboratory,
    pending_name_form,
    reaches_citation_top,
)

OA_OPEN_SQL = in_clause(OA_OPEN_STATUSES)
OA_CLOSED_SQL = in_clause(OA_CLOSED_STATUSES)

OA_BREAKDOWN_COLS_SQL = ",\n            ".join(
    f"COUNT(DISTINCT p.id) FILTER (WHERE p.oa_status = '{status.value}') AS {status.value}"
    for status in OaStatus
)
"""Colonnes de ventilation open access (alias `p` des publications) : une colonne par statut de `OaStatus`, nommée par sa valeur, dans l'ordre de l'enum. Partagées par les statistiques des éditeurs, revues, laboratoires et années."""


def publication_in_perimeter(alias: str = "p") -> str:
    """Renvoie la condition SQL : la publication aliasée `alias` est dans le périmètre (`in_perimeter`).

    Seules les listes du périmètre l'appliquent ; les vues par personne montrent tout. `alias` sert quand `p` est déjà pris.
    """
    return f"({alias}.in_perimeter)"


PUBLICATION_IS_IN_PERIMETER = publication_in_perimeter()
"""La plupart des requêtes aliasent les publications `p` : constante de commodité."""


@dataclass(frozen=True)
class WhereClause:
    """Fragment SQL et ses paramètres nommés (`:nom`), à assembler par `assemble_where(...)` puis exécuter sur une `Connection` SQLAlchemy. Incompatible avec un curseur psycopg."""

    sql: str
    binds: dict[str, object]


def assemble_where(clauses: list[WhereClause | None]) -> tuple[str, dict[str, object]]:
    """Assemble les fragments en une condition SQL et ses paramètres. Sans clause, renvoie `("TRUE", {})` : l'appelant écrit `f"WHERE {where_sql}"` sans cas particulier."""
    valid = [c for c in clauses if c is not None]
    if not valid:
        return "TRUE", {}
    sql = " AND ".join(c.sql for c in valid)
    binds: dict[str, object] = {}
    for c in valid:
        binds.update(c.binds)
    return sql, binds


def year_clause(years: list[int]) -> WhereClause | None:
    if not years:
        return None
    return WhereClause("p.publication_year = ANY(:flt_years)", {"flt_years": years})


def lab_clause(lab_ids: list[int]) -> WhereClause | None:
    if not lab_ids:
        return None
    return WhereClause(
        """EXISTS (
            SELECT 1 FROM publication_structures ps
            WHERE ps.publication_id = p.id
              AND ps.structure_id = ANY(:flt_lab_ids)
        )""",
        {"flt_lab_ids": lab_ids},
    )


def own_rors_sql(structure_ids_param: str, *, descendants: bool = False) -> str:
    """Renvoie la requête des ROR propres aux structures du paramètre `structure_ids_param` : ceux des structures et de leurs structures parentes (`structure_relations`, récursivement), avec leurs ancêtres ROR. Avec `descendants`, les descendants ROR des structures s'y ajoutent, sans ceux des tutelles."""
    descendant_rors = f""",
    descendant_rors AS (
        SELECT s.ror_id FROM structures s
        WHERE s.id = ANY(CAST(:{structure_ids_param} AS integer[])) AND s.ror_id IS NOT NULL
        UNION
        SELECT rr.child_ror_id FROM ror_relations rr JOIN descendant_rors d ON rr.parent_ror_id = d.ror_id
    )"""
    return f"""
    WITH RECURSIVE own_structures AS (
        SELECT unnest(CAST(:{structure_ids_param} AS integer[])) AS id
        UNION
        SELECT sp.parent_id FROM structure_relations sp JOIN own_structures o ON sp.child_id = o.id
    ),
    own_rors AS (
        SELECT s.ror_id FROM structures s JOIN own_structures o ON o.id = s.id
        WHERE s.ror_id IS NOT NULL
        UNION
        SELECT rr.parent_ror_id FROM ror_relations rr JOIN own_rors r ON rr.child_ror_id = r.ror_id
    ){descendant_rors if descendants else ""}
    SELECT ror_id FROM own_rors{" UNION SELECT ror_id FROM descendant_rors" if descendants else ""}
"""


OWN_RORS_SQL = own_rors_sql("own_structure_ids")
"""ROR propres aux structures `:own_structure_ids`. Les organisations des coauteurs les excluent."""


def own_structure_ids(lab_ids: list[int], perimeter_structure_ids: list[int]) -> list[int]:
    """Renvoie les structures à ROR exclus des organisations des coauteurs : les laboratoires sélectionnés, sinon tout le périmètre."""
    return lab_ids or perimeter_structure_ids


def partner_clause(ror_ids: list[str]) -> WhereClause | None:
    """Renvoie le filtre par organisation des coauteurs : un ROR des auteurs de la publication, ancêtres compris (`publication_rors`). Les valeurs se combinent en OR."""
    if not ror_ids:
        return None
    return WhereClause(
        """EXISTS (
            SELECT 1 FROM publication_rors pr
            WHERE pr.publication_id = p.id AND pr.ror_id = ANY(:flt_partner_rors)
        )""",
        {"flt_partner_rors": ror_ids},
    )


def license_clause(values: list[str]) -> WhereClause | None:
    """Renvoie le filtre par licence de la version éditeur. `NO_LICENSE` retient les publications sans licence connue ; les valeurs se combinent en OR."""
    if not values:
        return None
    named = [v for v in values if v != NO_LICENSE]
    parts = ["p.license::text = ANY(:flt_license)"] if named else []
    if NO_LICENSE in values:
        parts.append("p.license IS NULL")
    sql = parts[0] if len(parts) == 1 else "(" + " OR ".join(parts) + ")"
    return WhereClause(sql, {"flt_license": named} if named else {})


# Agence d'enregistrement du DOI de la publication `p`, au vocabulaire `DOI_AGENCY_FILTER_VALUES`, lue dans `doi_prefixes.ra` par le préfixe du DOI. Le filtre et la facette lisent cette expression, donc classent de la même façon.
_DOI_AGENCY_CASES = " ".join(
    f"WHEN '{PROFILES[source].registration_agency}' THEN '{source.value}'"
    for source in DOI_AGENCY_SOURCES
)
DOI_AGENCY_SQL = f"""(CASE
    WHEN p.doi IS NULL THEN '{NO_DOI}'
    ELSE COALESCE(
        (SELECT CASE dp.ra {_DOI_AGENCY_CASES} END
         FROM doi_prefixes dp WHERE dp.prefix = p.doi_prefix),
        '{OTHER_DOI_AGENCY}'
    )
END)"""


def doi_agency_clause(values: list[str]) -> WhereClause | None:
    """Renvoie le filtre par agence d'enregistrement du DOI (`DOI_AGENCY_SQL`), les valeurs combinées en OR."""
    if not values:
        return None
    return WhereClause(
        f"{DOI_AGENCY_SQL} = ANY(CAST(:flt_doi_agency AS text[]))", {"flt_doi_agency": values}
    )


CITATION_TOP_SQL = (
    "(CASE "
    + " ".join(f"WHEN {reaches_citation_top(top)} THEN '{top}'" for top in CitationTop)
    + " END)"
)
"""Seuil de citation le plus haut atteint par la publication `p` (`CitationTop`), NULL sans seuil atteint. La liste et l'export lisent cette expression."""


HAS_CITATION_TOPS_SQL = f"p.impact ? '{CitationTop.TOP_10_PERCENT}'"
"""Condition vraie quand la publication `p` est pourvue des seuils de citation."""

CITATION_CLASS_SQL = f"COALESCE({CITATION_TOP_SQL}, '{BELOW_CITATION_TOPS}')"
"""Classe de citation de la publication `p`, pourvue des seuils : seuil le plus haut atteint, `BELOW_CITATION_TOPS` sous le top 10 %."""


def citation_top_clause(values: list[str]) -> WhereClause | None:
    """Renvoie le filtre par seuil de citation (`CitationTop`), les valeurs combinées en OR. Le top 10 % comprend le top 1 %."""
    parts = [reaches_citation_top(top) for top in CitationTop if top in values]
    if not parts:
        return None
    return WhereClause("(" + " OR ".join(parts) + ")", {})


def oa_clause(oa_status: list[str]) -> WhereClause | None:
    if not oa_status:
        return None
    if len(oa_status) == 1:
        return WhereClause("p.oa_status::text = :flt_oa_status", {"flt_oa_status": oa_status[0]})
    return WhereClause("p.oa_status::text = ANY(:flt_oa_status)", {"flt_oa_status": oa_status})


def access_clause(access: list[str]) -> WhereClause | None:
    """Renvoie le filtre par niveau d'accès, les niveaux demandés combinés en OR.

    Un niveau regroupe des statuts OA (`ACCESS_LEVELS`). Un `oa_status` nul compte comme fermé.
    """
    if not access:
        return None
    statuses = {s for level in access for s in ACCESS_LEVELS.get(level, frozenset())}
    include_null = "closed" in access
    if not statuses and not include_null:
        return None
    conditions: list[str] = []
    binds: dict[str, object] = {}
    if statuses:
        conditions.append("p.oa_status::text = ANY(:flt_access_statuses)")
        binds["flt_access_statuses"] = sorted(statuses)
    if include_null:
        conditions.append("p.oa_status IS NULL")
    sql = conditions[0] if len(conditions) == 1 else "(" + " OR ".join(conditions) + ")"
    return WhereClause(sql, binds)


def doc_type_clause(doc_types: list[str]) -> WhereClause | None:
    if not doc_types:
        return None
    return WhereClause("p.doc_type::text = ANY(:flt_doc_types)", {"flt_doc_types": doc_types})


def excluded_doc_type_clause(excluded_types: list[str]) -> WhereClause | None:
    if not excluded_types:
        return None
    return WhereClause(
        "p.doc_type::text != ALL(:flt_excluded_types)", {"flt_excluded_types": excluded_types}
    )


def search_clause(search: str) -> WhereClause | None:
    """Renvoie le filtre de recherche plein texte : titre normalisé ou libellé de sujet. La liste, l'export et les facettes le partagent, donc comptent le même ensemble. Paramètre `:flt_search_pat`."""
    if not search:
        return None
    pattern = f"%{normalize_text(search)}%"
    return WhereClause(
        "(p.title_normalized ILIKE :flt_search_pat "
        "OR p.id IN (SELECT ps.publication_id FROM publication_subjects ps "
        "JOIN subjects s ON s.id = ps.subject_id "
        "WHERE s.label_normalized ILIKE :flt_search_pat))",
        {"flt_search_pat": pattern},
    )


def person_search_clause(search: str) -> WhereClause | None:
    """Renvoie le filtre de recherche par nom : chaque mot saisi figure dans le nom ou le prénom (accent-insensible).

    L'ordre des mots est indifférent : « Valérie Legué » et « Legué Valérie » trouvent la même personne. Partagé par l'annuaire des personnes, ses facettes et l'autocomplétion. Alias `p` : la personne. Paramètres `:flt_person_search_<rang du mot>`.
    """
    words = search.split()
    if not words:
        return None
    conditions: list[str] = []
    binds: dict[str, object] = {}
    for i, word in enumerate(words):
        key = f"flt_person_search_{i}"
        conditions.append(
            f"(unaccent(p.last_name) ILIKE unaccent(:{key}) "
            f"OR unaccent(p.first_name) ILIKE unaccent(:{key}))"
        )
        binds[key] = f"%{word}%"
    return WhereClause(" AND ".join(conditions), binds)


def in_source_sql(source: str) -> str:
    """Renvoie la condition vraie quand la publication `p` est présente dans la source."""
    return f"p.sources @> ARRAY['{source}'::source_type]"


def source_clause(source_values: list[str]) -> WhereClause | None:
    """Renvoie le filtre par présence dans les sources, les valeurs combinées en AND. Seules comptent les valeurs de `SOURCE_FILTER_VALUES`, interpolées sans paramètre."""
    parts: list[str] = []
    for value in source_values:
        if value not in SOURCE_FILTER_VALUES:
            continue
        source, presence = value.rsplit("_", 1)
        parts.append(in_source_sql(source) if presence == "yes" else f"NOT {in_source_sql(source)}")
    if not parts:
        return None
    return WhereClause(" AND ".join(parts), {})


def _authored_by(person_id: int, bind: str) -> WhereClause:
    """Renvoie le filtre : la personne tient un rôle d'auteur de la publication (`has_author_role`). Son id est lié sous `:bind`."""
    return WhereClause(
        f"""EXISTS (SELECT 1 FROM contributions a
                WHERE a.publication_id = p.id AND a.person_id = :{bind}
                  AND {has_author_role("a")})""",
        {bind: person_id},
    )


def person_clause(person_id: int) -> WhereClause:
    """Renvoie le filtre : la personne donnée tient un rôle d'auteur de la publication."""
    return _authored_by(person_id, "flt_person_id")


def author_clause(author_id: int | None) -> WhereClause | None:
    """Renvoie le filtre : la personne choisie en facette est auteur de la publication.

    Se combine à `person_clause` sur une page personne (publications cosignées), d'où un paramètre lié distinct.
    """
    if not author_id:
        return None
    return _authored_by(author_id, "flt_author_id")


def _toggle_clause(
    values: list[str], exists_sql: str, binds: dict[str, object]
) -> WhereClause | None:
    """Renvoie le filtre d'une facette binaire `yes`/`no` sur un prédicat EXISTS. `yes` retient les publications vérifiant `exists_sql`, `no` les autres, combinés en OR. Une valeur inconnue est ignorée."""
    parts: list[str] = []
    if "yes" in values:
        parts.append(exists_sql)
    if "no" in values:
        parts.append(f"NOT {exists_sql}")
    if not parts:
        return None
    sql = parts[0] if len(parts) == 1 else "(" + " OR ".join(parts) + ")"
    return WhereClause(sql, binds)


def author_position_subject(person_id: int | None, lab_ids: list[int]) -> WhereClause | None:
    """Renvoie la condition sur la contribution `a` dont la position d'auteur compte : celle de la personne, sinon une contribution liée à l'un des laboratoires."""
    if person_id:
        return WhereClause("a.person_id = :flt_position_person", {"flt_position_person": person_id})
    if lab_ids:
        return WhereClause(
            """EXISTS (SELECT 1 FROM contribution_structures cs
                WHERE cs.contribution_id = a.id AND cs.structure_id = ANY(:flt_position_labs))""",
            {"flt_position_labs": lab_ids},
        )
    return None


def author_position_predicate(position: str, subject: WhereClause) -> str:
    """Renvoie le prédicat : une contribution de `subject` occupe la position d'auteur dans la publication `p`. `OTHER_AUTHOR_POSITION` : aucune n'occupe de position."""
    if position == OTHER_AUTHOR_POSITION:
        return f"""NOT EXISTS (SELECT 1 FROM contributions a
                WHERE a.publication_id = p.id AND {subject.sql}
                  AND cardinality(a.author_positions) > 0)"""
    return f"""EXISTS (SELECT 1 FROM contributions a
                WHERE a.publication_id = p.id AND {subject.sql}
                  AND {has_author_position(AuthorPosition(position))})"""


def author_position_clause(
    person_id: int | None, lab_ids: list[int], values: list[str]
) -> WhereClause | None:
    """Renvoie le filtre par position d'auteur de la personne, sinon des laboratoires. Les valeurs de `AUTHOR_POSITION_FILTER_VALUES` se combinent en OR."""
    subject = author_position_subject(person_id, lab_ids)
    if subject is None or not values:
        return None
    parts = [author_position_predicate(v, subject) for v in values]
    return WhereClause("(" + " OR ".join(parts) + ")", subject.binds)


_SQL_HAS_HAL_SOURCE_CONTRIBUTION = (
    "EXISTS (SELECT 1 FROM source_records sr "
    f"WHERE sr.publication_id = p.id AND sr.source = '{Source.HAL.value}')"
)
_SQL_IN_COLLECTION_SOURCE_CONTRIBUTION = (
    "EXISTS (SELECT 1 FROM source_records sr "
    f"WHERE sr.publication_id = p.id AND sr.source = '{Source.HAL.value}' "
    "AND sr.hal_collections @> ARRAY[:flt_hal_collection])"
)


def hal_status_expression(lab_hal_col: str | None) -> WhereClause:
    """Renvoie l'expression SQL du statut de dépôt HAL de la publication `p` (`HalDepositStatus`), au regard de la collection du laboratoire.

    Sans collection déclarée, aucune publication n'est en collection : un dépôt HAL vaut `hors_collection`. Le filtre, la facette et l'export lisent tous cette expression, donc classent de la même façon.
    """
    if lab_hal_col is None:
        return WhereClause(
            f"(CASE WHEN {_SQL_HAS_HAL_SOURCE_CONTRIBUTION} THEN '{HalDepositStatus.OUTSIDE_COLLECTION}'"
            f" ELSE '{HalDepositStatus.OUTSIDE_HAL}' END)",
            {},
        )
    return WhereClause(
        f"""(CASE
            WHEN NOT {_SQL_HAS_HAL_SOURCE_CONTRIBUTION} THEN '{HalDepositStatus.OUTSIDE_HAL}'
            WHEN NOT {_SQL_IN_COLLECTION_SOURCE_CONTRIBUTION} THEN '{HalDepositStatus.OUTSIDE_COLLECTION}'
            WHEN p.oa_status IS NULL OR p.oa_status::text IN {OA_CLOSED_SQL} THEN '{HalDepositStatus.NOTICE}'
            ELSE '{HalDepositStatus.OK}'
        END)""",
        {"flt_hal_collection": lab_hal_col},
    )


def hal_status_clause(values: list[str], lab_hal_col: str | None) -> WhereClause | None:
    """Renvoie le filtre : le statut de dépôt HAL de la publication est l'un de `values`."""
    if not values:
        return None
    status = hal_status_expression(lab_hal_col)
    return WhereClause(
        f"{status.sql} = ANY(CAST(:flt_hal_status AS text[]))",
        {**status.binds, "flt_hal_status": values},
    )


def institution_apc_payment_sql(root_ids_param: str) -> str:
    """Renvoie la condition SQL : la publication `p` a un paiement d'APC imputé au budget d'une structure du périmètre. Le paramètre nommé `root_ids_param` contient les identifiants de ces structures."""
    return (
        "EXISTS (SELECT 1 FROM apc_payments ap WHERE ap.publication_id = p.id "
        f"AND ap.budget_structure_id = ANY(CAST(:{root_ids_param} AS int[])))"
    )


def apc_clause(has_apc: list[str], perimeter_structure_ids: list[int]) -> WhereClause | None:
    """Renvoie le filtre `yes` / `no` des publications à paiement d'APC imputé au budget d'une structure du périmètre des personnes (`perimeter_structure_ids`, résolu par les adaptateurs)."""
    return _toggle_clause(
        has_apc,
        institution_apc_payment_sql("flt_apc_root_ids"),
        {"flt_apc_root_ids": perimeter_structure_ids},
    )


def retracted_clause(retracted: list[str]) -> WhereClause | None:
    """Renvoie le filtre `yes` / `no` des publications rétractées (`publications.is_retracted`)."""
    return _toggle_clause(retracted, "p.is_retracted", {})


def in_perimeter_person_clause(
    in_perimeter: list[str], person_id: int | None
) -> WhereClause | None:
    if not in_perimeter or not person_id:
        return None
    return _toggle_clause(
        in_perimeter,
        """EXISTS (SELECT 1 FROM contributions a
                WHERE a.publication_id = p.id AND a.person_id = :flt_in_per_person
                  AND a.in_perimeter = TRUE)""",
        {"flt_in_per_person": person_id},
    )


def no_lab_clause() -> WhereClause:
    return WhereClause(
        f"""NOT EXISTS (
            SELECT 1 FROM publication_structures ps
            JOIN structures s ON s.id = ps.structure_id
            WHERE ps.publication_id = p.id
              AND {is_laboratory("s")}
        )""",
        {},
    )


def country_clause(country_values: list[str]) -> WhereClause | None:
    if not country_values:
        return None
    return WhereClause(
        "p.countries && CAST(:flt_countries AS text[])", {"flt_countries": country_values}
    )


def language_clause(language_codes: list[str]) -> WhereClause | None:
    """Renvoie le filtre : la langue de la publication est l'une des langues choisies."""
    if not language_codes:
        return None
    return WhereClause(
        "p.language = ANY(CAST(:flt_languages AS text[]))", {"flt_languages": language_codes}
    )


def subject_clause(subject_labels: list[str]) -> WhereClause | None:
    """Renvoie le filtre : la publication a un sujet d'au moins un des libellés normalisés, quel que soit son vocabulaire."""
    if not subject_labels:
        return None
    return WhereClause(
        "EXISTS (SELECT 1 FROM publication_subjects ps JOIN subjects s ON s.id = ps.subject_id "
        "WHERE ps.publication_id = p.id "
        "AND s.label_normalized = ANY(CAST(:flt_subject_labels AS text[])))",
        {"flt_subject_labels": subject_labels},
    )


def publisher_id_clause(publisher_id: int | None) -> WhereClause | None:
    if not publisher_id:
        return None
    return WhereClause("p.publisher_id = :flt_publisher_id", {"flt_publisher_id": publisher_id})


def serial_id_clause(serial_id: int | None) -> WhereClause | None:
    if not serial_id:
        return None
    return WhereClause("p.serial_id = :flt_serial_id", {"flt_serial_id": serial_id})


def monograph_id_clause(monograph_id: int | None) -> WhereClause | None:
    if not monograph_id:
        return None
    return WhereClause("p.monograph_id = :flt_monograph_id", {"flt_monograph_id": monograph_id})


def person_has_identifier_sql(id_type: str) -> str:
    """Renvoie la condition SQL : la personne `p` a un identifiant de ce type, non rejeté. Le type, constante d'appel (orcid, idhal, idref), est interpolé en SQL."""
    return f"""EXISTS (
            SELECT 1 FROM person_identifiers pi
            WHERE pi.person_id = p.id
              AND pi.id_type = '{id_type}'
              AND pi.status != '{AttributionStatus.REJECTED.value}'
        )"""


def person_has_identifier_clause(id_type: str, value: bool | None) -> WhereClause | None:
    """Renvoie le filtre : la personne a (`value` vrai) ou non un identifiant de ce type (`person_has_identifier_sql`)."""
    if value is None:
        return None
    negate = "" if value else "NOT "
    return WhereClause(f"{negate}{person_has_identifier_sql(id_type)}", {})


PERSON_HAS_PENDING_NAME_FORMS_SQL = f"""EXISTS (
            SELECT 1 FROM person_name_forms pnf
            WHERE pnf.person_id = p.id AND {pending_name_form("pnf")}
        )"""
"""Prédicat : la personne `p` a au moins une forme de nom à confirmer (`pending_name_form`)."""

PERSON_HAS_PENDING_IDENTIFIERS_SQL = f"""EXISTS (
            SELECT 1 FROM person_identifiers pi
            WHERE pi.person_id = p.id AND pi.status = '{AttributionStatus.PENDING.value}'
        )"""
"""Prédicat : la personne `p` a au moins un identifiant à confirmer (`pending`)."""


def person_has_pending_name_forms_clause(value: bool | None) -> WhereClause | None:
    """Renvoie le filtre : la personne a (`value` vrai) ou non une forme de nom à confirmer (`PERSON_HAS_PENDING_NAME_FORMS_SQL`)."""
    if value is None:
        return None
    negate = "" if value else "NOT "
    return WhereClause(f"{negate}{PERSON_HAS_PENDING_NAME_FORMS_SQL}", {})


def person_has_pending_identifiers_clause(value: bool | None) -> WhereClause | None:
    """Renvoie le filtre : la personne a (`value` vrai) ou non un identifiant à confirmer (`PERSON_HAS_PENDING_IDENTIFIERS_SQL`)."""
    if value is None:
        return None
    negate = "" if value else "NOT "
    return WhereClause(f"{negate}{PERSON_HAS_PENDING_IDENTIFIERS_SQL}", {})


def person_category_clause(categories: list[str]) -> WhereClause | None:
    """Renvoie le filtre : la personne relève de l'une des catégories de personnel données (alias `prh`)."""
    if not categories:
        return None
    return WhereClause("prh.staff_category = ANY(:flt_categories)", {"flt_categories": categories})


def person_laboratory_clause(structure_ids: list[int]) -> WhereClause | None:
    """Renvoie le filtre : la personne (alias `p`) a une période de présence actuelle dans l'une des structures données."""
    if not structure_ids:
        return None
    return WhereClause(
        f"""EXISTS (
            SELECT 1 FROM {EFFECTIVE_HR_PERIODS} lab_hp
            WHERE lab_hp.person_id = p.id
              AND lab_hp.structure_id = ANY(:flt_laboratories)
              AND {current_hr_period("lab_hp")}
        )""",
        {"flt_laboratories": structure_ids},
    )


def person_has_rh_clause(value: bool | None) -> WhereClause | None:
    """Renvoie le filtre : la personne est (ou n'est pas) présente dans le SI RH."""
    if value is None:
        return None
    return WhereClause("prh.id IS NOT NULL" if value else "prh.id IS NULL", {})


def person_active_clause(value: bool | None) -> WhereClause | None:
    """Renvoie le filtre : la personne a (ou n'a pas) une contribution ou une fiche RH."""
    if value is None:
        return None
    active = (
        "(prh.id IS NOT NULL OR EXISTS (SELECT 1 FROM contributions a WHERE a.person_id = p.id))"
    )
    return WhereClause(active if value else f"NOT {active}", {})


def person_exclusion_clause(exclusions: list[PersonExclusion | None]) -> WhereClause | None:
    """Renvoie le filtre : le motif d'exclusion de la personne figure dans `exclusions`, `None` désignant une personne retenue."""
    if not exclusions:
        return None
    reasons = [e.value for e in exclusions if e is not None]
    parts = ["p.exclusion = ANY(CAST(:flt_person_exclusions AS person_exclusion[]))"]
    if None in exclusions:
        parts.append("p.exclusion IS NULL")
    return WhereClause(f"({' OR '.join(parts)})", {"flt_person_exclusions": reasons})


def person_in_lab_clause(lab_id: int | None) -> WhereClause | None:
    """Renvoie le filtre : la personne (alias `p`) a une période de présence dans le laboratoire, ou une contribution d'auteur rattachée au laboratoire. Restreint l'annuaire et ses facettes à un laboratoire, comme `lab_clause` pour les publications."""
    if not lab_id:
        return None
    return WhereClause(
        f"""(EXISTS (
            SELECT 1 FROM {EFFECTIVE_HR_PERIODS} in_lab_hp
            WHERE in_lab_hp.person_id = p.id AND in_lab_hp.structure_id = :flt_person_lab_id
        ) OR EXISTS (
            SELECT 1 FROM contributions a
            JOIN contribution_structures aus ON aus.contribution_id = a.id
            WHERE a.person_id = p.id
              AND aus.structure_id = :flt_person_lab_id
              AND {has_author_role("a")}
        ))""",
        {"flt_person_lab_id": lab_id},
    )


_PERSONS_SORT_MAP = {
    "name_asc": "LOWER(p.last_name) ASC, LOWER(p.first_name) ASC",
    "name_desc": "LOWER(p.last_name) DESC, LOWER(p.first_name) DESC",
    "contributions_asc": "contribution_count ASC, LOWER(p.last_name) ASC",
    "contributions_desc": "contribution_count DESC, LOWER(p.last_name) ASC",
    "in_perimeter_contributions_asc": "in_perimeter_contribution_count ASC, LOWER(p.last_name) ASC",
    "in_perimeter_contributions_desc": "in_perimeter_contribution_count DESC, LOWER(p.last_name) ASC",
    "lab_asc": f"{current_laboratory_label()} ASC NULLS LAST, LOWER(p.last_name) ASC",
    "lab_desc": f"{current_laboratory_label()} DESC NULLS LAST, LOWER(p.last_name) ASC",
    "corps_asc": "prh.corps ASC NULLS LAST, LOWER(p.last_name) ASC",
    "corps_desc": "prh.corps DESC NULLS LAST, LOWER(p.last_name) ASC",
}


def persons_sort_clause(sort: str) -> str:
    """Renvoie la clause ORDER BY de la liste des personnes. `sort` est une valeur du contrat, validée en amont."""
    return _PERSONS_SORT_MAP[sort]
