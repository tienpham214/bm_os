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
            try:
                result[name] = m.wp(d, args, timeout=7200)
            except BMError as e:
                result[name] = "lỗi/không có cập nhật: " + str(e)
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


# --- Batch 2: WordPress / domain / SSL / DB / backup / rclone ----------------

LSWS = Path("/usr/local/lsws")


def wp_reinstall_all(m, d):
    d = domain(d)
    with m.lock():
        core = m.wp(d, ["core", "download", "--force"], timeout=1800)
        try:
            plugins = m.wp(d, ["plugin", "update", "--all"], timeout=3600)
        except BMError as e:
            plugins = "lỗi: " + str(e)
        try:
            themes = m.wp(d, ["theme", "update", "--all"], timeout=3600)
        except BMError as e:
            themes = "lỗi: " + str(e)
    m.event("wp-reinstall-all", d)
    return {"domain": d, "core": core, "plugins": plugins, "themes": themes}


def wp_multisite(m, d, subdomains=False):
    d = domain(d)
    with m.lock():
        try:
            m.wp(d, ["core", "is-installed"])
        except BMError:
            raise BMError("WordPress chưa cài xong.")
        args = ["core", "multisite-convert"] + (["--subdomains"] if subdomains else [])
        result = m.wp(d, args, timeout=1800)
    m.event("wp-multisite", d)
    return {"domain": d, "subdomains": bool(subdomains), "result": result}


def wp_change_prefix(m, d, new_prefix):
    d = domain(d)
    new = new_prefix.strip()
    if not re.fullmatch(r"[A-Za-z0-9_]{2,16}_", new):
        raise BMError("Tiền tố mới phải 2-16 ký tự chữ/số/gạch dưới và kết thúc bằng _ (vd wp2_).")
    s = m.site(d)
    cfg = Path(s["path"]) / "wp-config.php"
    if not cfg.is_file():
        raise BMError("Không có wp-config.php.")
    txt = cfg.read_text(errors="replace")
    mm = re.search(r"\$table_prefix\s*=\s*['\"]([A-Za-z0-9_]+)['\"]\s*;", txt)
    if not mm:
        raise BMError("Không đọc được $table_prefix trong wp-config.php.")
    cur = mm.group(1)
    if new == cur:
        raise BMError("Tiền tố mới trùng tiền tố hiện tại (" + cur + ").")
    with m.lock():
        code = 'global $wpdb; foreach ($wpdb->get_col("SHOW TABLES") as $t) { echo $t."\n"; }'
        tables = [t.strip() for t in m.wp(d, ["eval", code]).splitlines() if t.strip()]
        todo = [t for t in tables if t.startswith(cur)]
        if not todo:
            raise BMError("Không thấy bảng nào với tiền tố " + cur + ".")
        renames = []
        try:
            for t in todo:
                if not re.fullmatch(r"[A-Za-z0-9_]+", t):
                    raise BMError("Tên bảng không hợp lệ: " + t)
                nt = new + t[len(cur):]
                m.wp(d, ["db", "query", "RENAME TABLE `" + t + "` TO `" + nt + "`"])
                renames.append((t, nt))
            m.wp(d, ["config", "set", "table_prefix", new, "--type=variable", "--quiet"])
        except BMError:
            for t, nt in reversed(renames):
                try:
                    m.wp(d, ["db", "query", "RENAME TABLE `" + nt + "` TO `" + t + "`"])
                except BMError:
                    pass
            raise
    m.event("wp-change-prefix", d + ":" + cur + "->" + new)
    return {"domain": d, "old_prefix": cur, "new_prefix": new, "tables": len(todo)}


def wp_db_connect(m, d, dbname, dbuser, dbpassword, dbhost="localhost"):
    d = domain(d)
    n = name(dbname)
    u = name(dbuser)
    if not dbpassword or "\n" in dbpassword or len(dbpassword) > 128:
        raise BMError("Mật khẩu DB không hợp lệ.")
    if not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,120}", dbhost):
        raise BMError("DB host không hợp lệ.")
    with m.lock():
        for k, v in (("DB_NAME", n), ("DB_USER", u), ("DB_PASSWORD", dbpassword), ("DB_HOST", dbhost)):
            m.wp(d, ["config", "set", k, v, "--quiet"])
    m.event("wp-db-connect", d + ":" + n)
    return {"domain": d, "DB_NAME": n, "DB_USER": u, "DB_HOST": dbhost}


