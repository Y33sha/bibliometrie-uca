"""Moteur d'agrégation générique (pivot) : registre des dimensions et des mesures, et constructeur de requête.

Une vue est une **mesure** agrégée selon un ou plusieurs **groupements**, sous des filtres. Le registre décrit chaque dimension et chaque mesure, avec sa liaison SQL. Une dimension ou une mesure s'ajoute par une entrée du registre.

Propriétés d'une dimension :
- **cardinalité** : `low` (peu de valeurs, portables sur un axe) ou `high` (milliers de valeurs : table classée ou top-N).
- **ordinal** : axe ordonné (l'année) ou catégoriel, qui change le tri et l'éligibilité au filtrage par plage.
- **comparable** : la dimension sert aussi d'axe de comparaison (abscisse). Toute dimension sert de ventilation.

Une mesure s'agrège sur les publications distinctes de chaque groupe : leur nombre, ou le montant des APC payées pour elles par l'établissement. Le taux d'open access relève de la présentation.

Un **indicateur** est une mesure proposée par l'interface, ventilée par une dimension empilée dans chaque barre. L'indicateur impose sa mesure. Un axe de comparaison facultatif s'ajoute à la ventilation (`indicator_pivot`).

La requête est composée sur **liste blanche** : `SELECT <dimensions>, <mesure> … GROUP BY <dimensions>` utilise seulement les expressions du registre, indexées par des clés validées (`validate_pivot`). Le grain est tenu par une sous-requête qui renvoie chaque publication une fois par groupe (`SELECT DISTINCT <dimensions>, p.id`). Une dimension qui multiplie les lignes (`lab`) compte et somme ainsi chaque publication une fois.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import Connection, text

from domain.countries import non_international_country_codes
from domain.documents.doc_types import DOC_TYPE_FAMILIES
from domain.errors import ValidationError
from domain.publications.oa_status import OaStatus
from infrastructure.read_models.filters import (
    CITATION_CLASS_SQL,
    HAS_CITATION_TOPS_SQL,
    OA_OPEN_SQL,
    OWN_RORS_SQL,
    own_rors_sql,
    own_structure_ids,
)
from infrastructure.read_models.perimeters.queries import get_institution_country
from infrastructure.read_models.publications.filtering import (
    filter_context,
    publication_filter_where,
)
from infrastructure.read_models.publications.models import NO_LICENSE, PublicationFilters
from infrastructure.read_models.sql_fragments import structure_option_label
from infrastructure.read_models.stats.models import (
    PivotDimensionOut,
    PivotIndicatorOut,
    PivotResponse,
    PivotSchemaResponse,
)
from infrastructure.sql_fragments import is_laboratory

Cardinality = Literal["low", "high"]


@dataclass(frozen=True, slots=True)
class Dimension:
    """Attribut d'une publication, axe de ventilation du pivot."""

    key: str
    label: str
    cardinality: Cardinality
    ordinal: bool
    comparable: bool
    """Vrai si la dimension sert aussi d'axe de comparaison (abscisse)."""
    group_sql: str
    """Expression de groupement sur la publication `p` et la revue `j`."""
    join_sql: str = ""
    """Jointure demandée par `group_sql`."""
    where_sql: str = ""
    """Condition qui restreint le groupement aux publications pourvues d'une valeur."""


@dataclass(frozen=True, slots=True)
class Measure:
    """Grandeur agrégée sur les publications distinctes `g` d'un groupe."""

    key: str
    label: str
    agg_sql: str
    join_sql: str = ""
    """Jointure demandée par `agg_sql`."""
    unit: str = ""
    """Unité affichée, vide pour un nombre de publications."""


def _doc_type_in_family_sql(column: str, family: str) -> str:
    """Renvoie la condition vraie quand la colonne `doc_type` relève de la famille de types `family`."""
    types = ", ".join(f"{t.value!r}" for t in DOC_TYPE_FAMILIES[family].types)
    return f"{column}::text IN ({types})"


