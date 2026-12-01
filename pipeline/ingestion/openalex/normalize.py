"""Normalisation des enregistrements sources OpenAlex."""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from urllib.parse import urlsplit

from domain.contributions.contribution_roles import ContributionRole
from domain.countries import normalize_country_code
from domain.documents.dates import PublicationDate, date_from_parts, parse_iso_date
from domain.documents.identifiers import DOI, PMCID, HALId, extract_doi_from_url
from domain.documents.licenses import normalize_license
from domain.persons.contributor_name import ContributorName
from domain.platforms.platform import PlatformType
from domain.platforms.registry import PMC_ARTICLE_URL, PUBMED_CENTRAL, known_platform_of_source
from domain.serials.containers import ContainerDescription
from domain.serials.issns import source_issns
from domain.source_records.biblio import compact_biblio
from domain.source_records.identifiers import (
    SourceIdentifier,
    SourceIdentifierRole,
    SourceIdentifierType,
    normalize_identifiers,
)
from domain.source_records.impact import Impact
from domain.source_records.inspire_author_lists import DocumentKey, document_keys
from domain.source_records.shifted_affiliations import unshifted_affiliations
from domain.structures.identifiers import RorId, parse_ror_ids
from domain.subjects.subject import Subject, SubjectLink, SubjectVocabulary
from domain.types import (
    JsonValue,
    as_bool,
    as_float,
    as_int,
    as_mapping,
    as_sequence,
    as_str,
    as_strs,
)
from pipeline.ingestion.common.inspire_author_lists import fetch_author_list_keys
from pipeline.ingestion.common.locations import LocationFacts, PlatformFacts
from pipeline.ingestion.common.normalizer import Document, PublisherFacts, SourceNormalizer
from pipeline.ingestion.common.source_contributions import (
    AddressRecord,
    AuthorBlock,
    AuthorRecord,
    contributor_identifiers,
)
from pipeline.ingestion.common.source_records import (
    SourceRecordUpsert,
)
from pipeline.ingestion.common.staging import StagingRow
from pipeline.ingestion.openalex.payload import (
    OpenalexLocation,
    location_url,
    names_publisher,
    names_serial,
    openalex_derived_identifier,
    parse_primary_location,
    short_openalex_id,
    url_identifiers,
)


def extract_locations_data(
    work: Mapping[str, JsonValue],
) -> tuple[list[str], list[SourceIdentifier]]:
    """Renvoie les URLs dédoublonnées des localisations d'un work (`landing_page_url` et `pdf_url`), et identifiants secondaires de ces localisations.

    Les identifiants viennent des URLs (`url_identifiers`), puis des `hal_id` et DOI des URLs et des `location.id` (formes OAI-PMH `pmh:oai:HAL:<halid>` et `doi:<doi>`). `location.id` donne ces identifiants même quand la page de la localisation est une page éditeur.
    """
    urls: list[str] = []
    seen: set[str] = set()
    location_ids: list[str] = []
    for entry in as_sequence(work.get("locations")):
        loc = as_mapping(entry)
        for key in ("landing_page_url", "pdf_url"):
            url = location_url(loc, key)
            if url and url not in seen:
                seen.add(url)
                urls.append(url)
        if loc_id := as_str(loc.get("id")):
            location_ids.append(loc_id)

    identifiers = url_identifiers(urls)
    for s in (*urls, *location_ids):
        if hal_id := HALId.normalize(s):
            identifiers.append(
                SourceIdentifier(
                    SourceIdentifierType.HAL_ID, hal_id, SourceIdentifierRole.SECONDARY
                )
            )
        if doi := extract_doi_from_url(s):
            identifiers.append(
                SourceIdentifier(SourceIdentifierType.DOI, doi, SourceIdentifierRole.SECONDARY)
            )
    return urls, identifiers


def openalex_identifiers(
    identifiers: list[SourceIdentifier], doi: str | None, primary: OpenalexLocation | None
) -> tuple[SourceIdentifier, ...]:
    """Renvoie les identifiants d'un work : son DOI, les identifiants secondaires de ses localisations (`extract_locations_data`), et l'identifiant dérivé de sa localisation principale (`openalex_derived_identifier`)."""
    work_doi = (
        [SourceIdentifier(SourceIdentifierType.DOI, doi, SourceIdentifierRole.SECONDARY)]
        if doi
        else []
    )
    derived = openalex_derived_identifier(primary)
    return (*work_doi, *identifiers, *([derived] if derived else []))


