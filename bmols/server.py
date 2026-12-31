"""Server-side features: disk, PHP ini, resources, .htaccess toggles, permissions."""
from .core import *

PHP_BIN = "/usr/local/lsws/lsphp83/bin/php"
OVERRIDE_NAME = "99-bm-ols.ini"
PHP_KEYS = ["upload_max_filesize", "post_max_size", "memory_limit", "max_execution_time",
            "max_input_time", "max_input_vars", "opcache.enable", "opcache.jit", "opcache.jit_buffer_size",
            "disable_functions", "open_basedir"]


def _size(n):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}"
        n /= 1024.0


def disk_info():
    u = shutil.disk_usage("/")
    return {"mount": "/", "total": _size(u.total), "used": _size(u.used), "free": _size(u.free),
            "percent_used": round(u.used * 100.0 / u.total, 1) if u.total else 0}


def _quota_mount(path):
    target = os.path.realpath(str(path))
    best = None
    try:
        lines = Path("/proc/mounts").read_text(errors="replace").splitlines()
    except OSError:
        lines = []
    for line in lines:
        parts = line.split()
        if len(parts) < 2:
            continue
        mp = parts[1].replace("\\040", " ")
        if target == mp or target.startswith(mp.rstrip("/") + "/"):
            if best is None or len(mp) > len(best):
                best = mp
    if not best:
        raise BMError("Không xác định được mount point của website.")
    return best


def _quota_require(mount):
    r = run([exe("/usr/sbin/quotaon", "quotaon"), "-p", mount], check=False, timeout=15)
    txt = (r.stdout + r.stderr).decode("utf-8", "replace")
    if not re.search(r"(?mi)^\s*user quota on\s+.*\bis on\s*$", txt):
        raise BMError("Filesystem " + mount + " chưa bật user quota; không thể giới hạn dung lượng.")


def _quota_row(user, mount):
    txt = out([exe("/usr/sbin/repquota", "repquota"), "-O", "csv", "-u", mount], timeout=30,
              env={"PATH": "/usr/sbin:/usr/bin:/bin", "LANG": "C"})
    for line in txt.splitlines():
        parts = line.split(",")
        if parts and parts[0] == user:
            return parts
    return None


def _quota_bytes(kib):
    return max(0, int(kib)) * 1024


def _quota_limit_kib(value):
    raw = str(value).strip().lower()
    if raw in ("0", "none", "off", "unlimited", "khong"):
        return 0
    mm = re.fullmatch(r"(\d+)\s*([kmgt])i?b?", raw)
    if not mm:
        raise BMError("Giới hạn không hợp lệ (vd 500M, 2G, 0 = bỏ giới hạn).")
    mult = {"k": 1, "m": 1024, "g": 1024 * 1024, "t": 1024 * 1024 * 1024}[mm.group(2)]
    kib = int(mm.group(1)) * mult
    if kib <= 0:
        raise BMError("Giới hạn phải lớn hơn 0.")
    if kib < 1024:
        raise BMError("Giới hạn tối thiểu 1M.")
    return kib


def _quota_status(m, d):
    d = domain(d)
    s = m.site(d)
    u = pwd.getpwnam(s["owner"])
    mount = _quota_mount(s["path"])
    _quota_require(mount)
    parts = _quota_row(u.pw_name, mount)
    if parts and len(parts) >= 6:
        used = int(parts[3] or 0)
        soft = int(parts[4] or 0)
        hard = int(parts[5] or 0)
    else:
        used = soft = hard = 0
    return {"domain": d, "owner": s["owner"], "mount": mount,
            "used": _size(_quota_bytes(used)), "used_bytes": _quota_bytes(used),
            "soft_limit": _size(_quota_bytes(soft)) if soft else "không giới hạn",
            "hard_limit": _size(_quota_bytes(hard)) if hard else "không giới hạn",
            "limit": _size(_quota_bytes(hard)) if hard else "không giới hạn"}


def site_quota(m, d, limit=None):
    d = domain(d)
    if os.geteuid() != 0:
        raise BMError("Đặt quota website yêu cầu root.")
    if limit is None:
        return _quota_status(m, d)
    s = m.site(d)
    u = pwd.getpwnam(s["owner"])
    mount = _quota_mount(s["path"])
    _quota_require(mount)
    kib = _quota_limit_kib(limit)
    run([exe("/usr/sbin/setquota", "setquota"), "-u", u.pw_name, str(kib), str(kib), "0", "0", mount], timeout=30)
    m.event("site-quota", d + ":" + (str(kib) + "K" if kib else "0"))
    res = _quota_status(m, d)
    res["set"] = limit
    return res


