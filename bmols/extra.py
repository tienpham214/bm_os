"""Extra management features for the BM-OLS console and CLI."""
from .core import *
from .operations import (_account, _prepare_docroot, _ensure_registered, _read_wp_config,
                         db_cmd, create_vhost)


def server_info(m):
    s = system()
    osname = ""
    for line in s.get("os", "").splitlines():
        if line.startswith("PRETTY_NAME="):
            osname = line.split("=", 1)[1].strip().strip('"')
    ip = ""
    try:
        ip = out([exe("hostname"), "-I"], check=False, timeout=5).strip()
    except BMError:
        pass
    up = 0.0
    parts = readtext("/proc/uptime").split()
    if parts:
        try:
            up = float(parts[0])
        except ValueError:
            pass
    swap_total = swap_free = 0
    for line in readtext("/proc/meminfo").splitlines():
        a = line.split()
        if len(a) > 1 and a[1].isdigit():
            if a[0] == "SwapTotal:":
                swap_total = int(a[1]) * 1024
            elif a[0] == "SwapFree:":
                swap_free = int(a[1]) * 1024
    d, h = divmod(int(up), 86400)
    h, mi = divmod(h, 3600)
    mi //= 60
    return {"os": osname or "unknown", "hostname": s["hostname"], "ip": ip or "unknown",
            "virtualization": s["virtualization"], "cpu_cores": s["cpu"], "load": s["load"],
            "ram_used_mb": round(s["ram_used"] / 2**20, 1), "ram_total_mb": round(s["ram_total"] / 2**20, 1),
            "swap_used_mb": round((swap_total - swap_free) / 2**20, 1),
            "swap_total_mb": round(swap_total / 2**20, 1),
            "disk_used_gib": round(s["disk_used"] / 2**30, 1),
            "disk_total_gib": round(s["disk_total"] / 2**30, 1),
            "uptime": f"{d}d {h}h {mi}m", "services": s["services"], "versions": s["versions"],
            "time": s["time"]}


def vhost_list():
    root = Path("/usr/local/lsws/conf/vhosts")
    rows = []
    if not root.is_dir():
        return rows
    for vh in sorted(root.glob("*/vhconf.conf")):
        txt = readtext(vh)
        m = re.search(r"(?mi)^\s*docRoot\s+(\S+)", txt)
        rows.append({"domain": vh.parent.name, "docroot": m.group(1) if m else "",
                     "bm_managed": "Managed by BM-OLS" in txt, "config": str(vh)})
    return rows


def ols_test():
    binary = Path("/usr/local/lsws/bin/openlitespeed")
    if not binary.is_file():
        raise BMError("Chưa cài OpenLiteSpeed.")
    r = run([binary, "-t"], check=False, timeout=60)
    txt = (r.stdout + r.stderr).decode("utf-8", "replace").strip()
    status = "OK" if r.returncode == 0 else ("WARN" if r.returncode == 1 and "[ERROR]" not in txt else "ERROR")
    return {"status": status, "exit_code": r.returncode, "output": txt[-3000:]}


def _cert_expiry(d):
    pem = Path("/etc/letsencrypt/live") / domain(d) / "fullchain.pem"
    if not pem.is_file():
        return None
    r = run([exe("openssl"), "x509", "-in", str(pem), "-noout", "-enddate"], check=False, timeout=15)
    m = re.search(r"notAfter=(.+)", (r.stdout + r.stderr).decode("utf-8", "replace"))
    return m.group(1).strip() if m else "unknown"


def cert_list():
    live = Path("/etc/letsencrypt/live")
    rows = []
    if not live.is_dir():
        return rows
    for d in sorted(live.iterdir()):
        pem = d / "fullchain.pem"
        if not pem.is_file():
            continue
        r = run([exe("openssl"), "x509", "-in", str(pem), "-noout", "-enddate", "-subject"],
                check=False, timeout=15)
        txt = (r.stdout + r.stderr).decode("utf-8", "replace")
        end = re.search(r"notAfter=(.+)", txt)
        subj = re.search(r"subject=(.+)", txt)
        rows.append({"domain": d.name, "expires": end.group(1).strip() if end else "unknown",
                     "subject": subj.group(1).strip() if subj else ""})
    return rows


