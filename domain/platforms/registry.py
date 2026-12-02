"""Liste fermée des plateformes connues : archives ouvertes, serveurs de preprints et plateformes d'éditeurs. Une plateforme reconnue prend le nom de la liste."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from urllib.parse import quote, urlsplit

from domain.documents.doc_types import DocType
from domain.documents.identifiers import DOI, is_hal_host
from domain.platforms.platform import PlatformType
from domain.title_comparison import compatible_titles, nested_titles
from domain.urls import is_host, on_site, url_host


@dataclass(frozen=True, slots=True)
class KnownPlatform:
    """Plateforme de la liste fermée."""

    name: str
    platform_type: PlatformType
    doi_prefixes: frozenset[str] = frozenset()
    openalex_ids: tuple[str, ...] = ()
    """Sources OpenAlex, la principale en tête."""
    hosts: tuple[str, ...] = ()
    """Hôtes de la plateforme. Un hôte vaut pour ses sous-domaines. Il peut se compléter d'un début de chemin (`ncbi.nlm.nih.gov/pmc`)."""
    doi_suffix: re.Pattern[str] | None = None
    """Motif du suffixe des DOI de la plateforme, lu depuis son début, quand ses préfixes couvrent aussi d'autres publications."""
    fully_open: bool = False
    """La plateforme donne librement accès à tout son contenu, d'après sa propre déclaration."""
    deposit_doc_types: frozenset[str] | None = frozenset()
    """Types de document dont le DOI de la plateforme est un DOI de dépôt (`is_deposit_doi`). `None` pour tous les types, absent compris."""
    icon: str | None = None
    """Fichier de l'icône de la plateforme dans l'interface (`static/icons/`)."""


def _preprint_server(
    name: str,
    *,
    prefixes: Iterable[str] = (),
    openalex_ids: tuple[str, ...] = (),
    hosts: tuple[str, ...] = (),
    doi_suffix: re.Pattern[str] | None = None,
    fully_open: bool = False,
    icon: str | None = None,
) -> KnownPlatform:
    return KnownPlatform(
        name,
        PlatformType.PREPRINT_SERVER,
        frozenset(prefixes),
        openalex_ids,
        hosts,
        doi_suffix,
        fully_open,
        deposit_doc_types=None,
        icon=icon,
    )


def _publisher_platform(
    name: str,
    *,
    prefixes: Iterable[str] = (),
    openalex_ids: tuple[str, ...] = (),
    hosts: tuple[str, ...] = (),
    icon: str | None = None,
) -> KnownPlatform:
    return KnownPlatform(
        name, PlatformType.PUBLISHER_PLATFORM, frozenset(prefixes), openalex_ids, hosts, icon=icon
    )


def _repository(
    name: str,
    *,
    prefixes: Iterable[str] = (),
    openalex_ids: tuple[str, ...] = (),
    hosts: tuple[str, ...] = (),
    fully_open: bool = False,
    deposit_doc_types: frozenset[str] | None = frozenset(),
    icon: str | None = None,
) -> KnownPlatform:
    return KnownPlatform(
        name,
        PlatformType.REPOSITORY,
        frozenset(prefixes),
        openalex_ids,
        hosts,
        fully_open=fully_open,
        deposit_doc_types=deposit_doc_types,
        icon=icon,
    )


def _copy_archive(
    name: str,
    *,
    prefixes: Iterable[str],
    openalex_ids: tuple[str, ...] = (),
    hosts: tuple[str, ...] = (),
) -> KnownPlatform:
    """Archive de copies de documents publiés ailleurs : tout DOI de l'archive est un DOI de dépôt."""
    return _repository(
        name, prefixes=prefixes, openalex_ids=openalex_ids, hosts=hosts, deposit_doc_types=None
    )


_TEXT_DOC_TYPES = frozenset(
    {
        DocType.PREPRINT,
        DocType.ARTICLE,
        DocType.REVIEW,
        DocType.CONFERENCE_PAPER,
        DocType.BOOK_CHAPTER,
        DocType.REPORT,
    }
)
"""Types d'un dépôt de texte : sur Zenodo, un preprint ou la copie d'un document publié ailleurs. Un jeu de données, un logiciel ou un poster y forme une publication distincte."""


