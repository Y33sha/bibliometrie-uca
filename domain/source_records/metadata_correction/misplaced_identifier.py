"""Identifiant cité par un enregistrement source qui désigne une autre œuvre.

Un enregistrement source cite en rôle `secondary` l'identifiant d'une autre source : identifiant HAL, DOI, NNT. L'émetteur de cet identifiant est comparé à l'émetteur de l'identifiant propre de l'enregistrement source : l'enregistrement source lui-même, ou pour un agrégateur l'émetteur de son identifiant propre (`OWN_ISSUER_PRIORITY`). `IssuerRecord` décrit chacun des deux émetteurs.

Seules les paires aux titres éloignés sont jugées (`is_candidate`). Une même première page désigne la même œuvre, sauf face à un titre de conteneur ou sans auteur commun. Sinon, un seul signal d'œuvres distinctes suffit (`distinct_work_signals`) : l'enregistrement source perd l'identifiant cité (`IDENTIFIER_OF_ANOTHER_WORK`).
"""

import re
from dataclasses import dataclass
from enum import StrEnum

from domain.documents.doc_types import DocType
from domain.source_records.identifiers import SourceIdentifierType
from domain.source_records.metadata_correction.shared_doi import distant_titles
from domain.sources.registry import Source

IDENTIFIER_OF_ANOTHER_WORK = "IDENTIFIANT_D_UNE_AUTRE_OEUVRE"
"""Motif du retrait d'un identifiant cité qui désigne une autre œuvre. Inscrit dans `source_record_identifiers.removed_by`."""

ISSUER_SOURCES: dict[SourceIdentifierType, tuple[Source, ...]] = {
    SourceIdentifierType.HAL_ID: (Source.HAL,),
    SourceIdentifierType.NNT: (Source.THESES,),
    SourceIdentifierType.DOI: (Source.CROSSREF, Source.DATACITE),
}
"""Sources émettrices de chaque type d'identifiant jugé. Pour un DOI, Crossref prime sur DataCite."""

OWN_ISSUER_PRIORITY: tuple[tuple[SourceIdentifierType, Source], ...] = (
    (SourceIdentifierType.DOI, Source.CROSSREF),
    (SourceIdentifierType.DOI, Source.DATACITE),
    (SourceIdentifierType.HAL_ID, Source.HAL),
    (SourceIdentifierType.NNT, Source.THESES),
)
"""Émetteur de l'identifiant propre d'un agrégateur, par ordre de priorité : son DOI, à défaut son identifiant HAL, à défaut son NNT."""

EXCLUDED_HOLDER_SOURCES = frozenset({Source.WOS})
"""Sources dont les identifiants cités restent hors de la règle."""


class DistinctWorkSignal(StrEnum):
    """Signal d'œuvres distinctes entre deux émetteurs."""

    CONTAINER_TITLE = "container_title"
    """Titre de conteneur d'un seul côté : rubrique de comptes rendus, dossier, recueil de résumés, actes, sommaire, pages liminaires."""
    DISJOINT_PAGES = "disjoint_pages"
    """Paginations sans page commune."""
    NON_TEXT_DATACITE_TYPE = "non_text_datacite_type"
    """Type de ressource DataCite non textuel face à un enregistrement source textuel."""
    GARNIER_PAGE = "garnier_page"
    """Première page lue dans le DOI d'une partie de volume des Classiques Garnier, hors de la pagination d'en face."""
    GARNIER_VOLUME = "garnier_volume"
    """Volume des Classiques Garnier face à un article."""
    CONTAINER_TYPE = "container_type"
    """Type conteneur (ouvrage, volume d'actes, numéro de revue) face à un type contenu."""
    PEER_REVIEW = "peer_review"
    """Rapport d'évaluation d'un seul côté."""
    NO_COMMON_AUTHOR = "no_common_author"
    """Aucun nom de famille d'auteur commun, avec des auteurs individuels des deux côtés."""


