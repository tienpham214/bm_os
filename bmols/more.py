"""Additional management features (WordPress, database, logs, backups, checks)."""
from .core import *
from .operations import db_cmd


MU_PLUGINS = {
    "heartbeat": ("bm-ols-heartbeat.php", """<?php
// Managed by BM-OLS: limit WordPress Heartbeat API load.
add_filter('heartbeat_settings', function ($settings) {
    $settings['interval'] = 60;
    return $settings;
});
add_filter('heartbeat_send', function ($response, $screen_id) {
    if (!in_array($screen_id, array('post', 'post-new'), true)) {
        return array();
    }
    return $response;
}, 10, 2);
"""),
    "xmlrpc": ("bm-ols-xmlrpc.php", """<?php
// Managed by BM-OLS: disable XML-RPC.
add_filter('xmlrpc_enabled', '__return_false');
add_filter('xmlrpc_methods', function ($methods) {
    return array();
});
"""),
}

VERSION_RE = re.compile(r"^\d+\.\d+(?:\.\d+)?(?:[-.][A-Za-z0-9]+)?$")
SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")


def _mu_target(m, d, key):
    s = m.site(d)
    docroot = Path(s["path"])
    content = docroot / "wp-content"
    if not content.is_dir() or content.is_symlink():
        raise BMError("Website không có thư mục wp-content.")
    mu = content / "mu-plugins"
    if mu.is_symlink():
        raise BMError("mu-plugins là symlink; không ghi.")
    fname, text = MU_PLUGINS[key]
    return docroot, content, mu, mu / fname, text


def _toggle_mu(m, d, key, action):
    d = domain(d)
    if action not in ("on", "off"):
        raise BMError("Hành động phải là on hoặc off.")
    docroot, content, mu, target, text = _mu_target(m, d, key)
    if action == "on":
        u = pwd.getpwnam(m.site(d)["owner"])
        mu.mkdir(mode=0o755, exist_ok=True)
        os.chown(mu, u.pw_uid, u.pw_gid)
        os.chmod(mu, 0o755)
        target.write_text(text, encoding="utf-8")
        os.chown(target, u.pw_uid, u.pw_gid)
        os.chmod(target, 0o644)
    else:
        target.unlink(missing_ok=True)
    m.event("wp-" + key + "-" + action, d)
    return {"domain": d, "feature": key, "state": action, "file": str(target)}


def wp_heartbeat(m, d, action):
    return _toggle_mu(m, d, "heartbeat", action)


def wp_xmlrpc(m, d, action):
    return _toggle_mu(m, d, "xmlrpc", action)


def wp_update_all(m, d):
    d = domain(d)
    steps = [("core", ["core", "update"]), ("plugins", ["plugin", "update", "--all"]),
             ("themes", ["theme", "update", "--all"]), ("db", ["core", "update-db"])]
    result = {}
    with m.lock():
        for name, args in steps:
            result[name] = m.wp(d, args, timeout=7200)
    m.event("wp-update-all", d)
    return result


def wp_downgrade_core(m, d, version):
    d = domain(d)
    version = version.strip()
    if not VERSION_RE.fullmatch(version):
        raise BMError("Phiên bản core không hợp lệ (vd 6.7.2).")
    with m.lock():
        result = m.wp(d, ["core", "update", "--version=" + version, "--force"], timeout=7200)
        m.wp(d, ["core", "update-db"], timeout=3600)
    m.event("wp-downgrade-core", d + ":" + version)
    return {"domain": d, "version": version, "result": result}


def wp_downgrade_plugin(m, d, slug, version):
    d = domain(d)
    slug = slug.strip()
    version = version.strip()
    if not SLUG_RE.fullmatch(slug):
        raise BMError("Slug plugin không hợp lệ.")
    if not VERSION_RE.fullmatch(version):
        raise BMError("Phiên bản plugin không hợp lệ (vd 1.2.3).")
    with m.lock():
        result = m.wp(d, ["plugin", "install", slug, "--version=" + version, "--force"], timeout=1800)
    m.event("wp-downgrade-plugin", d + ":" + slug + "@" + version)
    return {"domain": d, "plugin": slug, "version": version, "result": result}


def wp_reinstall_core(m, d):
    d = domain(d)
    with m.lock():
        result = m.wp(d, ["core", "download", "--force"], timeout=1800)
    m.event("wp-reinstall-core", d)
    return {"domain": d, "result": result}


