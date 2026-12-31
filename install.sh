#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
version=2.0.0-rc.12
prefix=/opt/bm-ols
dry=0
for arg in "$@"; do
  case "$arg" in --dry-run) dry=1;; *) echo "Usage: bash install.sh [--dry-run]" >&2; exit 2;; esac
done
py="$(command -v python3.12 || command -v python3 || true)"
[[ -n "$py" ]] && "$py" -c 'import sys; assert sys.version_info >= (3,9)' || { echo "Python 3.9+ required. AlmaLinux 9: dnf install python3 (review transaction)."; exit 1; }
echo "BM-OLS $version · adopt-safe manager only"
echo "Python: $py; install: $prefix; state: /var/lib/bm-ols"
echo "No changes to OLS, PHP, MariaDB, network, kernel, DNF, SSH or WordPress."
if [[ "$dry" = 1 ]]; then exit 0; fi
[[ "$EUID" = 0 ]] || { echo "Run as root to install.";exit 1; }
[[ ! -L "$prefix" && ! -L /var/lib/bm-ols ]] || exit 1
install -d -m 0755 "$prefix" "$prefix/releases"
install -d -m 0700 /var/lib/bm-ols
exec 9>"$prefix/.install.lock"; flock -n 9 || { echo "Another install in progress";exit 1; }
dest="$prefix/releases/$version"
for bin in /usr/bin/bm-ols /usr/local/bin/bm-ols /usr/bin/tienpv /usr/local/bin/tienpv; do
  [[ ! -e "$bin" && ! -L "$bin" || -L "$bin" && "$(readlink "$bin")" = "$prefix/launcher" ]] || { echo "Existing command at $bin; refusing overwrite"; exit 1; }
done
if [[ -e "$dest" ]]; then
  [[ -f "$dest/bmols/cli.py" ]] || { echo "Existing release is incomplete; remove $dest or use a new release."; exit 1; }
  echo "Version already present; repairing launcher and command links."
else
  stage="$(mktemp -d "$prefix/releases/.stage.XXXXXX")"
  trap 'rm -rf -- "$stage"' EXIT
  cp -a "$DIR/bmols" "$DIR/requirements-tui.txt" "$DIR/requirements-web.txt" "$DIR/LICENSE" "$DIR/THIRD_PARTY_NOTICES.md" "$stage/"
  if [[ -d "$DIR/licenses" ]]; then cp -a "$DIR/licenses" "$stage/"; fi
  if [[ -d "$DIR/web/dist" ]]; then mkdir "$stage/web";cp -a "$DIR/web/dist" "$stage/web/";fi
  find "$stage" -type l -print -quit | grep -q . && { echo "Unexpected symlink";exit 1; } || true
  chown -R root:root "$stage"; chmod -R go-w "$stage"; chmod 0755 "$stage" "$stage/bmols"; find "$stage" -type d -exec chmod 0755 {} +; find "$stage" -type f -exec chmod 0644 {} +
  "$py" -m compileall -q "$stage/bmols"
  PYTHONPATH="$stage" "$py" -m bmols.cli --version
  # Optional Rich; no package installation on adopt path. Install explicitly afterward.
  mv "$stage" "$dest"
fi
if [[ -L "$prefix/current" ]]; then
  previous="$(readlink "$prefix/current")"
  ln -s "$previous" "$prefix/.previous.$$";mv -Tf "$prefix/.previous.$$" "$prefix/previous"
fi
cat > "$prefix/.launcher.$$" <<EOF
#!/usr/bin/env bash
set -eu
export PYTHONPATH="$prefix/current"
export PYTHONNOUSERSITE=1
cd /
if [[ -x "$prefix/venv/bin/python" ]]; then exec "$prefix/venv/bin/python" -m bmols.cli "\$@"; fi
exec "$py" -m bmols.cli "\$@"
EOF
chmod 0755 "$prefix/.launcher.$$";mv -Tf "$prefix/.launcher.$$" "$prefix/launcher"
ln -s "releases/$version" "$prefix/.current.$$";mv -Tf "$prefix/.current.$$" "$prefix/current"
ln -sfn "$prefix/launcher" /usr/bin/bm-ols
ln -sfn "$prefix/launcher" /usr/local/bin/bm-ols
ln -sfn "$prefix/launcher" /usr/bin/tienpv
ln -sfn "$prefix/launcher" /usr/local/bin/tienpv
trap - EXIT
bm-ols --version
echo "Installed. Run 'tienpv' to open the menu, or 'bm-ols adopt'. Optional Rich: install in a dedicated venv; see README."
