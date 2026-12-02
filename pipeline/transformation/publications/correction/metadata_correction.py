"""Phase `metadata_correction` : écriture sur les enregistrements sources de leurs métadonnées corrigées.

Tâches (`pipeline.graph`), dans l'ordre du graphe :

- **correct_source_records** applique à chaque enregistrement source les règles de correction (`correct_source_record`). Il retire les identifiants et les liens des dépôts HAL introuvables, et les DOI inconnus de doi.org.
- **doi_targets** donne une cible au DOI d'une version, d'une copie de repository ou d'une pièce de dataset, déclaré par un enregistrement source DataCite.
- **remove_misplaced_identifiers** retire les identifiants mal attribués : identifiant HAL, DOI ou NNT de rôle `secondary` dont l'émetteur décrit un autre document.
- **decide_matchability** écarte de la réconciliation des enregistrements sources (`is_matchable`), d'après les valeurs corrigées.

Chaque tâche renvoie ses éléments examinés (`total`), mis à jour (`updated`), et son décompte par règle (`extras`).
"""

from __future__ import annotations

from collections.abc import Mapping

from pipeline.graph import Block, Phase, Task, in_transaction
from pipeline.runtime.observability.metrics import PhaseMetrics
from pipeline.transformation.publications.correction import (
    correct_unary,
    doi_targets,
    matchable,
    misplaced_identifiers,
)

_CHILDREN = (
    Task(
        "correct_source_records",
        summary="Corrige le type de document et les identifiants de chaque enregistrement source.",
        reads=(
            *(
                f"source_records.{column}"
                for column in (
                    "id",
                    "source",
                    "source_id",
                    "title",
                    "doc_type",
                    "serial_id",
                    "monograph_id",
                    "language",
                    "urls",
                    "corrections",
                    "source_extras",
                )
            ),
            "serials.serial_type",
            "monographs.proceedings",
            "doi_prefixes.publisher_id",
            "publishers.publisher_type",
            "language_forms",
            "source_contributions.source_record_id",
            "source_record_identifiers",
            # Dépôts HAL introuvables dans HAL.
            "failed_lookups",
            # DOI inconnus de doi.org.
            "dois.registered",
        ),
        writes=(
            "source_records.doc_type",
            "source_records.language",
            "source_records.urls",
            "source_records.corrections",
            "source_record_identifiers.removed_by",
            "source_record_locations",
            "source_record_keys_queue",
        ),
        # Revues, monographies et éditeurs vides, supprimés par `finalize`.
        previous_runs=(
            "source_records",
            "source_record_identifiers.removed_by",
            "serials.serial_type",
            "monographs.proceedings",
            "publishers.publisher_type",
        ),
        section="Corrections de métadonnées par document",
        run=in_transaction(correct_unary.run),
    ),
    Task(
        "doi_targets",
        summary="Relie le DOI d'une version, d'une copie de repository ou d'une pièce de dataset au DOI de la publication.",
        reads=(
            *(
                f"source_records.{column}"
                for column in (
                    "id",
                    "source",
                    "doc_type",
                    "title_normalized",
                    "publication_year",
                    "corrections",
                    "source_extras",
                )
            ),
            # DOI présents en base.
            "source_record_identifiers",
            # DOI inconnus de doi.org.
            "dois.registered",
        ),
        writes=("doi_targets", "source_record_keys_queue"),
        previous_runs=("source_records", "source_record_identifiers.removed_by", "doi_targets"),
        section="Cibles des DOI des versions, copies et pièces de dataset",
        run=in_transaction(doi_targets.run),
    ),
    Task(
        "remove_misplaced_identifiers",
        summary="Retire les identifiants mal attribués aux enregistrements sources.",
        reads=(
            *(
                f"source_records.{column}"
                for column in (
                    "id",
                    "source",
                    "source_id",
                    "doc_type",
                    "raw_doc_type",
                    "title_normalized",
                    "source_extras",
                    "biblio",
                )
            ),
            "source_record_identifiers",
            "doi_targets",
            # Noms des auteurs des deux émetteurs d'une paire candidate.
            "source_contributions.source_record_id",
            "source_contributions.contributor_information_id",
            "source_contributions.collective",
            "contributor_information",
        ),
        writes=(
            "source_record_identifiers.removed_by",
            # DOI du document corrigé, ajouté à l'enregistrement source qui perd le DOI d'un avis.
            "source_record_identifiers.added_by",
            "source_record_keys_queue",
        ),
        previous_runs=("source_records", "source_record_identifiers"),
        section="Retrait des identifiants mal attribués",
        run=in_transaction(misplaced_identifiers.run),
    ),
    Task(
        "decide_matchability",
        summary="Écarte de la réconciliation certains enregistrements sources.",
        reads=(
            *(
                f"source_records.{column}"
                for column in (
                    "id",
                    "source",
                    "source_id",
                    "title_normalized",
                    "urls",
                    "corrections",
                    "is_matchable",
                )
            ),
            "source_record_identifiers",
            "doi_targets",
            # Dépôts HAL introuvables dans HAL.
            "failed_lookups",
        ),
        writes=("source_records.is_matchable", "source_record_keys_queue"),
        # Retraits de DOI de la réconciliation, que `is_matchable` ignore (`reconsidered`).
        previous_runs=("source_records.is_matchable", "source_record_identifiers.removed_by"),
        section="Enregistrements sources écartés de la réconciliation",
        run=in_transaction(matchable.run),
    ),
)


def assemble(by_task: Mapping[str, PhaseMetrics]) -> PhaseMetrics:
    """Renvoie les métriques de la phase : compteurs des tâches, chiffres par tâche, et décompte par règle."""
    metrics = PhaseMetrics()
    for task_metrics in by_task.values():
        metrics.add(seen=task_metrics.total, updated=task_metrics.updated)
    # Chiffres à plat, `{tâche}_{examined,corrected}`, disposés en matrice par l'interface.
    metrics.details["summary"] = {
        f"{name}_{column}": value
        for name, task_metrics in by_task.items()
        for column, value in (
            ("examined", task_metrics.total),
            ("corrected", task_metrics.updated),
        )
    }
    counts = [item for task_metrics in by_task.values() for item in task_metrics.extras.items()]
    counts.sort(key=lambda kc: kc[1], reverse=True)
    metrics.details["table"] = {"rows": [{"key": key, "count": count} for key, count in counts]}
    return metrics


PHASE = Phase(
    "metadata_correction",
    "Correction des enregistrements sources",
    _CHILDREN,
    Block.SOURCE_RECORDS,
    assemble=assemble,
)
