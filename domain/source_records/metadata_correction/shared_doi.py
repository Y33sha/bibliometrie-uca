"""Cible du DOI partagé par plusieurs enregistrements sources.

Une forme secondaire DataCite (version, variante, pièce d'un jeu de données) qui déclare son œuvre principale, présente en base, donne au DOI partagé une cible : le DOI de cette œuvre (`doi_target`). Un DOI à suffixe de version a pour cible sa forme sans version ou sa version la plus récente (`version_targets`).
"""

from collections import defaultdict
from collections.abc import Iterable, Set
from enum import StrEnum
from typing import NamedTuple

from domain.documents.doc_types import DocType
from domain.documents.identifiers import doi_version, same_registrant


class DoiTargetRule(StrEnum):
    """Règle qui donne une cible au DOI d'une forme secondaire. Inscrite dans `doi_targets.rule`."""

    DATACITE_VERSION_TO_CONCEPT = "DATACITE_VERSION_TO_CONCEPT"
    """Version → concept (`IsVersionOf`)."""
    DATACITE_VARIANT_TO_PRIMARY = "DATACITE_VARIANT_TO_PRIMARY"
    """Copie de repository → version publiée (`IsVariantFormOf`)."""
    DATACITE_PACKAGE_PIECE = "DATACITE_PACKAGE_PIECE"
    """Pièce d'un dataset → dataset parent présent (`IsPartOf`, ou fichier complémentaire figshare)."""
    DOI_VERSION_TO_UNVERSIONED = "DOI_VERSION_TO_UNVERSIONED"
    """DOI à suffixe de version → sa forme sans version, DOI `primary` ou `derived` d'un enregistrement source."""
    DOI_VERSION_TO_LATEST = "DOI_VERSION_TO_LATEST"
    """DOI à suffixe de version → version de plus grand numéro en base."""


DATACITE_DIRECT_CONVERGENCE: dict[str, DoiTargetRule] = {
    "IsVersionOf": DoiTargetRule.DATACITE_VERSION_TO_CONCEPT,
    "IsVariantFormOf": DoiTargetRule.DATACITE_VARIANT_TO_PRIMARY,
}
"""Types de relation DataCite qui désignent l'œuvre principale par son DOI. La requête des candidats en tire son `CASE` et son filtre."""
DATACITE_PACKAGE_PIECE_RELATION = "IsPartOf"
"""Pièce d'un package : la requête exige en plus que le parent soit un dataset présent en base."""

# Fichier complémentaire figshare « Additional file [N] of T » : pièce de la collection figshare de titre T.
FIGSHARE_ITEM_DOI_PATTERN = r"^10\.6084/m9\.figshare\.[0-9]+$"
FIGSHARE_COLLECTION_DOI_PREFIX = "10.6084/m9.figshare.c."
FIGSHARE_ADDITIONAL_FILE_TITLE_PATTERN = r"^additional file( [0-9]+)? of "
"""Préfixe du titre normalisé (`normalize_text`) d'un fichier complémentaire figshare."""


def declares_same_work(
    case: DoiTargetRule, doc_type: str | None, own_doi: str | None, target_doi: str | None
) -> bool:
    """Vrai si la relation déclarée par un enregistrement source réunit son DOI `own_doi` et `target_doi` en une seule œuvre.

    Une pièce de dataset rejoint son parent, et deux DOI d'un même registrant forment une seule œuvre. Entre deux registrants, une copie de repository rejoint la forme publiée, sauf un enregistrement source `preprint`. Une version d'un autre registrant relie deux œuvres, comme un preprint arXiv et l'article publié.
    """
    if case is DoiTargetRule.DATACITE_PACKAGE_PIECE or same_registrant(own_doi, target_doi):
        return True
    return case is DoiTargetRule.DATACITE_VARIANT_TO_PRIMARY and doc_type != DocType.PREPRINT


class SecondaryFormDeclaration(NamedTuple):
    """Enregistrement source qui déclare son DOI forme secondaire de l'œuvre principale `target_doi`, présente en base, sous la règle `rule`."""

    id: int
    doc_type: str | None
    """Type après la correction unaire."""
    target_doi: str
    rule: DoiTargetRule


class DoiTarget(NamedTuple):
    """Cible du DOI d'une forme secondaire : le DOI de l'œuvre principale, et la règle qui relie les deux DOI."""

    doi: str
    target_doi: str
    rule: DoiTargetRule


def doi_target(declarations: Iterable[SecondaryFormDeclaration], *, doi: str) -> DoiTarget | None:
    """Renvoie la cible de `doi` quand un enregistrement source le déclare forme secondaire d'une autre forme de la même œuvre (cf. `declares_same_work`) : version → concept, variante → version publiée, fichier → dépôt parent."""
    declaration = next(
        (
            d
            for d in declarations
            if d.target_doi != doi and declares_same_work(d.rule, d.doc_type, doi, d.target_doi)
        ),
        None,
    )
    return DoiTarget(doi, declaration.target_doi, declaration.rule) if declaration else None


def version_targets(dois: Iterable[str], strong_dois: Set[str]) -> list[DoiTarget]:
    """Renvoie la cible de chaque DOI à suffixe de version de `dois` (`doi_version`) : sa forme sans version quand c'est un DOI de `strong_dois`, sinon la version de plus grand numéro parmi `dois`. La version la plus récente reste alors sans cible."""
    families: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for doi in set(dois):
        if (version := doi_version(doi)) is not None:
            families[version.unversioned].append((version.number, doi))
    targets: list[DoiTarget] = []
    for unversioned, versions in families.items():
        if unversioned in strong_dois:
            targets.extend(
                DoiTarget(doi, unversioned, DoiTargetRule.DOI_VERSION_TO_UNVERSIONED)
                for _, doi in versions
            )
            continue
        latest = max(versions)[1]
        targets.extend(
            DoiTarget(doi, latest, DoiTargetRule.DOI_VERSION_TO_LATEST)
            for _, doi in versions
            if doi != latest
        )
    return sorted(targets)