def wp_db_wipe(m, d):
    d = domain(d)
    with m.lock():
        result = m.wp(d, ["db", "reset", "--yes"], timeout=3600)
    m.event("wp-db-wipe", d)
    return {"domain": d, "result": result}


def _vhost_conf(d):
    d = domain(d)
    p = LSWS / "conf/vhosts" / d / "vhconf.conf"
    if not p.is_file():
        raise BMError("Chưa có vhost OLS cho " + d + ".")
    txt = p.read_text(errors="replace")
    if "Managed by BM-OLS" not in txt:
        raise BMError("Vhost không do BM-OLS quản lý; không tự sửa.")
    return p, txt


def _reload_ols():
    r = run([str(LSWS / "bin/lswsctrl"), "reload"], check=False, timeout=60)
    if r.returncode:
        run(["systemctl", "restart", "lsws"], check=False, timeout=90)
    for _ in range(10):
        if out(["systemctl", "is-active", "lsws"], check=False).strip() == "active":
            return
        time.sleep(1)
    raise BMError("lsws không active sau khi đổi cấu hình.")


def _write_vhost(m, d, p, old, new):
    if new == old:
        return False
    backup = m.root / "drafts" / ("vhconf." + d + "." + secrets.token_hex(4) + ".bak")
    atomic(backup, old.encode(), 0o600)
    atomic(p, new.encode(), 0o644)
    res = run([str(LSWS / "bin/openlitespeed"), "-t"], check=False, timeout=60)
    txt = (res.stdout + res.stderr).decode("utf-8", "replace")
    if res.returncode not in (0, 1) or "[ERROR]" in txt:
        atomic(p, old.encode(), 0o644)
        raise BMError("Cấu hình OLS không hợp lệ; đã hoàn tác. " + txt[-500:])
    _reload_ols()
    return True


def domain_alias_add(m, d, alias):
    d = domain(d)
    alias = domain(alias)
    if alias == d:
        raise BMError("Alias trùng domain chính.")
    p, old = _vhost_conf(d)
    main_conf = readtext(LSWS / "conf/httpd_config.conf")
    if re.search(r"(?mi)^\s*virtualHost\s+" + re.escape(alias) + r"\s*\{", main_conf):
        raise BMError("Alias đã là domain chính của vhost khác.")
    mm = re.search(r"(?m)^(\s*vhAliases\s+)(.*)$", old)
    if mm:
        aliases = [x for x in re.split(r"[\s,]+", mm.group(2).strip()) if x]
        if alias in [a.lower() for a in aliases]:
            return {"domain": d, "alias": alias, "aliases": [a.lower() for a in aliases], "changed": False}
        aliases.append(alias)
        new = old[:mm.start(2)] + " ".join(aliases) + old[mm.end(2):]
    else:
        aliases = [alias]
        new = old.rstrip("\n") + "\nvhAliases                 " + alias + "\n"
    changed = _write_vhost(m, d, p, old, new)
    m.event("domain-alias-add", d + ":" + alias)
    return {"domain": d, "alias": alias, "aliases": [a.lower() for a in aliases], "changed": changed}


def domain_alias_remove(m, d, alias):
    d = domain(d)
    alias = domain(alias)
    p, old = _vhost_conf(d)
    mm = re.search(r"(?m)^(\s*vhAliases\s+)(.*)$", old)
    if not mm:
        raise BMError("Vhost không có alias nào.")
    aliases = [x for x in re.split(r"[\s,]+", mm.group(2).strip()) if x]
    if alias not in [a.lower() for a in aliases]:
        raise BMError("Không thấy alias " + alias + " trong vhost.")
    keep = [a for a in aliases if a.lower() != alias]
    if keep:
        new = old[:mm.start(2)] + " ".join(keep) + old[mm.end(2):]
    else:
        new = old[:mm.start()] + old[mm.end():]
    changed = _write_vhost(m, d, p, old, new)
    m.event("domain-alias-remove", d + ":" + alias)
    return {"domain": d, "alias": alias, "aliases": [a.lower() for a in keep], "changed": changed}


