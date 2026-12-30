#!/usr/bin/env bash
# Update from a locally downloaded BM release with independently obtained digest.
set -Eeuo pipefail
umask 077
[[ "$EUID" = 0 ]] || { echo "Root required"; exit 1; }
[[ $# = 2 && "$2" =~ ^[a-fA-F0-9]{64}$ ]] || { echo "Usage: update.sh RELEASE.zip EXPECTED_SHA256"; exit 2; }
tmp="$(mktemp -d)";trap 'rm -rf "$tmp"' EXIT
zip="$tmp/release.zip"; expected="${2,,}"
cp -- "$1" "$zip"
[[ "$(sha256sum "$zip" | cut -d' ' -f1)" = "$expected" ]] || { echo "Digest mismatch";exit 1; }
python3.12 - "$zip" "$tmp" <<'PY'
import sys,zipfile,pathlib,stat
with zipfile.ZipFile(sys.argv[1]) as z:
    if sum(i.file_size for i in z.infolist())>250*1024**2:raise SystemExit("Package too big")
    seen=set()
    for i in z.infolist():
        p=pathlib.PurePosixPath(i.filename)
        if p.is_absolute() or ".." in p.parts or i.filename in seen or stat.S_ISLNK(i.external_attr>>16):raise SystemExit("Unsafe archive")
        seen.add(i.filename)
    z.extractall(sys.argv[2])
PY
[[ -f "$tmp/BM_OLS_Independent/install.sh" ]] || { echo "Invalid BM package";exit 1; }
if command -v bm-ols >/dev/null; then bm-ols checkpoint;fi
bash "$tmp/BM_OLS_Independent/install.sh"
