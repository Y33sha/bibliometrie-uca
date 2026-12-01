#!/usr/bin/env bash
# Versions de Python, de Node et de uv portées par les images de production, et version de trivy portée par l'image de `docker-compose.yml`.
#
# Le Dockerfile épingle ses images par empreinte, ce qui l'oblige à en écrire la version en clair : il fait donc autorité, et rien d'autre n'a à la redéclarer. L'intégration continue y lit les outils qu'elle installe, et le contrôle d'avant envoi y confronte les fichiers de version du poste. `docker-compose.yml` joue le même rôle pour trivy.
#
# Écrit des lignes `clé=valeur`, telles que `$GITHUB_OUTPUT` les attend.
set -euo pipefail

racine=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
dockerfile="$racine/Dockerfile"
composition="$racine/docker-compose.yml"

python=$(sed -n 's|^FROM python:\([0-9][0-9.]*\)-.*|\1|p' "$dockerfile" | head -1)
node=$(sed -n 's|^FROM node:\([0-9][0-9.]*\)-.*|\1|p' "$dockerfile" | head -1)
uv=$(sed -n 's|^FROM ghcr.io/astral-sh/uv:\([0-9][0-9.]*\)@.*|\1|p' "$dockerfile" | head -1)
trivy=$(sed -n 's|^ *image: aquasec/trivy:\([0-9][0-9.]*\)@.*|\1|p' "$composition" | head -1)

for outil in python node uv trivy; do
    if [ -z "${!outil}" ]; then
        echo "Aucune image $outil lue dans $dockerfile ni dans $composition." >&2
        exit 1
    fi
done

echo "python=$python"
echo "node=$node"
echo "uv=$uv"
echo "trivy=$trivy"
