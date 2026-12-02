"""Correction du type de document par table de règles, pour un enregistrement source comme pour une publication.

Une règle est un membre de `MetadataCorrectionRule` et son entrée dans `_RULES`. La première règle de `_RULES` qui s'applique aux faits l'emporte. Un fait inconnu vaut `None`, et les conditions qui le lisent sont fausses. Une publication connaît seulement les faits de `MetadataForCorrection.for_publication`.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from functools import cache
from typing import NamedTuple

from domain.documents.doc_types import DocType
from domain.platforms.registry import preprint_servers_of_doi
from domain.publishers.publisher import PublisherType
from domain.serials.serial import SerialType
from domain.source_records.identifiers import SourceIdentifier, SourceIdentifierType
from domain.source_records.notices import notice_doc_type, wos_corrected_article


@dataclass(frozen=True, slots=True)
class MetadataForCorrection:
    """Faits lus par les règles de correction, pour un enregistrement source ou une publication."""

    title: str
    title_normalized: str
    """Forme de comparaison du titre (`normalize_text`)."""
    doc_type: str | None
    serial_id: int | None
    dois: frozenset[str] = frozenset()
    """DOI propres actifs d'un enregistrement source (`own_dois`), DOI d'une publication."""
    serial_type: str | None = None
    serial_title: str | None = None
    urls: list[str] | None = None
    self_declared_preprint: bool | None = None
    """L'enregistrement source déclare la relation Crossref `is-preprint-of` : il est le preprint d'un autre document."""
    declares_conference: bool | None = None
    """L'enregistrement source nomme son congrès (Crossref `event`, ou `assertion` Springer)."""
    registrant_publisher_types: frozenset[str] = frozenset()
    """Types des éditeurs qui ont déposé le préfixe de l'un des `dois` (`doi_prefixes`)."""
    in_proceedings_volume: bool | None = None
    """La monographie de l'enregistrement source est un volume d'actes (`monographs.proceedings`)."""
    group_title: str | None = None
    """Forme de présentation d'un `posted-content` Crossref (`oral`, `pico`, `display`)."""
    source: str | None = None
    author_count: int | None = None
    """`source_records.author_count` : contributions sources d'auteur non collectives."""
    crossref_update_types: list[str] | None = None
    """Types des mises à jour déclarées par l'enregistrement source vers un autre document (Crossref `update-to`)."""

    @classmethod
    def for_publication(
        cls,
        *,
        title: str,
        title_normalized: str,
        doc_type: str | None,
        doi: str | None,
        serial_id: int | None,
        serial_type: str | None,
        serial_title: str | None,
    ) -> MetadataForCorrection:
        """Construit les faits d'une publication : les champs arbitrés par l'agrégation, le type et le titre de sa revue."""
        return cls(
            title=title,
            title_normalized=title_normalized,
            doc_type=doc_type,
            dois=frozenset({doi} if doi else ()),
            serial_id=serial_id,
            serial_type=serial_type,
            serial_title=serial_title,
        )