def ssl_delete(m, d):
    d = domain(d)
    if not (Path("/etc/letsencrypt/live") / d).is_dir():
        raise BMError("Không có chứng chỉ Let's Encrypt cho " + d + ".")
    r = out([exe("certbot"), "delete", "--cert-name", d, "--non-interactive"], timeout=120)
    m.event("ssl-delete", d)
    return {"domain": d, "deleted": True, "output": r}


def ssl_expand(m, d, email):
    d = domain(d)
    if not email or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise BMError("Email không hợp lệ.")
    s = m.site(d)
    args = ["certonly", "--webroot", "-w", s["path"], "-d", d, "-d", "www." + d,
            "--cert-name", d, "--expand", "--non-interactive", "--agree-tos", "-m", email]
    r = out([exe("certbot"), *args], timeout=1800)
    m.event("ssl-expand", d)
    return {"domain": d, "output": r}


def db_optimize_schedule(m, action, hour="3", minute="0"):
    if os.geteuid() != 0:
        raise BMError("Hẹn lịch cron yêu cầu root.")
    path = Path("/etc/cron.d/bm-ols-db-optimize")
    if action == "off":
        path.unlink(missing_ok=True)
        m.event("db-optimize-schedule-off", "all")
        return {"schedule": "off", "file": str(path)}
    if action != "on":
        raise BMError("Hành động phải là on hoặc off.")
    hour, minute = str(hour).strip(), str(minute).strip()
    if not re.fullmatch(r"\d{1,2}", hour) or not 0 <= int(hour) <= 23:
        raise BMError("Giờ không hợp lệ (0-23).")
    if not re.fullmatch(r"\d{1,2}", minute) or not 0 <= int(minute) <= 59:
        raise BMError("Phút không hợp lệ (0-59).")
    Path("/var/log/bm-ols").mkdir(parents=True, exist_ok=True)
    content = (f"{int(minute)} {int(hour)} * * * root /usr/bin/bm-ols db-optimize-all "
               ">/var/log/bm-ols/db-optimize.log 2>&1\n")
    atomic(path, content.encode(), 0o644)
    m.event("db-optimize-schedule-on", f"{int(hour)}:{int(minute)}")
    return {"schedule": "on", "hour": int(hour), "minute": int(minute), "file": str(path)}


def db_convert_engine(m, defaults, dbname, engine):
    n = name(dbname)
    if engine not in ("InnoDB", "MyISAM", "Aria"):
        raise BMError("Storage engine phải là InnoDB, MyISAM hoặc Aria.")
    rows = db_cmd(defaults, ["-e",
        f"SELECT table_name,engine FROM information_schema.tables WHERE table_schema='{n}'"])
    sql = []
    for line in rows.splitlines()[1:]:
        parts = line.split("\t")
        if len(parts) >= 2 and parts[0] and parts[1] != engine and re.fullmatch(r"[A-Za-z0-9_]+", parts[0]):
            sql.append(f"ALTER TABLE `{n}`.`{parts[0]}` ENGINE={engine};")
    if not sql:
        return {"database": n, "engine": engine, "converted": 0}
    db_cmd(defaults, [], input=("\n".join(sql) + "\n").encode())
    m.event("db-convert-engine", n + ":" + engine)
    return {"database": n, "engine": engine, "converted": len(sql)}


def _backup_row(m, bid):
    bid = bid.strip()
    if not re.fullmatch(r"\d{8}T\d{6}-[a-f0-9]{8}", bid):
        raise BMError("Backup ID không hợp lệ.")
    with m.connect() as c:
        row = c.execute("SELECT * FROM backups WHERE id=?", (bid,)).fetchone()
    if not row:
        raise BMError("Backup không tồn tại.")
    return dict(row)


