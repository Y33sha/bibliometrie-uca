#!/usr/bin/env bash
# Installe uv, Python et Node aux versions du Dockerfile, pour l'intégration continue de GitLab.
#
# Équivalent GitLab des actions `setup-*` de GitHub. Les versions viennent de `versions-des-images.sh`, comme dans `.github/actions/versions-de-langage`.
#
# Usage : `installer-les-outils.sh [uv] [python] [node]` ; `python` exige `uv`. Les exécutables vont dans `$OUTILS_CI/bin`, à placer dans le PATH. Les archives de uv et de Node sont vérifiées par leur empreinte SHA-256 publiée.
set -euo pipefail

racine=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
eval "$("$racine/scripts/versions-des-images.sh")"

: "${OUTILS_CI:?répertoire où installer les outils}"
mkdir -p "$OUTILS_CI/bin"
telechargements=$(mktemp -d)

case $(uname -m) in
    x86_64) uv_cible=x86_64-unknown-linux-gnu node_cible=linux-x64 ;;
    aarch64) uv_cible=aarch64-unknown-linux-gnu node_cible=linux-arm64 ;;
    *) echo "Architecture non prise en charge : $(uname -m)" >&2; exit 1 ;;
esac

# Trois nouvelles tentatives sur toute erreur : les serveurs de téléchargement renvoient des erreurs passagères.
recuperer() {
    curl -fsSL --retry 3 --retry-all-errors "$@"
}

# Télécharge une archive et vérifie son empreinte, lue dans un fichier d'empreintes au format de `sha256sum`.
telecharger() {
    local url=$1 empreintes=$2 archive
    archive=$(basename "$url")
    recuperer -o "$telechargements/$archive" "$url"
    (cd "$telechargements" && grep " \*\?$archive\$" <<<"$empreintes" | sha256sum -c --quiet -)
}

for outil in "$@"; do
    case $outil in
        uv)
            url="https://github.com/astral-sh/uv/releases/download/$uv/uv-$uv_cible.tar.gz"
            empreintes=$(recuperer "$url.sha256")
            telecharger "$url" "$empreintes"
            tar -xzf "$telechargements/uv-$uv_cible.tar.gz" -C "$OUTILS_CI/bin" --strip-components=1
            ;;
        python)
            "$OUTILS_CI/bin/uv" python install "$python"
            ;;
        node)
            depot="https://nodejs.org/dist/latest-v$node.x"
            empreintes=$(recuperer "$depot/SHASUMS256.txt")
            archive=$(grep -o "node-v[0-9.]*-$node_cible\.tar\.gz" <<<"$empreintes" | head -1)
            telecharger "$depot/$archive" "$empreintes"
            mkdir -p "$OUTILS_CI/node"
            tar -xzf "$telechargements/$archive" -C "$OUTILS_CI/node" --strip-components=1
            ln -sf "$OUTILS_CI"/node/bin/* "$OUTILS_CI/bin/"
            ;;
        *)
            echo "Outil inconnu : $outil" >&2
            exit 1
            ;;
    esac
done