HAL = _repository(
    "HAL",
    openalex_ids=("S4306402512", "S4406922276", "S4406922393", "S4406922470", "S4377196329"),
    icon="hal.ico",
)
"""L'archive ouverte HAL. OpenAlex range aussi des copies de HAL sous des sources de portails. Ses hôtes sont les portails HAL (`is_hal_host`)."""

PUBMED_CENTRAL = _repository(
    "PubMed Central",
    openalex_ids=("S2764455111", "S4306400806"),
    hosts=("ncbi.nlm.nih.gov/pmc", "pmc.ncbi.nlm.nih.gov", "europepmc.org"),
    fully_open=True,
    icon="ncbi.png",
)
"""L'archive de PubMed Central, que désigne aussi l'identifiant PMCID d'un document. La source OpenAlex de son miroir Europe PMC donne surtout des adresses de PubMed Central."""

ESPACENET = KnownPlatform(
    "Espacenet",
    PlatformType.PUBLISHER_PLATFORM,
    hosts=("worldwide.espacenet.com",),
    fully_open=True,
    icon="espacenet.svg",
)
"""Base de l'Office européen des brevets : les demandes de brevet publiées par les offices du monde entier."""


def espacenet_url(office: str, publication_number: str) -> str:
    """Renvoie la recherche Espacenet d'une demande publiée : code de l'office, puis numéro de publication avec son code de type (`FR`, `2980802A1`)."""
    return f"https://worldwide.espacenet.com/patent/search?q={quote(f'pn="{office}{publication_number}"')}"