def doc_type_grouped_sql(column: str = "p.doc_type") -> str:
    """Renvoie l'expression `CASE` projetant une colonne `doc_type` sur la clé de groupement du pivot.

    Les types de la famille « publications » (article, communication, chapitre…) gardent leur grain fin. Les autres familles se regroupent sous leur clé de famille. Un type non listé tombe dans `misc`.
    """
    whens = [f"WHEN {_doc_type_in_family_sql(column, 'publications')} THEN {column}::text"]
    whens += [
        f"WHEN {_doc_type_in_family_sql(column, key)} THEN {key!r}"
        for key in DOC_TYPE_FAMILIES
        if key != "publications"
    ]
    return f"CASE {' '.join(whens)} ELSE 'misc' END"


COLLABORATION_SQL = f"""CASE
    WHEN EXISTS (
        SELECT 1 FROM unnest(p.countries) cc WHERE cc <> ALL(:non_international_countries)
    ) THEN 'international'
    WHEN EXISTS (
        SELECT 1 FROM publication_rors cpr
        JOIN ror_organizations cro ON cro.ror_id = cpr.ror_id
        WHERE cpr.publication_id = p.id
          AND cro.country_code = :institution_country
          AND cpr.ror_id NOT IN ({own_rors_sql("collaboration_structure_ids", descendants=True)})
    ) THEN 'national'
    ELSE 'none'
END"""
"""Collaboration d'une publication. Internationale : un pays étranger dans les affiliations. Nationale : un ROR des auteurs, ancêtres compris, situé dans le pays de l'établissement et étranger au périmètre. Le périmètre couvre ses structures, leurs tutelles et leurs ancêtres ROR, et les descendants ROR de ses structures. Une copublication entre structures du périmètre est sans collaboration."""


DIMENSIONS: dict[str, Dimension] = {
    d.key: d
    for d in (
        Dimension(
            "year",
            "Année",
            "low",
            ordinal=True,
            comparable=True,
            group_sql="p.publication_year",
        ),
        Dimension(
            "oa_access",
            "Open access",
            "low",
            ordinal=False,
            comparable=False,
            group_sql=(
                f"CASE WHEN p.oa_status::text IN {OA_OPEN_SQL} THEN 'ouvert' "
                f"WHEN p.oa_status = '{OaStatus.EMBARGOED.value}' THEN 'embargo' "
                f"WHEN p.oa_status = '{OaStatus.CLOSED.value}' THEN 'ferme' "
                "ELSE 'indetermine' END"
            ),
        ),
        Dimension(
            "oa_voie",
            "Modèle OA",
            "low",
            ordinal=False,
            comparable=False,
            group_sql="p.oa_status::text",
        ),
        Dimension(
            "doc_type_grouped",
            "Productions",
            "low",
            ordinal=False,
            comparable=False,
            group_sql=doc_type_grouped_sql("p.doc_type"),
        ),
        # Forte cardinalité : comparaison paginée, sans groupement primaire. Une publication compte dans chacun des laboratoires de ses auteurs. Alias dédiés (`lps`/`ls`), distincts de la sous-requête de `lab_clause`.
        Dimension(
            "lab",
            "Unité",
            "high",
            ordinal=False,
            comparable=True,
            group_sql=structure_option_label("ls"),
            join_sql=(
                "JOIN publication_structures lps ON lps.publication_id = p.id "
                f"JOIN structures ls ON ls.id = lps.structure_id AND {is_laboratory('ls')}"
            ),
        ),
        # Forte cardinalité : comparaison et facette (filtre par éditeur, recherche serveur). Jointure interne : exclut les publications sans éditeur.
        Dimension(
            "publisher",
            "Éditeur",
            "high",
            ordinal=False,
            comparable=True,
            group_sql="pub.name",
            join_sql="JOIN publishers pub ON pub.id = p.publisher_id",
        ),
        # Forte cardinalité : comparaison et facette (filtre par revue, recherche serveur). Jointure interne : exclut les publications sans revue.
        Dimension(
            "serial",
            "Revue",
            "high",
            ordinal=False,
            comparable=True,
            group_sql="jt.title",
            join_sql="JOIN serials jt ON jt.id = p.serial_id",
        ),
        # Forte cardinalité : comparaison et facette (filtre par organisation des coauteurs, recherche serveur). Une publication compte dans chaque ROR de ses auteurs, ancêtres compris, hors les ROR propres aux laboratoires sélectionnés, ou à tout le périmètre sans sélection.
        Dimension(
            "partner",
            "Organisation des coauteurs",
            "high",
            ordinal=False,
            comparable=True,
            group_sql="pro.name",
            join_sql=(
                "JOIN publication_rors ppr ON ppr.publication_id = p.id "
                f"AND ppr.ror_id NOT IN ({OWN_RORS_SQL}) "
                "JOIN ror_organizations pro ON pro.ror_id = ppr.ror_id"
            ),
        ),
        # Forte cardinalité : comparaison paginée. Une publication compte dans chacun des pays de ses affiliations, hors le pays de l'établissement et l'absence de pays.
        Dimension(
            "country",
            "Pays des coauteurs",
            "high",
            ordinal=False,
            comparable=True,
            group_sql="COALESCE(pcn.name, pcc.code)",
            join_sql=(
                "CROSS JOIN LATERAL unnest(p.countries) AS pcc(code) "
                "LEFT JOIN countries pcn ON pcn.code = pcc.code"
            ),
            where_sql="pcc.code <> ALL(:non_international_countries)",
        ),
        # Licence de la version éditeur.
        Dimension(
            "license",
            "Licence",
            "low",
            ordinal=False,
            comparable=False,
            group_sql=f"COALESCE(p.license::text, '{NO_LICENSE}')",
        ),
        Dimension(
            "citation_class",
            "Top citations",
            "low",
            ordinal=False,
            comparable=False,
            group_sql=CITATION_CLASS_SQL,
            where_sql=HAS_CITATION_TOPS_SQL,
        ),
        # Les seules publications au sens strict (articles, communications, livres, chapitres).
        Dimension(
            "collaboration",
            "Collaboration",
            "low",
            ordinal=False,
            comparable=False,
            group_sql=COLLABORATION_SQL,
            where_sql=_doc_type_in_family_sql("p.doc_type", "publications"),
        ),
    )
}