class MetadataCorrectionRule(StrEnum):
    """Règle de correction, nommée `ENTRÉE_CONDITION_TO_SORTIE`. Sa valeur s'enregistre dans `corrections.<champ>.corrected_by`, de `source_records` comme de `publications`."""

    THESES_FR_URL_TO_THESIS = "THESES_FR_URL_TO_THESIS"
    DUMAS_URL_TO_MEMOIR = "DUMAS_URL_TO_MEMOIR"
    THESIS_WITH_SERIAL_TO_ARTICLE = "THESIS_WITH_SERIAL_TO_ARTICLE"
    SERIAL_TYPE_MEDIA_TO_MEDIA = "SERIAL_TYPE_MEDIA_TO_MEDIA"
    SERIAL_TITLE_ABSTRACTS_TO_CONFERENCE_ABSTRACT = "SERIAL_TITLE_ABSTRACTS_TO_CONFERENCE_ABSTRACT"
    SERIAL_TYPE_JOURNAL_CONFERENCE_TO_CONFERENCE_ABSTRACT = (
        "SERIAL_TYPE_JOURNAL_CONFERENCE_TO_CONFERENCE_ABSTRACT"
    )
    SERIAL_TYPE_PROCEEDINGS_TO_CONFERENCE_PAPER = "SERIAL_TYPE_PROCEEDINGS_TO_CONFERENCE_PAPER"
    CONFERENCE_DECLARED_TO_CONFERENCE_PAPER = "CONFERENCE_DECLARED_TO_CONFERENCE_PAPER"
    PROCEEDINGS_VOLUME_TO_CONFERENCE_PAPER = "PROCEEDINGS_VOLUME_TO_CONFERENCE_PAPER"
    PRESENTATION_ORAL_TO_CONFERENCE = "PRESENTATION_ORAL_TO_CONFERENCE"
    PRESENTATION_DISPLAY_TO_POSTER = "PRESENTATION_DISPLAY_TO_POSTER"
    DOI_REGISTRANT_MEDIA_TO_MEDIA = "DOI_REGISTRANT_MEDIA_TO_MEDIA"
    DOI_ISBN_CHAPTER_TO_BOOK_CHAPTER = "DOI_ISBN_CHAPTER_TO_BOOK_CHAPTER"
    CROSSREF_AUTHORLESS_VOLUME_TITLE_TO_PROCEEDINGS = (
        "CROSSREF_AUTHORLESS_VOLUME_TITLE_TO_PROCEEDINGS"
    )
    CROSSREF_VOLUME_TITLE_PREFIX_TO_PROCEEDINGS = "CROSSREF_VOLUME_TITLE_PREFIX_TO_PROCEEDINGS"
    DOI_PREPRINT_SERVER_TO_PREPRINT = "DOI_PREPRINT_SERVER_TO_PREPRINT"
    PREPRINT_RELATION_TO_PREPRINT = "PREPRINT_RELATION_TO_PREPRINT"
    TITLE_MEDIA_PREFIX_TO_MEDIA = "TITLE_MEDIA_PREFIX_TO_MEDIA"
    TITLE_SUPPLEMENTARY_CONTENT_TO_DATASET = "TITLE_SUPPLEMENTARY_CONTENT_TO_DATASET"
    TITLE_ERRATUM_PREFIX_TO_ERRATUM = "TITLE_ERRATUM_PREFIX_TO_ERRATUM"
    TITLE_RETRACTION_PREFIX_TO_RETRACTION = "TITLE_RETRACTION_PREFIX_TO_RETRACTION"
    CROSSREF_RETRACTION_UPDATE_TO_RETRACTION = "CROSSREF_RETRACTION_UPDATE_TO_RETRACTION"
    CROSSREF_CORRECTION_UPDATE_TO_ERRATUM = "CROSSREF_CORRECTION_UPDATE_TO_ERRATUM"
    WOS_REFERENCE_TITLE_TO_ERRATUM = "WOS_REFERENCE_TITLE_TO_ERRATUM"
    RETRACTED_TITLE_TO_ARTICLE = "RETRACTED_TITLE_TO_ARTICLE"
    NOTICE_DOI_TO_NOTICE_TYPE = "NOTICE_DOI_TO_NOTICE_TYPE"
    TITLE_EDITORIAL_PREFIX_TO_EDITORIAL = "TITLE_EDITORIAL_PREFIX_TO_EDITORIAL"
    TITLE_LETTER_PREFIX_TO_LETTER = "TITLE_LETTER_PREFIX_TO_LETTER"
    TITLE_SYSTEMATIC_REVIEW_TO_REVIEW = "TITLE_SYSTEMATIC_REVIEW_TO_REVIEW"
    TITLE_ISBN_TO_BOOK_REVIEW = "TITLE_ISBN_TO_BOOK_REVIEW"
    TITLE_YEAR_PAGES_END_TO_BOOK_REVIEW = "TITLE_YEAR_PAGES_END_TO_BOOK_REVIEW"
    TITLE_RECENSION_TO_BOOK_REVIEW = "TITLE_RECENSION_TO_BOOK_REVIEW"
    SERIAL_TYPE_DATA_JOURNAL_TO_DATA_PAPER = "SERIAL_TYPE_DATA_JOURNAL_TO_DATA_PAPER"
    DOI_FIGSHARE_COLLECTION_TO_DATASET = "DOI_FIGSHARE_COLLECTION_TO_DATASET"
    SCANR_FROM_HAL_TO_HAL_TYPE = "SCANR_FROM_HAL_TO_HAL_TYPE"
    HAL_DEPOSIT_MISSING_TO_REMOVED = "HAL_DEPOSIT_MISSING_TO_REMOVED"
    UNRESOLVED_DOI_TO_NULL = "UNRESOLVED_DOI_TO_NULL"
    """DOI inconnu de doi.org (`dois.registered`), de rôle autre que `related` : retiré."""


class Correction(NamedTuple):
    """Type de document corrigé, et règle qui le produit."""

    value: str
    rule: MetadataCorrectionRule


_MEDIA_TITLE_PREFIXES = ("interview", "reportage", "podcast")
"""Débuts de titre normalisé d'une intervention dans les médias."""

