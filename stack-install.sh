#!/usr/bin/env bash
# BM-OLS stack installer for AlmaLinux 9.
# Installs OpenLiteSpeed, lsphp83 and MariaDB from their official repositories.
set -Eeuo pipefail
umask 022

OLS_VERSION="${OLS_VERSION:-1.9.6}"
MARIADB_SERIES="${MARIADB_SERIES:-10.11}"
dry=0
yes=0

for arg in "$@"; do
  case "$arg" in
    --dry-run) dry=1 ;;
    --yes|-y) yes=1 ;;
    *) echo "Usage: bash stack-install.sh [--dry-run] [--yes]" >&2; exit 2 ;;
  esac
done

[[ "$EUID" = 0 ]] || { echo "Run as root."; exit 1; }
[[ -r /etc/os-release ]] || { echo "Cannot read /etc/os-release."; exit 1; }
# shellcheck disable=SC1091
. /etc/os-release
[[ "${ID:-}" = "almalinux" ]] || { echo "Only AlmaLinux is supported."; exit 1; }
[[ "${VERSION_ID:-}" = 9 || "${VERSION_ID:-}" = 9.* ]] || { echo "Only AlmaLinux 9 is supported."; exit 1; }

for c in dnf systemctl rpm curl sha512sum awk; do
  command -v "$c" >/dev/null 2>&1 || { echo "$c is required."; exit 1; }
done

cat <<EOF
BM-OLS stack installer
- OpenLiteSpeed: ${OLS_VERSION}
- PHP: 8.3 (lsphp83) + WordPress extensions
- MariaDB: ${MARIADB_SERIES}
- Repositories: LiteSpeed, MariaDB, EPEL, Remi-safe (runtime libraries for lsphp83)
- WP-CLI: /usr/local/bin/wp
- Services: lsws, mariadb
- DB admin file: /root/bm-db.cnf (mode 600, local root socket)
EOF

if [[ "$dry" = 1 ]]; then
  echo "Dry run only. No changes made."
  echo "Will add EPEL, Remi-safe, LiteSpeed and MariaDB repositories, install packages, start services."
  echo "Will not change firewall, SSH, kernel, existing websites or OLS vhost configurations."
  exit 0
fi

if [[ -e /usr/local/lsws ]] && ! rpm -q openlitespeed >/dev/null 2>&1; then
  echo "Existing /usr/local/lsws was not installed by the openlitespeed RPM; refusing to overwrite." >&2
  exit 1
fi
if rpm -q mariadb-server >/dev/null 2>&1 && ! rpm -q MariaDB-server >/dev/null 2>&1; then
  echo "Distro mariadb-server is already installed; remove or migrate it before installing MariaDB ${MARIADB_SERIES}." >&2
  exit 1
fi

if [[ "$yes" != 1 ]]; then
  read -r -p "Continue? [y/N] " answer
  [[ "$answer" =~ ^[Yy]$ ]] || { echo "Cancelled."; exit 1; }
fi

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

# Import official repository signing keys.
install -d -m 0755 /etc/pki/rpm-gpg
curl -fsSL https://rpms.litespeedtech.com/centos/RPM-GPG-KEY-litespeed -o "$tmp/ls-old.key"
curl -fsSL https://rpms.litespeedtech.com/centos/RPM-GPG-KEY-litespeed2025 -o "$tmp/ls-new.key"
cat "$tmp/ls-old.key" "$tmp/ls-new.key" > /etc/pki/rpm-gpg/RPM-GPG-KEY-litespeed-all
curl -fsSL https://supplychain.mariadb.com/MariaDB-Server-GPG-KEY -o /etc/pki/rpm-gpg/MariaDB-Server-GPG-KEY
for k in 2021 2025 2026; do
  curl -fsSL "https://rpms.remirepo.net/RPM-GPG-KEY-remi${k}" -o "$tmp/remi${k}.key"
done
cat "$tmp/remi2021.key" "$tmp/remi2025.key" "$tmp/remi2026.key" > /etc/pki/rpm-gpg/RPM-GPG-KEY-remi-bm-ols
chmod 0644 /etc/pki/rpm-gpg/RPM-GPG-KEY-litespeed-all /etc/pki/rpm-gpg/MariaDB-Server-GPG-KEY /etc/pki/rpm-gpg/RPM-GPG-KEY-remi-bm-ols
rpm --import /etc/pki/rpm-gpg/RPM-GPG-KEY-litespeed-all
rpm --import /etc/pki/rpm-gpg/MariaDB-Server-GPG-KEY
rpm --import /etc/pki/rpm-gpg/RPM-GPG-KEY-remi-bm-ols

cat > /etc/yum.repos.d/bm-ols-litespeed.repo <<'EOF'
[litespeed]
name=LiteSpeed Tech Repository for AlmaLinux 9 - $basearch
baseurl=https://rpms.litespeedtech.com/centos/9/$basearch/
enabled=1
gpgcheck=1
repo_gpgcheck=0
gpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-litespeed-all
EOF

cat > /etc/yum.repos.d/bm-ols-mariadb.repo <<EOF
[mariadb-main]
name=MariaDB Server ${MARIADB_SERIES}
baseurl=https://dlm.mariadb.com/repo/mariadb-server/${MARIADB_SERIES}/yum/rhel/9/\$basearch
enabled=1
gpgcheck=1
module_hotfixes=1
gpgkey=file:///etc/pki/rpm-gpg/MariaDB-Server-GPG-KEY
EOF

