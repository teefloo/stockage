#!/usr/bin/env bash
# Construit le DMG macOS et joint les deux fichiers (versionné + nom stable)
# à la release GitHub du tag v<version>. Crée la release si elle n'existe pas
# et publie un brouillon existant pour ce tag. Si la release existe déjà et que
# le tag pointe sur un commit plus ancien que HEAD, les deux fichiers sont
# remplacés sur cette release ; le tag n'est jamais déplacé.
# Usage : bash scripts/publish_macos.sh
# Prérequis : gh installé et connecté (gh auth login), commits poussés sur la branche courante.
# Variables :
#   STOCKAGE_NOTES_FILE    fichier de notes pour une release créée (sinon notes générées par GitHub)
#   STOCKAGE_SKIP_BUILD=1  réutilise les DMG déjà présents dans release/
#   STOCKAGE_ALLOW_DIRTY=1 accepte des modifications non validées ou non poussées (tests)
set -euo pipefail
cd "$(dirname "$0")/.."

VERSION="$(sed -n 's/^[[:space:]]*"version": *"\([^"]*\)".*/\1/p' package.json | head -n 1)"
if [ -z "$VERSION" ]; then
  echo "Version introuvable dans package.json" >&2
  exit 1
fi
TAG="v${VERSION}"
DMG_VERSIONED="release/Stockage-${VERSION}-macOS.dmg"
DMG_STABLE="release/Stockage-macOS.dmg"

if ! command -v gh >/dev/null 2>&1; then
  echo "GitHub CLI (gh) introuvable. Installez-le : https://cli.github.com" >&2
  exit 1
fi
if ! gh auth status >/dev/null 2>&1; then
  echo "gh n'est pas connecté. Lancez : gh auth login" >&2
  exit 1
fi
if [ -n "${STOCKAGE_NOTES_FILE:-}" ] && [ ! -r "$STOCKAGE_NOTES_FILE" ]; then
  echo "Fichier de notes introuvable : ${STOCKAGE_NOTES_FILE}" >&2
  exit 1
fi

if [ "${STOCKAGE_ALLOW_DIRTY:-0}" != "1" ]; then
  if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
    echo "Des modifications ne sont pas validées : committez-les avant de publier." >&2
    exit 1
  fi
  BRANCH="$(git rev-parse --abbrev-ref HEAD)"
  REMOTE_SHA="$(git ls-remote origin "refs/heads/${BRANCH}" | awk '{print $1}')"
  if [ -z "$REMOTE_SHA" ]; then
    echo "La branche ${BRANCH} n'existe pas sur origin : poussez-la avant de publier." >&2
    exit 1
  fi
  HEAD_SHA="$(git rev-parse HEAD)"
  if [ "$HEAD_SHA" != "$REMOTE_SHA" ]; then
    echo "Des commits ne sont pas poussés sur origin/${BRANCH} : poussez-les avant de publier." >&2
    exit 1
  fi
  TAG_LINES="$(git ls-remote origin "refs/tags/${TAG}" "refs/tags/${TAG}^{}")"
  TAG_SHA="$(printf '%s\n' "$TAG_LINES" | awk '/\^\{\}$/ { peeled = $1 } END { print peeled }')"
  if [ -z "$TAG_SHA" ]; then
    TAG_SHA="$(printf '%s\n' "$TAG_LINES" | awk 'NF { print $1; exit }')"
  fi
  if [ -n "$TAG_SHA" ] && [ "$TAG_SHA" != "$HEAD_SHA" ]; then
    if ! gh release view "$TAG" >/dev/null 2>&1; then
      echo "Le tag ${TAG} pointe sur un autre commit que HEAD et aucune release n'existe pour ce tag : augmentez la version dans package.json." >&2
      exit 1
    fi
    echo "==> Le tag ${TAG} pointe sur un autre commit que HEAD : les fichiers de la release existante seront remplacés, le tag reste inchangé."
  fi
fi

if [ "${STOCKAGE_SKIP_BUILD:-0}" = "1" ]; then
  echo "==> Construction ignorée (STOCKAGE_SKIP_BUILD=1)"
else
  echo "==> Construction du DMG macOS"
  bash scripts/build_macos.sh
fi

for FILE in "$DMG_VERSIONED" "$DMG_STABLE"; do
  if [ ! -s "$FILE" ]; then
    echo "Fichier introuvable ou vide : ${FILE}" >&2
    exit 1
  fi
done
if ! cmp -s "$DMG_VERSIONED" "$DMG_STABLE"; then
  echo "${DMG_VERSIONED} et ${DMG_STABLE} sont différents : relancez la construction." >&2
  exit 1
fi

REPO_SLUG="$(gh repo view --json nameWithOwner --jq .nameWithOwner)"
echo "==> Publication sur ${REPO_SLUG} (${TAG})"
# Sortie : "<brouillon>\t<noms des fichiers séparés par des espaces>"
RELEASE_QUERY='[.isDraft, ([.assets[].name] | join(" "))] | @tsv'
PUBLISHED=0
if STATE="$(gh release view "$TAG" --json isDraft,assets --jq "$RELEASE_QUERY" 2>/dev/null)"; then
  echo "    Release existante : envoi des deux fichiers..."
  gh release upload "$TAG" "$DMG_VERSIONED" "$DMG_STABLE" --clobber
  if [ "${STATE%%$'\t'*}" = "true" ]; then
    echo "    Publication du brouillon..."
    gh release edit "$TAG" --draft=false
    PUBLISHED=1
  fi
else
  echo "    Création de la release ${TAG}..."
  CREATE_ARGS=(--target "$(git rev-parse HEAD)" --title "Stockage ${VERSION}")
  if [ -n "${STOCKAGE_NOTES_FILE:-}" ]; then
    CREATE_ARGS+=(--notes-file "$STOCKAGE_NOTES_FILE")
  else
    CREATE_ARGS+=(--generate-notes)
  fi
  gh release create "$TAG" "$DMG_VERSIONED" "$DMG_STABLE" "${CREATE_ARGS[@]}"
  PUBLISHED=1
fi

STATE="$(gh release view "$TAG" --json isDraft,assets --jq "$RELEASE_QUERY")"
if [ "${STATE%%$'\t'*}" = "true" ]; then
  echo "Erreur : la release ${TAG} est encore un brouillon." >&2
  exit 1
fi
ASSETS=" ${STATE#*$'\t'} "
for NAME in "Stockage-${VERSION}-macOS.dmg" "Stockage-macOS.dmg"; do
  case "$ASSETS" in
    *" $NAME "*) ;;
    *)
      echo "Erreur : ${NAME} est absent de la release ${TAG}." >&2
      exit 1
      ;;
  esac
done

if [ "$PUBLISHED" = "1" ]; then
  echo "Release publiée : le workflow Windows va joindre Stockage-Windows.exe automatiquement."
fi
echo "Terminé : ${DMG_VERSIONED} et ${DMG_STABLE} sont joints à la release ${TAG}."
echo "Lien stable : https://github.com/${REPO_SLUG}/releases/latest/download/Stockage-macOS.dmg"