def get_locations(work: Mapping[str, JsonValue]) -> list[LocationFacts]:
    """Renvoie les localisations du work. Une source de type `repository` donne la plateforme de la localisation."""
    locations: list[LocationFacts] = []
    for entry in as_sequence(work.get("locations")):
        loc = as_mapping(entry)
        pdf_url = location_url(loc, "pdf_url")
        url = location_url(loc, "landing_page_url") or pdf_url
        if not url:
            continue
        location_id = as_str(loc.get("id")) or ""
        platform = _repository(as_mapping(loc.get("source")))
        if platform and platform.openalex_id in PUBMED_CENTRAL.openalex_ids:
            url = _pmc_url(url, pdf_url)
        locations.append(
            LocationFacts(
                url=url,
                pdf_url=pdf_url,
                oai_id=location_id.removeprefix("pmh:") if location_id.startswith("pmh:") else None,
                version=as_str(loc.get("version")),
                license=normalize_license(as_str(loc.get("license"))),
                is_oa=as_bool(loc.get("is_oa")),
                platform=platform,
            )
        )
    return locations


def _pmc_url(url: str, pdf_url: str | None) -> str:
    """Renvoie l'adresse d'une copie rangée par OpenAlex sous PubMed Central. Une page PubMed, page descriptive, devient la page de l'article sur PMC, d'après le PMCID de son PDF."""
    if urlsplit(url).hostname == "pubmed.ncbi.nlm.nih.gov" and (pmcid := PMCID.normalize(pdf_url)):
        return PMC_ARTICLE_URL.format(pmcid)
    return url


def _repository(source: Mapping[str, JsonValue]) -> PlatformFacts | None:
    """Renvoie la plateforme d'une source OpenAlex de type `repository`.

    Une plateforme de la liste des plateformes connues prend le nom et le type de cette liste. Une autre est un entrepôt, au nom donné par OpenAlex.
    """
    if as_str(source.get("type")) != "repository":
        return None
    openalex_id = short_openalex_id(as_str(source.get("id")) or "")
    name = as_str(source.get("display_name"))
    if not openalex_id or not name:
        return None
    if known := known_platform_of_source(openalex_id):
        return PlatformFacts(openalex_id, known.name, known.platform_type)
    return PlatformFacts(openalex_id, name, PlatformType.REPOSITORY)


def reconstruct_abstract(inverted_index: Mapping[str, JsonValue] | None) -> str | None:
    """Reconstitue le résumé depuis l'index inversé d'OpenAlex (`{mot: [positions]}`)."""
    if not inverted_index:
        return None
    positions: dict[int, str] = {}
    for word, word_positions in inverted_index.items():
        for raw in as_sequence(word_positions):
            if (idx := as_int(raw)) is not None:
                positions[idx] = word
    if not positions:
        return None
    return " ".join(positions[k] for k in sorted(positions))


_OPENALEX_URL = "https://openalex.org/"
_TOPIC_ANCESTORS = ("domain", "field", "subfield")


def _openalex_subject(entry: Mapping[str, JsonValue], parent: Subject | None) -> Subject | None:
    """Renvoie le sujet d'un niveau du classement OpenAlex (`id`, `display_name`), codé par son identifiant sans le préfixe d'URL."""
    code = (as_str(entry.get("id")) or "").removeprefix(_OPENALEX_URL)
    label = as_str(entry.get("display_name"))
    return Subject(SubjectVocabulary.OPENALEX, code, label, parent) if code and label else None


def get_subjects(work: Mapping[str, JsonValue]) -> list[SubjectLink]:
    """Renvoie les topics du work avec leur score. Un topic a pour ancêtres son subfield, son field et son domain ; un topic à la chaîne incomplète est écarté."""
    links: list[SubjectLink] = []
    for entry in as_sequence(work.get("topics")):
        topic = as_mapping(entry)
        subject: Subject | None = None
        for level in (*(as_mapping(topic.get(name)) for name in _TOPIC_ANCESTORS), topic):
            subject = _openalex_subject(level, subject)
            if subject is None:
                break
        if subject is not None:
            links.append(SubjectLink(subject, as_float(topic.get("score"))))
    return links


