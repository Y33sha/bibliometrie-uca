#!/usr/bin/env bash
# Contrôles du frontend, lancés par l'intégration continue de GitHub et par celle de GitLab.
#
# Attend Node et uv sur le PATH.
set -euxo pipefail

racine=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$racine/interfaces/frontend"

npm ci

# `--omit=dev` : seul `dependencies` part dans le bundle servi au navigateur. Seuil `moderate` : CVSS y classe les XSS et les pollutions de prototype, menaces propres au code de navigateur.
npm audit --omit=dev --audit-level=moderate

# L'outillage de construction produit le bundle : ses failles sont signalées sans bloquer, ses auteurs ne les corrigeant pas toujours.
npm audit --audit-level=moderate || true

npm run check

# `svelte/no-at-html-tags` : un `{@html}` hors des dérogations de `eslint.config.js` fait échouer l'intégration.
npm run lint

npm test
npm run build

# `schema.ts` suit le contrat OpenAPI de l'API.
contrat=$(mktemp -d)
(cd "$racine" && uv sync --locked --no-dev && uv run python -m interfaces.cli.dev.dump_openapi "$contrat/openapi.json")
npx openapi-typescript "$contrat/openapi.json" -o "$contrat/schema.ts"
diff -q src/lib/api/schema.ts "$contrat/schema.ts" ||
    { echo "schema.ts a dérivé de l'OpenAPI : lancer npm run types:gen puis commiter"; exit 1; }