def site_sizes(m):
    rows = []
    for r in m.rows("sites"):
        p = Path(r["path"])
        size = 0
        try:
            for base, dirs, files in os.walk(p):
                dirs[:] = [x for x in dirs if not (Path(base) / x).is_symlink()]
                for f in files:
                    fp = Path(base) / f
                    if not fp.is_symlink():
                        try:
                            size += fp.stat().st_size
                        except OSError:
                            pass
        except OSError:
            pass
        rows.append({"domain": r["domain"], "size": _size(size), "bytes": size})
    return sorted(rows, key=lambda x: -x["bytes"])


def _walk_files(roots, limit=20, min_bytes=1024 * 1024, max_seen=200000):
    skip = {"/proc", "/sys", "/dev", "/run"}
    found = []
    seen = 0
    for root in roots:
        rp = Path(root)
        if not rp.exists():
            continue
        for base, dirs, files in os.walk(rp):
            if base in skip or base.startswith("/proc/") or base.startswith("/sys/"):
                dirs[:] = []
                continue
            dirs[:] = [x for x in dirs if not (Path(base) / x).is_symlink()]
            for f in files:
                fp = Path(base) / f
                if fp.is_symlink():
                    continue
                try:
                    st = fp.stat()
                except OSError:
                    continue
                seen += 1
                if st.st_size >= min_bytes:
                    found.append((st.st_size, str(fp)))
            if seen >= max_seen:
                break
        if seen >= max_seen:
            break
    found.sort(reverse=True)
    return seen, [{"size": _size(s), "bytes": s, "path": p} for s, p in found[:limit]]


def large_files(m, domain_name=None, limit=20):
    if domain_name:
        roots = [m.site(domain_name)["path"]]
    else:
        roots = ["/home", "/var/www", "/srv/www", "/var/log", "/var/lib/mysql", "/usr/local/lsws"]
    seen, rows = _walk_files(roots, limit=limit)
    return {"scanned_files": seen, "root": roots[0] if len(roots) == 1 else "server", "files": rows}


def large_dirs(path, limit=15, depth=1):
    p = realdir(path)
    r = run([exe("du"), "-x", "-k", f"--max-depth={depth}", "--", str(p)], check=False, timeout=600)
    rows = []
    for line in (r.stdout or b"").decode("utf-8", "replace").splitlines():
        parts = line.split("\t", 1)
        if len(parts) == 2 and parts[0].strip().isdigit():
            rows.append({"size": _size(int(parts[0]) * 1024), "bytes": int(parts[0]) * 1024, "path": parts[1]})
    rows.sort(key=lambda x: -x["bytes"])
    return rows[:limit]


def server_large_dirs(limit=15):
    return large_dirs("/", limit=limit)


def site_large_dirs(m, domain_name, limit=15):
    return large_dirs(m.site(domain_name)["path"], limit=limit)


# --- PHP configuration ---------------------------------------------------------

def _php_bin():
    return exe(PHP_BIN, "/usr/bin/php")


def _php_scan_dir():
    r = run([_php_bin(), "--ini"], check=False, timeout=30)
    txt = (r.stdout + r.stderr).decode("utf-8", "replace")
    scan = re.search(r"Scan for additional \.ini files in:\s*(\S+)", txt)
    loaded = re.search(r"Loaded Configuration File:\s*(\S+)", txt)
    if scan and scan.group(1) not in ("(none)", "") and Path(scan.group(1)).is_dir():
        return Path(scan.group(1))
    if loaded and loaded.group(1) not in ("(none)", "") and Path(loaded.group(1)).parent.is_dir():
        return Path(loaded.group(1)).parent
    raise BMError("Không xác định được thư mục cấu hình PHP (php --ini).")


def _override_path():
    return _php_scan_dir() / OVERRIDE_NAME


def _read_override():
    try:
        path = _override_path()
    except BMError:
        return {}
    if not path.is_file():
        return {}
    data = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith(";") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        data[k.strip()] = v.strip()
    return data


def _write_override(data):
    path = _override_path()
    lines = ["; Managed by BM-OLS"] + [f"{k}={v}" for k, v in sorted(data.items())]
    atomic(path, ("\n".join(lines) + "\n").encode("utf-8"), 0o644)