MEASURES: dict[str, Measure] = {
    m.key: m
    for m in (
        Measure("publication_count", "Nombre de publications", agg_sql="COUNT(*)"),
        # Tous les frais de publication imputés au budget d'une structure du périmètre : APC et frais hors open access.
        Measure(
            "apc_amount",
            "Montant des APC",
            unit="€ HT",
            agg_sql="COALESCE(SUM(apc.amount), 0)::float8",
            join_sql=(
                "LEFT JOIN (SELECT ap.publication_id, SUM(ap.amount_eur_ht) AS amount "
                "FROM apc_payments ap "
                "WHERE ap.budget_structure_id = ANY(CAST(:measure_apc_root_ids AS int[])) "
                "GROUP BY ap.publication_id) apc ON apc.publication_id = g.publication_id"
            ),
        ),
    )
}


@dataclass(frozen=True, slots=True)
class Indicator:
    """Une mesure ventilée par la dimension `breakdown`, empilée dans chaque barre."""

    key: str
    label: str
    measure: str
    breakdown: str


INDICATORS: dict[str, Indicator] = {
    i.key: i
    for i in (
        Indicator("doc_type_grouped", "Productions", "publication_count", "doc_type_grouped"),
        Indicator("oa_access", "Open access", "publication_count", "oa_access"),
        Indicator("oa_voie", "Modèle OA", "publication_count", "oa_voie"),
        Indicator("license", "Licence", "publication_count", "license"),
        Indicator("citation_class", "Top citations", "publication_count", "citation_class"),
        Indicator("apc_amount", "Montant des APC", "apc_amount", "oa_voie"),
        Indicator("collaboration", "Collaborations", "publication_count", "collaboration"),
    )
}
"""L'ordre du registre est celui du sélecteur de l'interface."""

assert all(
    i.measure in MEASURES and i.breakdown in DIMENSIONS and not DIMENSIONS[i.breakdown].comparable
    for i in INDICATORS.values()
), (
    "un indicateur agrège une mesure du registre, ventilée par une dimension du registre non comparable"
)


def validate_pivot(measure: str, groups: Sequence[str]) -> tuple[Measure, list[Dimension]]:
    """Valide une requête de pivot contre le registre (liste blanche).

    Renvoie la mesure et les dimensions de groupement. Lève `ValidationError` (400) pour une clé inconnue ou un groupement répété : seul le vocabulaire déclaré atteint le constructeur SQL.
    """
    if measure not in MEASURES:
        raise ValidationError(f"Mesure inconnue : {measure!r}")
    dims: list[Dimension] = []
    seen: set[str] = set()
    for key in groups:
        if key not in DIMENSIONS:
            raise ValidationError(f"Dimension inconnue : {key!r}")
        if key in seen:
            raise ValidationError(f"Groupement répété : {key!r}")
        seen.add(key)
        dims.append(DIMENSIONS[key])
    return MEASURES[measure], dims