_SUPPLEMENTARY_CONTENT_TITLE_PREFIXES = (
    "additional file",
    "supplementary material",
    "supplementary data",
    "supplementary information",
    "supplementary file",  # couvre "file" et "files"
    "supplementary dataset",  # couvre "dataset" et "datasets"
    "supplementary video",
    "supplementary movie",
    "supporting video",
    "supporting movie",
    "data from",
)
"""Débuts de titre normalisé d'un contenu supplémentaire. « Supplementary roles of X » est un article."""

_ERRATUM_TITLE_PREFIXES = (
    DocType.ERRATUM,
    "errata",
    "corrigendum",
    "author correction",
    "publisher correction",
)
"""Débuts de titre normalisé d'un erratum."""

_ERRATUM_TITLE_PATTERN = re.compile(
    r"^\s*(?:withdrawn\s*:\s*)?(?:"
    r"(?:(?:author|publisher)\s+)?(?:corrections?|erratum|errata|corrigendum|addendum)\s*(?:to\b|(?:(?:for|of)\s*)?[:“\"‘'«])"
    r"|corrections?\s+for\s+[^,:]+\bet\s+al\b"
    r"|publisher['’]s\s+note\s*:"
    r"|corrections?\s*$"
    r"|department\s+of\s+error\b"
    r")",
    re.IGNORECASE,
)
"""Titre brut d'un erratum, avec ou sans « WITHDRAWN: » devant : « Correction: … », « Publisher Erratum: … », « Correction(s) to … », « Correction for X et al. », « Publisher's note: … », « Correction » seul, « Department of Error » (The Lancet). Hors « to », un deux-points ou un guillemet suit le mot : « Correction of hallux valgus » est un article."""

_RETRACTION_TITLE_PREFIXES = ("retraction notice", "retraction note")
"""Débuts de titre normalisé d'un avis de rétractation. « Retraction of consent in clinical trials » est un article."""

_RETRACTION_TITLE_PATTERN = re.compile(
    r"^\s*retraction(?:\s+(?:notice|note))?(?:\s+(?:to|of|for))?\s*[:“\"‘'«]", re.IGNORECASE
)
"""Titre brut d'un avis de rétractation : « RETRACTION: … » (WoS), « Retraction Note to: … »."""

_RETRACTED_TITLE_PATTERN = re.compile(
    r"^\s*(?:retracted(?:\s+article)?|withdrawn)\s*:", re.IGNORECASE
)
"""Titre brut d'un article rétracté ou retiré sur place : « RETRACTED: … », « WITHDRAWN: … »."""

_EDITORIAL_PREFIX_PATTERN = re.compile(r"^\s*editorial\s*:", re.IGNORECASE)
"""« Editorial: <titre> » (Frontiers). Le deux-points écarte « Editorial Board » ; `normalize_text` l'efface, d'où un motif sur le titre brut."""
_LETTER_PREFIX_PATTERN = re.compile(r"^\s*letter\s*:", re.IGNORECASE)
"""« Letter: <titre> » (courrier à l'éditeur, research letter)."""
_SYSTEMATIC_REVIEW_PATTERN = re.compile(r"(^|:\s*)(a\s+)?systematic reviews?\b", re.IGNORECASE)
"""« Systematic review » en tête de titre ou de sous-titre. Au fil du titre (« …cohort, and a systematic review »), la mention désigne une étude primaire."""

_ISBN_PATTERN = re.compile(r"\bisbn\b|\b97[89][-\s0-9]{10,17}\b", re.IGNORECASE)
"""Recension d'ouvrage : mention « ISBN », ou ISBN-13, dans le titre brut."""
_YEAR_PAGES_END_PATTERN = re.compile(
    r"(19|20)\d{2}[\s,.]+\d{1,4}\s*(pp|pages?|p)\.?\s*$", re.IGNORECASE
)
"""Recension d'ouvrage : titre terminé par « AAAA, N p. », référence de l'ouvrage saisie dans le titre (HAL). Moins sûr que l'ISBN."""
_RECENSION_TITLE_PATTERN = re.compile(r"^\s*(recension|comptes?\s+rendus?\s*:)", re.IGNORECASE)
"""Recension d'ouvrage : titre commençant par « Recension » ou « Compte(s) rendu(s) : ». Le deux-points écarte les rapports (« Compte rendu de mission : … »)."""

_VOLUME_TITLE_PATTERN = re.compile(
    r"\b(proceedings|abstracts?|congress|congrès|congres|meeting|symposium|conference|colloque"
    r"|communications\s+affich[ée]es|poster\s+presentations|posters)\b",
    re.IGNORECASE,
)
"""Vocabulaire d'un volume d'actes ou d'un recueil de résumés, n'importe où dans le titre. Seul, il désigne aussi des articles (discours présidentiel, introduction éditoriale) : la règle qui le lit exige un enregistrement source sans auteur."""
_VOLUME_TITLE_PREFIX_PATTERN = re.compile(
    r"^\s*(proceedings|abstracts|book\s+of\s+abstracts|abstract\s+book)\b", re.IGNORECASE
)
"""Début de titre d'un volume. « Abstract » au singulier en est exclu : « Abstract 4007: … » est un résumé isolé."""
_ABSTRACTS_SERIAL_TITLE_PATTERN = re.compile(r"\babstracts?\b", re.IGNORECASE)
"""Titre de revue ou de collection d'un recueil de résumés : « Goldschmidt Abstracts », « Abstracts with programs »."""