def php_get(keys=None):
    keys = list(keys or PHP_KEYS)
    code = "$ks=json_decode($argv[1],true);$o=[];foreach($ks as $k){$o[$k]=ini_get($k);}echo json_encode($o);"
    r = run([_php_bin(), "-r", code, "--", json.dumps(keys)], check=False, timeout=30)
    txt = (r.stdout or b"").decode("utf-8", "replace").strip()
    out_data = {}
    try:
        out_data = json.loads(txt)
    except ValueError:
        out_data = {}
    override = _read_override()
    try:
        ovfile = str(_override_path()) if _has_override() else "chưa có"
    except BMError:
        ovfile = "chưa có"
    return {"override_file": ovfile, "values": out_data, "override": override}


def _has_override():
    try:
        return _override_path().is_file()
    except BMError:
        return False


def _ini_bytes(v):
    mm = re.fullmatch(r"(\d+)\s*([KMGkmg]?)", str(v).strip())
    if not mm:
        return 0
    mult = {"": 1, "K": 1024, "M": 1024 ** 2, "G": 1024 ** 3}[mm.group(2).upper()]
    return int(mm.group(1)) * mult


def _reload_lsws():
    root = Path("/usr/local/lsws")
    r = run([str(root / "bin/lswsctrl"), "restart"], check=False, timeout=120)
    if r.returncode:
        run(["systemctl", "restart", "lsws"], check=False, timeout=90)
    for _ in range(10):
        if out(["systemctl", "is-active", "lsws"], check=False).strip() == "active":
            return
        time.sleep(1)
    raise BMError("lsws không active sau khi đổi cấu hình PHP.")


def php_set(m, key, value):
    key = key.strip()
    value = str(value).strip()
    if key not in PHP_KEYS:
        raise BMError("Khóa PHP không được hỗ trợ: " + key)
    if (not value and key != "disable_functions") or "\n" in value or "\r" in value or len(value) > 500:
        raise BMError("Giá trị PHP không hợp lệ.")
    if key in ("upload_max_filesize", "post_max_size", "memory_limit", "opcache.jit_buffer_size") and not re.fullmatch(r"\d+[KMGkmg]?", value):
        raise BMError("Giá trị phải có dạng số + đơn vị (vd 256M).")
    if key in ("max_execution_time", "max_input_time", "max_input_vars") and not re.fullmatch(r"\d{1,7}", value):
        raise BMError("Giá trị phải là số nguyên.")
    if key in ("opcache.enable",) and value.lower() not in ("0", "1", "on", "off", "true", "false"):
        raise BMError("Giá trị phải là on/off hoặc 1/0.")
    data = _read_override()
    old = dict(data)
    data[key] = value
    _write_override(data)
    try:
        chk = run([_php_bin(), "-r", "echo ini_get('" + key + "');"], check=False, timeout=30)
        if chk.returncode != 0:
            raise BMError("PHP không đọc được cấu hình mới.")
    except BMError:
        if old:
            _write_override(old)
        else:
            try:
                _override_path().unlink(missing_ok=True)
            except BMError:
                pass
        raise
    if key == "upload_max_filesize":
        if _ini_bytes(data.get("post_max_size", "0")) < _ini_bytes(value):
            data["post_max_size"] = value
            _write_override(data)
    _reload_lsws()
    m.event("php-set", key + "=" + value)
    return {"key": key, "value": value, "override_file": str(_override_path())}


def php_jit(m, action):
    if action not in ("on", "off"):
        raise BMError("Hành động phải là on hoặc off.")
    data = _read_override()
    if action == "on":
        data["opcache.jit"] = "1255"
        data["opcache.jit_buffer_size"] = "64M"
    else:
        data["opcache.jit"] = "0"
    _write_override(data)
    _reload_lsws()
    m.event("php-jit-" + action, "opcache.jit")
    return {"action": action, "override_file": str(_override_path())}


def php_reset(m):
    path = _override_path()
    if path.is_file():
        path.unlink()
    _reload_lsws()
    m.event("php-reset", "override")
    return {"removed": str(path), "reset": True}


