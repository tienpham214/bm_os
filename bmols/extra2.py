"""Advanced system features: preload cache, OPCache, PHP benchmark, open_basedir,
backup prune schedule, hostname, SSH settings, MariaDB slow log, speed test, config views."""
from .core import *
from . import more as mo
from . import server as sv
from . import operations as op
from urllib.parse import urlparse

PHP_BIN = "/usr/local/lsws/lsphp83/bin/php"
CRON_DIR = Path("/etc/cron.d")
PRELOAD_LOG_DIR = Path("/var/log/bm-ols")
SSHD_CONF = Path("/etc/ssh/sshd_config")


def _slug(d):
    return domain(d).replace(".", "_").replace("-", "_")


def _require_root(what="Thao tác"):
    if os.geteuid() != 0:
        raise BMError(what + " yêu cầu root.")


def _php_exec(code, timeout=30, *extra):
    r = run([PHP_BIN, "-d", "opcache.enable_cli=1", *extra, "-r", code], check=False, timeout=timeout)
    return r.returncode, (r.stdout or b"").decode("utf-8", "replace").strip(), \
        (r.stderr or b"").decode("utf-8", "replace").strip()


def _php_version():
    r = run([PHP_BIN, "-v"], check=False, timeout=10)
    first = (r.stdout or b"").decode("utf-8", "replace").splitlines()
    return first[0] if first else "unknown"


# --- preload cache ------------------------------------------------------------

def _fetch(d, path, timeout=20):
    url = "http://127.0.0.1" + path
    r = run([exe("curl"), "-sS", "-m", str(timeout), "-H", "Host: " + d,
             "-o", "/dev/null", "-w", "%{http_code} %{time_total}", url], check=False, timeout=timeout + 5)
    txt = (r.stdout or b"").decode("utf-8", "replace").strip()
    parts = txt.split()
    status = parts[0] if parts else "000"
    elapsed = parts[1] if len(parts) > 1 else ""
    return status, elapsed


def _sitemap_paths(d, timeout=20, max_urls=50):
    r = run([exe("curl"), "-sS", "-m", str(timeout), "-H", "Host: " + d,
             "http://127.0.0.1/sitemap.xml"], check=False, timeout=timeout + 5)
    xml = (r.stdout or b"").decode("utf-8", "replace")
    paths = []
    for loc in re.findall(r"<loc>\s*([^<]+?)\s*</loc>", xml):
        u = urlparse(loc.strip())
        if u.hostname and u.hostname.lower() not in (d, "www." + d):
            continue
        p = u.path or "/"
        if u.query:
            p += "?" + u.query
        if p not in paths:
            paths.append(p)
        if len(paths) >= max_urls:
            break
    return paths