@dataclass(frozen=True, slots=True)
class IssuerRecord:
    """Enregistrement source émetteur d'un identifiant."""

    id: int
    source: str
    source_id: str
    titles: tuple[str, ...]
    """Titres normalisés : le titre, et pour une thèse ses titres de chaque langue."""
    doc_type: str | None = None
    raw_doc_type: str | None = None
    """Type brut. Pour DataCite, le type de ressource."""
    pages: tuple[int, int] | None = None
    """Première et dernière page (`page_span`)."""
    author_names: frozenset[str] = frozenset()
    """Noms de famille normalisés des contributions sources individuelles."""


_CONTAINER_TITLE = re.compile(
    r"^(comptes rendus( d ouvrages| de theses soutenues)?|analyses et comptes rendus|recensions|notes de lecture"
    r"|notes bibliographiques|revue critique|book reviews"
    r"|dossier\b.*|(book of )?abstracts\b.*|.*\bbook of abstracts\b.*|recueil des resumes\b.*|.*\brecueil des resumes"
    r"|proceedings of\b.*|actes du\b.*|sommaire|inhalt\b.*|table of contents|about this title\b.*)$"
)
"""Titre normalisé d'un conteneur."""

GENERIC_TITLES = frozenset({"oup accepted manuscript"})
"""Titres normalisés génériques, hors de la comparaison des titres."""

_DOI_TITLE = re.compile(r"^10 \d{4,9} ")
"""Titre normalisé réduit à un DOI."""

NON_TEXT_DATACITE_TYPES = frozenset(
    {
        "Audiovisual",
        "Dataset",
        "Event",
        "Image",
        "Instrument",
        "InteractiveResource",
        "Model",
        "Other",
        "PhysicalObject",
        "Service",
        "Software",
        "Sound",
        "StudyRegistration",
        "Workflow",
    }
)
"""Types de ressource DataCite non textuels."""

NON_TEXT_DOC_TYPES = frozenset(
    {DocType.VIDEO, DocType.DATASET, DocType.SOFTWARE, DocType.PHYSICAL_OBJECT, DocType.OTHER}
)
"""Types de document hors de la comparaison au type DataCite : non textuels, ou indéterminés (`other`)."""

CONTAINER_DOC_TYPES = frozenset({DocType.BOOK, DocType.PROCEEDINGS, DocType.JOURNAL_ISSUE})
CONTENT_DOC_TYPES = frozenset(
    {
        DocType.ARTICLE,
        DocType.BOOK_CHAPTER,
        DocType.BOOK_REVIEW,
        DocType.CONFERENCE_ABSTRACT,
        DocType.CONFERENCE_PAPER,
        DocType.DATA_PAPER,
        DocType.EDITORIAL,
        DocType.ERRATUM,
        DocType.LETTER,
        DocType.POSTER,
        DocType.REVIEW,
    }
)
BOOK_CONTENT_DOC_TYPES = CONTENT_DOC_TYPES | {DocType.OTHER, DocType.PREPRINT}
"""Types contenus face à un livre : un chapitre est souvent typé `other` ou `preprint`."""

_GARNIER_PART = re.compile(r"^10\.(?:15122|48611)/.*\.p\.(\d+)$")
"""DOI d'une partie de volume des Classiques Garnier : le suffixe donne sa première page."""
_GARNIER_VOLUME = re.compile(r"^10\.(?:15122|48611)/isbn\.[\d-]+$")
"""DOI d'un volume des Classiques Garnier."""


def page_span(first_page: str | None, last_page: str | None) -> tuple[int, int] | None:
    """Renvoie la première et la dernière page numériques d'une pagination. Une pagination réduite à un nombre (nombre de pages, numéro d'article), nulle ou inversée donne `None`."""
    try:
        first, last = int(first_page or ""), int(last_page or "")
    except ValueError:
        return None
    return (first, last) if 0 < first <= last else None