def php_extension(m, action, name):
    name = name.strip().lower()
    if action not in ("install", "remove"):
        raise BMError("Hành động phải là install hoặc remove.")
    if not re.fullmatch(r"[a-z][a-z0-9_-]{1,29}", name):
        raise BMError("Tên extension không hợp lệ.")
    base = name[4:] if name.startswith("php-") else name
    candidates = ["lsphp83-" + base, "lsphp83-pecl-" + base, "lsphp83-php-" + base]
    pkg = None
    out_txt = ""
    if action == "install":
        errs = []
        for cand in candidates:
            r = run([exe("dnf"), "-y", "install", cand], check=False, timeout=1800)
            txt = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace")
            if r.returncode == 0:
                pkg = cand; out_txt = txt[-1000:]; break
            errs.append(txt.strip().splitlines()[-1] if txt.strip() else cand)
        if pkg is None:
            raise BMError("Không cài được extension " + name + ": " + " | ".join(errs[-2:]))
    else:
        for cand in candidates:
            r = run([exe("rpm"), "-q", cand], check=False, timeout=30)
            if r.returncode == 0:
                pkg = cand; break
        if pkg is None:
            raise BMError("Extension " + name + " chưa được cài (không thấy gói lsphp83-*).")
        r = run([exe("dnf"), "-y", "remove", pkg], timeout=1800)
        out_txt = (r.stdout or b"").decode("utf-8", "replace")[-1000:]
    _reload_lsws()
    m.event("php-extension-" + action, name)
    return {"extension": name, "package": pkg, "action": action, "output": out_txt}


# --- Resources -----------------------------------------------------------------

def top_snapshot(lines=15):
    r = run([exe("ps"), "-eo", "pid,user,pcpu,pmem,rss,args", "--sort=-pcpu"], check=False, timeout=15)
    rows = (r.stdout or b"").decode("utf-8", "replace").splitlines()
    return "\n".join(rows[:max(1, lines) + 1])


def bandwidth():
    txt = Path("/proc/net/dev").read_text(errors="replace")
    rows = []
    for line in txt.splitlines()[2:]:
        if ":" not in line:
            continue
        name, data = line.split(":", 1)
        parts = data.split()
        if len(parts) >= 9:
            rows.append({"interface": name.strip(), "rx": _size(int(parts[0])), "tx": _size(int(parts[8])),
                         "rx_bytes": int(parts[0]), "tx_bytes": int(parts[8])})
    return rows


def ping_test(host="1.1.1.1", count=4):
    host = host.strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}", host):
        raise BMError("Host không hợp lệ.")
    count = max(1, min(int(count), 10))
    r = run([exe("ping"), "-c", str(count), "-W", "3", "--", host], check=False, timeout=60)
    txt = (r.stdout or b"").decode("utf-8", "replace") + (r.stderr or b"").decode("utf-8", "replace")
    return txt.strip() or "Không có phản hồi."


# --- .htaccess blocks and settings ---------------------------------------------

