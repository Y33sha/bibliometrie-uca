"""Garde des écritures de l'administration pendant un run du pipeline.

Chaque écriture déclare ses données, recalculs immédiats compris (`Writes`). Une écriture qui gêne une tâche en cours d'exécution est refusée (423), avec le libellé de la phase de la tâche. Une écriture acceptée retarde le démarrage des tâches qu'elle gêne jusqu'à la fin de sa transaction. Une tâche de fond attend la fin des tâches qu'elle gêne (`deps._run_detached`).
"""

from fastapi import Depends, HTTPException, params, status
from sqlalchemy import Connection

from interfaces.api.deps import PERSON_MERGE_WRITES, PUBLISHER_MERGE_WRITES, DbConn
from pipeline.public import (
    CountryRecompute,
    PerimeterStructures,
    PublicationCountRecompute,
    PublicationPerimeterRecompute,
    PublicationRecompute,
    SerialRecompute,
    Writes,
    hold_hindered_tasks,
    task_label,
)

# ----- Structures et périmètres -----

STRUCTURE_CREATE = Writes(("structures.id",))
STRUCTURE_UPDATE = Writes(("structures",)) | PerimeterStructures.REFRESH_WRITES
STRUCTURE_DELETE = (
    Writes(("structures.id", "perimeters.root_structure_ids")) | PerimeterStructures.REFRESH_WRITES
)
STRUCTURE_RELATION_WRITE = Writes(("structure_relations.id",)) | PerimeterStructures.REFRESH_WRITES
STRUCTURE_FILIATION_CREATE = (
    Writes(("structure_filiations.id", "structures.start_date", "structures.end_date"))
    | PerimeterStructures.REFRESH_WRITES
)
STRUCTURE_FILIATION_DELETE = Writes(("structure_filiations.id",))
STRUCTURE_NAME_FORM_WRITE = Writes(("structure_name_forms",))
STRUCTURE_NAME_FORM_DELETE = Writes(("structure_name_forms.id",))
PERIMETER_WRITE = Writes(("perimeters",)) | PerimeterStructures.REFRESH_WRITES
PERIMETER_DELETE = Writes(("perimeters.id",))

# ----- Personnes et contributions -----

DISTINCT_PERSONS = Writes(("distinct_persons.id",))
PERSON_IDENTIFIER_STATUS = Writes(
    (
        "person_identifiers.status",
        "contribution_resolution_queue",
        "publication_contributions_queue",
    )
)
PERSON_IDENTIFIER_ADD = Writes(("person_identifiers", "publication_contributions_queue"))
PERSON_EXCLUSION = Writes(("persons.exclusion",)) | PublicationPerimeterRecompute.WRITES
PERSON_NAME = Writes(("persons", "person_name_forms.id", "publication_contributions_queue"))
PERSON_MERGE = PERSON_MERGE_WRITES | Writes(("publication_contributions_queue",))
PERSON_NAME_FORM_STATUS = Writes(("person_name_forms.status", "contribution_resolution_queue"))
CONTRIBUTION_REJECTION = (
    Writes(
        (
            "rejected_contributions.id",
            "confirmed_source_contributions.id",
            "contributions.person_id",
            "contributions.resolution_mode",
            "person_name_forms.id",
        )
    )
    | PublicationPerimeterRecompute.WRITES
)
"""Rejet d'une paire personne–publication : détachement de contributions, exclusion d'une contribution."""
ORPHAN_ASSIGNMENT = (
    Writes(
        (
            "persons.id",
            "person_name_forms",
            "rejected_contributions.id",
            "confirmed_source_contributions",
            "contributions.person_id",
            "contributions.resolution_mode",
        )
    )
    | PublicationPerimeterRecompute.WRITES
)

# ----- Adresses -----

ADDRESS_STRUCTURE_REVIEW = Writes(("address_structures.id",))
"""Le recalcul du périmètre suit en tâche de fond (`deps.bg_propagate_in_perimeter`)."""
ADDRESS_COUNTRY = (
    Writes(("address_country_candidates.id", "address_candidates_queue"))
    | CountryRecompute.RESOLVE_WRITES
)
"""Le recalcul des pays des contributions sources et des publications suit en tâche de fond (`deps.bg_propagate_countries`)."""

# ----- Revues, éditeurs, publications -----

SERIAL_FIELDS = Writes(
    (
        "serials.title",
        "serials.title_normalized",
        "serials.oa_model",
        "serials.serial_type",
        "serials.is_academic",
        "serials.manual_fields",
    )
)
"""Modification d'une revue qui garde son type et son modèle open access."""
SERIAL_REQUALIFICATION = SERIAL_FIELDS | SerialRecompute.REQUALIFY_WRITES
"""Modification d'une revue qui change son type ou son modèle open access : ses publications sont requalifiées."""
SERIAL_MERGE = Writes(("serial_title_decisions",)) | SerialRecompute.MERGE_WRITES
PUBLISHER_UPDATE = Writes(
    (
        "publishers.name",
        "publishers.name_normalized",
        "publishers.country",
        "publishers.publisher_type",
    )
)
PUBLISHER_MERGE = PUBLISHER_MERGE_WRITES | SERIAL_MERGE | PublicationCountRecompute.WRITES
PUBLICATION_MERGE = (
    Writes(
        (
            "manual_merges.id",
            "manual_merge_source_records.id",
            "contributions.person_id",
            "contributions.resolution_mode",
        )
    )
    | PublicationRecompute.RECONCILE_WRITES
    | PublicationRecompute.REALIGN_WRITES
    | PublicationPerimeterRecompute.WRITES
)

# ----- Réglages -----

CONFIG = Writes(("config",))


def hold_pipeline(conn: Connection, writes: Writes) -> None:
    """Prend, dans la transaction de `conn`, le verrou partagé des tâches gênées par `writes`. Lève une erreur 423 si l'une d'elles s'exécute."""
    running = hold_hindered_tasks(conn, writes)
    if running:
        phase = task_label(running[0])
        raise HTTPException(
            status.HTTP_423_LOCKED,
            detail=(
                f"Le pipeline exécute la phase « {phase} », qui écrit ces données. "
                "Réessayez à la fin de la phase."
            ),
        )


class PipelineGuard:
    """Dépendance d'une route d'écriture : `hold_pipeline` sur la connexion de la requête."""

    def __init__(self, writes: Writes) -> None:
        self.writes = writes

    def __call__(self, conn: DbConn) -> None:
        hold_pipeline(conn, self.writes)


def guarded(writes: Writes) -> list[params.Depends]:
    """Renvoie les dépendances d'une route d'écriture qui gêne les tâches écrivant `writes`, pour `dependencies=` du décorateur."""
    return [Depends(PipelineGuard(writes))]