def site_info(m, d):
    s = m.site(d)
    p = Path(s["path"])
    size = "unknown"
    try:
        r = out([exe("du"), "-sk", str(p)], check=False, timeout=120).split()
        if r and r[0].isdigit():
            size = f"{int(r[0])/1024:.1f} MB"
    except BMError:
        pass
    wpver = "không phải WordPress"
    if (p / "wp-config.php").is_file():
        try:
            wpver = m.wp(d, ["core", "version"])
        except BMError:
            wpver = "không đọc được"
    vh = Path("/usr/local/lsws/conf/vhosts") / domain(d) / "vhconf.conf"
    return {"domain": s["domain"], "docroot": s["path"], "owner": s["owner"], "size": size,
            "wordpress": wpver, "ssl_expires": _cert_expiry(d) or "chưa có",
            "vhost": str(vh) if vh.is_file() else "chưa có", "created": s["created"]}


def site_check(m, d):
    d = domain(d)
    r = run([exe("curl"), "-sS", "-o", "/dev/null", "-m", "10", "-w", "%{http_code}",
             "-H", "Host: " + d, "http://127.0.0.1/"], check=False, timeout=20)
    code = (r.stdout or b"").decode("utf-8", "replace").strip() or "000"
    return {"domain": d, "http_code": code, "ok": code.startswith(("2", "3")),
            "https_cert": _cert_expiry(d) or "chưa có"}


def site_log(m, d, kind="error", lines=100):
    d = domain(d)
    if kind not in ("error", "access") or not 1 <= lines <= 1000:
        raise BMError("Log website không hợp lệ.")
    p = Path("/var/log/bm-ols") / d / (kind + ".log")
    if not p.is_file():
        raise BMError("Chưa có file log: " + str(p))
    return out([exe("/usr/bin/tail"), "-n", str(lines), "--", str(p)])


def journal(unit, lines=100):
    units = {"lsws": "lsws", "mariadb": "mariadb", "sshd": "sshd"}
    if unit not in units or not 1 <= lines <= 1000:
        raise BMError("Unit journal không hợp lệ.")
    r = run([exe("journalctl"), "-u", units[unit], "-n", str(lines), "--no-pager"],
            check=False, timeout=60)
    txt = (r.stdout + r.stderr).decode("utf-8", "replace").strip()
    return txt or "Không có log."


def diagnose(m):
    checks = []
    try:
        t = ols_test()
        first = t["output"].splitlines()[0] if t["output"] else "sạch"
        checks.append({"check": "Cấu hình OpenLiteSpeed", "status": t["status"], "detail": first})
    except BMError as e:
        checks.append({"check": "Cấu hình OpenLiteSpeed", "status": "FAIL", "detail": str(e)})
    for svc in ("lsws", "mariadb"):
        try:
            st = out(["systemctl", "is-active", svc], check=False, timeout=5).strip() or "unknown"
            checks.append({"check": "Dịch vụ " + svc, "status": "OK" if st == "active" else "FAIL", "detail": st})
        except BMError as e:
            checks.append({"check": "Dịch vụ " + svc, "status": "FAIL", "detail": str(e)})
    for label, path, args in (("PHP 8.3", "/usr/local/lsws/lsphp83/bin/php", ["-v"]),
                              ("WP-CLI", "/usr/local/bin/wp", ["--info"])):
        try:
            v = out([path, *args], check=False, timeout=15).splitlines()[0]
            checks.append({"check": label, "status": "OK", "detail": v})
        except (BMError, IndexError):
            checks.append({"check": label, "status": "FAIL", "detail": "không chạy được " + path})
    dbcnf = Path("/root/bm-db.cnf")
    if not dbcnf.is_file():
        checks.append({"check": "DB client /root/bm-db.cnf", "status": "FAIL", "detail": "thiếu file"})
    else:
        bad = bool(dbcnf.stat().st_mode & 0o077)
        checks.append({"check": "DB client /root/bm-db.cnf", "status": "WARN" if bad else "OK",
                       "detail": oct(dbcnf.stat().st_mode & 0o777)})
    try:
        checks.append({"check": "Certbot", "status": "OK",
                       "detail": out([exe("certbot"), "--version"], check=False, timeout=15)})
    except BMError:
        checks.append({"check": "Certbot", "status": "WARN", "detail": "chưa cài (SSL Let's Encrypt cần certbot)"})
    vhosts = vhost_list()
    checks.append({"check": "Vhost OLS", "status": "OK" if vhosts else "WARN", "detail": f"{len(vhosts)} vhost"})
    checks.append({"check": "Website đã đăng ký", "status": "OK", "detail": f"{len(m.rows('sites'))} site"})
    return checks