def preload_site(m, d, max_urls=50, timeout=20):
    _require_root("Preload cache")
    d = domain(d)
    s = m.site(d)
    if not 1 <= int(max_urls) <= 500:
        raise BMError("Số URL preload phải từ 1 đến 500.")
    paths = _sitemap_paths(d, timeout, int(max_urls))
    if "/" not in paths:
        paths.insert(0, "/")
    results = []
    ok = 0
    started = time.time()
    for p in paths:
        status, elapsed = _fetch(d, p, timeout)
        if status.startswith(("2", "3")):
            ok += 1
        results.append({"path": p, "status": status, "time": elapsed})
    logdir = PRELOAD_LOG_DIR
    logdir.mkdir(parents=True, exist_ok=True)
    log = logdir / ("preload-" + d + ".log")
    lines = [now() + " preload " + d + " urls=" + str(len(results)) + " ok=" + str(ok)]
    lines += ["  " + r["status"] + " " + r["time"] + " " + r["path"] for r in results]
    with log.open("a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    try:
        os.chmod(log, 0o644)
    except OSError:
        pass
    m.event("preload", d + ":" + str(ok) + "/" + str(len(results)))
    return {"domain": d, "urls": len(results), "ok": ok, "failed": len(results) - ok,
            "duration_s": round(time.time() - started, 2), "log": str(log), "results": results}


def preload_schedule(m, d, action, hour="4", minute="0"):
    if action not in ("on", "off", "status"):
        raise BMError("Hành động phải là on, off hoặc status.")
    d = domain(d)
    m.site(d)
    path = CRON_DIR / ("bm-ols-preload-" + _slug(d))
    if action == "status":
        return {"domain": d, "enabled": path.is_file(), "file": str(path)}
    _require_root("Đặt lịch preload")
    if action == "on":
        try:
            hour_i, min_i = int(hour), int(minute)
        except (TypeError, ValueError):
            raise BMError("Giờ/phút không hợp lệ.")
        if not (0 <= hour_i <= 23 and 0 <= min_i <= 59):
            raise BMError("Giờ phải 0-23, phút phải 0-59.")
        PRELOAD_LOG_DIR.mkdir(parents=True, exist_ok=True)
        text = ("# Managed by BM-OLS preload for " + d + "\n" +
                f"{min_i} {hour_i} * * * root /usr/bin/bm-ols preload {d} >> /var/log/bm-ols/preload-cron.log 2>&1\n")
        atomic(path, text.encode("utf-8"), 0o644)
        try:
            os.chown(path, 0, 0)
            os.chmod(path, 0o644)
        except OSError:
            pass
    else:
        path.unlink(missing_ok=True)
    m.event("preload-schedule-" + action, d)
    return {"domain": d, "enabled": action == "on", "file": str(path)}


# --- PHP opcache / benchmark / open_basedir -----------------------------------

def php_opcache(m, action="status"):
    if action not in ("status", "reset"):
        raise BMError("Hành động phải là status hoặc reset.")
    if action == "reset":
        _require_root("Xóa cache OPCache")
        mo._reload_ols()
        m.event("php-opcache-reset", "ok")
        return {"reset": True, "note": "Đã reload OLS để xóa OPCache web."}
    code = ("$s=function_exists('opcache_get_status')?opcache_get_status(false):false;"
            "echo json_encode(['available'=>is_array($s),'enabled'=>ini_get('opcache.enable'),"
            "'status'=>is_array($s)?$s:null]);")
    rc, out_txt, err = _php_exec(code, 20)
    if rc != 0:
        raise BMError("PHP không chạy được: " + (err or out_txt)[:200])
    try:
        data = json.loads(out_txt)
    except ValueError:
        raise BMError("Không đọc được trạng thái OPCache.")
    st = data.get("status") or {}
    mem = st.get("memory_usage") or {}
    stats = st.get("opcache_statistics") or {}
    return {"available": data.get("available"), "enabled": data.get("enabled"),
            "memory_used_mb": round(mem.get("used_memory", 0) / 1048576, 2),
            "memory_free_mb": round(mem.get("free_memory", 0) / 1048576, 2),
            "cached_scripts": stats.get("num_cached_scripts", 0),
            "hits": stats.get("hits", 0), "misses": stats.get("misses", 0),
            "restart_pending": st.get("restart_pending", False)}


def php_speed(iterations=1500000):
    try:
        n = int(iterations)
    except (TypeError, ValueError):
        raise BMError("Số vòng lặp không hợp lệ.")
    if not 10000 <= n <= 20000000:
        raise BMError("Số vòng lặp phải từ 10.000 đến 20.000.000.")
    code = ("$n=" + str(n) + ";$t=microtime(true);$x=0.0;"
            "for($i=0;$i<$n;$i++){$x+=sqrt($i+1);}"
            "echo json_encode(['ms'=>round((microtime(true)-$t)*1000,2),'checksum'=>round($x,2)]);")
    rc, out_txt, err = _php_exec(code, 60, "-d", "opcache.jit=1255", "-d", "opcache.jit_buffer_size=16M")
    if rc != 0:
        raise BMError("PHP benchmark lỗi: " + (err or out_txt)[:200])
    try:
        data = json.loads(out_txt)
    except ValueError:
        raise BMError("Không đọc được kết quả benchmark PHP.")
    return {"php": _php_version(), "iterations": n, "ms": data.get("ms"),
            "checksum": data.get("checksum")}


def _ob_block_find(text):
    return re.search(r"(?ms)^[ \t]*phpIniOverride[ \t]*\{\s*\n(.*?)^[ \t]*\}[ \t]*\n?", text)


def php_open_basedir(m, d, action):
    if action not in ("on", "off", "status"):
        raise BMError("Hành động phải là on, off hoặc status.")
    d = domain(d)
    p, old = mo._vhost_conf(d)
    line_rx = re.compile(r"(?mi)^[ \t]*php_admin_value[ \t]+open_basedir\b.*\n?")
    if action == "status":
        return {"domain": d, "open_basedir": bool(line_rx.search(old))}
    s = m.site(d)
    home = str(Path(s["path"]).parent)
    value = home + ":/tmp:/usr/share/php:/var/lib/php/sessions"
    line = '  php_admin_value open_basedir "' + value + '"\n'
    if action == "on":
        if line_rx.search(old):
            new = line_rx.sub(line, old, count=1)
        else:
            mm = _ob_block_find(old)
            if mm:
                new = old[:mm.end(1)] + line + old[mm.end(1):]
            else:
                block = "\nphpIniOverride {\n" + line + "}\n"
                new = old.rstrip("\n") + "\n" + block
    else:
        new = line_rx.sub("", old)
        mm = _ob_block_find(new)
        if mm and not mm.group(1).strip():
            new = new[:mm.start()] + new[mm.end():]
    changed = mo._write_vhost(m, d, p, old, new)
    if changed:
        m.event("php-open-basedir-" + action, d)
    return {"domain": d, "open_basedir": action == "on", "value": value if action == "on" else "",
            "changed": changed}


# --- backup prune schedule ----------------------------------------------------

def backup_prune_schedule(m, action, days=30):
    if action not in ("on", "off", "status"):
        raise BMError("Hành động phải là on, off hoặc status.")
    path = CRON_DIR / "bm-ols-backup-prune"
    if action == "status":
        enabled = path.is_file()
        detail = path.read_text(encoding="utf-8", errors="replace").strip() if enabled else ""
        return {"enabled": enabled, "file": str(path), "detail": detail}
    _require_root("Đặt lịch xóa backup")
    if action == "on":
        try:
            days_i = int(days)
        except (TypeError, ValueError):
            raise BMError("Số ngày phải là số nguyên.")
        if not 1 <= days_i <= 3650:
            raise BMError("Số ngày phải từ 1 đến 3650.")
        PRELOAD_LOG_DIR.mkdir(parents=True, exist_ok=True)
        text = ("# Managed by BM-OLS backup prune\n"
                f"0 3 * * * root /usr/bin/bm-ols backup-prune {days_i} --yes >> /var/log/bm-ols/backup-prune.log 2>&1\n")
        atomic(path, text.encode("utf-8"), 0o644)
        try:
            os.chown(path, 0, 0)
            os.chmod(path, 0o644)
        except OSError:
            pass
    else:
        path.unlink(missing_ok=True)
    m.event("backup-prune-schedule-" + action, str(days))
    return {"enabled": action == "on", "file": str(path), "days": int(days) if action == "on" else None}


# --- hostname -----------------------------------------------------------------

def hostname_get():
    static = readtext("/etc/hostname")
    try:
        hn = os.uname().nodename
    except AttributeError:
        import socket
        hn = socket.gethostname()
    return {"hostname": hn, "static": static, "pretty": out(["hostnamectl", "--static"], check=False).strip()
            if shutil.which("hostnamectl") else ""}


def hostname_set(m, name):
    _require_root("Đổi hostname")
    name = str(name).strip().lower()
    if not re.fullmatch(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*", name) or len(name) > 253:
        raise BMError("Hostname không hợp lệ (vd: vps.example.com).")
    run([exe("hostnamectl"), "set-hostname", name], timeout=30)
    m.event("hostname-set", name)
    return hostname_get()


# --- SSH management -----------------------------------------------------------

def _sshd_bin():
    return exe("/usr/sbin/sshd", "/usr/bin/sshd", "sshd")


def _sshd_test():
    r = run([_sshd_bin(), "-t"], check=False, timeout=20)
    txt = (r.stdout + r.stderr).decode("utf-8", "replace").strip()
    if r.returncode != 0:
        raise BMError("sshd_config không hợp lệ: " + txt[-300:])


def _sshd_set(m, key, value):
    _require_root("Sửa cấu hình SSH")
    if not SSHD_CONF.is_file():
        raise BMError("Chưa có /etc/ssh/sshd_config.")
    old = SSHD_CONF.read_text(encoding="utf-8", errors="replace")
    lines = old.splitlines(keepends=True)
    rx = re.compile(r"(?mi)^[ \t]*" + re.escape(key) + r"(?:[ \t]+[^\r\n]*)?[ \t]*\r?\n?")
    replaced = False
    for i, l in enumerate(lines):
        if rx.match(l):
            lines[i] = key + " " + str(value) + "\n"
            replaced = True
    if not replaced:
        if lines and not lines[-1].endswith("\n"):
            lines[-1] += "\n"
        lines.append(key + " " + str(value) + "\n")
    new = "".join(lines)
    backup = m.root / "drafts" / ("sshd_config." + secrets.token_hex(4) + ".bak")
    atomic(backup, old.encode("utf-8"), 0o600)
    atomic(SSHD_CONF, new.encode("utf-8"), 0o600)
    try:
        _sshd_test()
        r = run(["systemctl", "reload", "sshd"], check=False, timeout=30)
        if r.returncode != 0:
            raise BMError("systemctl reload sshd thất bại.")
    except BMError:
        atomic(SSHD_CONF, old.encode("utf-8"), 0o600)
        raise


def _sshd_remove(m, key):
    _require_root("Sửa cấu hình SSH")
    old = SSHD_CONF.read_text(encoding="utf-8", errors="replace")
    rx = re.compile(r"(?mi)^[ \t]*" + re.escape(key) + r"(?:[ \t]+[^\r\n]*)?[ \t]*\r?\n?")
    new = rx.sub("", old)
    if new == old:
        return False
    backup = m.root / "drafts" / ("sshd_config." + secrets.token_hex(4) + ".bak")
    atomic(backup, old.encode("utf-8"), 0o600)
    atomic(SSHD_CONF, new.encode("utf-8"), 0o600)
    try:
        _sshd_test()
        r = run(["systemctl", "reload", "sshd"], check=False, timeout=30)
        if r.returncode != 0:
            raise BMError("systemctl reload sshd thất bại.")
    except BMError:
        atomic(SSHD_CONF, old.encode("utf-8"), 0o600)
        raise
    return True


def ssh_password(m, user, password):
    _require_root("Đổi mật khẩu SSH/SFTP")
    user = str(user).strip()
    if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", user):
        raise BMError("Tên user SSH không hợp lệ.")
    try:
        pwd.getpwnam(user)
    except KeyError:
        raise BMError("User không tồn tại: " + user)
    if not isinstance(password, str) or not 12 <= len(password) <= 128 or any(c in password for c in "\n\r\x00"):
        raise BMError("Mật khẩu phải 12-128 ký tự, không xuống dòng.")
    run([exe("/usr/sbin/chpasswd", "/usr/bin/chpasswd", "chpasswd")],
        input=(user + ":" + password + "\n").encode("utf-8"), timeout=30)
    m.event("ssh-password", user)
    return {"user": user, "changed": True}


def ssh_timeout(m, action, seconds=None):
    if action == "show":
        val = ""
        if SSHD_CONF.is_file():
            for l in SSHD_CONF.read_text(encoding="utf-8", errors="replace").splitlines():
                mm = re.match(r"(?i)^\s*ClientAliveInterval\s+(\d+)", l)
                if mm:
                    val = mm.group(1)
        return {"client_alive_interval": int(val) if val else 0,
                "note": "0 = mặc định OpenSSH (không gửi gói keepalive)."}
    if action == "set":
        try:
            n = int(seconds)
        except (TypeError, ValueError):
            raise BMError("Timeout SSH phải là số nguyên giây.")
        if not 30 <= n <= 3600:
            raise BMError("Timeout SSH phải từ 30 đến 3600 giây.")
        _sshd_set(m, "ClientAliveInterval", n)
        m.event("ssh-timeout-set", str(n))
        return {"client_alive_interval": n, "changed": True}
    if action == "off":
        changed = _sshd_remove(m, "ClientAliveInterval")
        m.event("ssh-timeout-off", str(changed))
        return {"client_alive_interval": 0, "changed": changed}
    raise BMError("Hành động phải là show, set hoặc off.")


def _current_ssh_port():
    if SSHD_CONF.is_file():
        for l in SSHD_CONF.read_text(encoding="utf-8", errors="replace").splitlines():
            mm = re.match(r"(?i)^\s*Port\s+(\d+)", l)
            if mm:
                return int(mm.group(1))
    return 22


def ssh_port(m, action, port=None):
    if action == "show":
        return {"port": _current_ssh_port(), "config": str(SSHD_CONF),
                "note": "Cần mở cổng mới trên firewall và SELinux trước khi đổi; BM-OLS không tự sửa firewall."}
    if action == "set":
        try:
            n = int(port)
        except (TypeError, ValueError):
            raise BMError("Cổng SSH phải là số nguyên.")
        if not 1 <= n <= 65535:
            raise BMError("Cổng SSH phải từ 1 đến 65535.")
        _sshd_set(m, "Port", n)
        m.event("ssh-port-set", str(n))
        return {"port": n, "changed": True,
                "warning": "Kiểm tra firewall/SELinux và mở cổng " + str(n) + " trước khi đăng nhập lại."}
    if action == "off":
        changed = _sshd_remove(m, "Port")
        m.event("ssh-port-off", str(changed))
        return {"port": _current_ssh_port(), "changed": changed}
    raise BMError("Hành động phải là show, set hoặc off.")


# --- MariaDB slow query log ---------------------------------------------------

def _db_vars(defaults):
    sql = ("SHOW VARIABLES WHERE Variable_name IN ('slow_query_log','slow_query_log_file',"
           "'long_query_time','log_output','datadir','max_connections','innodb_buffer_pool_size',"
           "'character_set_server','bind_address','version');")
    txt = op.db_cmd(defaults, ["-e", sql])
    data = {}
    for line in txt.splitlines()[1:]:
        parts = line.split("\t")
        if len(parts) >= 2:
            data[parts[0]] = parts[1]
    return data


def db_slowlog(m, action, seconds=None, lines=100, defaults="/root/bm-db.cnf"):
    if action not in ("status", "on", "off", "view"):
        raise BMError("Hành động phải là status, on, off hoặc view.")
    _require_root("Quản lý slow query log")
    if action == "status":
        return {"variables": _db_vars(defaults)}
    if action == "on":
        try:
            sec = float(seconds if seconds is not None else 10)
        except (TypeError, ValueError):
            raise BMError("Ngưỡng giây không hợp lệ.")
        if not 0 < sec <= 3600:
            raise BMError("Ngưỡng slow query phải từ 0 đến 3600 giây.")
        op.db_cmd(defaults, [], input=(
            "SET GLOBAL slow_query_log=ON;\nSET GLOBAL log_output='FILE';\n"
            "SET GLOBAL long_query_time=" + str(sec) + ";\n").encode("utf-8"))
        m.event("db-slowlog-on", str(sec))
        return {"slow_query_log": "ON", "long_query_time": sec,
                "note": "Thiết lập runtime, mất khi MariaDB restart."}
    if action == "off":
        op.db_cmd(defaults, [], input=b"SET GLOBAL slow_query_log=OFF;\n")
        m.event("db-slowlog-off", "ok")
        return {"slow_query_log": "OFF"}
    v = _db_vars(defaults)
    name = v.get("slow_query_log_file", "")
    if not name:
        raise BMError("Không đọc được slow_query_log_file.")
    p = Path(name)
    if not p.is_absolute():
        p = Path(v.get("datadir", "/var/lib/mysql")) / name
    if not p.is_file() or p.is_symlink():
        return {"file": str(p), "exists": False, "lines": []}
    if not 1 <= int(lines) <= 2000:
        raise BMError("Số dòng log phải từ 1 đến 2000.")
    r = run([exe("/usr/bin/tail"), "-n", str(int(lines)), "--", str(p)], check=False, timeout=20)
    return {"file": str(p), "exists": True,
            "lines": (r.stdout or b"").decode("utf-8", "replace").splitlines()}


# --- speed test & config views ------------------------------------------------

def net_speed(m=None, size_mb=5, timeout=20):
    try:
        size = int(size_mb)
    except (TypeError, ValueError):
        raise BMError("Dung lượng test phải là số MB.")
    if not 1 <= size <= 50:
        raise BMError("Dung lượng test phải từ 1 đến 50 MB.")
    bytes_n = size * 1024 * 1024
    url = "https://speed.cloudflare.com/__down?bytes=" + str(bytes_n)
    r = run([exe("curl"), "-sS", "-L", "-m", str(timeout), "-o", "/dev/null",
             "-w", "%{http_code} %{speed_download} %{time_total}", url], check=False, timeout=timeout + 8)
    txt = (r.stdout or b"").decode("utf-8", "replace").strip()
    parts = txt.split()
    if len(parts) < 3 or not parts[0].startswith("2"):
        raise BMError("Không đo được tốc độ mạng: " + (txt or (r.stderr or b"").decode("utf-8", "replace"))[:160])
    speed_bps = float(parts[1])
    return {"bytes": bytes_n, "seconds": round(float(parts[2]), 2),
            "mbps": round(speed_bps * 8 / 1e6, 2), "source": "speed.cloudflare.com"}


def htaccess_show(m, d):
    d = domain(d)
    s = m.site(d)
    p = Path(s["path"]) / ".htaccess"
    if not p.is_file() or p.is_symlink():
        return {"domain": d, "exists": False, "content": ""}
    return {"domain": d, "exists": True, "path": str(p),
            "content": p.read_text(encoding="utf-8", errors="replace")[:100000]}


def db_config_show(defaults="/root/bm-db.cnf"):
    files = []
    for p in [Path("/etc/my.cnf")] + sorted(Path("/etc/my.cnf.d").glob("*.cnf")):
        if p.is_file() and not p.is_symlink():
            files.append({"file": str(p), "content": p.read_text(encoding="utf-8", errors="replace")[:20000]})
    data = _db_vars(defaults)
    keep = ("version", "datadir", "max_connections", "innodb_buffer_pool_size",
            "character_set_server", "bind_address", "slow_query_log", "long_query_time", "log_output")
    return {"runtime": {k: data.get(k) for k in keep if k in data}, "files": files}


def php_ini_show():
    keys = ["memory_limit", "upload_max_filesize", "post_max_size", "max_execution_time",
            "max_input_time", "max_input_vars", "disable_functions", "open_basedir",
            "opcache.enable", "opcache.jit", "opcache.jit_buffer_size"]
    vals = sv.php_get(keys).get("values", {})
    r = run([PHP_BIN, "--ini"], check=False, timeout=10)
    return {"php": _php_version(), "ini": vals, "ini_files": (r.stdout or b"").decode("utf-8", "replace").strip()}
