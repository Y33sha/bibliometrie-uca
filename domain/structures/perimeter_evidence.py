"""Indices d'appartenance au périmètre d'une contribution source ou d'une publication."""

from enum import StrEnum


class PerimeterEvidence(StrEnum):
    """Indice qui fait entrer une contribution source ou une publication dans le périmètre. Reflet du type PostgreSQL `perimeter_evidence`."""

    ADDRESS = "address"
    """Une adresse de la contribution source est rattachée à une structure du périmètre."""
    HR_RECORD = "hr_record"
    """La contribution source contient l'identifiant fort d'une personne qui a une fiche RH, et la publication paraît pendant son contrat."""
    HAL_STRUCTURE = "hal_structure"
    """Une structure HAL directe de la contribution source, ou un de ses parents HAL, correspond à une structure du périmètre."""
    ROR = "ror"
    """La contribution source, sans adresse, a le ROR d'une structure du périmètre."""
    THESIS_INSTITUTION = "thesis_institution"
    """Indice d'une publication : la thèse est soutenue dans un établissement du périmètre (PPN de l'établissement de soutenance parmi les `api_ids.theses`)."""
    THESIS_PARTNER = "thesis_partner"
    """Un laboratoire partenaire de la thèse, reconnu par son PPN IdRef, est une structure du périmètre. Rattache la contribution source du doctorant."""
    PATENT_APPLICANT = "patent_applicant"
    """Un déposant de la famille de brevets, reconnu par la forme de comparaison de son nom parmi les graphies de `api_ids.ops`, est une structure du périmètre. Rattache toutes les contributions sources de la famille."""
    ADDRESS_LIST = "address_list"
    """Une adresse de l'enregistrement source, sans attribution à un auteur, est rattachée à une structure du périmètre : adresse concaténée, ou adresse brute d'un enregistrement source qui donne ses adresses à tous ses auteurs (`addresses_given_to_all_authors`), quand ses adresses du périmètre sont minoritaires."""


DOCUMENT_EVIDENCE: frozenset[PerimeterEvidence] = frozenset(
    {
        PerimeterEvidence.THESIS_INSTITUTION,
        PerimeterEvidence.PATENT_APPLICANT,
        PerimeterEvidence.ADDRESS_LIST,
    }
)
"""Indices d'appartenance au périmètre liés au document : thèse soutenue ou brevet déposé par une structure du périmètre, adresse sans attribution à un auteur. Les autres indices sont liés à une contribution. Un indice lié au document va à toutes les contributions sources de l'enregistrement source, quel que soit leur rôle. La publication entre dans le périmètre, même sans contribution rattachée à une personne."""

PUBLICATION_ONLY_EVIDENCE: frozenset[PerimeterEvidence] = frozenset(
    {PerimeterEvidence.ADDRESS_LIST}
)
"""Indices liés au document qui vont à la publication seule. Les contributions et les structures des auteurs les écartent."""

AFFILIATION_EVIDENCE: frozenset[PerimeterEvidence] = frozenset(
    {PerimeterEvidence.ADDRESS, PerimeterEvidence.ROR}
)
"""Indices tirés de l'affiliation donnée par la source à l'auteur. Dans une contribution qui a une contribution source dans l'enregistrement OpenAlex éditeur, au DOI de la publication, ces indices des autres enregistrements OpenAlex sont écartés : prépublications et dépôts."""
