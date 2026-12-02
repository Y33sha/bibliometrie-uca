#!/usr/bin/env bash
# Analyse et tests du frontend : vulnérabilités du bundle, types, lint, tests. Lancés par `frontend.sh` dans l'intégration continue, et par le hook pre-push.
#
# Attend les dépendances installées dans `interfaces/frontend/node_modules`.
set -euxo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../../interfaces/frontend"

# `--omit=dev` : seul `dependencies` part dans le bundle servi au navigateur. Seuil `moderate` : CVSS y classe les XSS et les pollutions de prototype, menaces propres au code de navigateur.
npm audit --omit=dev --audit-level=moderate

npm run check

# `svelte/no-at-html-tags` : un `{@html}` hors des dérogations de `eslint.config.js` fait échouer l'intégration.
npm run lint

npm test