def restore_live_db(m, bid):
    from .operations import trusted_backup
    p = trusted_backup(m, bid)
    row = _backup_row(m, bid)
    if row["kind"] != "db":
        raise BMError("Backup không phải loại db.")
    d = row["domain"]
    s = m.site(d)
    if os.geteuid() != 0:
        raise BMError("Phục hồi DB live yêu cầu root.")
    u = pwd.getpwnam(s["owner"])
    safety = m.backup(d, "db")
    # WP-CLI runs under the site owner; copy the root-only backup to a private temp file readable by that owner.
    tmpdir = Path(tempfile.mkdtemp(prefix="bm-restore-", dir="/tmp"))
    try:
        shutil.copyfile(p, tmpdir / "database.sql")
        os.chown(tmpdir, u.pw_uid, u.pw_gid); os.chmod(tmpdir, 0o700)
        tmpfile = tmpdir / "database.sql"
        os.chown(tmpfile, u.pw_uid, u.pw_gid); os.chmod(tmpfile, 0o600)
        with m.lock():
            result = m.wp(d, ["db", "import", str(tmpfile)], timeout=7200)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    m.event("restore-live-db", bid)
    return {"domain": d, "backup_id": bid, "safety_backup": safety, "result": result}


def restore_live_files(m, bid):
    from .operations import trusted_backup
    p = trusted_backup(m, bid)
    row = _backup_row(m, bid)
    if row["kind"] != "files":
        raise BMError("Backup không phải loại files.")
    if os.geteuid() != 0:
        raise BMError("Phục hồi files live yêu cầu root.")
    d = row["domain"]
    s = m.site(d)
    docroot = Path(s["path"])
    base = docroot.resolve()
    with tarfile.open(p) as t:
        for mem in t.getmembers():
            mp = Path(mem.name)
            if mp.is_absolute() or ".." in mp.parts or not (mem.isfile() or mem.isdir()) or not (base / mp).resolve().is_relative_to(base):
                raise BMError("Backup chứa đường dẫn không an toàn.")
    safety = m.backup(d, "files")
    res = run([exe("/usr/bin/tar"), "-xzf", str(p), "-C", str(docroot)], check=False, timeout=7200)
    if res.returncode:
        raise BMError(f"Giải nén backup thất bại (exit {res.returncode}).")
    u = pwd.getpwnam(s["owner"])
    for base_dir, dirs, files in os.walk(docroot):
        bp = Path(base_dir)
        os.chown(bp, u.pw_uid, u.pw_gid)
        for f in files:
            fp = bp / f
            if not fp.is_symlink():
                os.chown(fp, u.pw_uid, u.pw_gid)
    m.event("restore-live-files", bid)
    return {"domain": d, "backup_id": bid, "safety_backup": safety, "docroot": str(docroot)}


def backup_schedule(m, action, domain_name=None, kind="files", hour="2", minute="0"):
    if os.geteuid() != 0:
        raise BMError("Hẹn lịch backup yêu cầu root.")
    if not domain_name:
        raise BMError("Cần chọn domain cho lịch backup.")
    d = domain(domain_name)
    if kind not in ("files", "db"):
        raise BMError("Loại backup phải là files hoặc db.")
    slug = re.sub(r"[^a-z0-9]+", "-", (d + "-" + kind).lower()).strip("-")
    path = Path("/etc/cron.d/bm-ols-backup-" + slug)
    if action == "off":
        m.site(d)
        path.unlink(missing_ok=True)
        m.event("backup-schedule-off", d + ":" + kind)
        return {"schedule": "off", "domain": d, "kind": kind, "file": str(path)}
    if action != "on":
        raise BMError("Hành động phải là on hoặc off.")
    m.site(d)
    hour, minute = str(hour).strip(), str(minute).strip()
    if not re.fullmatch(r"\d{1,2}", hour) or not 0 <= int(hour) <= 23:
        raise BMError("Giờ không hợp lệ (0-23).")
    if not re.fullmatch(r"\d{1,2}", minute) or not 0 <= int(minute) <= 59:
        raise BMError("Phút không hợp lệ (0-59).")
    Path("/var/log/bm-ols").mkdir(parents=True, exist_ok=True)
    log = "/var/log/bm-ols/backup-" + slug + ".log"
    content = f"{int(minute)} {int(hour)} * * * root /usr/bin/bm-ols backup {d} {kind} >{log} 2>&1\n"
    atomic(path, content.encode(), 0o644)
    m.event("backup-schedule-on", d + ":" + kind)
    return {"schedule": "on", "domain": d, "kind": kind, "hour": int(hour), "minute": int(minute),
            "file": str(path)}