_ISBN_CHAPTER_DOI_PATTERN = re.compile(r"/97[89](?:-?\d){10}\.ch\d{1,3}$")
"""DOI de chapitre : ISBN-13 de l'ouvrage, puis `.ch` et le numéro du chapitre (`10.1002/9781119507284.ch1`, `10.4018/978-1-5225-3168-5.ch007`)."""

_THESIS_REGISTRY_DOI_PREFIXES = ("10.70675",)
"""Préfixes DOI des registres de thèses, dont le DOI est celui de la thèse elle-même : `10.70675` (ABES). Les thèses des archives institutionnelles ont des préfixes variés, absents de la liste."""


def _url_contains(facts: MetadataForCorrection, part: str) -> bool:
    return any(part in url for url in facts.urls or ())


def _doi_contains(facts: MetadataForCorrection, part: str) -> bool:
    return any(part in doi for doi in facts.dois)


def _title_starts_with(facts: MetadataForCorrection, prefixes: tuple[str, ...]) -> bool:
    return bool(facts.title) and facts.title_normalized.startswith(prefixes)


def _title_matches(facts: MetadataForCorrection, pattern: re.Pattern[str]) -> bool:
    return bool(facts.title and pattern.search(facts.title))


def _doi_prefix_outside(facts: MetadataForCorrection, prefixes: tuple[str, ...]) -> bool:
    """Vrai si un des DOI a un préfixe hors de `prefixes`."""
    return any(doi.split("/", 1)[0] not in prefixes for doi in facts.dois)


def _preprint_server_dois(facts: MetadataForCorrection) -> bool:
    """Vrai si les DOI, un au moins, sont tous des DOI de serveur de preprints."""
    return bool(facts.dois) and all(preprint_servers_of_doi(doi) for doi in facts.dois)


def _group_title_in(facts: MetadataForCorrection, values: frozenset[str]) -> bool:
    return (facts.group_title or "").lower() in values


class _Rule(NamedTuple):
    """Règle de correction du type de document."""

    doc_types: frozenset[str] | None
    """Types de document que la règle corrige, `None` pour tous, type absent compris."""
    applies: Callable[[MetadataForCorrection], bool]
    """Condition sur les faits, hors type de document."""
    corrected_to: DocType


_ARTICLE_OR_OTHER = frozenset({DocType.ARTICLE, DocType.OTHER})
"""Types qu'une règle de titre peut corriger."""

_NOTICE_CANDIDATE_TYPES = frozenset(
    {
        DocType.ARTICLE,
        DocType.PREPRINT,
        DocType.REVIEW,
        DocType.CONFERENCE_PAPER,
        DocType.DATA_PAPER,
        DocType.LETTER,
        DocType.BOOK_CHAPTER,
        DocType.BOOK_REVIEW,
        DocType.OTHER,
    }
)
"""Types qu'une règle d'erratum ou d'avis de rétractation peut corriger. HAL type parfois `book_review` le dépôt d'une correction."""


