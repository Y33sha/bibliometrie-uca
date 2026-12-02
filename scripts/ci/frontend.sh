#!/usr/bin/env bash
# Contrôles du frontend, lancés par l'intégration continue de GitHub et par celle de GitLab.
#
# Attend Node et uv sur le PATH.
set -euxo pipefail

racine=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$racine/interfaces/frontend"

npm ci

"$racine/scripts/ci/frontend-analyse-et-tests.sh"

# L'outillage de construction produit le bundle : ses failles sont signalées sans bloquer, ses auteurs ne les corrigeant pas toujours.
npm audit --audit-level=moderate || true

npm run build

"$racine/scripts/ci/frontend-contrat-openapi.sh"
