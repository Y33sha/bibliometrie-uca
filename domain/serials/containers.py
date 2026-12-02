"""Règles de rattachement d'un document à son conteneur, revue ou monographie, et de typage d'une revue selon ses documents."""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import NamedTuple

from domain.documents.doc_types import DocType
from domain.normalize import normalize_text, optional_plain_text
from domain.serials.issns import SerialIssn, received_issns
from domain.serials.series import names_a_volume, series_title
from domain.serials.titles import names_a_dated_event, names_ebook_platform, names_proceedings
from domain.source_records.doc_types import map_doc_type


class ContainerRole(StrEnum):
    """Rôle du conteneur d'un document."""

    JOURNAL = "journal"
    """Le document paraît dans une revue."""
    BOOK = "book"
    """Le document est lui-même un livre : sa monographie a son titre."""
    PART = "part"
    """Le document est un chapitre ou un article de congrès : sa monographie est le livre ou le volume d'actes qui le contient."""


def _doc_types(raw_doc_type: str | None, source: str) -> set[str]:
    """Renvoie les valeurs `doc_type` d'un type brut, composite ou non (WoS « Book Chapter; Proceedings Paper »). Une partie inconnue donne `other`."""
    return {map_doc_type(part, source) or "other" for part in (raw_doc_type or "").split(";")}


def container_role(
    raw_doc_type: str | None, source: str, *, declares_conference: bool = False
) -> ContainerRole:
    """Renvoie le rôle du conteneur d'un document, d'après son type brut dans la source. Un document qui déclare un congrès (`declares_conference`) est un article de congrès."""
    types = _doc_types(raw_doc_type, source)
    if declares_conference or types & {DocType.BOOK_CHAPTER, DocType.CONFERENCE_PAPER}:
        return ContainerRole.PART
    if DocType.BOOK in types:
        return ContainerRole.BOOK
    return ContainerRole.JOURNAL


def is_book_or_chapter(raw_doc_type: str | None, source: str) -> bool:
    """Vrai si un document est un livre ou un chapitre, hors article de congrès."""
    types = _doc_types(raw_doc_type, source)
    return (
        bool(types & {DocType.BOOK, DocType.BOOK_CHAPTER}) and DocType.CONFERENCE_PAPER not in types
    )


def is_conference(
    raw_doc_type: str | None, source: str, *, declares_conference: bool = False
) -> bool:
    """Vrai si un document est issu d'un congrès : sa monographie est un volume d'actes."""
    return declares_conference or DocType.CONFERENCE_PAPER in _doc_types(raw_doc_type, source)


class SerialDocument(NamedTuple):
    """Enregistrement source d'une revue, avec son type brut : celui de la source, sans les retypages de la correction d'après le type de la revue."""

    record_id: int
    publication_id: int | None
    """Publication de l'enregistrement source au run précédent."""
    source: str
    raw_doc_type: str | None

    @property
    def publication_key(self) -> tuple[str, int]:
        """Publication de l'enregistrement source, à défaut l'enregistrement source lui-même."""
        if self.publication_id is None:
            return ("record", self.record_id)
        return ("publication", self.publication_id)


def conference_publication_share(documents: Iterable[SerialDocument]) -> tuple[int, int]:
    """Compte les publications de congrès et les publications d'une revue. Une publication est de congrès quand l'un de ses enregistrements sources au moins est un article de congrès. Un enregistrement source sans publication compte pour une publication."""
    conference: dict[tuple[str, int], bool] = {}
    for d in documents:
        is_paper = DocType.CONFERENCE_PAPER in _doc_types(d.raw_doc_type, d.source)
        conference[d.publication_key] = conference.get(d.publication_key, False) or is_paper
    return sum(conference.values()), len(conference)


def is_dated_event_without_issn(title: str, *, has_issn: bool) -> bool:
    """Vrai si une revue sans ISSN a pour titre une édition datée de congrès (`names_a_dated_event`). Le titre d'une revue avec ISSN peut contenir une année (« Periodontology 2000 »)."""
    return not has_issn and names_a_dated_event(title)


def is_proceedings_title_without_issn(title: str, *, has_issn: bool) -> bool:
    """Vrai si une revue sans ISSN a un titre d'actes (`names_proceedings`)."""
    return not has_issn and names_proceedings(title)


def holds_mostly_conference_publications(
    documents: Iterable[SerialDocument], *, min_publications: int = 1
) -> bool:
    """Vrai si une revue a au moins `min_publications` publications, en majorité stricte de congrès (`conference_publication_share`)."""
    conference, publications = conference_publication_share(documents)
    return publications >= min_publications and conference * 2 > publications


def holds_mostly_articles(documents: Iterable[SerialDocument]) -> bool:
    """Vrai si la majorité stricte des enregistrements sources d'une revue sont des articles."""
    documents = list(documents)
    articles = sum(DocType.ARTICLE in _doc_types(d.raw_doc_type, d.source) for d in documents)
    return articles * 2 > len(documents)