def _strip_vhost(lines, d):
    res = []
    i = 0
    pat = re.compile(r"^\s*virtualHost\s+" + re.escape(d) + r"\s*\{", re.I)
    while i < len(lines):
        if pat.match(lines[i]):
            depth = 0
            while i < len(lines):
                depth += lines[i].count("{") - lines[i].count("}")
                i += 1
                if depth <= 0:
                    break
        else:
            res.append(lines[i])
            i += 1
    return res


def _listener_remove_map(lines, d):
    res = []
    for l in lines:
        mm = re.match(r"^\s*map\s+(\S+)\s+(.+?)\s*$", l, re.I)
        if mm and d in [x.strip().lower() for x in re.split(r"[,\s]+", mm.group(2))]:
            continue
        res.append(l)
    return res


def _strip_empty_bm_listener(lines):
    res = []
    i = 0
    pat = re.compile(r"^\s*listener\s+BM-HTTP\s*\{", re.I)
    while i < len(lines):
        if pat.match(lines[i]):
            depth = 0
            block = []
            while i < len(lines):
                block.append(lines[i])
                depth += lines[i].count("{") - lines[i].count("}")
                i += 1
                if depth <= 0:
                    break
            if any(re.match(r"^\s*map\s+", l, re.I) for l in block):
                res.extend(block)
        else:
            res.append(lines[i])
            i += 1
    return res


def delete_vhost(m, d):
    d = domain(d)
    if os.geteuid() != 0:
        raise BMError("Xóa vhost yêu cầu root.")
    root = Path("/usr/local/lsws")
    conf = root / "conf/httpd_config.conf"
    if not conf.is_file():
        raise BMError("Chưa có OpenLiteSpeed config.")
    vhdir = root / "conf/vhosts" / d
    vhconf = vhdir / "vhconf.conf"
    old = conf.read_text()
    if not re.search(r"(?mi)^\s*virtualHost\s+" + re.escape(d) + r"\s*\{", old):
        raise BMError("Không tìm thấy vhost " + d + " trong OLS.")
    if vhconf.is_file() and "Managed by BM-OLS" not in vhconf.read_text(errors="replace"):
        raise BMError("Vhost không do BM-OLS quản lý; không tự xóa.")
    lines = _strip_empty_bm_listener(_listener_remove_map(_strip_vhost(old.splitlines(keepends=True), d), d))
    backup = m.root / "drafts" / ("httpd_config.conf." + secrets.token_hex(4) + ".bak")
    atomic(backup, old.encode(), 0o600)
    atomic(conf, "".join(lines).encode(), 0o644)
    res = run([str(root / "bin/openlitespeed"), "-t"], check=False, timeout=60)
    txt = (res.stdout + res.stderr).decode("utf-8", "replace")
    if res.returncode not in (0, 1) or "[ERROR]" in txt:
        atomic(conf, old.encode(), 0o644)
        raise BMError("Cấu hình OLS không hợp lệ; đã hoàn tác. " + txt[-700:])
    r = run([str(root / "bin/lswsctrl"), "reload"], check=False, timeout=60)
    if r.returncode:
        run(["systemctl", "restart", "lsws"], check=False, timeout=90)
    for _ in range(10):
        if out(["systemctl", "is-active", "lsws"], check=False).strip() == "active":
            break
        time.sleep(1)
    else:
        raise BMError("lsws không active sau khi xóa vhost.")
    if vhdir.is_dir():
        try:
            shutil.rmtree(vhdir)
        except OSError:
            pass
    m.event("vhost-delete", d)
    return str(vhconf)


