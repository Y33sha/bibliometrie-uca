"""Fragments SQL partagés entre read models, rendus depuis les alias de la requête hôte."""

from domain.persons.identifiers import AttributionStatus
from domain.publications.relations import RelationType
from domain.structures.relations import StructureRelationType


def contributor_display_name(source_contribution: str = "sc") -> str:
    """Renvoie le nom de la contribution source aliasée `source_contribution`, tel que donné par la source : chaîne brute, ou « Prénom Nom » (`ContributorName.display`)."""
    return (
        f"coalesce({source_contribution}.raw_author_name,"
        f" concat_ws(' ', {source_contribution}.raw_first_name, {source_contribution}.raw_last_name))"
    )


def source_contribution_structure_ids(source_contribution: str = "sc") -> str:
    """Renvoie la sous-requête (`structure_id`) des structures atteintes par la contribution source aliasée `source_contribution`, chacune une fois.

    La vue matérialisée `source_contribution_structures` contient une ligne par indice (adresse, ROR, structure HAL) : une structure atteinte par deux indices y figure deux fois.
    """
    return (
        "SELECT DISTINCT scs.structure_id FROM source_contribution_structures scs"
        f" WHERE scs.source_contribution_id = {source_contribution}.id"
    )


def contribution_has_source(source: str, group: str = "a") -> str:
    """Renvoie la condition : la contribution aliasée `group` a une contribution source alignée dont l'enregistrement source est de `source`."""
    return (
        "EXISTS (SELECT 1 FROM aligned_source_contributions m_src"
        " JOIN source_records sr_src ON sr_src.id = m_src.source_record_id"
        f" WHERE m_src.contribution_id = {group}.id AND sr_src.source = '{source}')"
    )


def name_form_holder(form: str, person: str) -> str:
    """Renvoie la condition : la personne aliasée `person` détient la forme de nom aliasée `form` (forme non rejetée, personne non exclue)."""
    return f"{form}.status <> '{AttributionStatus.REJECTED.value}' AND {person}.exclusion IS NULL"


def other_name_form_holders(name_form: str, person_id: str) -> str:
    """Renvoie la sous-requête (`person_id`) des autres personnes détenant la forme de nom au sens de `name_form_holder`, `person_id` exclu.

    `name_form` et `person_id` sont des expressions SQL : paramètres (`:nf`) ou colonnes de la requête hôte.
    """
    return (
        "SELECT holder.person_id FROM person_name_forms holder"
        " JOIN persons holder_person ON holder_person.id = holder.person_id"
        f" WHERE holder.name_form = {name_form} AND holder.person_id <> {person_id}"
        f" AND {name_form_holder('holder', 'holder_person')}"
    )


def structure_option_label(structure: str = "s") -> str:
    """Renvoie le libellé de la structure aliasée `structure` dans une liste d'options : sigle, à défaut nom, suivi de « (fermée) » pour une structure fermée avant la date du jour."""
    return (
        f"(COALESCE({structure}.acronym, {structure}.name)"
        f" || CASE WHEN {structure}.end_date < current_date THEN ' (fermée)' ELSE '' END)"
    )


EFFECTIVE_HR_PERIODS = f"""(
    SELECT segment.id, segment.person_id, segment.unit_label,
           coalesce(integration.parent_id, segment.structure_id) AS structure_id,
           greatest(segment.start_date, integration.start_date) AS start_date,
           least(segment.end_date, integration.end_date) AS end_date
    FROM (
        SELECT * FROM (
            SELECT hp.id, hp.person_id, hp.unit_label, hp.structure_id, hp.start_date,
                   least(hp.end_date, s.end_date) AS end_date
            FROM hr_periods hp
            LEFT JOIN structures s ON s.id = hp.structure_id
            UNION ALL
            SELECT hp.id, hp.person_id, hp.unit_label, h.heir_id,
                   greatest(hp.start_date, closed.end_date + 1),
                   least(hp.end_date, heir.end_date)
            FROM hr_periods hp
            JOIN structure_heirs h ON h.structure_id = hp.structure_id
            LEFT JOIN structure_heirs previous
              ON previous.structure_id = h.structure_id AND previous.depth = h.depth - 1
            JOIN structures closed ON closed.id = coalesce(previous.heir_id, h.structure_id)
            JOIN structures heir ON heir.id = h.heir_id
            WHERE closed.end_date IS NOT NULL
        ) bounded
        WHERE bounded.start_date IS NULL OR bounded.end_date IS NULL
           OR bounded.start_date <= bounded.end_date
    ) segment
    LEFT JOIN structure_relations integration
      ON integration.child_id = segment.structure_id
     AND integration.relation_type = '{StructureRelationType.INTEGRATED.value}'
     AND daterange(integration.start_date, integration.end_date, '[]')
         && daterange(segment.start_date, segment.end_date, '[]')
)"""
"""Périodes de présence lues à travers les filiations et les intégrations, aux colonnes de `hr_periods`. Une période s'arrête à la fermeture de sa structure. Sa suite désigne les héritières successives (`structure_heirs`). Une période dans une structure intégrée désigne la structure qui l'intègre."""


def current_hr_period(period: str = "hp") -> str:
    """Renvoie la condition vraie quand la période de présence aliasée `period` couvre la date du jour. Une date absente est une borne ouverte."""
    return (
        f"({period}.start_date IS NULL OR {period}.start_date <= current_date)"
        f" AND ({period}.end_date IS NULL OR {period}.end_date >= current_date)"
    )


def current_unit(person: str = "p") -> str:
    """Renvoie la sous-requête du libellé de l'unité actuelle de la personne aliasée `person`, qui sert à départager des homonymes : structure reconnue d'abord, à défaut libellé de l'unité."""
    return f"""(
        SELECT coalesce(cu_s.acronym, cu_s.name, cu_hp.unit_label)
        FROM {EFFECTIVE_HR_PERIODS} cu_hp
        LEFT JOIN structures cu_s ON cu_s.id = cu_hp.structure_id
        WHERE cu_hp.person_id = {person}.id AND {current_hr_period("cu_hp")}
        ORDER BY cu_hp.structure_id IS NULL, cu_hp.start_date DESC NULLS LAST, cu_hp.unit_label
        LIMIT 1
    )"""


def current_laboratory_label(person: str = "p") -> str:
    """Renvoie la sous-requête du premier libellé, dans l'ordre alphabétique, des structures des périodes actuelles de la personne aliasée `person`. Sert au tri."""
    return f"""(
        SELECT min(coalesce(cl_s.acronym, cl_s.name))
        FROM {EFFECTIVE_HR_PERIODS} cl_hp
        JOIN structures cl_s ON cl_s.id = cl_hp.structure_id
        WHERE cl_hp.person_id = {person}.id AND {current_hr_period("cl_hp")}
    )"""


def retraction_doi(publication: str = "p") -> str:
    """Renvoie le DOI à consulter pour la rétractation de la publication aliasée `publication` : celui de son avis de rétractation (`has_retraction`), à défaut son propre DOI. NULL pour une publication non rétractée."""
    return (
        f"CASE WHEN {publication}.is_retracted THEN coalesce("
        "(SELECT min(r.target_doi) FROM publication_relations r"
        f" WHERE r.from_publication_id = {publication}.id"
        f" AND r.relation_type = '{RelationType.HAS_RETRACTION.value}'),"
        f" {publication}.doi) END"
    )
