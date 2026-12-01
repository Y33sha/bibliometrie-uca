#!/usr/bin/env python3
"""Hook PreToolUse (Bash) — garde-fous sur les commandes git de Claude Code.

Règle 1 : contournement des hooks git (`--no-verify` & co), au commit comme au push. Le pre-commit et le pre-push font partie du contrat du dépôt.

Règle 2 : indexation globale (`git add .`, `-A`, `-u`, `git commit -a`). Elle embarque les modifications d'autrui — l'utilisateur, ou un autre agent — présentes dans l'arbre de travail.

Règle 3 : commit par chemins. Tout `git commit` nomme ses chemins après `--`. Une indexation (`git add`, `git rm`, `git mv`, `git apply --cached` ou `--index`) est suivie, dans la même commande, d'un commit par chemins. Un index laissé plein est embarqué par le commit d'un autre agent.

Installation : .claude/settings.json

{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [
          { "type": "command",
            "command": "python \"$CLAUDE_PROJECT_DIR/.claude/hooks/commit_guard.py\"",
            "timeout": 10 }
        ]
      }
    ]
  }
}
"""

from __future__ import annotations

import json
import re
import sys

# --- Règle 1 : contournement des hooks git --------------------------------

BYPASS_RE = re.compile(r"--no-verify|--no-gpg-sign|HUSKY=0|SKIP=|PRE_COMMIT_ALLOW")

# --- Règle 2 : indexation globale -----------------------------------------

PROMISCUOUS_RE = re.compile(
    r"\bgit\s+(?:-C\s+\S+\s+)*add\s+(?:-A\b|--all\b|-u\b|--update\b|\.(?=\s|$)|\*(?=\s|$))"
    r"|\bgit\s+commit(?![\w-])(?=[^\n]*\s-(?:a\b|[a-zA-Z]*a[a-zA-Z]*\b))"
    r"|\bgit\s+stash\b(?!\s+list\b)"
    r"|\bgit\s+checkout\s+--\s+\.(?=\s|$)"
    r"|\bgit\s+reset\s+--hard\b"
)


# --- Règle 3 : commit par chemins -----------------------------------------

GIT_PREFIX = r"\bgit\s+(?:-C\s+\S+\s+)*"
STAGING_RE = re.compile(GIT_PREFIX + r"(?:(?:add|rm|mv)\b|apply\b[^\n]*?--(?:cached|index)\b)")
# `(?![\w-])` : `git commit-tree` part d'un arbre, sans lire l'index.
COMMIT_RE = re.compile(GIT_PREFIX + r"commit(?![\w-])")
# Le message d'un commit peut tenir sur plusieurs lignes : les chemins se cherchent dans tout le reste de la commande.
PATHS_RE = re.compile(r"\s--\s+\S")


def strip_heredocs(cmd: str) -> str:
    """Neutralise le corps des heredocs : ce n'est pas du shell."""
    out = cmd
    for m in re.finditer(r"<<-?\s*(['\"]?)(\w+)\1", cmd):
        delim = re.escape(m.group(2))
        body = re.compile(
            r"(<<-?\s*['\"]?" + delim + r"['\"]?)(.*?)(^\s*" + delim + r"\s*$)",
            re.DOTALL | re.MULTILINE,
        )
        out = body.sub(r"\1 <HEREDOC>", out)
    return out


def decide(decision: str, reason: str) -> int:
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": decision,
                    "permissionDecisionReason": reason,
                }
            }
        )
    )
    return 0


def check_bypass(cmd: str) -> int | None:
    if not BYPASS_RE.search(cmd):
        return None
    return decide(
        "deny",
        "Commande refusée : contournement des hooks git (`--no-verify` ou "
        "équivalent), au commit comme au push. Le pre-commit ne modifie aucun "
        "fichier ; le pre-push exécute les tests. Les deux font partie du contrat "
        "du dépôt et ne se désactivent pas.\n"
        "S'ils échouent, l'échec est le résultat : corrige la cause, ou remonte-la. "
        "Ne rejoue pas la commande avec un contournement, et ne propose pas de le "
        "faire.",
    )


def check_promiscuous(cmd: str) -> int | None:
    if not PROMISCUOUS_RE.search(cmd):
        return None
    return decide(
        "deny",
        "Commande refusée : opération indiscriminée sur l'arbre de travail "
        "(`git add .` / `-A` / `-u`, `git commit -a`, `git stash`, "
        "`git reset --hard`, `git checkout -- .`).\n"
        "L'arbre de travail contient des modifications qui ne sont pas les tiennes : "
        "celles de l'utilisatrice, ou celles d'une autre session. Tu n'as le droit "
        "de toucher qu'aux fichiers que tu as toi-même modifiés.\n"
        "Indexe-les explicitement, chemin par chemin : "
        "`git add chemin/vers/fichier.py autre/fichier.ts`.",
    )


def check_commit_by_path(cmd: str) -> int | None:
    commits = list(COMMIT_RE.finditer(cmd))
    for m in commits:
        if not PATHS_RE.search(cmd, m.end()):
            return decide(
                "deny",
                "Commande refusée : `git commit` sans chemins. Commite TOUJOURS par "
                'chemins : `git commit -m "..." -- chemin/a.py chemin/b.ts`. Un commit '
                "sans chemins embarque tout l'index, y compris ce qu'une autre session "
                "y a mis.",
            )
    staging = STAGING_RE.search(cmd)
    if staging and not any(m.start() > staging.start() for m in commits):
        return decide(
            "deny",
            "Commande refusée : indexation sans commit. Ne laisse jamais l'index "
            "plein : une autre session commiterait ton travail, ou toi le sien.\n"
            'Commite par chemins : `git commit -m "..." -- chemins`. Un fichier '
            "nouveau s'indexe dans la même commande que son commit : "
            '`git add -- nouveau.py && git commit -m "..." -- nouveau.py autre.py`.',
        )
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    if payload.get("tool_name") != "Bash":
        return 0

    raw = (payload.get("tool_input") or {}).get("command", "")
    if not raw.strip():
        return 0

    cmd = strip_heredocs(raw)

    for result in (
        check_bypass(cmd),
        check_promiscuous(cmd),
        check_commit_by_path(cmd),
    ):
        if result is not None:
            return result

    return 0


if __name__ == "__main__":
    sys.exit(main())