_RULES: dict[MetadataCorrectionRule, _Rule] = {
    # theses.fr fait autorité sur les thèses françaises. Un enregistrement source theses.fr rattaché à une revue relève de `THESIS_WITH_SERIAL_TO_ARTICLE`.
    MetadataCorrectionRule.THESES_FR_URL_TO_THESIS: _Rule(
        None,
        lambda f: _url_contains(f, "theses.fr/") and f.serial_id is None,
        DocType.THESIS,
    ),
    # DUMAS héberge des mémoires et des thèses d'exercice. Seul l'enregistrement source HAL distingue la thèse d'exercice, par le diplôme : elle garde son type. Même exception que theses.fr pour un enregistrement source rattaché à une revue.
    MetadataCorrectionRule.DUMAS_URL_TO_MEMOIR: _Rule(
        None,
        lambda f: (
            _url_contains(f, "dumas.ccsd")
            and f.serial_id is None
            and f.doc_type != DocType.PRACTICE_THESIS
        ),
        DocType.MEMOIR,
    ),
    # Thèse ou mémoire rattaché à une revue, avec un DOI d'éditeur : c'est l'article publié, que OpenAlex ou ScanR confondent avec la thèse.
    # Avec un DOI de registre de thèses, ou sans DOI, le type reste thèse. L'article perd ses identifiants de thèse (`is_dissertation_identifier`).
    MetadataCorrectionRule.THESIS_WITH_SERIAL_TO_ARTICLE: _Rule(
        frozenset(
            {DocType.THESIS, DocType.ONGOING_THESIS, DocType.PRACTICE_THESIS, DocType.MEMOIR}
        ),
        lambda f: f.serial_id is not None and _doi_prefix_outside(f, _THESIS_REGISTRY_DOI_PREFIXES),
        DocType.ARTICLE,
    ),
    # Revue typée `media` à la main ⇒ `media`, quel que soit le `doc_type`.
    MetadataCorrectionRule.SERIAL_TYPE_MEDIA_TO_MEDIA: _Rule(
        None, lambda f: f.serial_type == SerialType.MEDIA, DocType.MEDIA
    ),
    # DOI déposé par un éditeur de presse ⇒ `media`, quel que soit le `doc_type`. The Conversation dépose ses articles sans titre de revue.
    MetadataCorrectionRule.DOI_REGISTRANT_MEDIA_TO_MEDIA: _Rule(
        None, lambda f: PublisherType.MEDIA in f.registrant_publisher_types, DocType.MEDIA
    ),
    # DOI de chapitre + doc_type `other` ⇒ `book_chapter`. Crossref, OpenAlex et ScanR typent `other` les chapitres de Wiley. Évaluée avant les règles de titre de volume.
    MetadataCorrectionRule.DOI_ISBN_CHAPTER_TO_BOOK_CHAPTER: _Rule(
        frozenset({DocType.OTHER}),
        lambda f: any(_ISBN_CHAPTER_DOI_PATTERN.search(doi) for doi in f.dois),
        DocType.BOOK_CHAPTER,
    ),
    # Enregistrement source Crossref sans auteur dont le titre nomme un volume d'actes ou un recueil de résumés ⇒ `proceedings`.
    MetadataCorrectionRule.CROSSREF_AUTHORLESS_VOLUME_TITLE_TO_PROCEEDINGS: _Rule(
        frozenset({DocType.ARTICLE, DocType.CONFERENCE_PAPER, DocType.OTHER}),
        lambda f: (
            f.source == "crossref"
            and f.author_count == 0
            and _title_matches(f, _VOLUME_TITLE_PATTERN)
        ),
        DocType.PROCEEDINGS,
    ),
    # Enregistrement source Crossref dont le titre commence par un mot de volume ⇒ `proceedings`, quel que soit son nombre d'auteurs.
    MetadataCorrectionRule.CROSSREF_VOLUME_TITLE_PREFIX_TO_PROCEEDINGS: _Rule(
        frozenset({DocType.ARTICLE, DocType.CONFERENCE_PAPER, DocType.OTHER}),
        lambda f: f.source == "crossref" and _title_matches(f, _VOLUME_TITLE_PREFIX_PATTERN),
        DocType.PROCEEDINGS,
    ),
    # Article, conference paper ou communication d'une revue ou d'une collection de résumés ⇒ `conference_abstract`. Évaluée avant la règle des revues d'actes : « Goldschmidt Abstracts » est une revue d'actes.
    MetadataCorrectionRule.SERIAL_TITLE_ABSTRACTS_TO_CONFERENCE_ABSTRACT: _Rule(
        frozenset({DocType.ARTICLE, DocType.CONFERENCE_PAPER, DocType.CONFERENCE}),
        lambda f: bool(f.serial_title and _ABSTRACTS_SERIAL_TITLE_PATTERN.search(f.serial_title)),
        DocType.CONFERENCE_ABSTRACT,
    ),
    # Communication rattachée à une revue ⇒ `conference_abstract`. La revue publie son résumé.
    MetadataCorrectionRule.SERIAL_TYPE_JOURNAL_CONFERENCE_TO_CONFERENCE_ABSTRACT: _Rule(
        frozenset({DocType.CONFERENCE}),
        lambda f: f.serial_type == SerialType.JOURNAL,
        DocType.CONFERENCE_ABSTRACT,
    ),
    # Article ou chapitre d'une revue d'actes ⇒ `conference_paper`. Un `book` peut être un volume entier d'actes.
    MetadataCorrectionRule.SERIAL_TYPE_PROCEEDINGS_TO_CONFERENCE_PAPER: _Rule(
        frozenset({DocType.ARTICLE, DocType.BOOK_CHAPTER}),
        lambda f: f.serial_type == SerialType.PROCEEDINGS,
        DocType.CONFERENCE_PAPER,
    ),
    # Article ou chapitre d'un volume d'actes (sa monographie) ⇒ `conference_paper`.
    MetadataCorrectionRule.PROCEEDINGS_VOLUME_TO_CONFERENCE_PAPER: _Rule(
        frozenset({DocType.ARTICLE, DocType.BOOK_CHAPTER}),
        lambda f: bool(f.in_proceedings_volume),
        DocType.CONFERENCE_PAPER,
    ),
    # Contenu déposé sans sous-type `preprint`, présenté oralement (`oral`, `pico`) ⇒ `conference`. Copernicus dépose ainsi les résumés de ses réunions (assemblée générale de l'EGU).
    MetadataCorrectionRule.PRESENTATION_ORAL_TO_CONFERENCE: _Rule(
        frozenset({DocType.OTHER}),
        lambda f: _group_title_in(f, frozenset({"oral", "pico"})),
        DocType.CONFERENCE,
    ),
    # Même contenu présenté en session d'affichage (`display`) ⇒ `poster`.
    MetadataCorrectionRule.PRESENTATION_DISPLAY_TO_POSTER: _Rule(
        frozenset({DocType.OTHER}),
        lambda f: _group_title_in(f, frozenset({"display"})),
        DocType.POSTER,
    ),
    # Chapitre qui nomme son congrès ⇒ `conference_paper`. Springer décrit ainsi les actes publiés en livre.
    MetadataCorrectionRule.CONFERENCE_DECLARED_TO_CONFERENCE_PAPER: _Rule(
        frozenset({DocType.BOOK_CHAPTER}),
        lambda f: bool(f.declares_conference),
        DocType.CONFERENCE_PAPER,
    ),
    # DOI de serveur de preprints (arXiv, bioRxiv, SSRN, Research Square, …), sans revue + doc_type ∈ {article, other, journal_issue} ⇒ `preprint`. Une revue désigne l'article publié, déposé sous le DOI du preprint.
    MetadataCorrectionRule.DOI_PREPRINT_SERVER_TO_PREPRINT: _Rule(
        _ARTICLE_OR_OTHER | {DocType.JOURNAL_ISSUE},
        lambda f: f.serial_id is None and _preprint_server_dois(f),
        DocType.PREPRINT,
    ),
    # L'enregistrement source se déclare preprint d'un autre document (relation Crossref `is-preprint-of`). La déclaration prime sur tout type de document, absent compris.
    MetadataCorrectionRule.PREPRINT_RELATION_TO_PREPRINT: _Rule(
        None, lambda f: bool(f.self_declared_preprint), DocType.PREPRINT
    ),
    # Titre `interview`/`reportage`/`podcast` + `doc_type` ∈ {article, other, video} ⇒ `media`.
    MetadataCorrectionRule.TITLE_MEDIA_PREFIX_TO_MEDIA: _Rule(
        _ARTICLE_OR_OTHER | {DocType.VIDEO},
        lambda f: _title_starts_with(f, _MEDIA_TITLE_PREFIXES),
        DocType.MEDIA,
    ),
    # Collection Figshare (`10.6084/m9.figshare.c.<id>`), ensemble de fichiers supplémentaires ⇒ `dataset`. Son titre est celui de l'article, d'où une règle sur le DOI.
    MetadataCorrectionRule.DOI_FIGSHARE_COLLECTION_TO_DATASET: _Rule(
        _ARTICLE_OR_OTHER, lambda f: _doi_contains(f, "m9.figshare.c."), DocType.DATASET
    ),
    # Titre de fichiers complémentaires + doc_type ∈ {article, other, conference, video} ⇒ `dataset`. DataCite et des entrepôts (Dryad, Zenodo) les décrivent à part ; Figshare en type certains `Presentation`, DataCite les vidéos `Audiovisual`.
    MetadataCorrectionRule.TITLE_SUPPLEMENTARY_CONTENT_TO_DATASET: _Rule(
        _ARTICLE_OR_OTHER | {DocType.CONFERENCE, DocType.VIDEO},
        lambda f: _title_starts_with(f, _SUPPLEMENTARY_CONTENT_TITLE_PREFIXES),
        DocType.DATASET,
    ),
    # Titre d'erratum ⇒ `erratum`. OpenAlex type souvent les errata `article`, `preprint` ou `data_paper`, Crossref et ScanR `article`, Springer `book_chapter` la correction d'un chapitre.
    MetadataCorrectionRule.TITLE_ERRATUM_PREFIX_TO_ERRATUM: _Rule(
        _NOTICE_CANDIDATE_TYPES,
        lambda f: (
            _title_starts_with(f, _ERRATUM_TITLE_PREFIXES)
            or _title_matches(f, _ERRATUM_TITLE_PATTERN)
        ),
        DocType.ERRATUM,
    ),
    # Titre d'avis de rétractation + doc_type ∈ {article, other} ⇒ `retraction`.
    MetadataCorrectionRule.TITLE_RETRACTION_PREFIX_TO_RETRACTION: _Rule(
        _ARTICLE_OR_OTHER,
        lambda f: (
            _title_starts_with(f, _RETRACTION_TITLE_PREFIXES)
            or _title_matches(f, _RETRACTION_TITLE_PATTERN)
        ),
        DocType.RETRACTION,
    ),
    # Rétractation déclarée à Crossref vers un autre document ⇒ `retraction`. Crossref type les avis `journal-article`.
    MetadataCorrectionRule.CROSSREF_RETRACTION_UPDATE_TO_RETRACTION: _Rule(
        _NOTICE_CANDIDATE_TYPES,
        lambda f: notice_doc_type(f.crossref_update_types or ()) == DocType.RETRACTION,
        DocType.RETRACTION,
    ),
    # Correction déclarée à Crossref vers un autre document ⇒ `erratum`. Évaluée après la règle de titre des avis de rétractation : Elsevier déclare ses avis de rétractation comme des errata.
    MetadataCorrectionRule.CROSSREF_CORRECTION_UPDATE_TO_ERRATUM: _Rule(
        _NOTICE_CANDIDATE_TYPES,
        lambda f: notice_doc_type(f.crossref_update_types or ()) == DocType.ERRATUM,
        DocType.ERRATUM,
    ),
    # Titre WoS terminé par la référence de l'article corrigé + doc_type `other` ⇒ `erratum`. WoS type `other` une partie de ses corrections.
    MetadataCorrectionRule.WOS_REFERENCE_TITLE_TO_ERRATUM: _Rule(
        frozenset({DocType.OTHER}),
        lambda f: f.source == "wos" and wos_corrected_article(f.title) is not None,
        DocType.ERRATUM,
    ),
    # Titre « RETRACTED: » ou « WITHDRAWN: » + doc_type `retraction` ⇒ `article`. OpenAlex type `retraction` l'article rétracté sur place.
    MetadataCorrectionRule.RETRACTED_TITLE_TO_ARTICLE: _Rule(
        frozenset({DocType.RETRACTION}),
        lambda f: _title_matches(f, _RETRACTED_TITLE_PATTERN),
        DocType.ARTICLE,
    ),
    # Titre « Editorial: … » + doc_type ∈ {article, other, journal_issue} ⇒ `editorial`. Les sources typent souvent ces éditoriaux `article`. HAL type parfois `ISSUE` l'éditorial d'un numéro thématique.
    MetadataCorrectionRule.TITLE_EDITORIAL_PREFIX_TO_EDITORIAL: _Rule(
        _ARTICLE_OR_OTHER | {DocType.JOURNAL_ISSUE},
        lambda f: _title_matches(f, _EDITORIAL_PREFIX_PATTERN),
        DocType.EDITORIAL,
    ),
    # Titre « Letter: … » + doc_type ∈ {article, other} ⇒ `letter`.
    MetadataCorrectionRule.TITLE_LETTER_PREFIX_TO_LETTER: _Rule(
        _ARTICLE_OR_OTHER, lambda f: _title_matches(f, _LETTER_PREFIX_PATTERN), DocType.LETTER
    ),
    # Titre de revue systématique + doc_type `article` ⇒ `review`. Une revue systématique peut aussi être un poster, un preprint ou un mémoire.
    MetadataCorrectionRule.TITLE_SYSTEMATIC_REVIEW_TO_REVIEW: _Rule(
        frozenset({DocType.ARTICLE}),
        lambda f: _title_matches(f, _SYSTEMATIC_REVIEW_PATTERN),
        DocType.REVIEW,
    ),
    # Titre avec un ISBN + doc_type ∈ {article, review, other} ⇒ `book_review`. Un livre ou un chapitre a parfois son propre ISBN dans le titre (saisie HAL).
    MetadataCorrectionRule.TITLE_ISBN_TO_BOOK_REVIEW: _Rule(
        frozenset({DocType.ARTICLE, DocType.REVIEW, DocType.OTHER}),
        lambda f: _title_matches(f, _ISBN_PATTERN),
        DocType.BOOK_REVIEW,
    ),
    # Titre terminé par « AAAA, N p. » + mêmes types que la règle ISBN ⇒ `book_review`. Moins sûre, elle suit la règle ISBN.
    MetadataCorrectionRule.TITLE_YEAR_PAGES_END_TO_BOOK_REVIEW: _Rule(
        frozenset({DocType.ARTICLE, DocType.REVIEW, DocType.OTHER}),
        lambda f: _title_matches(f, _YEAR_PAGES_END_PATTERN),
        DocType.BOOK_REVIEW,
    ),
    # Titre de recension ⇒ `book_review`. OpenAlex type souvent les recensions `preprint`.
    MetadataCorrectionRule.TITLE_RECENSION_TO_BOOK_REVIEW: _Rule(
        frozenset({DocType.ARTICLE, DocType.REVIEW, DocType.OTHER, DocType.PREPRINT}),
        lambda f: _title_matches(f, _RECENSION_TITLE_PATTERN),
        DocType.BOOK_REVIEW,
    ),
    # Revue de données + doc_type `article` ⇒ `data_paper`. Les sources typent `article` les data papers de ces revues. Évaluée après les règles de titre : un erratum ou un éditorial d'une revue de données garde son type.
    MetadataCorrectionRule.SERIAL_TYPE_DATA_JOURNAL_TO_DATA_PAPER: _Rule(
        frozenset({DocType.ARTICLE}),
        lambda f: f.serial_type == SerialType.DATA_JOURNAL,
        DocType.DATA_PAPER,
    ),
}
"""Ordre de priorité : URL, type de revue, puis titre."""