def extract_impact(work: Mapping[str, JsonValue]) -> Impact:
    """Renvoie les indicateurs de citation OpenAlex : nombre de citations, FWCI et percentile de citations normalisé."""
    percentile = as_mapping(work.get("citation_normalized_percentile"))
    return Impact(
        cited_by_count=as_int(work.get("cited_by_count")),
        fwci=as_float(work.get("fwci")),
        citation_percentile=as_float(percentile.get("value")),
        top_10_percent=as_bool(percentile.get("is_in_top_10_percent")),
        top_1_percent=as_bool(percentile.get("is_in_top_1_percent")),
    )


def get_publisher(work: Mapping[str, JsonValue]) -> PublisherFacts | None:
    """Renvoie l'éditeur du work : l'organisation hôte de la source de sa localisation principale."""
    source = as_mapping(as_mapping(work.get("primary_location")).get("source"))
    publisher_name = as_str(source.get("host_organization_name"))
    if not publisher_name:
        return None
    openalex_id = short_openalex_id(as_str(source.get("host_organization")) or "")
    return PublisherFacts(publisher_name, openalex_id or None)


def get_container_facts(work: Mapping[str, JsonValue]) -> ContainerDescription:
    """Décrit le conteneur d'un document d'après OpenAlex : la source de sa localisation principale.

    Une source `book series` ou `journal` est la collection d'un livre, d'un chapitre ou d'un article de congrès ; une source `conference` est son volume d'actes. OpenAlex omet le titre du livre d'un chapitre et les ISBN.
    """
    source = as_mapping(as_mapping(work.get("primary_location")).get("source"))
    title = as_str(source.get("display_name"))

    openalex_id = short_openalex_id(as_str(source.get("id")) or "")
    # OpenAlex ne donne pas le support de ses ISSN.
    issns = source_issns(unknown=as_strs(source.get("issn")), linking=as_str(source.get("issn_l")))

    source_type = as_str(source.get("type"))
    return ContainerDescription(
        source="openalex",
        raw_doc_type=as_str(work.get("type")),
        document_title=as_str(work.get("title")) or as_str(work.get("display_name")),
        journal_title=title,
        collection_title=title if source_type in ("book series", "journal") else None,
        book_title=title if source_type == "conference" else None,
        issns=issns,
        openalex_id=openalex_id or None,
        year=as_int(work.get("publication_year")),
    )


def get_title(work: Mapping[str, JsonValue]) -> str | None:
    """Renvoie le titre du work, à défaut son `display_name`."""
    return as_str(work.get("title")) or as_str(work.get("display_name"))


def get_publication_year(work: Mapping[str, JsonValue]) -> int | None:
    return as_int(work.get("publication_year"))


def get_publication_date(work: Mapping[str, JsonValue]) -> PublicationDate | None:
    """Renvoie la date de publication (`publication_date`), au 1er janvier ramenée à l'année et au 1er d'un autre mois ramenée au mois (`without_placeholder_day`). À défaut, renvoie l'année (`publication_year`)."""
    if parsed := parse_iso_date(as_str(work.get("publication_date"))):
        return parsed.without_placeholder_day()
    return date_from_parts(get_publication_year(work))