def wp_set_url(m, d, url):
    d = domain(d)
    url = url.strip().rstrip("/")
    mm = re.fullmatch(r"(https?)://([A-Za-z0-9.-]+)(?::(\d{1,5}))?(/[^\s]*)?", url)
    if not mm:
        raise BMError("URL không hợp lệ (vd https://example.com).")
    host = domain(mm.group(2))
    if mm.group(3) and not 1 <= int(mm.group(3)) <= 65535:
        raise BMError("Cổng URL không hợp lệ.")
    with m.lock():
        old_home = m.wp(d, ["option", "get", "home"])
        old_site = m.wp(d, ["option", "get", "siteurl"])
        home = m.wp(d, ["option", "update", "home", url])
        site = m.wp(d, ["option", "update", "siteurl", url])
        try:
            m.wp(d, ["rewrite", "flush"])
        except BMError:
            pass
    m.event("wp-set-url", d + ":" + host)
    return {"domain": d, "old_home": old_home, "old_siteurl": old_site, "home": url, "siteurl": url}


def wp_delete_spam(m, d):
    d = domain(d)
    with m.lock():
        ids = m.wp(d, ["comment", "list", "--status=spam", "--format=ids"]).split()
        if not ids:
            return {"domain": d, "deleted": 0, "message": "Không có bình luận spam."}
        if any(not x.isdigit() for x in ids):
            raise BMError("Danh sách comment ID không hợp lệ.")
        result = m.wp(d, ["comment", "delete", *ids, "--force"])
    m.event("wp-delete-spam", d)
    return {"domain": d, "deleted": len(ids), "result": result}


def wp_db_socket(m, d, action):
    d = domain(d)
    if action not in ("on", "off"):
        raise BMError("Hành động phải là on hoặc off.")
    socket = "/var/lib/mysql/mysql.sock"
    if action == "on" and not Path(socket).exists():
        raise BMError("Không thấy socket MariaDB tại " + socket + ".")
    value = "localhost:" + socket if action == "on" else "localhost"
    with m.lock():
        result = m.wp(d, ["config", "set", "DB_HOST", value, "--quiet"])
    m.event("wp-db-socket-" + action, d)
    return {"domain": d, "DB_HOST": value, "result": result}


def wp_memory_limit(m, d, size):
    d = domain(d)
    size = size.strip().upper()
    if not re.fullmatch(r"\d{2,5}[MG]", size):
        raise BMError("Giới hạn RAM không hợp lệ (vd 256M).")
    with m.lock():
        result = m.wp(d, ["config", "set", "WP_MEMORY_LIMIT", size, "--quiet"])
        try:
            m.wp(d, ["config", "set", "WP_MAX_MEMORY_LIMIT", size, "--quiet"])
        except BMError:
            pass
    m.event("wp-memory-limit", d + ":" + size)
    return {"domain": d, "WP_MEMORY_LIMIT": size, "result": result}


SCAN_PATTERNS = [
    ("base64_decode", re.compile(r"base64_decode\s*\(")),
    ("gzinflate/gzuncompress", re.compile(r"gz(?:in)?(?:flate|uncompress)\s*\(")),
    ("str_rot13", re.compile(r"str_rot13\s*\(")),
    ("eval", re.compile(r"\beval\s*\(")),
    ("assert", re.compile(r"\bassert\s*\(")),
    ("preg_replace /e", re.compile(r"preg_replace\s*\(\s*['\"][^'\"]*['\"]e", re.I)),
    ("create_function", re.compile(r"create_function\s*\(")),
    ("shell exec", re.compile(r"\b(?:shell_exec|system|passthru|exec|popen)\s*\(")),
]


def wp_base64_scan(m, d, max_files=None):
    d = domain(d)
    s = m.site(d)
    docroot = Path(s["path"])
    skip_dirs = {"wp-includes", "wp-admin", "node_modules", ".git"}
    scanned = 0
    matches = []
    for base, dirs, files in os.walk(docroot):
        bp = Path(base)
        rel = bp.relative_to(docroot)
        if rel == Path("."):
            dirs[:] = [x for x in dirs if x not in skip_dirs and not (bp / x).is_symlink()]
        else:
            dirs[:] = [x for x in dirs if not (bp / x).is_symlink()]
        for f in sorted(files):
            if not f.lower().endswith(".php"):
                continue
            p = bp / f
            if p.is_symlink() or not p.is_file():
                continue
            try:
                if p.stat().st_size > 2 * 1024 * 1024:
                    continue
                text = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            scanned += 1
            hits = [label for label, rx in SCAN_PATTERNS if rx.search(text)]
            if hits:
                matches.append({"file": str(p.relative_to(docroot)).replace("\\", "/"), "patterns": ", ".join(hits)})
                if max_files and len(matches) >= max_files:
                    return {"domain": d, "scanned": scanned, "matches": matches, "truncated": True}
    return {"domain": d, "scanned": scanned, "matches": matches, "truncated": False}