@cache
def _candidate_rules(doc_type: str | None) -> tuple[tuple[MetadataCorrectionRule, _Rule], ...]:
    """Renvoie, dans l'ordre de `_RULES`, les règles qui corrigent le type `doc_type`."""
    return tuple(
        (rule_id, rule)
        for rule_id, rule in _RULES.items()
        if rule.doc_types is None or doc_type in rule.doc_types
    )


def doc_type_correction(facts: MetadataForCorrection) -> Correction | None:
    """Renvoie la correction du type de document par la première règle de `_RULES` qui s'applique, `None` sans correction. Une correction qui dépend d'une autre, comme un type corrigé selon le type de la revue rattachée, passe par l'ordre des sous-étapes de la phase `metadata_correction`."""
    for rule_id, rule in _candidate_rules(facts.doc_type):
        if rule.applies(facts):
            return Correction(rule.corrected_to, rule_id)
    return None


_DISSERTATION_HALID_PREFIXES = ("tel-", "dumas-")
"""Préfixes d'identifiants HAL des thèses (TEL) et des mémoires (DUMAS)."""


def is_dissertation_identifier(identifier: SourceIdentifier) -> bool:
    """Vrai si l'identifiant est propre à une thèse ou un mémoire : NNT, ou identifiant HAL `tel-` ou `dumas-`. Il est erroné sur un enregistrement source corrigé en article (`THESIS_WITH_SERIAL_TO_ARTICLE`) : OpenAlex et ScanR réunissent parfois une thèse et son article, avec les identifiants de la thèse."""
    if identifier.id_type is SourceIdentifierType.NNT:
        return True
    return identifier.id_type is SourceIdentifierType.HAL_ID and identifier.value.startswith(
        _DISSERTATION_HALID_PREFIXES
    )