def openalex_source_record(  # noqa: C901
    work: Mapping[str, JsonValue],
    staging_id: int,
    *,
    has_series: bool,
    primary: OpenalexLocation | None = None,
) -> SourceRecordUpsert:
    """Construit l'enregistrement source OpenAlex d'un work.

    `primary` est la localisation principale déjà analysée ; à défaut, la fonction l'analyse. Sans revue identifiée, le titre du conteneur est le nom de la source de la localisation principale, quand cette source peut être une revue (`names_serial`).
    """
    openalex_id = short_openalex_id(as_str(work.get("id")) or "")
    if primary is None:
        primary = parse_primary_location(work)

    doi = DOI.normalize(as_str(work.get("doi")))

    urls, location_identifiers = extract_locations_data(work)

    is_retracted = bool(work.get("is_retracted"))

    raw_biblio = as_mapping(work.get("biblio"))
    biblio_json = compact_biblio(
        volume=as_str(raw_biblio.get("volume")),
        issue=as_str(raw_biblio.get("issue")),
        first_page=as_str(raw_biblio.get("first_page")),
        last_page=as_str(raw_biblio.get("last_page")),
    )

    abstract = reconstruct_abstract(as_mapping(work.get("abstract_inverted_index")))
    words = [
        as_str(as_mapping(k).get("keyword")) or as_str(k) for k in as_sequence(work.get("keywords"))
    ]
    keywords = [m for m in words if m] or None

    # Licence de la localisation principale seule : HAL et Crossref donnent celles de leurs propres localisations.
    raw_license = as_str(as_mapping(work.get("primary_location")).get("license"))
    publisher_license = raw_license if names_publisher(primary) else None

    return SourceRecordUpsert(
        source="openalex",
        source_id=openalex_id,
        staging_id=staging_id,
        identifiers=openalex_identifiers(location_identifiers, doi, primary),
        title=get_title(work) or "",
        raw_doc_type=as_str(work.get("type")),
        # Une archive, un entrepôt ou une plateforme d'ebooks héberge le work sans le contenir.
        container_title=(
            primary.source_display_name
            if primary and names_serial(primary) and not has_series
            else None
        ),
        raw_language=as_str(work.get("language")),
        biblio=biblio_json,
        abstract=abstract,
        keywords=keywords,
        license=normalize_license(publisher_license),
        urls=urls or None,
        impact=extract_impact(work).to_json(),
        is_retracted=is_retracted,
    )


# Les entités auteurs d'OpenAlex sont calculées et peu fiables : seul l'ORCID déposé est gardé, dans les informations du contributeur.


def _extract_openalex_orcid(authorship: Mapping[str, JsonValue]) -> str | None:
    """Renvoie l'ORCID déposé par l'auteur sur son `authorship` (`raw_orcid`).

    OpenAlex donne deux ORCID par `authorship` :

    - `raw_orcid` recopie la métadonnée du work donnée par la source amont d'OpenAlex, Crossref pour la plupart des articles d'éditeur. C'est l'ORCID déposé à la soumission, aussi fiable qu'un ORCID Crossref.
    - `author.orcid` est l'ORCID de l'entité auteur désambiguïsée par OpenAlex par nom et affiliation, souvent fautive.

    Seul `raw_orcid` est retenu.
    """
    return as_str(authorship.get("raw_orcid"))


def _countries(institutions: Iterable[Mapping[str, JsonValue]]) -> list[str] | None:
    """Renvoie les codes pays des institutions, triés, ou `None` sans pays."""
    return (
        sorted(
            {
                country
                for i in institutions
                if (country := normalize_country_code(as_str(i.get("country_code"))))
            }
        )
        or None
    )


def _rors(institutions: Iterable[Mapping[str, JsonValue]]) -> frozenset[RorId]:
    return parse_ror_ids(as_str(i.get("ror")) for i in institutions)