def site_create_static(m, d, owner=None):
    if os.geteuid() != 0:
        raise BMError("Tạo website yêu cầu root.")
    d = domain(d)
    u = _account(m, d, owner)
    docroot = _prepare_docroot(m, d, u, None)
    if any(docroot.iterdir()):
        raise BMError("Docroot không trống; dùng domain khác hoặc dọn thư mục.")
    idx = docroot / "index.html"
    idx.write_text("<!doctype html>\n<html lang=\"vi\">\n<head><meta charset=\"utf-8\"><title>" + d +
                   "</title></head>\n<body><h1>" + d + "</h1><p>Website đang hoạt động.</p></body>\n</html>\n",
                   encoding="utf-8")
    os.chown(idx, u.pw_uid, u.pw_gid)
    os.chmod(idx, 0o644)
    _ensure_registered(m, d, u, docroot)
    vh = create_vhost(m, d)
    m.event("static-site-create", d)
    return {"domain": d, "url": "http://" + d, "docroot": str(docroot), "linux_user": u.pw_name,
            "vhost_config": str(vh)}


def site_delete(m, d, purge_files=False, purge_db=False, defaults="/root/bm-db.cnf"):
    d = domain(d)
    if os.geteuid() != 0:
        raise BMError("Xóa website yêu cầu root.")
    s = m.site(d)
    docroot = Path(s["path"])
    conf = Path("/usr/local/lsws/conf/httpd_config.conf")
    vhost_removed = False
    if conf.is_file() and re.search(r"(?mi)^\s*virtualHost\s+" + re.escape(d) + r"\s*\{",
                                    conf.read_text(errors="replace")):
        delete_vhost(m, d)
        vhost_removed = True
    dbname = None
    cfg = docroot / "wp-config.php"
    if cfg.is_file():
        try:
            dbname, _, _ = _read_wp_config(cfg)
        except OSError:
            dbname = None
    database = "giữ lại"
    if purge_db and dbname:
        if not re.fullmatch(r"[A-Za-z0-9_]{1,64}", dbname) or dbname.lower() in (
                "mysql", "sys", "information_schema", "performance_schema"):
            raise BMError("Tên DB trong wp-config.php không hợp lệ.")
        db_cmd(defaults, [], input=(f"DROP DATABASE IF EXISTS `{dbname}`;\n").encode())
        database = "đã xóa " + dbname
    files = "giữ lại"
    if purge_files:
        allowed = any(docroot.is_relative_to(Path(x)) and docroot != Path(x)
                      for x in ("/home", "/var/www", "/srv/www"))
        if docroot.is_symlink() or not docroot.is_dir() or not allowed:
            raise BMError("Docroot không an toàn để xóa.")
    m.unregister(d)
    if purge_files:
        shutil.rmtree(docroot)
        files = "đã xóa"
    m.event("site-delete", d, "purge-files" if purge_files else "keep-files")
    return {"domain": d, "vhost_removed": vhost_removed, "files": files, "database": database,
            "note": "Tài khoản Linux được giữ lại."}