def validate_indicator(indicator: str, compare: str) -> tuple[str, list[str]]:
    """Résout un indicateur et son axe de comparaison facultatif en mesure et groupements du moteur.

    Lève `ValidationError` si l'indicateur est inconnu ou si `compare` nomme une dimension hors des dimensions comparables.
    """
    if indicator not in INDICATORS:
        raise ValidationError(f"Indicateur inconnu : {indicator!r}")
    ind = INDICATORS[indicator]
    if not compare:
        return ind.measure, [ind.breakdown]
    if compare not in DIMENSIONS or not DIMENSIONS[compare].comparable:
        raise ValidationError(f"Axe de comparaison inconnu : {compare!r}")
    return ind.measure, [ind.breakdown, compare]


def _order_by(dims: list[Dimension]) -> str:
    """Renvoie la clause de tri : dimensions ordinales d'abord (ordre croissant), puis mesure décroissante."""
    parts = [d.key for d in dims if d.ordinal]
    parts.append("value DESC NULLS LAST")
    return ", ".join(parts)


class StatsPivotQueries:
    _conn: Connection

    def pivot_schema(self) -> PivotSchemaResponse:
        return PivotSchemaResponse(
            dimensions=[
                PivotDimensionOut(
                    key=d.key,
                    label=d.label,
                    cardinality=d.cardinality,
                    ordinal=d.ordinal,
                    comparable=d.comparable,
                )
                for d in DIMENSIONS.values()
            ],
            indicators=[
                PivotIndicatorOut(
                    key=i.key,
                    label=i.label,
                    unit=MEASURES[i.measure].unit,
                    breakdown=i.breakdown,
                )
                for i in INDICATORS.values()
            ],
        )

    def indicator_pivot(
        self, *, indicator: str, compare: str, filters: PublicationFilters
    ) -> PivotResponse:
        """Exécute l'agrégation d'un indicateur, ventilé par sa dimension puis par `compare` si renseigné."""
        measure, groups = validate_indicator(indicator, compare)
        return self.pivot(measure=measure, groups=groups, filters=filters)

    def pivot(
        self, *, measure: str, groups: list[str], filters: PublicationFilters
    ) -> PivotResponse:
        """Exécute l'agrégation de `measure` ventilée selon `groups`, sous les filtres. Les clés sont validées contre le registre (`validate_pivot`) avant toute composition SQL."""
        m, dims = validate_pivot(measure, groups)
        context = filter_context(self._conn, filters)
        perimeter_structure_ids = context.perimeter_structure_ids
        where, binds = publication_filter_where(filters, context)
        joins = " ".join(dict.fromkeys(d.join_sql for d in dims if d.join_sql))
        restrictions = "".join(f" AND {d.where_sql}" for d in dims if d.where_sql)
        inner_select = ", ".join(
            [*[f"{d.group_sql} AS {d.key}" for d in dims], "p.id AS publication_id"]
        )
        inner = (
            f"SELECT DISTINCT {inner_select} FROM publications p "
            f"LEFT JOIN serials j ON j.id = p.serial_id {joins} "
            f"WHERE {where}{restrictions}"
        )
        keys = [d.key for d in dims]
        select = ", ".join([*keys, f"{m.agg_sql} AS value"])
        sql = f"SELECT {select} FROM ({inner}) g {m.join_sql}"
        if dims:
            sql += f" GROUP BY {', '.join(keys)} ORDER BY {_order_by(dims)}"

        institution_country = get_institution_country(self._conn)
        self._conn.execute(text("SET LOCAL jit = off"))
        rows = self._conn.execute(
            text(sql),
            {
                **binds,
                "measure_apc_root_ids": perimeter_structure_ids,
                "own_structure_ids": own_structure_ids(filters.lab_ids, perimeter_structure_ids),
                "collaboration_structure_ids": perimeter_structure_ids,
                "institution_country": institution_country,
                "non_international_countries": non_international_country_codes(institution_country),
            },
        ).all()
        return PivotResponse(
            measure=m.key,
            groups=[d.key for d in dims],
            rows=[dict(r._mapping) for r in rows],
        )