def build_openalex_author_records(work: Mapping[str, JsonValue]) -> list[AuthorRecord]:
    """Lit les contributions sources des `authorships` d'un work OpenAlex.

    - nom brut : `raw_author_name`, le nom imprimé ; `author.display_name` est le nom de l'auteur désambiguïsé ;
    - ORCID déposé (`raw_orcid`) sur `identifiers` ;
    - adresses : les `raw_affiliation_strings`, moins celles d'un voisin dans un enregistrement source aux affiliations décalées (`unshifted_affiliations`) ;
    - pays d'une adresse : `country_code` des institutions reliées à son texte par `affiliations` ;
    - ROR des institutions : sur l'adresse désignant l'institution par son texte, sur la contribution source pour les autres ;
    - rôle toujours `author` : OpenAlex ne distingue pas les rôles.
    """
    authorships = [as_mapping(a) for a in as_sequence(work.get("authorships"))]
    ids_by_position = [
        contributor_identifiers(orcid=_extract_openalex_orcid(a)) for a in authorships
    ]

    records: list[AuthorRecord] = []
    for position, authorship in enumerate(authorships):
        name = ContributorName.from_raw(as_str(authorship.get("raw_author_name")))
        if name is None:
            # Sans nom, l'`authorship` est inexploitable pour la résolution des personnes.
            continue

        institutions = {
            institution_id: i
            for i in (as_mapping(e) for e in as_sequence(authorship.get("institutions")))
            if (institution_id := as_str(i.get("id")))
        }
        institutions_by_text: dict[str, set[str]] = defaultdict(set)
        for affiliation in as_sequence(authorship.get("affiliations")):
            affiliation = as_mapping(affiliation)
            if text := as_str(affiliation.get("raw_affiliation_string")):
                institutions_by_text[text].update(
                    institution_id
                    for e in as_sequence(affiliation.get("institution_ids"))
                    if (institution_id := as_str(e)) in institutions
                )
        raw_strings = [
            text
            for e in as_sequence(authorship.get("raw_affiliation_strings"))
            if (text := as_str(e))
        ]
        with_text = {i for text in raw_strings for i in institutions_by_text.get(text, ())}

        ids = ids_by_position[position]
        records.append(
            AuthorRecord(
                position=position,
                name=name,
                is_corresponding=bool(authorship.get("is_corresponding")),
                roles=[ContributionRole.AUTHOR],
                identifiers=ids if ids else None,
                addresses=[
                    AddressRecord(
                        text=text,
                        countries=_countries(
                            institutions[i] for i in institutions_by_text.get(text, ())
                        ),
                        ror_ids=_rors(institutions[i] for i in institutions_by_text.get(text, ())),
                    )
                    for text in raw_strings
                ],
                ror_ids=_rors(institutions[i] for i in institutions.keys() - with_text),
            )
        )
    _unshift_affiliations(records)
    return records


def _unshift_affiliations(records: list[AuthorRecord]) -> None:
    """Retire à chaque contribution source les adresses d'un voisin, dans un enregistrement source aux affiliations décalées. Les pays et les ROR d'une adresse suivent son texte."""
    kept = unshifted_affiliations(
        [[a.text for a in r.addresses] for r in records], [r.is_collective for r in records]
    )
    if kept is None:
        return
    for record, texts in zip(records, kept, strict=True):
        record.addresses = [a for a in record.addresses if a.text in texts]


def extract_openalex_author_block(work: Mapping[str, JsonValue]) -> AuthorBlock:
    """Renvoie le bloc auteurs d'un work OpenAlex : `authorships`."""
    return {"authorships": work.get("authorships")}


class OpenalexNormalizer(SourceNormalizer):
    SOURCE = "openalex"
    BATCH_SIZE = 500

    def minimal_metadata(self, doc: Document) -> tuple[str | None, int | None]:
        return get_title(doc), get_publication_year(doc)

    def publisher(self, doc: Document) -> PublisherFacts | None:
        if not names_publisher(parse_primary_location(doc)):
            return None
        return get_publisher(doc)

    def container_facts(self, doc: Document) -> ContainerDescription | None:
        if not names_serial(parse_primary_location(doc)):
            return None
        return get_container_facts(doc)

    def locations(self, doc: Document) -> list[LocationFacts]:
        return get_locations(doc)

    def publication_date(self, doc: Document) -> PublicationDate | None:
        return get_publication_date(doc)

    def subjects(self, doc: Document) -> list[SubjectLink]:
        return get_subjects(doc)

    def source_record(
        self, row: StagingRow, doc: Document, *, has_series: bool
    ) -> SourceRecordUpsert:
        return openalex_source_record(
            doc, row.id, has_series=has_series, primary=parse_primary_location(doc)
        )

    def author_block(self, doc: Document) -> AuthorBlock:
        return extract_openalex_author_block(doc)

    def author_records(self, block: AuthorBlock) -> list[AuthorRecord]:
        return build_openalex_author_records(block)

    _author_list_keys: frozenset[DocumentKey] = frozenset()
    """Identifiants des enregistrements sources INSPIRE-HEP qui désignent leur document."""

    def preload_caches(self) -> None:
        self._author_list_keys = fetch_author_list_keys(self.conn)

    def withholds_authors(self, record: SourceRecordUpsert) -> bool:
        """Vrai pour un enregistrement source du même document qu'un enregistrement source INSPIRE-HEP (`domain.source_records.inspire_author_lists`)."""
        identifiers, _ = normalize_identifiers(record.identifiers)
        return not self._author_list_keys.isdisjoint(document_keys(identifiers))
