"""Périmètre des publications : types de document admissibles, enregistrements sources écartés."""

from collections.abc import Sequence
from typing import NamedTuple

from domain.documents.doc_types import DocType
from domain.publications.metadata import normalized_title
from domain.source_records.identifiers import (
    SourceIdentifier,
    SourceIdentifierRole,
    SourceIdentifierType,
    active,
    own_dois,
    reconsidered,
)
from domain.source_records.keys import CONFIRMATION_ID_TYPES, is_multi_valued_key
from domain.sources.registry import AGGREGATOR_SOURCES, Source

OUT_OF_SCOPE_DOC_TYPES = frozenset(
    {
        DocType.PEER_REVIEW,
        DocType.PRACTICE_THESIS,
        DocType.MEMOIR,
        DocType.PHYSICAL_OBJECT,
        DocType.JOURNAL_ISSUE,
        DocType.ERRATUM,
        DocType.RETRACTION,
    }
)
"""Types de document exclus des publications. Un document de l'un de ces types reste sans publication. Ses enregistrements sources et ses contributions sources restent en base, sans contribution ni personne.

- `peer_review` : rapport d'évaluation d'un article.
- `practice_thesis`, `memoir` : thèse d'exercice et mémoire d'étudiant, surtout de DUMAS ; leurs auteurs sont de passage.
- `physical_object` : échantillon ou instrument identifié par un DOI DataCite (IGSN).
- `journal_issue` : numéro de revue, dirigé ou non ; ses articles sont des publications.
- `erratum`, `retraction` : erratum et avis de rétractation. La publication concernée les relie par leur DOI.
"""

PARTITIONED_OUT_OF_SCOPE_DOC_TYPES = frozenset(
    {DocType.PRACTICE_THESIS, DocType.MEMOIR, DocType.PHYSICAL_OBJECT, DocType.JOURNAL_ISSUE}
)
"""Types exclus qui entrent dans les partitions de la réconciliation. Une partition faite seulement de ces types et d'enregistrements d'agrégateurs de types génériques (`GENERIC_DOC_TYPES`) reste sans publication. Dans une autre partition, ces enregistrements sources restent hors de la publication. Un enregistrement OpenAlex jumeau d'une thèse d'exercice DUMAS ou d'un échantillon DataCite reste ainsi sans publication."""

GENERIC_DOC_TYPES = frozenset({DocType.THESIS, DocType.OTHER})
"""Types peu précis donnés par un agrégateur à un document d'un type exclu : `thesis` pour une thèse d'exercice, `other` pour un échantillon ou un numéro de revue. Donné par une autre source, `thesis` désigne une thèse de doctorat."""

_EXCLUDED_DOI_PREFIXES = frozenset({"10.60692"})
"""Préfixes DOI dont les enregistrements sources sont écartés de la réconciliation.

- `10.60692` : GRESIS (gresis.osc.int). Copies d'enregistrements OpenAlex aux titres traduits automatiquement, sans relation déclarée avec le DOI de l'éditeur.
"""

_PARATEXT_TITLES = frozenset(
    normalized_title(title)
    for title in (
        "Auteurs",
        "Acknowledgments",
        "Bibliographie",
        "Bibliographie sélective",
        "Collaborateurs",
        "Contributeurs",
        "Contributors",
        "Front Matter",
        "Frontmatter",
        "Index",
        "Index des notions",
        "Index des personnes",
        "Les auteurs",
        "List of Authors",
        "List of Contributors",
        "Liste des auteurs",
        "Notes on Contributors",
        "README.txt",
        "References",
        "Remerciements",
        "Sommaire",
        "Table des matières",
        "Table of Contents",
    )
)
"""Titres normalisés de paratexte : pages liminaires, listes d'auteurs, index, bibliographies. Leurs enregistrements sources sont écartés de la réconciliation."""


class MatchabilityFacts(NamedTuple):
    """Faits d'un enregistrement source lus par `is_matchable`."""

    source: str
    title_normalized: str | None
    urls: Sequence[str]
    """URL de copie, privées des dépôts HAL introuvables."""
    identifiers: Sequence[SourceIdentifier]
    """Identifiants de l'enregistrement source, avec leur statut."""
    primary_doi_target_recorded: bool = False
    """Le DOI `primary` a une cible dans `doi_targets`, et cette cible est le DOI `primary` d'un autre enregistrement source."""
    withdrawn_duplicate_dois: frozenset[str] = frozenset()
    """DOI de l'enregistrement source retirés par l'éditeur comme doublons d'un article original, DOI `primary` d'un autre enregistrement source (`withdrawn_original_doi`)."""


def is_matchable(facts: MatchabilityFacts) -> bool:
    """Vrai si l'enregistrement source entre dans la réconciliation. Il en est écarté si :

    - tous ses DOI propres (`own_dois`), quel que soit leur statut, ont un préfixe de `_EXCLUDED_DOI_PREFIXES` ;
    - il vient de DataCite et la cible de son DOI `primary` est le DOI `primary` d'un autre enregistrement source : il est une version, une copie ou une pièce de la publication représentée par cet enregistrement source ;
    - l'un de ses DOI actifs de rôle autre que `related` est celui d'un doublon retiré par l'éditeur, dont l'original est en base (`withdrawn_duplicate_dois`) : l'original représente la publication ;
    - son titre normalisé est dans `_PARATEXT_TITLES` ;
    - il vient d'une source de `AGGREGATOR_SOURCES` et il n'a aucun DOI actif de rôle autre que `related`, aucune URL de copie et aucune clé de confirmation active.

    Un DOI retiré par la réconciliation (`reconsidered`) compte comme actif : la réconciliation redécide de ce retrait à chaque passe.
    """
    own = own_dois(facts.identifiers)
    if own and all(doi.split("/", 1)[0] in _EXCLUDED_DOI_PREFIXES for doi in own):
        return False
    if facts.source == Source.DATACITE and facts.primary_doi_target_recorded:
        return False
    if any(
        i.id_type is SourceIdentifierType.DOI
        and i.role is not SourceIdentifierRole.RELATED
        and i.value in facts.withdrawn_duplicate_dois
        for i in active(reconsidered(facts.identifiers))
    ):
        return False
    if facts.title_normalized in _PARATEXT_TITLES:
        return False
    if facts.source in AGGREGATOR_SOURCES:
        return bool(facts.urls) or any(
            i.id_type in CONFIRMATION_ID_TYPES
            or is_multi_valued_key(i)
            or (
                i.id_type is SourceIdentifierType.DOI and i.role is not SourceIdentifierRole.RELATED
            )
            for i in active(reconsidered(facts.identifiers))
        )
    return True
