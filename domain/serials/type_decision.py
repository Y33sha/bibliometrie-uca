"""Type d'une publication en série d'après ses indices : titre, type de sa source OpenAlex, types de ses documents, présence dans le DOAJ, volumes. Les indices s'appliquent dans l'ordre de `decide_serial_type`."""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from domain.serials.containers import (
    SerialDocument,
    holds_mostly_articles,
    holds_mostly_conference_publications,
    is_dated_event_without_issn,
    is_proceedings_title_without_issn,
)
from domain.serials.openalex_sources import serial_type_of_source
from domain.serials.serial import SerialType

MIN_PUBLICATIONS_FOR_CONFERENCE_MAJORITY = 3
"""Nombre de publications à partir duquel la majorité de publications de congrès type la revue."""


class TypeEvidence(StrEnum):
    """Indice qui décide le type d'une revue."""

    DATED_TITLE = "titre daté"
    PROCEEDINGS_TITLE = "titre d'actes"
    OPENALEX = "type OpenAlex"
    CONFERENCE_PUBLICATIONS = "publications de congrès"
    ARTICLES = "articles"
    DOAJ = "DOAJ"
    VOLUMES = "volumes"
    NONE = "aucun indice"


@dataclass(frozen=True, slots=True, kw_only=True)
class SerialFacts:
    """Indices du type d'une revue."""

    title: str
    has_issn: bool
    """La revue a un ISSN actif."""
    openalex_type: str | None
    """Type de sa source OpenAlex, dans le vocabulaire d'OpenAlex."""
    documents: Sequence[SerialDocument]
    in_doaj: bool
    volumes: Sequence[bool]
    """Pour chaque monographie de la revue : vrai si c'est un volume d'actes."""


def decide_serial_type(facts: SerialFacts) -> tuple[SerialType, TypeEvidence]:
    """Renvoie le type d'une revue et l'indice qui le décide. Dans l'ordre :

    1. titre d'actes ou titre daté, pour une revue sans ISSN : recueil d'actes ;
    2. type `journal` ou `conference` de la source OpenAlex ;
    3. majorité stricte de publications de congrès, sur `MIN_PUBLICATIONS_FOR_CONFERENCE_MAJORITY` publications au moins : recueil d'actes ;
    4. type `book series` de la source OpenAlex ;
    5. majorité stricte d'articles parmi les enregistrements sources : revue ;
    6. présence dans le DOAJ, qui répertorie seulement des revues : revue ;
    7. volumes d'une revue sans ISSN : recueil d'actes s'ils sont tous des volumes d'actes, collection d'ouvrages sinon ;
    8. à défaut, type inconnu.
    """
    if is_dated_event_without_issn(facts.title, has_issn=facts.has_issn):
        return SerialType.PROCEEDINGS, TypeEvidence.DATED_TITLE
    if is_proceedings_title_without_issn(facts.title, has_issn=facts.has_issn):
        return SerialType.PROCEEDINGS, TypeEvidence.PROCEEDINGS_TITLE
    openalex = serial_type_of_source(facts.openalex_type)
    if openalex in (SerialType.JOURNAL, SerialType.PROCEEDINGS):
        return openalex, TypeEvidence.OPENALEX
    if holds_mostly_conference_publications(
        facts.documents, min_publications=MIN_PUBLICATIONS_FOR_CONFERENCE_MAJORITY
    ):
        return SerialType.PROCEEDINGS, TypeEvidence.CONFERENCE_PUBLICATIONS
    if openalex is not None:
        return openalex, TypeEvidence.OPENALEX
    if holds_mostly_articles(facts.documents):
        return SerialType.JOURNAL, TypeEvidence.ARTICLES
    if facts.in_doaj:
        return SerialType.JOURNAL, TypeEvidence.DOAJ
    if not facts.has_issn and facts.volumes:
        if all(facts.volumes):
            return SerialType.PROCEEDINGS, TypeEvidence.VOLUMES
        return SerialType.BOOK_SERIES, TypeEvidence.VOLUMES
    return SerialType.UNKNOWN, TypeEvidence.NONE
