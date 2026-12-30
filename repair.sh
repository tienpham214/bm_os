#!/usr/bin/env bash
set -Eeuo pipefail
prefix=/opt/bm-ols
case "${1:---check}" in
--check)
  command -v bm-ols >/dev/null
  bm-ols --version
  bm-ols adopt
  echo "Read-only check; no service restart."
  ;;
--rollback-release)
  [[ "$EUID" = 0 ]] || exit 1
  exec 9>"$prefix/.install.lock";flock -n 9
  previous="$(readlink "$prefix/previous")"
  [[ "$previous" =~ ^releases/[0-9A-Za-z.-]+$ && -f "$prefix/$previous/bmols/cli.py" ]] || exit 1
  echo "Restoring manager code only: $previous"
  ln -s "$previous" "$prefix/.restore.$$";mv -Tf "$prefix/.restore.$$" "$prefix/current"
  bm-ols --version
  ;;
*) echo "Usage: repair.sh [--check|--rollback-release]";exit 2;;
esac