def _comparable(title: str) -> bool:
    return bool(title) and title not in GENERIC_TITLES and not _DOI_TITLE.match(title)


def is_candidate(cited: IssuerRecord, own: IssuerRecord) -> bool:
    """Vrai quand chaque titre d'un émetteur est éloigné de chaque titre de l'autre (`distant_titles`). Un émetteur sans titre, au titre réduit au DOI ou générique reste hors de la comparaison."""
    titles = (*cited.titles, *own.titles)
    if not cited.titles or not own.titles or not all(_comparable(t) for t in titles):
        return False
    return all(distant_titles(a, b) for a in cited.titles for b in own.titles)


def _has_container_title(record: IssuerRecord) -> bool:
    return any(_CONTAINER_TITLE.match(t) for t in record.titles)


def _contains(container: str | None, content: str | None) -> bool:
    """Vrai pour un type conteneur face à un type contenu (`CONTENT_DOC_TYPES`, `BOOK_CONTENT_DOC_TYPES` face à un livre)."""
    if container == DocType.BOOK:
        return content in BOOK_CONTENT_DOC_TYPES
    return container in CONTAINER_DOC_TYPES and content in CONTENT_DOC_TYPES


def _datacite_signals(record: IssuerRecord, other: IssuerRecord) -> list[DistinctWorkSignal]:
    """Renvoie les signaux d'un émetteur DataCite face à l'émetteur d'en face : type non textuel, DOI des Classiques Garnier."""
    if record.source != Source.DATACITE:
        return []
    signals = []
    if record.raw_doc_type in NON_TEXT_DATACITE_TYPES and other.doc_type not in NON_TEXT_DOC_TYPES:
        signals.append(DistinctWorkSignal.NON_TEXT_DATACITE_TYPE)
    if (part := _GARNIER_PART.match(record.source_id)) and other.pages:
        if not other.pages[0] <= int(part.group(1)) <= other.pages[1]:
            signals.append(DistinctWorkSignal.GARNIER_PAGE)
    if _GARNIER_VOLUME.match(record.source_id) and other.doc_type == DocType.ARTICLE:
        signals.append(DistinctWorkSignal.GARNIER_VOLUME)
    return signals


def distinct_work_signals(cited: IssuerRecord, own: IssuerRecord) -> list[DistinctWorkSignal]:
    """Renvoie les signaux d'œuvres distinctes des deux émetteurs d'une paire candidate. Vide pour une même œuvre.

    Une même première page désigne la même œuvre, sauf face à un titre de conteneur ou sans auteur commun. Un dépôt HAL au DOI erroné recopie souvent la pagination de ce DOI.
    """
    signals: dict[DistinctWorkSignal, None] = {}
    no_common_author = bool(
        cited.author_names and own.author_names and not cited.author_names & own.author_names
    )
    if _has_container_title(cited) != _has_container_title(own):
        signals[DistinctWorkSignal.CONTAINER_TITLE] = None
    elif cited.pages and own.pages and cited.pages[0] == own.pages[0] and not no_common_author:
        return []
    if (
        cited.pages
        and own.pages
        and (cited.pages[1] < own.pages[0] or own.pages[1] < cited.pages[0])
    ):
        signals[DistinctWorkSignal.DISJOINT_PAGES] = None
    for record, other in ((cited, own), (own, cited)):
        signals.update(dict.fromkeys(_datacite_signals(record, other)))
    types = (cited.doc_type, own.doc_type)
    if any(_contains(a, b) for a, b in (types, types[::-1])):
        signals[DistinctWorkSignal.CONTAINER_TYPE] = None
    if (cited.doc_type == DocType.PEER_REVIEW) != (own.doc_type == DocType.PEER_REVIEW):
        signals[DistinctWorkSignal.PEER_REVIEW] = None
    if no_common_author:
        signals[DistinctWorkSignal.NO_COMMON_AUTHOR] = None
    return list(signals)
