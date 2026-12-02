"""Correction unaire d'un enregistrement source : ses valeurs corrigées et la trace de ses corrections."""

from collections.abc import Mapping, Sequence
from typing import NamedTuple

from domain.documents.identifiers import HALId
from domain.source_records.corrections import (
    UNARY_KEYS,
    CorrectionKey,
    hydrate_raw_view,
    other_entries,
    stash_entry,
)
from domain.source_records.identifiers import (
    SourceIdentifier,
    SourceIdentifierRole,
    SourceIdentifierType,
    with_removals,
)
from domain.source_records.metadata_correction.rules import (
    MetadataCorrectionRule,
    MetadataForCorrection,
    NoticeOfDoi,
    doc_type_correction,
    is_dissertation_identifier,
    notice_doi_correction,
    origin_doc_type_correction,
)
from domain.types import JsonValue


class CorrectedSourceRecord(NamedTuple):
    """Valeurs corrigées d'un enregistrement source. Chaque champ a le nom de sa colonne de `source_records`."""

    doc_type: str | None
    urls: list[str] | None
    corrections: dict[str, JsonValue]
    """Colonne `corrections` complète : entrées de la correction unaire recalculées, entrées des autres sous-étapes gardées."""


class UnaryCorrection(NamedTuple):
    """Correction unaire d'un enregistrement source : ses colonnes corrigées et ses identifiants, aux statuts recalculés."""

    columns: CorrectedSourceRecord
    identifiers: tuple[SourceIdentifier, ...]
    rules: frozenset[str] = frozenset()
    """Règles de la correction unaire qui s'appliquent à l'enregistrement source."""


class UnknownIdentifiers(NamedTuple):
    """Identifiants inconnus de leur émetteur, retirés par la correction unaire."""

    hal_ids: frozenset[str] = frozenset()
    """Dépôts introuvables dans HAL."""
    dois: frozenset[str] = frozenset()
    """DOI inconnus de doi.org."""


_UNARY_IDENTIFIER_RULES = frozenset(
    {
        MetadataCorrectionRule.THESIS_WITH_SERIAL_TO_ARTICLE.value,
        MetadataCorrectionRule.HAL_DEPOSIT_MISSING_TO_REMOVED.value,
        MetadataCorrectionRule.UNRESOLVED_DOI_TO_NULL.value,
    }
)
"""Règles de retrait d'identifiants de la correction unaire."""


def corrected_doc_type(
    facts: MetadataForCorrection, corrections: Mapping[str, JsonValue]
) -> str | None:
    """Renvoie le type d'un enregistrement source après les règles de correction."""
    before = hydrate_raw_view(facts, corrections)
    corrected = doc_type_correction(before)
    return corrected.value if corrected is not None else before.doc_type


def correct_source_record(
    facts: MetadataForCorrection,
    identifiers: Sequence[SourceIdentifier],
    corrections: Mapping[str, JsonValue],
    *,
    origin_doc_type: str | None = None,
    unknown: UnknownIdentifiers = UnknownIdentifiers(),
    notice: NoticeOfDoi | None = None,
) -> UnaryCorrection | None:
    """Corrige un enregistrement source depuis ses valeurs d'avant correction, reconstruites à partir de `corrections` et de ses `identifiers`. Renvoie `None` si les valeurs courantes sont déjà les valeurs corrigées.

    Une conflation thèse-article corrigée en article perd ses identifiants de thèse (`is_dissertation_identifier`). Les identifiants inconnus de leur émetteur (`unknown`) sont retirés, avec les liens des dépôts HAL introuvables.

    Args:
        facts: valeurs courantes, éventuellement corrigées par un passage précédent.
        identifiers: tous les identifiants de l'enregistrement source, avec leur statut courant.
        corrections: colonne `corrections` courante.
        origin_doc_type: type corrigé du dépôt HAL d'origine de l'enregistrement source ScanR ; il prime sur son type.
        notice: erratum ou avis Crossref de l'un des DOI propres de l'enregistrement source (`notice_doi_correction`).
    """
    before = hydrate_raw_view(facts, corrections)
    corrected = doc_type_correction(before)
    new_corrections = other_entries(corrections, UNARY_KEYS)

    doc_type = before.doc_type
    doc_type_rule: str | None = None
    if corrected is not None and corrected.value != before.doc_type:
        doc_type, doc_type_rule = corrected.value, corrected.rule.value
    if origin := origin_doc_type_correction(doc_type, origin_doc_type):
        doc_type, doc_type_rule = origin.value, origin.rule.value
    if copy := notice_doi_correction(doc_type, before, notice):
        doc_type, doc_type_rule = copy.value, copy.rule.value
    rules: set[str] = set()
    if doc_type_rule is not None:
        new_corrections[CorrectionKey.DOC_TYPE] = stash_entry(before.doc_type, doc_type_rule)
        rules.add(doc_type_rule)

    removals: dict[tuple[SourceIdentifierType, str], str] = {}
    thesis_to_article = MetadataCorrectionRule.THESIS_WITH_SERIAL_TO_ARTICLE
    if corrected is not None and corrected.rule == thesis_to_article:
        for identifier in identifiers:
            if is_dissertation_identifier(identifier):
                removals.setdefault(identifier.key, thesis_to_article.value)

    urls = before.urls
    cited = {i.value for i in identifiers if i.id_type is SourceIdentifierType.HAL_ID}
    if not unknown.hal_ids.isdisjoint(cited):
        missing_rule = MetadataCorrectionRule.HAL_DEPOSIT_MISSING_TO_REMOVED.value
        for hal_id in cited & unknown.hal_ids:
            removals.setdefault((SourceIdentifierType.HAL_ID, hal_id), missing_rule)
        kept_urls = [u for u in urls or () if HALId.normalize(u) not in unknown.hal_ids]
        if len(kept_urls) != len(urls or ()):
            urls = kept_urls or None
            new_corrections[CorrectionKey.URLS] = stash_entry(before.urls, missing_rule)
            rules.add(missing_rule)

    for identifier in identifiers:
        if (
            identifier.id_type is SourceIdentifierType.DOI
            and identifier.role is not SourceIdentifierRole.RELATED
            and identifier.value in unknown.dois
        ):
            removals.setdefault(identifier.key, MetadataCorrectionRule.UNRESOLVED_DOI_TO_NULL.value)

    new_identifiers = with_removals(identifiers, _UNARY_IDENTIFIER_RULES, removals)
    columns = CorrectedSourceRecord(doc_type, urls, new_corrections)
    if columns == (
        facts.doc_type,
        facts.urls,
        dict(corrections),
    ) and new_identifiers == tuple(identifiers):
        return None
    rules |= {i.removed_by for i in new_identifiers if i.removed_by in _UNARY_IDENTIFIER_RULES}
    return UnaryCorrection(columns, new_identifiers, frozenset(rules))
