#!/usr/bin/env bash
# Analyse statique du backend : dépendances, vulnérabilités, lint, format, architecture, types. Lancée par `backend.sh` dans l'intégration continue, et par le hook pre-push.
#
# Les outils se lancent par `uv run python -m` : le contrôle d'application de Windows bloque les exécutables non signés posés dans un venv (« os error 4551 »), et l'interpréteur est signé.
set -euxo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."

uv run python -m deptry .
# Failles d'orjson 3.13.0 sans version corrigée : à retirer avec la montée d'orjson.
uv run python -m pip_audit --skip-editable \
  --ignore-vuln PYSEC-2026-4403 \
  --ignore-vuln PYSEC-2026-4404 \
  --ignore-vuln PYSEC-2026-4405 \
  --ignore-vuln PYSEC-2026-4406
uv run python -m ruff check .
uv run python -m ruff format --check .
# `import-linter`, sans point d'entrée module, se lance par sa fonction de console.
uv run python -c "from importlinter.cli import lint_imports_command; lint_imports_command()"
uv run python -m pyrefly check --summary=none
