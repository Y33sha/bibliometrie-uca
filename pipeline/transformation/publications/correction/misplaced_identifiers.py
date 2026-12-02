"""Tâche `remove_misplaced_identifiers` de la phase `metadata_correction` : retrait des identifiants cités qui désignent une autre œuvre (`misplaced_identifier`).

Un identifiant HAL, un DOI ou un NNT cité en rôle `secondary` est jugé en comparant son émetteur à l'émetteur de l'identifiant propre de l'enregistrement source qui le cite. Les noms d'auteur, plus coûteux à lire, sont lus pour les seules paires candidates. Le motif du retrait est inscrit dans `source_record_identifiers.removed_by`.

Chaque passage repart de tous les identifiants : un identifiant retiré par cette tâche redevient actif quand sa paire désigne une même œuvre.
"""

import logging
import time
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import replace
from typing import NamedTuple

from sqlalchemy import Connection

from domain.source_records.identifiers import SourceIdentifier, SourceIdentifierType, with_removals
from domain.source_records.metadata_correction.misplaced_identifier import (
    IDENTIFIER_OF_ANOTHER_WORK,
    DistinctWorkSignal,
    IssuerRecord,
    distinct_work_signals,
    is_candidate,
)
from pipeline.runtime.observability.log_format import BRANCH, LAST_BRANCH, inflect, quantity
from pipeline.runtime.observability.metrics import PhaseMetrics
from pipeline.transformation.publications.correction.correction_batches import persist_in_batches
from pipeline.transformation.publications.correction.correction_store import (
    CitedIdentifierPair,
    IdentifierStatusUpdate,
    SourceRecordCorrectionStore,
)

_OWNED_RULES = frozenset({IDENTIFIER_OF_ANOTHER_WORK})

Removals = dict[int, dict[tuple[SourceIdentifierType, str], str]]
"""Motif de retrait de chaque identifiant cité, par enregistrement source qui le cite."""


def candidate_pairs(
    pairs: Iterable[CitedIdentifierPair], issuers: Mapping[int, IssuerRecord]
) -> list[CitedIdentifierPair]:
    """Renvoie les paires candidates (`is_candidate`). Une paire aux deux émetteurs confondus désigne une même œuvre."""
    return [
        p
        for p in pairs
        if p.cited_issuer_id != p.own_issuer_id
        and p.cited_issuer_id in issuers
        and p.own_issuer_id in issuers
        and is_candidate(issuers[p.cited_issuer_id], issuers[p.own_issuer_id])
    ]


def decide_removals(
    candidates: Iterable[CitedIdentifierPair], issuers: Mapping[int, IssuerRecord]
) -> tuple[Removals, Counter[DistinctWorkSignal]]:
    """Renvoie les identifiants cités à retirer, et le décompte des signaux des paires retirées."""
    removals: Removals = {}
    signals: Counter[DistinctWorkSignal] = Counter()
    for p in candidates:
        found = distinct_work_signals(issuers[p.cited_issuer_id], issuers[p.own_issuer_id])
        if found:
            key = (SourceIdentifierType(p.id_type), p.value)
            removals.setdefault(p.holder_id, {})[key] = IDENTIFIER_OF_ANOTHER_WORK
            signals.update(found)
    return removals, signals


def compute_updates(
    identifiers: Mapping[int, tuple[SourceIdentifier, ...]], removals: Removals
) -> list[IdentifierStatusUpdate]:
    """Renvoie les identifiants aux statuts recalculés des enregistrements sources dont un statut change."""
    updates = []
    for source_record_id, current in identifiers.items():
        recomputed = with_removals(current, _OWNED_RULES, removals.get(source_record_id, {}))
        if recomputed != current:
            updates.append(IdentifierStatusUpdate(source_record_id, recomputed))
    return updates


class Plan(NamedTuple):
    """Décisions d'un passage de la tâche, avant écriture."""

    pairs: int
    """Identifiants cités examinés."""
    candidates: int
    """Paires aux titres éloignés."""
    removed: int
    """Identifiants cités retirés."""
    signals: Counter[DistinctWorkSignal]
    """Signaux des paires retirées."""
    updates: list[IdentifierStatusUpdate]


def plan(store: SourceRecordCorrectionStore) -> Plan:
    """Juge les identifiants cités et calcule les statuts à écrire, sans rien écrire."""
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
    removals, signals = decide_removals(candidates, issuers)
    holders = set(removals) | store.fetch_ids_with_removals(IDENTIFIER_OF_ANOTHER_WORK)
    return Plan(
        pairs=len(pairs),
        candidates=len(candidates),
        removed=sum(len(r) for r in removals.values()),
        signals=signals,
        updates=compute_updates(store.fetch_identifiers(holders), removals),
    )


def run(conn: Connection, logger: logging.Logger) -> PhaseMetrics:
    """Retire les identifiants cités qui désignent une autre œuvre, et rend actifs ceux qui désignent de nouveau une même œuvre.

    Renvoie les paires candidates, les enregistrements sources mis à jour, et le nombre d'identifiants retirés.
    """
    store = SourceRecordCorrectionStore(conn)
    t0 = time.perf_counter()
    decisions = plan(store)
    logger.info(
        "%s%s, dont %s aux titres éloignés",
        BRANCH,
        quantity(decisions.pairs, "identifiant cité", "identifiants cités"),
        quantity(decisions.candidates, "paire candidate", "paires candidates"),
    )
    logger.info(
        "%s%s %s",
        BRANCH,
        quantity(decisions.removed, "identifiant"),
        inflect(decisions.removed, "retiré"),
    )
    for signal, count in decisions.signals.most_common():
        logger.info("%s%s : %d", BRANCH, signal.value, count)
    written = persist_in_batches(conn, decisions.updates, store.persist_identifier_statuses)
    logger.info("%sTerminé en %.1fs", LAST_BRANCH, time.perf_counter() - t0)
    return PhaseMetrics(
        seen=decisions.candidates,
        updated=written,
        extras={IDENTIFIER_OF_ANOTHER_WORK: decisions.removed},
    )
