"""Identifiants recalculés par la tâche `remove_misplaced_identifiers` : retrait du DOI d'un avis, ajout du DOI du document corrigé, retour en arrière."""

from dataclasses import replace

from domain.source_records.identifiers import (
    SourceIdentifier,
    SourceIdentifierRole,
    SourceIdentifierType,
)
from domain.source_records.metadata_correction.misplaced_identifier import (
    IDENTIFIER_OF_ANOTHER_DOCUMENT,
    IssuerRecord,
)
from pipeline.transformation.publications.correction.correction_store import (
    CitedIdentifierPair,
    IdentifierUpdate,
)
from pipeline.transformation.publications.correction.misplaced_identifiers import (
    compute_updates,
    decide,
)

_NOTICE_DOI = "10.1038/s41567-023-02095-3"
_ARTICLE_DOI = "10.1038/s41567-021-01478-8"

_NOTICE = IssuerRecord(
    id=1,
    source="crossref",
    source_id=_NOTICE_DOI,
    titles=("addendum test of lepton universality",),
    doc_type="erratum",
    corrected_doi=_ARTICLE_DOI,
)
_DEPOSIT = IssuerRecord(
    id=2,
    source="hal",
    source_id="hal-1",
    titles=("test of lepton universality",),
    doc_type="article",
)
_PAIR = CitedIdentifierPair(2, SourceIdentifierType.DOI.value, _NOTICE_DOI, 1, 2)
"""Le dépôt HAL de l'article cite le DOI de l'addendum."""

_CITED = SourceIdentifier(SourceIdentifierType.DOI, _NOTICE_DOI, SourceIdentifierRole.SECONDARY)
_REMOVED = replace(_CITED, removed_by=IDENTIFIER_OF_ANOTHER_DOCUMENT)
_HAL = SourceIdentifier(SourceIdentifierType.HAL_ID, "hal-1", SourceIdentifierRole.PRIMARY)
_ADDED = SourceIdentifier(
    SourceIdentifierType.DOI,
    _ARTICLE_DOI,
    SourceIdentifierRole.SECONDARY,
    added_by=IDENTIFIER_OF_ANOTHER_DOCUMENT,
)


def _updates(notice: IssuerRecord, identifiers: tuple[SourceIdentifier, ...]):
    decisions = decide([_PAIR], {1: notice, 2: _DEPOSIT})
    return compute_updates({2: identifiers}, decisions)


def test_le_depot_recoit_le_doi_du_document_corrige():
    (update,) = _updates(_NOTICE, (_HAL, _CITED))
    assert update == IdentifierUpdate(2, (_HAL, _REMOVED, _ADDED))


def test_l_ajout_est_stable():
    """Un second passage sur les identifiants écrits ne change rien."""
    (update,) = _updates(_NOTICE, (_HAL, _CITED))
    assert _updates(_NOTICE, update.identifiers) == []


def test_sans_document_corrige_declare_le_doi_est_seulement_retire():
    (update,) = _updates(replace(_NOTICE, corrected_doi=None), (_HAL, _CITED))
    assert update == IdentifierUpdate(2, (_HAL, _REMOVED))


def test_le_retrait_et_l_ajout_suivent_la_regle():
    """L'avis retypé en article : le dépôt retrouve le DOI cité, et perd le DOI ajouté."""
    (update,) = _updates(_NOTICE, (_HAL, _CITED))
    (reverted,) = _updates(replace(_NOTICE, doc_type="article"), update.identifiers)
    assert reverted == IdentifierUpdate(2, (_HAL, _CITED))
