#!/usr/bin/env bash
set -Eeuo pipefail

REPO="https://github.com/tienpham214/bm_os.git"
BRANCH="main"

if ! command -v git >/dev/null 2>&1; then
  echo "git is required." >&2
  exit 1
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

git clone --depth 1 --branch "$BRANCH" "$REPO" "$TMP/bm_os"
cd "$TMP/bm_os"
bash install.sh "$@"
