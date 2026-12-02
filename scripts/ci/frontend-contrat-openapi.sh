#!/usr/bin/env bash
# Concordance de `schema.ts` et du contrat OpenAPI de l'API. Lancée par `frontend.sh` dans l'intégration continue, et par le hook pre-commit.
#
# Attend uv sur le PATH, et les dépendances installées dans `interfaces/frontend/node_modules`. Correction : `npm run types:gen` dans `interfaces/frontend`.
set -euxo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."

contrat=$(mktemp -d)
trap 'rm -rf "$contrat"' EXIT

uv run --locked --no-dev python -m interfaces.cli.dev.dump_openapi "$contrat/openapi.json"
(cd interfaces/frontend && npx openapi-typescript "$contrat/openapi.json" -o "$contrat/schema.ts")
diff -q interfaces/frontend/src/lib/api/schema.ts "$contrat/schema.ts" ||
    { echo "schema.ts a dérivé de l'OpenAPI : lancer npm run types:gen puis commiter"; exit 1; }
