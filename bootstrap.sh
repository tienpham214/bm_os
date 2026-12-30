#!/usr/bin/env bash
set -Eeuo pipefail

BRANCH="main"
ARCHIVE="https://github.com/tienpham214/bm_os/archive/refs/heads/${BRANCH}.tar.gz"

with_stack=0
dry=0
install_args=()
stack_args=()
for arg in "$@"; do
  case "$arg" in
    --with-stack) with_stack=1 ;;
    --yes|-y) stack_args+=("$arg") ;;
    --dry-run) dry=1; install_args+=("$arg"); stack_args+=("$arg") ;;
    *) install_args+=("$arg"); stack_args+=("$arg") ;;
  esac
done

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
bash install.sh "${install_args[@]}"
if [[ "$with_stack" = 1 ]]; then
  bash stack-install.sh "${stack_args[@]}"
  if [[ "$dry" != 1 && -t 0 && -t 1 ]]; then
    if [[ -x /usr/bin/bm-ols ]]; then exec /usr/bin/bm-ols menu; fi
    exec bm-ols menu
  fi
fi