def db_users(defaults="/root/bm-db.cnf"):
    return db_cmd(defaults, ["-e", "SELECT user, host FROM mysql.user ORDER BY user, host"])


def db_drop(m, defaults, dbname):
    n = name(dbname)
    if n.lower() in ("mysql", "sys", "information_schema", "performance_schema"):
        raise BMError("Không thao tác DB hệ thống.")
    db_cmd(defaults, [], input=("DROP DATABASE IF EXISTS `" + n + "`;\n").encode())
    m.event("db-drop", n)
    return {"database": n, "dropped": True}


def db_exec(m, defaults, sql):
    sql = (sql or "").strip()
    if not sql or "\x00" in sql:
        raise BMError("SQL không hợp lệ.")
    if len(sql) > 100000:
        raise BMError("SQL quá dài.")
    result = db_cmd(defaults, ["-e", sql])
    m.event("db-exec", sql.splitlines()[0][:120])
    return result or "OK"


def _all_wp_sites(m):
    for r in m.rows("sites"):
        if (Path(r["path"]) / "wp-config.php").is_file() and (Path(r["path"]) / "wp-includes").is_dir():
            yield r["domain"]


def db_optimize_all(m):
    result = []
    with m.lock():
        for d in _all_wp_sites(m):
            try:
                result.append({"domain": d, "status": "ok", "output": m.wp(d, ["db", "optimize"], timeout=7200)})
            except BMError as e:
                result.append({"domain": d, "status": "error", "output": str(e)})
    m.event("db-optimize-all", f"{len(result)} sites")
    return result


def db_repair_all(m):
    result = []
    with m.lock():
        for d in _all_wp_sites(m):
            try:
                result.append({"domain": d, "status": "ok", "output": m.wp(d, ["db", "repair"], timeout=7200)})
            except BMError as e:
                result.append({"domain": d, "status": "error", "output": str(e)})
    m.event("db-repair-all", f"{len(result)} sites")
    return result


def sites_check_all(m):
    from .extra import site_check
    result = []
    for r in m.rows("sites"):
        try:
            row = dict(site_check(m, r["domain"]))
            row["domain"] = r["domain"]
            result.append(row)
        except BMError as e:
            result.append({"domain": r["domain"], "http_code": "000", "ok": False, "https_cert": "lỗi: " + str(e)})
    return result


def delete_backup(m, bid):
    bid = bid.strip()
    if not re.fullmatch(r"\d{8}T\d{6}-[a-f0-9]{8}", bid):
        raise BMError("Backup ID không hợp lệ.")
    with m.connect() as c:
        row = c.execute("SELECT * FROM backups WHERE id=?", (bid,)).fetchone()
    if not row:
        raise BMError("Backup không tồn tại.")
    p = Path(row["path"])
    backups_dir = m.root / "backups"
    if p.parent != backups_dir or p.is_symlink():
        raise BMError("Đường dẫn backup không an toàn.")
    p.unlink(missing_ok=True)
    with m.lock(), m.connect() as c:
        c.execute("DELETE FROM backups WHERE id=?", (bid,))
    m.event("backup-delete", bid)
    return {"deleted": bid, "file": str(p)}


def truncate_log(which):
    logs = {"ols-error": "/usr/local/lsws/logs/error.log", "ols-access": "/usr/local/lsws/logs/access.log"}
    if which not in logs:
        raise BMError("Log không hợp lệ.")
    p = Path(logs[which])
    if p.is_symlink() or not p.is_file():
        raise BMError("Chưa có file log: " + str(p))
    with p.open("r+b") as f:
        f.truncate(0)
    return {"log": str(p), "cleared": True}


def clear_site_log(m, d, kind):
    d = domain(d)
    if kind not in ("error", "access"):
        raise BMError("Loại log không hợp lệ.")
    p = Path("/var/log/bm-ols") / d / (kind + ".log")
    if p.is_symlink() or not p.is_file():
        raise BMError("Chưa có file log: " + str(p))
    with p.open("r+b") as f:
        f.truncate(0)
    m.event("site-log-clear", d + ":" + kind)
    return {"domain": d, "log": str(p), "cleared": True}


def site_log_follow(m, d, kind="access", lines=50):
    d = domain(d)
    if kind not in ("error", "access") or not 1 <= lines <= 1000:
        raise BMError("Log website không hợp lệ.")
    p = Path("/var/log/bm-ols") / d / (kind + ".log")
    if not p.is_file():
        raise BMError("Chưa có file log: " + str(p))
    run([exe("/usr/bin/tail"), "-n", str(lines), "-f", "--", str(p)], check=False)