@dataclass(frozen=True, slots=True, kw_only=True)
class ContainerDescription:
    """Conteneur d'un document décrit par une source, tous niveaux mêlés.

    La construction normalise les ISSN (`received_issns`) et met les titres en texte brut (`to_plain_text`). Elle retire les titres de plateforme d'ebooks (`names_ebook_platform`), qui ne nomment aucun conteneur.
    """

    source: str
    raw_doc_type: str | None
    declares_conference: bool = False
    document_title: str | None = None
    """Titre du document, qui est celui du livre pour un livre."""
    journal_title: str | None = None
    """Revue d'un article."""
    collection_title: str | None = None
    """Collection d'un livre, d'un chapitre ou d'un article de congrès."""
    book_title: str | None = None
    """Livre ou volume d'actes qui contient un chapitre ou un article de congrès."""
    issns: tuple[SerialIssn, ...] = ()
    """ISSN de la revue ou de la collection, avec le support donné par la source."""
    openalex_id: str | None = None
    isbns: tuple[str, ...] = ()
    eisbns: tuple[str, ...] = ()
    year: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "issns", received_issns(self.issns))
        object.__setattr__(self, "document_title", optional_plain_text(self.document_title))
        for name in ("journal_title", "collection_title", "book_title"):
            title = optional_plain_text(getattr(self, name))
            if title and names_ebook_platform(title):
                title = None
            object.__setattr__(self, name, title)

    def without_series(self) -> ContainerDescription:
        """Renvoie la description privée de sa revue et de sa collection, avec leurs ISSN."""
        return replace(
            self,
            journal_title=None,
            collection_title=None,
            issns=(),
            openalex_id=None,
        )

    @property
    def has_issn(self) -> bool:
        """Vrai si un ISSN au moins est valide."""
        return any(not r.malformed for r in self.issns)


@dataclass(frozen=True, slots=True, kw_only=True)
class SeriesDescription:
    """Une série telle qu'une source la décrit : revue ou collection. Sans titre, elle se retrouve seulement par ses ISSN."""

    title: str | None
    issns: tuple[SerialIssn, ...] = ()
    openalex_id: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class VolumeDescription:
    """Un livre ou un volume d'actes tel qu'une source le décrit. Sans titre, il se retrouve seulement par ses ISBN."""

    title: str | None
    isbns: tuple[str, ...] = ()
    eisbns: tuple[str, ...] = ()
    proceedings: bool = False
    year: int | None = None


def _series(description: ContainerDescription, title: str | None) -> SeriesDescription:
    """Renvoie la série de titre `title`, avec les ISSN et la source OpenAlex de la description."""
    return SeriesDescription(
        title=title,
        issns=description.issns,
        openalex_id=description.openalex_id,
    )


def determine_container_type(
    description: ContainerDescription,
) -> tuple[SeriesDescription | None, VolumeDescription | None]:
    """Sépare le conteneur d'un document en série et volume, chacun pouvant manquer.

    Un article a sa revue pour série ; sans ISSN, un conteneur qui nomme une édition datée de congrès (« 2021 ICCAS ») est un volume d'actes. Un livre, un chapitre ou un article de congrès a pour volume le livre ou le volume d'actes, et pour série la collection désignée par un ISSN. Sans ISSN, sa série se reconnaît seulement entre plusieurs volumes. Un titre de collection qui a la forme d'un volume (« ICORES 2023 ») nomme le volume, à défaut d'autre titre, et sa série prend le titre de série. Un titre de volume identique à celui de la collection, sans marque d'édition, désigne la collection seule : c'est le cas d'un article de congrès paru dans une revue.
    """
    d = description
    role = container_role(d.raw_doc_type, d.source, declares_conference=d.declares_conference)
    if role is ContainerRole.JOURNAL:
        if not (d.journal_title or d.has_issn):
            return None, None
        if d.journal_title and is_dated_event_without_issn(d.journal_title, has_issn=d.has_issn):
            return None, VolumeDescription(title=d.journal_title, proceedings=True, year=d.year)
        return _series(d, d.journal_title), None

    collection_title = d.collection_title
    volume_title = d.document_title if role is ContainerRole.BOOK else d.book_title
    if collection_title and names_a_volume(collection_title):
        volume_title = volume_title or collection_title
        collection_title = series_title(collection_title)
    series = _series(d, collection_title) if d.has_issn else None
    same_as_collection = bool(volume_title) and normalize_text(volume_title) == normalize_text(
        collection_title or ""
    )
    if same_as_collection or not (volume_title or d.isbns or d.eisbns):
        return series, None
    return series, VolumeDescription(
        title=volume_title,
        isbns=d.isbns,
        eisbns=d.eisbns,
        proceedings=is_conference(
            d.raw_doc_type, d.source, declares_conference=d.declares_conference
        ),
        year=d.year,
    )
