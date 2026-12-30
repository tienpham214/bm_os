#!/usr/bin/env bash
set -Eeuo pipefail

BRANCH="main"
ARCHIVE="https://github.com/tienpham214/bm_os/archive/refs/heads/${BRANCH}.tar.gz"

if ! command -v curl >/dev/null 2>&1; then
  echo "curl is required." >&2
  exit 1
fi
if ! command -v tar >/dev/null 2>&1; then
  echo "tar is required." >&2
  exit 1
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

curl -fsSL "$ARCHIVE" -o "$TMP/bm_os.tar.gz"
tar -xzf "$TMP/bm_os.tar.gz" -C "$TMP"

cd "$TMP/bm_os-${BRANCH}"
bash install.sh "$@"