def _load_settings(m):
    p = m.root / "settings.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_settings(m, data):
    atomic(m.root / "settings.json", json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"), 0o600)


def _htaccess_set(m, d, key, body):
    d = domain(d)
    s = m.site(d)
    p = Path(s["path"]) / ".htaccess"
    if p.is_symlink():
        raise BMError(".htaccess là symlink; không ghi.")
    old = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
    begin = f"# BEGIN BM-OLS {key}"
    end = f"# END BM-OLS {key}"
    rx = re.compile(r"(?ms)^" + re.escape(begin) + r".*?^" + re.escape(end) + r"\r?\n?")
    if body is None:
        new = rx.sub("", old)
    else:
        block = begin + "\n" + body.strip("\n") + "\n" + end + "\n"
        if rx.search(old):
            new = rx.sub(lambda _m: block, old, count=1)
        else:
            new = old
            if new and not new.endswith("\n"):
                new += "\n"
            new += block
    if body is None and not p.is_file():
        return False
    if new == old:
        return False
    u = pwd.getpwnam(s["owner"])
    atomic(p, new.encode("utf-8"), 0o644)
    os.chown(p, u.pw_uid, u.pw_gid)
    os.chmod(p, 0o644)
    return True


def domain_redirect_set(m, d, url):
    d = domain(d)
    url = url.strip().rstrip("/")
    if not re.fullmatch(r"https?://[A-Za-z0-9.-]+(?::\d{1,5})?(/[^\s]*)?", url):
        raise BMError("URL chuyển hướng không hợp lệ (vd https://example.com).")
    body = "RewriteEngine On\nRewriteRule ^(.*)$ " + url + "/$1 [R=301,L]"
    _htaccess_set(m, d, "REDIRECT", body)
    m.event("domain-redirect-set", d + " -> " + url)
    return {"domain": d, "redirect": url}


def domain_redirect_remove(m, d):
    changed = _htaccess_set(m, d, "REDIRECT", None)
    m.event("domain-redirect-remove", d)
    return {"domain": d, "removed": changed}


def domain_redirect_get(m, d):
    s = m.site(d)
    p = Path(s["path"]) / ".htaccess"
    if not p.is_file():
        return {"domain": d, "redirect": None}
    txt = p.read_text(encoding="utf-8", errors="replace")
    mm = re.search(r"(?ms)^# BEGIN BM-OLS REDIRECT\s*RewriteEngine On\s*RewriteRule \^\(\.\*\)\$ (https?://\S+)/\$1", txt)
    return {"domain": d, "redirect": mm.group(1) if mm else None}


def ssl_redirect(m, d, action):
    d = domain(d)
    if action not in ("on", "off"):
        raise BMError("Hành động phải là on hoặc off.")
    if action == "on":
        body = ("RewriteEngine On\nRewriteCond %{HTTPS} !=on\n"
                "RewriteRule ^(.*)$ https://%{HTTP_HOST}/$1 [R=301,L]")
        _htaccess_set(m, d, "HTTPS", body)
    else:
        _htaccess_set(m, d, "HTTPS", None)
    m.event("ssl-redirect-" + action, d)
    return {"domain": d, "https_redirect": action}


def _hotlink_body(d, bypass):
    hosts = [d] + [x for x in bypass if x != d]
    conds = "\n".join("RewriteCond %{HTTP_REFERER} !^https?://(www\\.)?" + re.escape(h) + r"(?:[:/]|$) [NC]" for h in hosts)
    return ("RewriteEngine On\nRewriteCond %{HTTP_REFERER} !^$\n" + conds + "\n"
            r"RewriteRule \.(?:jpe?g|png|gif|webp|svg|bmp)$ - [F,NC,L]")


def hotlink_set(m, d, action):
    d = domain(d)
    if action not in ("on", "off"):
        raise BMError("Hành động phải là on hoặc off.")
    st = _load_settings(m)
    h = st.setdefault("hotlink", {})
    if action == "on":
        bypass = h.get(d, {}).get("bypass", [])
        h[d] = {"on": True, "bypass": bypass}
        _htaccess_set(m, d, "HOTLINK", _hotlink_body(d, bypass))
    else:
        if d in h:
            h[d]["on"] = False
        _htaccess_set(m, d, "HOTLINK", None)
    _save_settings(m, st)
    m.event("hotlink-" + action, d)
    return {"domain": d, "hotlink": action}


def hotlink_bypass_add(m, d, alias):
    d = domain(d)
    alias = domain(alias)
    st = _load_settings(m)
    h = st.setdefault("hotlink", {})
    entry = h.setdefault(d, {"on": False, "bypass": []})
    if alias not in entry["bypass"]:
        entry["bypass"].append(alias)
    if entry.get("on"):
        _htaccess_set(m, d, "HOTLINK", _hotlink_body(d, entry["bypass"]))
    _save_settings(m, st)
    m.event("hotlink-bypass-add", d + ":" + alias)
    return {"domain": d, "bypass": entry["bypass"], "hotlink_on": bool(entry.get("on"))}


def site_fix_perms(m, d):
    d = domain(d)
    if os.geteuid() != 0:
        raise BMError("Sửa quyền docroot yêu cầu root.")
    s = m.site(d)
    u = pwd.getpwnam(s["owner"])
    gid = u.pw_gid
    root = Path(s["path"])
    home = Path(u.pw_dir)
    if root.is_relative_to(home) and home.is_dir():
        try:
            os.chmod(home, 0o711)
        except OSError:
            pass
    logdir = Path("/var/log/bm-ols") / d
    if logdir.is_dir():
        try:
            os.chmod(logdir, 0o755)
        except OSError:
            pass
    dirs = files = 0
    for base, dnames, fnames in os.walk(root):
        bp = Path(base)
        os.chown(bp, u.pw_uid, gid)
        os.chmod(bp, 0o755)
        dirs += 1
        for f in fnames:
            fp = bp / f
            if fp.is_symlink():
                continue
            os.chown(fp, u.pw_uid, gid)
            os.chmod(fp, 0o600 if fp.name == "wp-config.php" else 0o644)
            files += 1
    m.event("site-fix-perms", d)
    return {"domain": d, "directories": dirs, "files": files}