cat > /etc/yum.repos.d/bm-ols-remi-safe.repo <<'EOF'
[remi-safe]
name=Safe Remi's RPM repository for AlmaLinux 9 - $basearch
baseurl=https://rpms.remirepo.net/enterprise/9/safe/$basearch/
enabled=1
gpgcheck=1
repo_gpgcheck=0
gpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-remi-bm-ols
EOF

echo "Installing EPEL..."
dnf -y install epel-release

echo "Installing OpenLiteSpeed and lsphp83..."
dnf -y --refresh install \
  "openlitespeed-${OLS_VERSION}" \
  lsphp83 lsphp83-common lsphp83-mysqlnd lsphp83-opcache lsphp83-pdo \
  lsphp83-xml lsphp83-mbstring lsphp83-gd lsphp83-bcmath lsphp83-intl \
  lsphp83-zip lsphp83-pecl-redis unzip certbot

echo "Installing MariaDB ${MARIADB_SERIES}..."
dnf -y install MariaDB-server MariaDB-client

[[ -x /usr/local/lsws/bin/openlitespeed ]] || { echo "openlitespeed binary missing." >&2; exit 1; }
[[ -x /usr/local/lsws/lsphp83/bin/lsphp ]] || { echo "lsphp83 binary missing." >&2; exit 1; }

# BM-OLS and WP-CLI expect a php binary at the lsphp83 path.
[[ -e /usr/local/lsws/lsphp83/bin/php ]] || ln -s lsphp /usr/local/lsws/lsphp83/bin/php
if ! command -v php >/dev/null 2>&1; then
  ln -sfn /usr/local/lsws/lsphp83/bin/php /usr/local/bin/php
fi
if [[ -d /usr/local/lsws/fcgi-bin && ! -e /usr/local/lsws/fcgi-bin/lsphp ]]; then
  ln -s /usr/local/lsws/lsphp83/bin/lsphp /usr/local/lsws/fcgi-bin/lsphp
fi

if [[ ! -x /usr/local/bin/wp ]]; then
  echo "Installing WP-CLI..."
  curl -fsSL https://raw.githubusercontent.com/wp-cli/builds/gh-pages/phar/wp-cli.phar -o "$tmp/wp-cli.phar"
  expected="$(curl -fsSL https://raw.githubusercontent.com/wp-cli/builds/gh-pages/phar/wp-cli.phar.sha512 | tr -d '[:space:]')"
  actual="$(sha512sum "$tmp/wp-cli.phar" | awk '{print $1}')"
  [[ "$actual" = "$expected" ]] || { echo "WP-CLI checksum mismatch." >&2; exit 1; }
  install -m 0755 "$tmp/wp-cli.phar" /usr/local/bin/wp
fi

if [[ ! -e /root/bm-db.cnf ]]; then
  cat > /root/bm-db.cnf <<'EOF'
[client]
user=root
socket=/var/lib/mysql/mysql.sock
EOF
  chmod 0600 /root/bm-db.cnf
fi

echo "Checking OpenLiteSpeed configuration..."
set +e
/usr/local/lsws/bin/openlitespeed -t
ols_test=$?
set -e
if [[ "$ols_test" -ge 2 ]]; then
  echo "OpenLiteSpeed config test failed (exit $ols_test)." >&2
  exit 1
fi
if [[ "$ols_test" = 1 ]]; then
  echo "OpenLiteSpeed config test returned warnings only; continuing."
fi

echo "Starting services..."
systemctl enable --now lsws || { systemctl status lsws --no-pager || true; exit 1; }
systemctl enable --now mariadb || { systemctl status mariadb --no-pager || true; exit 1; }

systemctl is-active --quiet lsws
systemctl is-active --quiet mariadb
ready=0
for _ in 1 2 3 4 5; do
  if mariadb --defaults-file=/root/bm-db.cnf -e 'SELECT 1' >/dev/null 2>&1; then ready=1; break; fi
  sleep 2
done
[[ "$ready" = 1 ]] || { echo "Cannot connect to MariaDB with /root/bm-db.cnf." >&2; exit 1; }

# Optional Rich UI for bm-ols menu; plain fallback works without it.
if ! /usr/bin/python3 -c 'import rich' >/dev/null 2>&1; then
  echo "Installing Rich for BM-OLS menu..."
  dnf -y install python3-pip >/dev/null 2>&1 || true
  /usr/bin/python3 -m pip install --quiet 'rich==14.1.0' >/dev/null 2>&1 || true
fi

echo "Stack installed."
echo "OpenLiteSpeed: $(/usr/local/lsws/bin/openlitespeed -v | head -1)"
echo "PHP: $(/usr/local/lsws/lsphp83/bin/php -v | head -1)"
echo "MariaDB: $(mariadb --version)"
echo "WP-CLI: $(/usr/local/lsws/lsphp83/bin/php /usr/local/bin/wp --info --allow-root 2>/dev/null | head -1 || echo installed)"
echo "Next: bm-ols adopt, then bm-ols menu -> 03 Tạo website WordPress"
echo "Optional OLS admin password: /usr/local/lsws/admin/misc/admpass.sh"
echo "Firewall was not changed. Open TCP 80/443 if external access is needed."