def backup_prune(m, days, domain_name=None):
    if not re.fullmatch(r"\d{1,4}", str(days).strip()) or int(days) < 1:
        raise BMError("Số ngày phải là số nguyên >= 1.")
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=int(days))
    removed = []
    with m.connect() as c:
        rows = [dict(x) for x in c.execute("SELECT * FROM backups")]
    for row in rows:
        if domain_name and row["domain"] != domain_name:
            continue
        try:
            created = dt.datetime.fromisoformat(row["created"])
        except ValueError:
            continue
        if created.tzinfo is None:
            created = created.replace(tzinfo=dt.timezone.utc)
        if created >= cutoff:
            continue
        p = Path(row["path"])
        if p.parent == m.root / "backups" and not p.is_symlink():
            p.unlink(missing_ok=True)
        with m.lock(), m.connect() as c:
            c.execute("DELETE FROM backups WHERE id=?", (row["id"],))
        removed.append(row["id"])
    m.event("backup-prune", f"{len(removed)} removed")
    return {"deleted": removed, "days": int(days), "domain": domain_name or "all"}


def _rclone():
    return exe("rclone")


def rclone_remotes():
    r = run([_rclone(), "listremotes"], check=False, timeout=30)
    txt = (r.stdout or b"").decode("utf-8", "replace")
    return [x.rstrip(":") for x in txt.splitlines() if x.strip()]


def _remote_name(remote):
    remote = str(remote).strip().rstrip(":")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", remote):
        raise BMError("Tên remote rclone không hợp lệ.")
    if remote not in rclone_remotes():
        raise BMError("Remote rclone chưa cấu hình: " + remote + ". Chạy 'rclone config' trước.")
    return remote


def rclone_upload(m, bid, remote):
    from .operations import trusted_backup
    p = trusted_backup(m, bid)
    remote = _remote_name(remote)
    r = out([_rclone(), "copyto", str(p), remote + ":bm-ols-backups/" + p.name], timeout=7200)
    m.event("rclone-upload", bid + ":" + remote)
    return {"backup_id": bid, "remote": remote, "result": r}


def rclone_cloud_list(remote):
    remote = _remote_name(remote)
    r = out([_rclone(), "lsf", remote + ":bm-ols-backups"], timeout=120)
    return {"remote": remote, "files": [x for x in r.splitlines() if x.strip()]}


def rclone_download(m, remote, filename):
    remote = _remote_name(remote)
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,120}", filename) or filename in (".", ".."):
        raise BMError("Tên file không hợp lệ.")
    target = m.root / "backups" / ("cloud-" + filename)
    if target.exists():
        raise BMError("File đã tồn tại: " + str(target))
    r = out([_rclone(), "copyto", remote + ":bm-ols-backups/" + filename, str(target)], timeout=7200)
    target.chmod(0o600)
    m.event("rclone-download", remote + ":" + filename)
    return {"saved": str(target), "result": r}


def rclone_delete(m, remote, filename):
    remote = _remote_name(remote)
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", filename) or filename in (".", ".."):
        raise BMError("Tên file không hợp lệ.")
    r = out([_rclone(), "deletefile", remote + ":bm-ols-backups/" + filename], timeout=300)
    m.event("rclone-delete", remote + ":" + filename)
    return {"deleted": filename, "result": r}
