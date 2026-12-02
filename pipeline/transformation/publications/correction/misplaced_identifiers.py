"""Tâche `remove_misplaced_identifiers` de la phase `metadata_correction` : retrait des identifiants mal attribués (`misplaced_identifier`).

Un identifiant HAL, un DOI ou un NNT de rôle `secondary` est jugé en comparant son émetteur à l'émetteur de l'identifiant propre de l'enregistrement source. Les noms d'auteur, plus coûteux à lire, sont lus pour les seules paires candidates. Un enregistrement source qui perd le DOI d'un avis Crossref reçoit le DOI du document corrigé. La règle est inscrite dans `source_record_identifiers.removed_by` et `added_by`.

Chaque passage repart de tous les identifiants : un identifiant retiré par cette tâche redevient actif quand sa paire désigne un même document.
"""

import logging
import time
from collections.abc import Iterable, Mapping
from dataclasses import replace
from typing import NamedTuple

from sqlalchemy import Connection

from domain.source_records.identifiers import (
    SourceIdentifier,
    SourceIdentifierRole,
    SourceIdentifierType,
    with_removals,
)
from domain.source_records.metadata_correction.misplaced_identifier import (
    IDENTIFIER_OF_ANOTHER_DOCUMENT,
    IssuerRecord,
    corrected_document_doi,
    distinct_document_signals,
    is_candidate,
)
from pipeline.runtime.observability.log_format import LAST_BRANCH, inflect, quantity
from pipeline.runtime.observability.metrics import PhaseMetrics
from pipeline.transformation.publications.correction.correction_batches import persist_in_batches
from pipeline.transformation.publications.correction.correction_store import (
    CitedIdentifierPair,
    IdentifierUpdate,
    SourceRecordCorrectionStore,
)

_OWNED_RULES = frozenset({IDENTIFIER_OF_ANOTHER_DOCUMENT})


class Decisions(NamedTuple):
    """Identifiants retirés et DOI ajoutés, par enregistrement source."""

    removals: dict[int, set[tuple[SourceIdentifierType, str]]]
    additions: dict[int, set[str]]
    """DOI du document corrigé, ajoutés en rôle `secondary` comme le DOI d'avis retiré."""


def candidate_pairs(
    pairs: Iterable[CitedIdentifierPair], issuers: Mapping[int, IssuerRecord]
) -> list[CitedIdentifierPair]:
    """Renvoie les paires candidates (`is_candidate`). Une paire aux deux émetteurs confondus désigne un même document."""
    return [
        p
        for p in pairs
        if p.cited_issuer_id != p.own_issuer_id
        and p.cited_issuer_id in issuers
        and p.own_issuer_id in issuers
        and is_candidate(issuers[p.cited_issuer_id], issuers[p.own_issuer_id])
    ]


def decide(
    candidates: Iterable[CitedIdentifierPair], issuers: Mapping[int, IssuerRecord]
) -> Decisions:
    """Renvoie les identifiants à retirer et les DOI à ajouter."""
    decisions = Decisions({}, {})
    for p in candidates:
        cited, own = issuers[p.cited_issuer_id], issuers[p.own_issuer_id]
        found = distinct_document_signals(cited, own)
        if not found:
            continue
        key = (SourceIdentifierType(p.id_type), p.value)
        decisions.removals.setdefault(p.holder_id, set()).add(key)
        if doi := corrected_document_doi(cited, own, found):
            decisions.additions.setdefault(p.holder_id, set()).add(doi)
    return decisions


def compute_updates(
    identifiers: Mapping[int, tuple[SourceIdentifier, ...]], decisions: Decisions
) -> list[IdentifierUpdate]:
    """Renvoie les identifiants recalculés des enregistrements sources dont un identifiant change. Un DOI ajouté déjà présent reste tel quel."""
    updates = []
    for source_record_id, current in identifiers.items():
        removals = dict.fromkeys(
            decisions.removals.get(source_record_id, ()), IDENTIFIER_OF_ANOTHER_DOCUMENT
        )
        given = tuple(i for i in current if i.added_by not in _OWNED_RULES)
        recomputed = with_removals(given, _OWNED_RULES, removals)
        present = {i.key for i in recomputed}
        recomputed += tuple(
            SourceIdentifier(
                SourceIdentifierType.DOI,
                doi,
                SourceIdentifierRole.SECONDARY,
                added_by=IDENTIFIER_OF_ANOTHER_DOCUMENT,
            )
            for doi in sorted(decisions.additions.get(source_record_id, ()))
            if (SourceIdentifierType.DOI, doi) not in present
        )
        if set(recomputed) != set(current):
            updates.append(IdentifierUpdate(source_record_id, recomputed))
    return updates


class Plan(NamedTuple):
    """Décisions d'un passage de la tâche, avant écriture."""

    candidates: int
    """Paires candidates (`is_candidate`)."""
    removed: int
    """Identifiants retirés."""
    updates: list[IdentifierUpdate]


def plan(store: SourceRecordCorrectionStore) -> Plan:
    """Juge les identifiants de rôle `secondary` et calcule les identifiants à écrire, sans rien écrire."""
    pairs = store.fetch_cited_identifier_pairs()
    issuers = store.fetch_issuer_records(
        {p.cited_issuer_id for p in pairs} | {p.own_issuer_id for p in pairs}
    )
    candidates = candidate_pairs(pairs, issuers)
    author_ids = {p.cited_issuer_id for p in candidates} | {p.own_issuer_id for p in candidates}
    names = store.fetch_author_names(author_ids)
    issuers = {
        i: replace(record, author_names=names.get(i, frozenset())) if i in author_ids else record
        for i, record in issuers.items()
    }
    decisions = decide(candidates, issuers)
    holders = (
        set(decisions.removals)
        | set(decisions.additions)
        | store.fetch_ids_corrected_by(IDENTIFIER_OF_ANOTHER_DOCUMENT)
    )
    return Plan(
        candidates=len(candidates),
        removed=sum(len(r) for r in decisions.removals.values()),
        updates=compute_updates(store.fetch_identifiers(holders), decisions),
    )


def run(conn: Connection, logger: logging.Logger) -> PhaseMetrics:
    """Retire les identifiants mal attribués, et rend actifs ceux qui désignent de nouveau le même document.

    Renvoie les paires candidates, les enregistrements sources mis à jour, et le nombre d'identifiants retirés.
    """
    store = SourceRecordCorrectionStore(conn)
    t0 = time.perf_counter()
    decisions = plan(store)
    written = persist_in_batches(conn, decisions.updates, store.persist_identifiers)
    logger.info(
        "%s%s %s en %.1f s",
        LAST_BRANCH,
        quantity(decisions.removed, "identifiant"),
        inflect(decisions.removed, "retiré"),
        time.perf_counter() - t0,
    )
    return PhaseMetrics(
        seen=decisions.candidates,
        updated=written,
        extras={IDENTIFIER_OF_ANOTHER_DOCUMENT: decisions.removed},
    )