def origin_doc_type_correction(
    doc_type: str | None, origin_doc_type: str | None
) -> Correction | None:
    """Renvoie la correction de type d'un enregistrement source ScanR issu d'un dépôt HAL : il prend le type corrigé de ce dépôt.

    Args:
        origin_doc_type: type corrigé du dépôt HAL, `None` pour un enregistrement source issu d'aucun dépôt HAL ou pour un dépôt absent.
    """
    if origin_doc_type is None or origin_doc_type == doc_type:
        return None
    return Correction(origin_doc_type, MetadataCorrectionRule.SCANR_FROM_HAL_TO_HAL_TYPE)


class NoticeOfDoi(NamedTuple):
    """Erratum ou avis de rétractation Crossref d'un DOI : son type corrigé et son titre normalisé."""

    doc_type: str
    title_normalized: str | None


def notice_doi_correction(
    doc_type: str | None, facts: MetadataForCorrection, notice: NoticeOfDoi | None
) -> Correction | None:
    """Renvoie la correction de type d'un enregistrement source au DOI d'un avis Crossref : il prend le type de l'avis s'il en est une copie, de même titre, ou s'il vient de WoS. WoS indexe l'avis sous son DOI, avec le titre de l'article corrigé.

    Un autre enregistrement source, d'un autre titre, est l'article corrigé : il garde son type.

    Args:
        doc_type: type de l'enregistrement source après les autres règles.
        notice: avis Crossref de l'un des DOI propres de l'enregistrement source.
    """
    if notice is None or facts.source == "crossref" or doc_type not in _NOTICE_CANDIDATE_TYPES:
        return None
    if facts.source == "wos" or facts.title_normalized == notice.title_normalized:
        return Correction(notice.doc_type, MetadataCorrectionRule.NOTICE_DOI_TO_NOTICE_TYPE)
    return None