KNOWN_PLATFORMS: tuple[KnownPlatform, ...] = (
    HAL,
    PUBMED_CENTRAL,
    ESPACENET,
    # L'archive ouverte Zenodo, du CERN.
    _repository(
        "Zenodo",
        prefixes={"10.5281"},
        openalex_ids=("S4306400562",),
        hosts=("zenodo.org",),
        deposit_doc_types=_TEXT_DOC_TYPES,
        icon="zenodo.png",
    ),
    _repository(
        "Figshare", openalex_ids=("S4377196282",), hosts=("figshare.com",), icon="figshare.png"
    ),
    _repository(
        "CERN Document Server",
        openalex_ids=("S4306402195",),
        hosts=("cds.cern.ch",),
        icon="cds.ico",
    ),
    _repository("theses.fr", openalex_ids=("S4406923047",), hosts=("theses.fr",)),
    _copy_archive(
        "DESY Publication Database",
        prefixes={"10.3204"},
        openalex_ids=("S4306400383", "S4306401365", "S4377196278"),
        hosts=("bib-pubdb1.desy.de",),
    ),
    _copy_archive(
        "RWTH Publications",
        prefixes={"10.18154"},
        openalex_ids=("S4306401033", "S4306401362"),
        hosts=("publications.rwth-aachen.de",),
    ),
    _copy_archive(
        "GSI Repository",
        prefixes={"10.15120"},
        openalex_ids=("S4306400339", "S4306401977"),
        hosts=("repository.gsi.de",),
    ),
    _repository(
        "Infoscience", openalex_ids=("S4306400487", "S4306400488"), hosts=("infoscience.epfl.ch",)
    ),
    _repository("ORBi", openalex_ids=("S4306401300",), hosts=("orbi.uliege.be",)),
    _repository("OSTI", openalex_ids=("S4306402487",), hosts=("osti.gov",)),
    _repository("Enlighten", hosts=("eprints.gla.ac.uk",)),
    _repository("Wageningen University & Research", hosts=("research.wur.nl",)),
    _repository("Aarhus University", hosts=("pure.au.dk",)),
    _copy_archive("ResearchGate", prefixes={"10.13140"}, hosts=("researchgate.net",)),
    # Résolveur des identifiants Handle, surtout ceux des archives institutionnelles.
    _repository("Handle", hosts=("hdl.handle.net",)),
    # Posters et diaporamas déposés sur F1000Research, hors de sa revue.
    _repository("F1000Research (posters et diaporamas)", prefixes={"10.7490"}),
    # Le serveur de preprints arXiv, que désigne aussi l'identifiant arXiv d'un document.
    _preprint_server(
        "arXiv",
        prefixes={"10.48550"},
        openalex_ids=("S4306400194", "S4393918464"),
        hosts=("arxiv.org",),
        fully_open=True,
        icon="arxiv.png",
    ),
    # Le préfixe 10.1101 couvre aussi les revues de Cold Spring Harbor (`10.1101/gad.…`).
    _preprint_server(
        "bioRxiv",
        prefixes={"10.1101", "10.64898"},
        openalex_ids=("S4306402567",),
        hosts=("biorxiv.org",),
        doi_suffix=re.compile(r"\d"),
        fully_open=True,
    ),
    _preprint_server(
        "medRxiv",
        prefixes={"10.1101", "10.64898"},
        openalex_ids=("S3005729997",),
        hosts=("medrxiv.org",),
        doi_suffix=re.compile(r"\d"),
        fully_open=True,
    ),
    # Discussions des revues de Copernicus et preprints EGUsphere : DOI `<revue>-<année>-<numéro>`. Un article publié a un DOI `<revue>-<volume>-<page>-<année>`, un commentaire d'évaluation un suffixe `-ac1`.
    _preprint_server(
        "Copernicus Discussions",
        prefixes={"10.5194"},
        hosts=("copernicus.org/preprints",),
        doi_suffix=re.compile(r"[a-z]+-\d{4}-\d+$"),
        fully_open=True,
    ),
    _preprint_server(
        "SSRN", prefixes={"10.2139"}, openalex_ids=("S4210172589",), hosts=("ssrn.com",)
    ),
    _preprint_server(
        "Research Square",
        prefixes={"10.21203"},
        openalex_ids=("S4306525896", "S4306402450"),
        hosts=("researchsquare.com",),
    ),
    _preprint_server(
        "Preprints.org",
        prefixes={"10.20944"},
        openalex_ids=("S6309402219",),
        hosts=("preprints.org",),
    ),
    _preprint_server(
        "ChemRxiv", prefixes={"10.26434"}, openalex_ids=("S4393918830",), hosts=("chemrxiv.org",)
    ),
    _preprint_server(
        "Authorea", prefixes={"10.22541"}, openalex_ids=("S4363604296",), hosts=("authorea.com",)
    ),
    # Le préfixe 10.2196 couvre aussi les revues de JMIR.
    _preprint_server("JMIR Preprints", prefixes={"10.2196"}, doi_suffix=re.compile(r"preprints\.")),
    # Les URL d'osf.io désignent plusieurs serveurs de preprints sans les distinguer : seule la source OpenAlex les départage.
    _preprint_server("OSF Preprints", prefixes={"10.31219"}, openalex_ids=("S4306401127",)),
    _preprint_server("PsyArXiv", prefixes={"10.31234"}, openalex_ids=("S4306401687",)),
    _preprint_server("SocArXiv", prefixes={"10.31235"}, openalex_ids=("S4306401238",)),
    _preprint_server(
        "EarthArXiv",
        prefixes={"10.31223"},
        openalex_ids=("S4306401273", "S4306402614"),
        hosts=("eartharxiv.org",),
    ),
    _preprint_server("AfricArXiv", openalex_ids=("S4306402219",)),
    _preprint_server("BioHackrXiv", openalex_ids=("S4306402587",)),
    _preprint_server("MindRxiv", openalex_ids=("S4306401745",)),
    _preprint_server("ECSarXiv", openalex_ids=("S4306402531",)),
    _preprint_server("SportRxiv", openalex_ids=("S4306402352",)),
    _preprint_server("Arabixiv", openalex_ids=("S4306400047",)),
    _preprint_server("EdArXiv", openalex_ids=("S4306402530",)),
    _preprint_server("EcoEvoRxiv", openalex_ids=("S4306402488",)),
    _publisher_platform(
        "Cairn", prefixes={"10.3917"}, openalex_ids=("S4406923042",), hosts=("cairn.info",)
    ),
    _publisher_platform(
        "OpenEdition",
        prefixes={"10.4000"},
        openalex_ids=("S4306402281", "S4306401026"),
        hosts=("openedition.org", "calenda.org", "hypotheses.org"),
        icon="openedition.png",
    ),
    _publisher_platform("Érudit", prefixes={"10.7202"}, hosts=("erudit.org",)),
    _publisher_platform("Persée", prefixes={"10.3406"}, hosts=("persee.fr",)),
    _publisher_platform(
        "SciELO",
        prefixes={"10.1590", "10.4067", "10.7476"},
        hosts=("scielo.br", "scielo.org", "scielo.cl"),
    ),
    _publisher_platform("Prairial", prefixes={"10.35562"}),
    _publisher_platform(
        "Episciences", prefixes={"10.46298", "10.23638"}, hosts=("episciences.org",)
    ),
    _publisher_platform("Centre Mersenne", prefixes={"10.5802"}, hosts=("centre-mersenne.org",)),
    _publisher_platform("Project MUSE", prefixes={"10.1353"}, hosts=("muse.jhu.edu",)),
    _publisher_platform("Université de Bordeaux", prefixes={"10.20870"}),
    # Éditeurs déposant leurs DOI chez DataCite, qu'OpenAlex range parmi les entrepôts. Leurs préfixes désignent l'éditeur lui-même, pas une plateforme d'éditeurs.
    _publisher_platform("Classiques Garnier", openalex_ids=("S7407051766", "S7407051950")),
    _publisher_platform(
        "Éditions et presses universitaires de Reims", openalex_ids=("S7407051763",)
    ),
    _publisher_platform("Underline Science", openalex_ids=("S7407053148",)),
    _publisher_platform("IUGG 2023", openalex_ids=("S7407051559",)),
    _publisher_platform("Association Universitaire de Génie Civil", openalex_ids=("S7407051738",)),
    _publisher_platform(
        "Association Française d'Etudes et de Recherches sur les Aérosols",
        openalex_ids=("S7407051736",),
    ),
)

