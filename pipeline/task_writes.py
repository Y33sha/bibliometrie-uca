"""Relevé des écritures de chaque tâche, pour la garde des écritures extérieures au pipeline (`pipeline.external_writes`).

L'API lit le relevé (`TASK_WRITES_FILE`) sans importer les phases, qui importent les moissonneurs. `uv run python -m pipeline.task_writes` le régénère. Un test vérifie qu'il suit les déclarations des tâches.
"""

import json
from pathlib import Path

from pipeline.graph import qualified_task_name
from pipeline.phases import PERIMETER_STRUCTURES, PHASES

TASK_WRITES_FILE = Path(__file__).with_name("task_writes.json")


def task_writes_document() -> dict[str, dict[str, object]]:
    """Renvoie, pour chaque tâche par nom qualifié, le libellé de sa phase et ses écritures déclarées. La tâche de l'orchestrateur a pour libellé son résumé."""
    document: dict[str, dict[str, object]] = {
        PERIMETER_STRUCTURES.name: {
            "label": PERIMETER_STRUCTURES.summary.rstrip("."),
            "writes": list(PERIMETER_STRUCTURES.writes),
        }
    }
    for phase in PHASES:
        for task in phase.tasks:
            document[qualified_task_name(phase.name, task.name)] = {
                "label": phase.label,
                "writes": list(task.writes),
            }
    return document


def render() -> str:
    """Renvoie le texte du relevé."""
    return json.dumps(task_writes_document(), ensure_ascii=False, indent=1) + "\n"


if __name__ == "__main__":
    TASK_WRITES_FILE.write_text(render())
    print(f"{TASK_WRITES_FILE} régénéré")
