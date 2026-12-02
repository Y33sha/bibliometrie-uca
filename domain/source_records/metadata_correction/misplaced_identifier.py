"""Identifiant cité par un enregistrement source qui désigne un autre document.

Un enregistrement source cite en rôle `secondary` l'identifiant d'une autre source : identifiant HAL, DOI, NNT. L'émetteur de cet identifiant est comparé à l'émetteur de l'identifiant propre de l'enregistrement source : l'enregistrement source lui-même, ou pour un agrégateur l'émetteur de son identifiant propre (`OWN_ISSUER_PRIORITY`). `IssuerRecord` décrit chacun des deux émetteurs.

Une paire est jugée quand ses titres sont éloignés, ou quand ses types suffisent : erratum face à un autre document, conteneur face à un contenu (`is_candidate`). Une même première page désigne le même document, sauf exceptions. Sinon, un seul signal de documents distincts suffit (`distinct_document_signals`) : l'enregistrement source perd l'identifiant cité (`IDENTIFIER_OF_ANOTHER_DOCUMENT`). Un enregistrement source qui perd le DOI d'un avis Crossref reçoit le DOI du document corrigé (`corrected_document_doi`).
"""

import re
from collections.abc import Collection
from dataclasses import dataclass
from difflib import SequenceMatcher
from enum import StrEnum

from domain.documents.doc_types import DocType
from domain.source_records.identifiers import SourceIdentifierType
from domain.sources.registry import Source

IDENTIFIER_OF_ANOTHER_DOCUMENT = "IDENTIFIANT_D_UN_AUTRE_DOCUMENT"
"""Règle de retrait d'un identifiant cité qui désigne un autre document, et d'ajout du DOI du document corrigé. Inscrite dans `source_record_identifiers.removed_by` et `added_by`."""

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


class DistinctDocumentSignal(StrEnum):
    """Signal de documents distincts entre deux émetteurs."""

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
    NOTICE = "notice"
    """Erratum ou avis de rétractation d'un seul côté."""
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
    corrected_doi: str | None = None
    """Pour un avis Crossref, DOI du document corrigé (`declared_corrected_doi`)."""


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
NOTICE_DOC_TYPES = frozenset({DocType.ERRATUM, DocType.RETRACTION})
"""Types d'un erratum ou d'un avis de rétractation."""
_NOTICE_TITLE = re.compile(
    r"^((author |publisher )?corrections?|erratum|corrigendum|addendum|retraction|expression of concern)\b"
)
"""Titre normalisé d'un erratum ou d'un avis de rétractation. Une archive ouverte dépose l'erratum sous un autre type."""

_DOI_ISSUERS = frozenset(ISSUER_SOURCES[SourceIdentifierType.DOI])

_CHAPTER_TITLE_MARKERS = re.compile(
    r"\b(chapitre|chapter|chap|ch|section|sec|partie|part|vol|tome|pp|p)\b"
)
"""Marqueurs de chapitre, retirés avant comparaison : une source saisit le numéro du chapitre (« chapitre 14 … »), une autre non."""

EQUAL_TITLES_MIN_RATIO = 0.95
"""Similarité minimale (`difflib.SequenceMatcher.ratio`) de deux titres égaux."""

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


_SHARED_TITLE_WORDS_MIN = 0.35
_TITLE_WORD_MIN_LENGTH = 3


def distant_titles(a: str | None, b: str | None) -> bool:
    """Vrai si moins de 35 % des mots du plus court des deux titres normalisés sont présents dans l'autre (`_SHARED_TITLE_WORDS_MIN`).

    Seuls comptent les mots de 3 lettres ou plus : les mots grammaticaux et les restes de formules mathématiques sont ignorés. Un titre sans mot retenu n'est éloigné d'aucun autre.
    """
    words_a = {w for w in (a or "").split() if len(w) >= _TITLE_WORD_MIN_LENGTH}
    words_b = {w for w in (b or "").split() if len(w) >= _TITLE_WORD_MIN_LENGTH}
    if not words_a or not words_b:
        return False
    return len(words_a & words_b) / min(len(words_a), len(words_b)) < _SHARED_TITLE_WORDS_MIN


def _comparable(title: str) -> bool:
    return bool(title) and title not in GENERIC_TITLES and not _DOI_TITLE.match(title)


def _clean_title(title: str) -> str:
    """Retire d'un titre normalisé les chiffres et les marqueurs de chapitre (`_CHAPTER_TITLE_MARKERS`)."""
    cleaned = _CHAPTER_TITLE_MARKERS.sub(" ", re.sub(r"\d+", " ", title))
    return re.sub(r"\s+", " ", cleaned).strip()


def same_title(a: str, b: str) -> bool:
    """Vrai pour deux titres normalisés égaux, ou l'un contenu dans l'autre (sous-titre tronqué), une fois nettoyés (`_clean_title`). L'égalité tolère les écarts d'espaces et les fautes de frappe (`EQUAL_TITLES_MIN_RATIO`)."""
    a, b = _clean_title(a), _clean_title(b)
    return bool(a and b) and (
        a in b or b in a or SequenceMatcher(None, a, b).ratio() >= EQUAL_TITLES_MIN_RATIO
    )


def _contains(container: str | None, content: str | None) -> bool:
    """Vrai pour un type conteneur face à un type contenu (`CONTENT_DOC_TYPES`, `BOOK_CONTENT_DOC_TYPES` face à un livre)."""
    if container == DocType.BOOK:
        return content in BOOK_CONTENT_DOC_TYPES
    return container in CONTAINER_DOC_TYPES and content in CONTENT_DOC_TYPES


