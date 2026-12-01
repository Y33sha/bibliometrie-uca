#!/usr/bin/env bash
# Contrôles du backend, lancés par l'intégration continue de GitHub et par celle de GitLab.
#
# Attend uv sur le PATH, et un PostgreSQL sur 127.0.0.1:5432 avec le superutilisateur postgres, mot de passe postgres.
set -euxo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."

export DB_HOST=127.0.0.1
export DB_PORT=5432
export DB_NAME=postgres
export DB_OWNER_USER=postgres
export DB_OWNER_PASSWORD=postgres
# Rôles PostgreSQL de l'API (tests d'API) et du pipeline (fixtures), comme en production. Créés sur la base de test s'ils manquent.
export DB_APP_USER=bibliometrie_app
export DB_APP_PASSWORD=bibliometrie_app_ci
export DB_PIPELINE_USER=bibliometrie_pipeline
export DB_PIPELINE_PASSWORD=bibliometrie_pipeline_ci
# Valeurs factices : l'API refuse de démarrer sans elles, et les tests d'intégration déclenchent son cycle de vie.
export ADMIN_HASH=ci-placeholder-not-used
export SESSION_SECRET=ci-placeholder-session-secret-of-sufficient-length

# `--locked` : versions de `uv.lock`, celles du Dockerfile ; échoue si `uv.lock` ne suit plus `pyproject.toml`.
uv sync --locked

uv run deptry .
uv run pip-audit --skip-editable
uv run ruff check .
uv run ruff format --check .
uv run lint-imports
uv run pyrefly check

# Seuil global de couverture fixé dans `pyproject.toml`.
uv run python -m pytest tests/ --cov --cov-report=term-missing

# Couverture intégrale de la surface sensible : contrôle d'accès, bornes d'entrée, lecture seule, audit. Relevé de l'étape précédente.
uv run python -m coverage report --fail-under=100 \
    --include="interfaces/api/app.py,interfaces/api/session.py,interfaces/api/rate_limit.py,interfaces/api/deps.py,interfaces/api/params.py,interfaces/api/filters.py,interfaces/api/route_path.py,interfaces/api/spa.py,interfaces/api/routers/auth.py,infrastructure/db/read_only_guard.py,infrastructure/db/dml_guard.py,application/audit_log.py"