def wp_plugin(m, d, action, slug=None):
    d = domain(d)
    if action == "list":
        return m.wp(d, ["plugin", "list"])
    if action not in ("install", "activate", "deactivate", "delete", "update"):
        raise BMError("Thao tác plugin không hợp lệ.")
    if not slug or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", slug):
        raise BMError("Slug plugin không hợp lệ.")
    args = {"install": ["plugin", "install", slug, "--activate"],
            "activate": ["plugin", "activate", slug],
            "deactivate": ["plugin", "deactivate", slug],
            "delete": ["plugin", "delete", slug],
            "update": ["plugin", "update", slug]}[action]
    with m.lock():
        result = m.wp(d, args, timeout=1800)
    m.event("wp-plugin-" + action, d + ":" + slug)
    return result


def wp_reset_password(m, d, login=None, password=None):
    d = domain(d)
    if not login:
        admins = [x.strip() for x in m.wp(d, ["user", "list", "--role=administrator",
                                              "--field=user_login"]).splitlines() if x.strip()]
        if not admins:
            raise BMError("Không tìm thấy tài khoản quản trị WordPress.")
        login = admins[0]
    if not re.fullmatch(r"[A-Za-z0-9_.@-]{1,60}", login):
        raise BMError("Username không hợp lệ.")
    if password is None:
        password = secrets.token_urlsafe(15)
    if len(password) < 12 or "\n" in password:
        raise BMError("Mật khẩu phải >=12 ký tự.")
    result = m.wp(d, ["user", "update", login, "--user_pass=" + password])
    m.event("wp-reset-password", d + ":" + login)
    return {"domain": d, "user": login, "password": password, "result": result}


def wp_language(m, d, locale):
    d = domain(d)
    if not re.fullmatch(r"[a-z]{2,3}(?:_[A-Z]{2})?", locale):
        raise BMError("Mã ngôn ngữ không hợp lệ (vd: vi, en_US).")
    with m.lock():
        try:
            m.wp(d, ["language", "core", "install", locale], timeout=600)
        except BMError:
            pass
        result = m.wp(d, ["site", "switch-language", locale])
    m.event("wp-language", d + ":" + locale)
    return result


def db_reset_password(m, d, defaults="/root/bm-db.cnf"):
    d = domain(d)
    if os.geteuid() != 0:
        raise BMError("Đổi mật khẩu DB yêu cầu root.")
    s = m.site(d)
    cfg = Path(s["path"]) / "wp-config.php"
    if not cfg.is_file():
        raise BMError("Website không có wp-config.php.")
    dbn, dbu, oldp = _read_wp_config(cfg)
    if not (dbn and dbu):
        raise BMError("Không đọc được DB trong wp-config.php.")
    if not re.fullmatch(r"[A-Za-z0-9_]{1,64}", dbn) or not re.fullmatch(r"[A-Za-z0-9_]{1,64}", dbu):
        raise BMError("Tên DB/user trong wp-config.php không hợp lệ.")
    pw = secrets.token_urlsafe(24)
    db_cmd(defaults, [], input=(f"ALTER USER '{dbu}'@'localhost' IDENTIFIED BY '{pw}';\nFLUSH PRIVILEGES;\n").encode())
    try:
        m.wp(d, ["config", "set", "DB_PASSWORD", pw, "--quiet"])
    except BMError:
        if oldp:
            try:
                db_cmd(defaults, [], input=(f"ALTER USER '{dbu}'@'localhost' IDENTIFIED BY '{oldp}';\nFLUSH PRIVILEGES;\n").encode())
            except BMError:
                pass
        raise
    m.event("db-reset-password", d + ":" + dbn)
    return {"domain": d, "database": dbn, "db_user": dbu, "password": pw}


def publish_panel(m, dest):
    dest = Path(dest)
    if (not dest.is_absolute() or dest.parent.resolve() != dest.parent or not dest.parent.is_dir()
            or dest.parent.stat().st_uid != os.geteuid() or dest.parent.stat().st_mode & 0o022):
        raise BMError("Thư mục đích phải tuyệt đối, thuộc admin, không ghi được bởi group/other.")
    atomic(dest, json.dumps(m.snapshot(), ensure_ascii=False).encode(), 0o644)
    m.event("publish-panel", str(dest))
    return str(dest)