def _container(cited: IssuerRecord, own: IssuerRecord) -> IssuerRecord | None:
    """Renvoie l'émetteur de type conteneur face à un émetteur de type contenu, ou `None`."""
    if _contains(cited.doc_type, own.doc_type):
        return cited
    if _contains(own.doc_type, cited.doc_type):
        return own
    return None


def _notice_pair(cited: IssuerRecord, own: IssuerRecord) -> bool:
    """Vrai pour un erratum ou un avis de rétractation face à un document d'un autre type, sans titre d'avis (`_NOTICE_TITLE`)."""
    if (cited.doc_type in NOTICE_DOC_TYPES) == (own.doc_type in NOTICE_DOC_TYPES):
        return False
    other = own if cited.doc_type in NOTICE_DOC_TYPES else cited
    return not any(_NOTICE_TITLE.match(t) for t in other.titles)


def is_candidate(cited: IssuerRecord, own: IssuerRecord) -> bool:
    """Vrai pour une paire à juger. Un émetteur sans titre, au titre réduit au DOI ou générique reste hors de la comparaison.

    Une paire est jugée quand chaque titre d'un émetteur est éloigné de chaque titre de l'autre (`distant_titles`). Elle l'est aussi quand ses types suffisent : un erratum ou un avis face à un autre document (`_notice_pair`) ; un conteneur face à un contenu, sauf titres égaux ou inclus l'un dans l'autre (`same_title`).
    """
    titles = (*cited.titles, *own.titles)
    if not cited.titles or not own.titles or not all(_comparable(t) for t in titles):
        return False
    if all(distant_titles(a, b) for a in cited.titles for b in own.titles):
        return True
    if _notice_pair(cited, own):
        return True
    return _container(cited, own) is not None and not any(
        same_title(a, b) for a in cited.titles for b in own.titles
    )


def _has_container_title(record: IssuerRecord) -> bool:
    return any(_CONTAINER_TITLE.match(t) for t in record.titles)


def _datacite_signals(record: IssuerRecord, other: IssuerRecord) -> list[DistinctDocumentSignal]:
    """Renvoie les signaux d'un émetteur DataCite face à l'émetteur d'en face : type non textuel, DOI des Classiques Garnier."""
    if record.source != Source.DATACITE:
        return []
    signals = []
    if record.raw_doc_type in NON_TEXT_DATACITE_TYPES and other.doc_type not in NON_TEXT_DOC_TYPES:
        signals.append(DistinctDocumentSignal.NON_TEXT_DATACITE_TYPE)
    if (part := _GARNIER_PART.match(record.source_id)) and other.pages:
        if not other.pages[0] <= int(part.group(1)) <= other.pages[1]:
            signals.append(DistinctDocumentSignal.GARNIER_PAGE)
    if _GARNIER_VOLUME.match(record.source_id) and other.doc_type == DocType.ARTICLE:
        signals.append(DistinctDocumentSignal.GARNIER_VOLUME)
    return signals


def distinct_document_signals(
    cited: IssuerRecord, own: IssuerRecord
) -> list[DistinctDocumentSignal]:
    """Renvoie les signaux de documents distincts des deux émetteurs d'une paire candidate. Vide pour un même document.

    Une même première page désigne le même document, sauf face à un titre de conteneur, sans auteur commun, ou face à un conteneur Crossref ou DataCite. Un dépôt HAL au DOI erroné recopie souvent la pagination de ce DOI.
    """
    signals: dict[DistinctDocumentSignal, None] = {}
    no_common_author = bool(
        cited.author_names and own.author_names and not cited.author_names & own.author_names
    )
    container = _container(cited, own)
    doi_container = container is not None and container.source in _DOI_ISSUERS
    if _has_container_title(cited) != _has_container_title(own):
        signals[DistinctDocumentSignal.CONTAINER_TITLE] = None
    elif (
        cited.pages
        and own.pages
        and cited.pages[0] == own.pages[0]
        and not no_common_author
        and not doi_container
    ):
        return []
    if (
        cited.pages
        and own.pages
        and (cited.pages[1] < own.pages[0] or own.pages[1] < cited.pages[0])
    ):
        signals[DistinctDocumentSignal.DISJOINT_PAGES] = None
    for record, other in ((cited, own), (own, cited)):
        signals.update(dict.fromkeys(_datacite_signals(record, other)))
    if container is not None:
        signals[DistinctDocumentSignal.CONTAINER_TYPE] = None
    if _notice_pair(cited, own):
        signals[DistinctDocumentSignal.NOTICE] = None
    if (cited.doc_type == DocType.PEER_REVIEW) != (own.doc_type == DocType.PEER_REVIEW):
        signals[DistinctDocumentSignal.PEER_REVIEW] = None
    if no_common_author:
        signals[DistinctDocumentSignal.NO_COMMON_AUTHOR] = None
    return list(signals)


def corrected_document_doi(
    cited: IssuerRecord, own: IssuerRecord, signals: Collection[DistinctDocumentSignal]
) -> str | None:
    """Renvoie le DOI du document corrigé, ajouté à l'enregistrement source qui perd le DOI d'un avis Crossref. Son titre est proche de celui de l'avis : c'est le document corrigé, déposé au DOI de l'avis. `None` sinon."""
    if (
        DistinctDocumentSignal.NOTICE not in signals
        or cited.source != Source.CROSSREF
        or cited.doc_type not in NOTICE_DOC_TYPES
        or all(distant_titles(a, b) for a in cited.titles for b in own.titles)
    ):
        return None
    return cited.corrected_doi
