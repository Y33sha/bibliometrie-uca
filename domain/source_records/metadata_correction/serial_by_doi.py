"""Rattachement d'une revue à un enregistrement source via l'espace de noms de ses DOI.

Un enregistrement source à DOI mais sans revue reçoit la revue désignée par les espaces de noms de ses DOI (`domain/serials/doi_namespaces.py`). Un DOI inconnu de doi.org compte : son espace de noms désigne la revue, enregistrée ou non chez doi.org. Si ses DOI désignent plusieurs revues, il reste sans revue. Un livre ou un chapitre reste sans revue : un éditeur publie sous un même espace de noms une revue et des livres (EAC, `10.17184/eac.`), ou une revue et les livres de sa collection (Hermès chez CAIRN, `10.3917/herm.`). Les DOI de serveur de preprints restent hors du rattachement : la discussion d'un article Copernicus partage l'espace de noms de sa revue (`10.5194/acp-`).
"""

from collections.abc import Collection, Iterable, Mapping
from typing import NamedTuple

from domain.platforms.registry import preprint_servers_of_doi
from domain.serials.containers import is_book_or_chapter
from domain.serials.doi_namespaces import DoiNamespace, resolve_serial
from domain.source_records.corrections import (
    SERIAL_BY_DOI_KEYS,
    CorrectionKey,
    other_entries,
    raw_value,
    stash_entry,
)
from domain.source_records.identifiers import SourceIdentifier, own_dois
from domain.source_records.metadata_correction.rules import MetadataCorrectionRule
from domain.types import JsonValue

_SERIAL_BY_DOI_NAMESPACE = "SERIAL_BY_DOI_NAMESPACE"
"""Provenance inscrite dans `corrections.serial_id.corrected_by`."""

NAMESPACE_DOI_REMOVALS: tuple[str | None, ...] = (
    None,
    MetadataCorrectionRule.UNRESOLVED_DOI_TO_NULL,
)
"""Valeurs de `removed_by` des DOI retenus pour le rattachement : DOI actif, DOI inconnu de doi.org."""


def namespace_dois(identifiers: Iterable[SourceIdentifier]) -> set[str]:
    """Renvoie les DOI propres d'un enregistrement source (`own_dois`) retenus pour le rattachement par espace de noms."""
    return own_dois(i for i in identifiers if i.removed_by in NAMESPACE_DOI_REMOVALS)


class SerialAttachment(NamedTuple):
    """Revue d'un enregistrement source, et `corrections` complète."""

    serial_id: int | None
    corrections: dict[str, JsonValue]


def attach_serial_by_doi(
    serial_id: int | None,
    dois: Collection[str],
    raw_doc_type: str | None,
    source: str,
    corrections: Mapping[str, JsonValue],
    namespaces: Mapping[str, DoiNamespace],
) -> SerialAttachment:
    """Rattache une revue à un enregistrement source par l'espace de noms de ses DOI.

    Repart du `serial_id` d'avant correction et agit seulement s'il est nul. Quand les espaces de noms désignent une autre revue, ou aucune, la revue suit.
    """
    raw_serial_id = raw_value(corrections, CorrectionKey.SERIAL_ID, serial_id)
    new_corrections = other_entries(corrections, SERIAL_BY_DOI_KEYS)
    if raw_serial_id is not None or not dois or is_book_or_chapter(raw_doc_type, source):
        return SerialAttachment(raw_serial_id, new_corrections)
    serials = {
        ns.serial_id
        for doi in dois
        if not preprint_servers_of_doi(doi) and (ns := resolve_serial(doi, namespaces))
    }
    if len(serials) != 1:
        return SerialAttachment(None, new_corrections)
    new_corrections[CorrectionKey.SERIAL_ID] = stash_entry(None, _SERIAL_BY_DOI_NAMESPACE)
    return SerialAttachment(serials.pop(), new_corrections)
