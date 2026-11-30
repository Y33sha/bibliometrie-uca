#!/usr/bin/env python3
"""Hook PreToolUse (Bash) — renvoie l'écriture des fichiers sources vers Write et Edit.

Les hooks de relecture (`presentism_guard`, `doc_style_guard`, `vale_check`, `renormalisation_guard`) se déclenchent sur Write et Edit. Une écriture par le shell leur échappe.

Formes détectées : `echo`, `printf` ou `cat` redirigés vers un fichier de code, `tee` vers un fichier de code, `sed -i`, écriture dans un `python -c`. Un script Python qui écrit des fichiers échappe à la détection.

Mécanisme : deny + motif.
"""

from __future__ import annotations

import json
import re
import sys

# Seuls les fichiers de code sont visés : .txt, .json, .md et .log restent des cibles de capture de sortie (`pytest > report.txt`).
SRC_CODE = r"\.(?:py|ts|tsx|js|jsx|svelte|vue|rs|go|java|rb|php|sql|sh|css|scss|html)(?![A-Za-z])"

AUTHOR_WRITE = re.compile(
    r"\b(?:echo|printf|cat)\b[^|;&]*?>\s*[^\s|;&<>]*"
    + SRC_CODE
    + r"|\btee\s+\S*"
    + SRC_CODE
    + r"|\bpython3?\s+-c\b[^\n]*(?:open\([^)]*['\"][wa]['\"]|\.write\()"
    + r"|\bsed\s+-i\b"
)


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    if payload.get("tool_name") != "Bash":
        return 0
    cmd = (payload.get("tool_input") or {}).get("command", "")
    if not AUTHOR_WRITE.search(cmd):
        return 0
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": (
                        "Commande refusée : rédaction d'un fichier source via le shell "
                        "(`echo >`, heredoc, `tee`, `sed -i`, `python -c ...write`). "
                        "Utilise Write pour créer un fichier, Edit pour en modifier un : "
                        "les hooks de relecture se déclenchent seulement sur ces outils."
                    ),
                }
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