PMC_ARTICLE_URL = "https://www.ncbi.nlm.nih.gov/pmc/articles/{}/"
"""Page d'un article de PubMed Central, à compléter par son PMCID."""

_BY_OPENALEX_ID = {i: p for p in KNOWN_PLATFORMS for i in p.openalex_ids}
_PUBLISHER_PLATFORM_PREFIXES = frozenset(
    prefix
    for p in KNOWN_PLATFORMS
    if p.platform_type is PlatformType.PUBLISHER_PLATFORM
    for prefix in p.doi_prefixes
)
_PLATFORMS_OF_PREFIX: dict[str, list[KnownPlatform]] = {
    prefix: [p for p in KNOWN_PLATFORMS if prefix in p.doi_prefixes]
    for prefix in {prefix for p in KNOWN_PLATFORMS for prefix in p.doi_prefixes}
}
"""Plateformes de chaque préfixe DOI, dans l'ordre de la liste."""


def known_platform_of_source(openalex_id: str) -> KnownPlatform | None:
    """Renvoie la plateforme de la liste dont `openalex_id` est une source OpenAlex."""
    return _BY_OPENALEX_ID.get(openalex_id)


def _platforms_of_doi(doi: str) -> list[KnownPlatform]:
    """Renvoie les plateformes de la liste dont le DOI normalisé `doi` a la forme : préfixe, et début de suffixe s'il est fixé."""
    prefix, _, suffix = doi.partition("/")
    return [
        p
        for p in _PLATFORMS_OF_PREFIX.get(prefix, ())
        if p.doi_suffix is None or p.doi_suffix.match(suffix)
    ]


def _platforms_of_doi_url(url: str) -> list[KnownPlatform]:
    """Renvoie les plateformes de la liste dont le DOI d'une URL doi.org a la forme."""
    if not is_host(url, "doi.org") or not (doi := DOI.normalize(url)):
        return []
    return _platforms_of_doi(doi)


def preprint_servers_of_doi(doi: str) -> tuple[KnownPlatform, ...]:
    """Renvoie les serveurs de preprints de la liste qui ont la forme du DOI normalisé `doi` : bioRxiv et medRxiv pour `10.1101/2020.…`, aucun pour `10.1101/gad.…`."""
    return tuple(
        p for p in _platforms_of_doi(doi) if p.platform_type is PlatformType.PREPRINT_SERVER
    )


def is_deposit_doi(doi: str, doc_type: str | None) -> bool:
    """Vrai pour un DOI de dépôt : DOI normalisé attribué par une plateforme de la liste à un document de type `doc_type`, dont la publication peut avoir un autre DOI. Serveur de preprints, archive de copies (DESY), dépôt de texte sur Zenodo."""
    return any(
        p.deposit_doc_types is None or doc_type in p.deposit_doc_types
        for p in _platforms_of_doi(doi)
    )


def is_fully_open(url: str) -> bool:
    """Vrai si `url` désigne une plateforme de la liste donnant librement accès à tout son contenu. Le DOI de plusieurs plateformes toutes ouvertes compte aussi (bioRxiv et medRxiv)."""
    if (known := _known_platform_of_url(url)) is not None:
        return known.fully_open
    platforms = _platforms_of_doi_url(url)
    return bool(platforms) and all(p.fully_open for p in platforms)


def preprint_copy_url(doi: str) -> str | None:
    """Renvoie l'adresse de la copie désignée par le DOI normalisé d'un serveur de preprints de la liste, ou `None` pour un autre DOI."""
    return f"https://doi.org/{doi}" if preprint_servers_of_doi(doi) else None


def _known_platform_of_url(url: str) -> KnownPlatform | None:
    """Renvoie la plateforme de la liste désignée par `url` : par son hôte, à défaut par le DOI d'une URL doi.org propre à une seule plateforme."""
    host = url_host(url)
    if not host:
        return None
    if is_hal_host(host):
        return HAL
    path = urlsplit(url).path
    for platform in KNOWN_PLATFORMS:
        if any(on_site(host, path, h) for h in platform.hosts):
            return platform
    platforms = _platforms_of_doi_url(url)
    return platforms[0] if len(platforms) == 1 else None


def known_platform_of_copy(url: str, openalex_id: str | None) -> KnownPlatform | None:
    """Renvoie la plateforme de la liste d'une copie : celle de son URL, à défaut celle de sa source OpenAlex."""
    if known := _known_platform_of_url(url):
        return known
    return known_platform_of_source(openalex_id) if openalex_id else None


_SHARED_HOST_TYPES = {"osf.io": PlatformType.REPOSITORY}
"""Type des hôtes de plusieurs plateformes : `osf.io` sert les serveurs de preprints d'OSF et ses projets."""


def platform_type_of_copy(url: str, openalex_id: str | None) -> PlatformType | None:
    """Renvoie le type de la plateforme de la liste d'une copie. Quand le DOI d'une URL doi.org désigne plusieurs plateformes de même type (bioRxiv et medRxiv), il donne ce type. Un hôte de plusieurs plateformes donne le type de `_SHARED_HOST_TYPES`."""
    if known := known_platform_of_copy(url, openalex_id):
        return known.platform_type
    types = {p.platform_type for p in _platforms_of_doi_url(url)}
    if len(types) == 1:
        return types.pop()
    return next((t for host, t in _SHARED_HOST_TYPES.items() if is_host(url, host)), None)


def is_publisher_platform_prefix(prefix: str) -> bool:
    """Vrai si `prefix` est le préfixe DOI d'une plateforme d'éditeurs. Une telle plateforme enregistre sous son préfixe les articles des revues diffusées : le titulaire du préfixe est la plateforme."""
    return prefix in _PUBLISHER_PLATFORM_PREFIXES


def names_platform(
    titles: Iterable[str | None], *, openalex_id: str | None, doi: str | None
) -> bool:
    """Vrai si la série décrite par une source désigne une plateforme : source OpenAlex de la liste (Cairn.info), ou titre qui nomme le serveur de preprints du DOI du document (« SSRN Electronic Journal » pour un DOI `10.2139`).

    Args:
        titles: titres de la série.
        doi: DOI du document.
    """
    if openalex_id and known_platform_of_source(openalex_id):
        return True
    servers = preprint_servers_of_doi(doi) if doi else ()
    return any(
        nested_titles(title, server.name) or compatible_titles(title, server.name)
        for server in servers
        for title in titles
        if title
    )


def preprint_servers_of_prefix(prefix: str) -> tuple[KnownPlatform, ...]:
    """Renvoie les serveurs de preprints dont `prefix` est un préfixe DOI, dans l'ordre de la liste."""
    return tuple(
        p
        for p in _PLATFORMS_OF_PREFIX.get(prefix, ())
        if p.platform_type is PlatformType.PREPRINT_SERVER
    )
