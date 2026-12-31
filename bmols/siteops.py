"""Website lifecycle and security hardening: HSTS, bot blocking, site lock,
website trash, cron jobs, source management, log search, DB user password,
certificate/domain expiry checks."""
from .core import *
from . import server as sv
from . import more as mo
from . import extra as ex
from . import operations as op
from . import security as sec
import urllib.request

HSTS_VALUE = "max-age=31536000; includeSubDomains"
BAD_BOTS = ("semrushbot|ahrefsbot|mj12bot|dotbot|blexbot|petalbot|bytespider|seznambot|"
            "serpstatbot|mauibot|dataforseo|zoominfobot|gbytespider|megaindex|linkpadbot")
AI_CRAWLERS = ("gptbot|chatgpt-user|oai-searchbot|claudebot|claude-web|anthropic-ai|ccbot|"
               "google-extended|perplexitybot|bytespider|amazonbot|applebot-extended|"
               "meta-externalagent|cohere-ai|diffbot")
CRON_DIR = Path("/etc/cron.d")
TRASH_ALLOWED = ("/home", "/var/www", "/srv/www")
EXIT_ACTIONS = ("on", "off")


# --- settings -----------------------------------------------------------------

def _settings_path(m):
    return m.root / "siteops.json"


def _settings(m):
    try:
        data = json.loads(_settings_path(m).read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    data.setdefault("trash", {"enabled": True, "days": 30})
    data.setdefault("expiry", {"enabled": False, "ssl_days": 14, "domain_days": 30})
    return data


def _save_settings(m, data):
    atomic(_settings_path(m), json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"), 0o600)


# --- .htaccess security blocks ------------------------------------------------

def _htaccess_toggle(m, d, key, action, body):
    if action not in ("on", "off"):
        raise BMError("Hành động phải là on hoặc off.")
    d = domain(d)
    changed = sv._htaccess_set(m, d, key, body if action == "on" else None)
    if changed:
        mo._reload_ols()
    m.event("security-" + key.lower() + "-" + action, d)
    return {"domain": d, "feature": key, "state": action, "changed": changed}


def badbot_set(m, d, action):
    body = ("RewriteEngine On\n"
            "RewriteCond %{HTTP_USER_AGENT} (" + BAD_BOTS + ") [NC]\n"
            "RewriteRule ^ - [F,L]")
    return _htaccess_toggle(m, d, "BADBOT", action, body)


def aicrawler_set(m, d, action):
    body = ("RewriteEngine On\n"
            "RewriteCond %{HTTP_USER_AGENT} (" + AI_CRAWLERS + ") [NC]\n"
            "RewriteRule ^ - [F,L]")
    return _htaccess_toggle(m, d, "AICRAWLER", action, body)


def direct_ip_block(m, d, action):
    body = ("RewriteEngine On\n"
            "RewriteCond %{HTTP_HOST} ^\\d{1,3}(\\.\\d{1,3}){3}(:\\d+)?$ [NC]\n"
            "RewriteRule ^ - [F,L]")
    return _htaccess_toggle(m, d, "DIRECTIP", action, body)


def site_lock(m, d, action):
    """Maintenance lock: every public request gets HTTP 503 while on."""
    body = ("RewriteEngine On\n"
            "RewriteRule ^ - [R=503,L]")
    res = _htaccess_toggle(m, d, "LOCK", action, body)
    res["locked"] = action == "on"
    return res


def hsts_set(m, d, action):
    if action not in ("on", "off", "status"):
        raise BMError("Hành động phải là on, off hoặc status.")
    d = domain(d)
    p, old = mo._vhost_conf(d)
    rx = re.compile(r"(?m)^[ \t]*extraHeaders[ \t]+Set[ \t]+Strict-Transport-Security\b.*\n?")
    if action == "status":
        return {"domain": d, "hsts": bool(rx.search(old))}
    if action == "off":
        new = rx.sub("", old)
    else:
        line = '  extraHeaders            Set Strict-Transport-Security "' + HSTS_VALUE + '"'
        if rx.search(old):
            new = rx.sub(line + "\n", old, count=1)
        elif re.search(r"(?m)^[ \t]*context[ \t]+/[ \t]*\{[ \t]*\r?\n", old):
            new = re.sub(r"(?m)^([ \t]*context[ \t]+/[ \t]*\{[ \t]*\r?\n)",
                         lambda mm: mm.group(1) + line + "\n", old, count=1)
        else:
            s = m.site(d)
            location = s["path"].rstrip("/") + "/"
            block = ("\ncontext / {\n"
                     "  location                " + location + "\n"
                     "  allowBrowse             1\n"
                     + line + "\n}\n")
            new = old.rstrip("\n") + "\n" + block
    changed = mo._write_vhost(m, d, p, old, new)
    if changed:
        m.event("security-hsts-" + action, d)
    return {"domain": d, "hsts": action == "on", "changed": changed}


# --- website trash (recycle bin) ----------------------------------------------

def _trash_root(m):
    p = m.root / "trash"
    p.mkdir(mode=0o700, exist_ok=True)
    return p


def _trash_index(m):
    try:
        data = json.loads((_trash_root(m) / "index.json").read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _trash_save(m, entries):
    atomic(_trash_root(m) / "index.json",
           json.dumps(entries, ensure_ascii=False, indent=1).encode("utf-8"), 0o600)


def _safe_docroot(m, d):
    s = m.site(d)
    docroot = Path(s["path"])
    if docroot.is_symlink() or not docroot.is_dir():
        raise BMError("Docroot không hợp lệ hoặc là symlink.")
    if not any(docroot.is_relative_to(Path(x)) and docroot != Path(x) for x in TRASH_ALLOWED):
        raise BMError("Docroot ngoài vùng an toàn (/home, /var/www, /srv/www).")
    return s, docroot


def trash_auto_purge(m):
    st = _settings(m)["trash"]
    days = int(st.get("days", 30) or 30)
    if days < 1:
        return []
    cutoff = time.time() - days * 86400
    idx = _trash_index(m)
    expired = [e for e in idx if float(e.get("trashed_ts", 0) or 0) < cutoff]
    purged = []
    for e in expired:
        target = _trash_root(m) / str(e["id"])
        try:
            if target.is_dir() and not target.is_symlink():
                shutil.rmtree(target)
            purged.append(e["domain"])
        except OSError:
            continue
    if purged:
        keep = [e for e in idx if e not in expired]
        _trash_save(m, keep)
    return purged


def trash_list(m):
    try:
        trash_auto_purge(m)
    except OSError:
        pass
    lines = []
    for e in _trash_index(m):
        row = dict(e)
        row.pop("trashed_ts", None)
        lines.append(row)
    return lines


def trash_config(m, action, days=None):
    if action not in ("on", "off", "status"):
        raise BMError("Hành động phải là on, off hoặc status.")
    st = _settings(m)
    t = st["trash"]
    if action == "status":
        return {"trash": dict(t)}
    if action == "on" or action == "off":
        t["enabled"] = action == "on"
    if days is not None:
        try:
            days = int(days)
        except (TypeError, ValueError):
            raise BMError("Số ngày lưu trữ phải là số nguyên.")
        if not 1 <= days <= 3650:
            raise BMError("Số ngày lưu trữ phải từ 1 đến 3650.")
        t["days"] = days
    _save_settings(m, st)
    m.event("trash-config", str(t))
    return {"trash": dict(t)}


def site_trash(m, d):
    if os.geteuid() != 0:
        raise BMError("Chuyển website vào thùng rác yêu cầu root.")
    d = domain(d)
    if not _settings(m)["trash"].get("enabled", True):
        raise BMError("Thùng rác ảo đang tắt; dùng menu xóa website để xóa vĩnh viễn.")
    s, docroot = _safe_docroot(m, d)
    tid = key()
    dest = _trash_root(m) / tid
    dest.mkdir(mode=0o700, parents=False, exist_ok=False)
    vhost_removed = False
    if (Path("/usr/local/lsws/conf/vhosts") / d / "vhconf.conf").is_file():
        ex.delete_vhost(m, d)
        vhost_removed = True
    m.unregister(d)
    try:
        shutil.move(str(docroot), str(dest / "files"))
    except OSError as e:
        try:
            m.register(d, docroot, s["owner"])
            if vhost_removed:
                op.create_vhost(m, d)
        except BMError:
            pass
        shutil.rmtree(dest, ignore_errors=True)
        raise BMError("Không chuyển được docroot vào thùng rác: " + str(e))
    entry = {"id": tid, "domain": d, "path": str(docroot), "owner": s["owner"],
             "created": s.get("created", ""), "trashed": now(), "trashed_ts": time.time()}
    idx = _trash_index(m)
    idx.append(entry)
    _trash_save(m, idx)
    m.event("site-trash", d)
    return {"domain": d, "trash_id": tid, "path": str(docroot), "vhost_removed": vhost_removed,
            "database": "giữ nguyên", "restore_hint": "bm-ols trash-restore " + tid + " --yes"}


def _find_trash(m, tid):
    for e in _trash_index(m):
        if e.get("id") == tid:
            return e
    raise BMError("Không tìm thấy website trong thùng rác: " + str(tid))


def trash_restore(m, tid):
    if os.geteuid() != 0:
        raise BMError("Phục hồi website yêu cầu root.")
    tid = str(tid).strip()
    idx = _trash_index(m)
    entry = _find_trash(m, tid)
    domain_name = entry["domain"]
    with m.connect() as c:
        exists = c.execute("SELECT 1 FROM sites WHERE domain=?", (domain_name,)).fetchone()
    if exists:
        raise BMError("Domain " + domain_name + " đang tồn tại trong danh sách website.")
    target = Path(entry["path"])
    if target.exists():
        raise BMError("Thư mục đích đã tồn tại: " + str(target))
    src = _trash_root(m) / tid / "files"
    if not (src.is_dir() and not src.is_symlink()):
        raise BMError("Thiếu dữ liệu website trong thùng rác.")
    if not any(target.is_relative_to(Path(x)) and target != Path(x) for x in TRASH_ALLOWED):
        raise BMError("Đường dích phục hồi ngoài vùng an toàn.")
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        u = pwd.getpwnam(entry["owner"])
    except KeyError:
        raise BMError("Tài khoản Linux " + str(entry["owner"]) + " không còn tồn tại.")
    try:
        os.chown(target.parent, u.pw_uid, u.pw_gid)
        os.chmod(target.parent, 0o711)
    except OSError:
        pass
    shutil.move(str(src), str(target))
    try:
        m.register(domain_name, target, entry["owner"])
        vhost = op.create_vhost(m, domain_name)
    except BMError:
        try:
            shutil.move(str(target), str(src))
        except OSError:
            pass
        raise
    idx2 = [e for e in idx if e.get("id") != tid]
    _trash_save(m, idx2)
    shutil.rmtree(_trash_root(m) / tid, ignore_errors=True)
    m.event("site-restore", domain_name)
    return {"domain": domain_name, "restored": True, "path": str(target), "vhost_config": str(vhost)}


def trash_purge(m, tid=None):
    if os.geteuid() != 0:
        raise BMError("Dọn thùng rác yêu cầu root.")
    idx = _trash_index(m)
    if tid:
        entry = _find_trash(m, tid)
        targets = [entry]
    else:
        targets = list(idx)
    purged = []
    for e in targets:
        p = _trash_root(m) / str(e["id"])
        if p.is_dir() and not p.is_symlink():
            shutil.rmtree(p)
        purged.append(e["domain"])
    if tid:
        idx2 = [e for e in idx if e.get("id") != tid]
    else:
        idx2 = []
    _trash_save(m, idx2)
    m.event("trash-purge", ",".join(purged) if purged else "empty")
    return {"purged": purged, "count": len(purged)}


# --- cron job management ------------------------------------------------------

def _cron_file(d):
    slug = domain(d).replace(".", "_").replace("-", "_")
    return CRON_DIR / ("bm-ols-site-" + slug)


def _valid_schedule(schedule):
    fields = str(schedule).strip().split()
    if len(fields) != 5:
        raise BMError("Lịch cron phải có 5 trường (vd \"*/5 * * * *\").")
    for f in fields:
        if not re.fullmatch(r"[0-9*/,\-A-Za-z]{1,40}", f):
            raise BMError("Trường lịch cron không hợp lệ: " + f)
    return " ".join(fields)


def _cron_jobs(path):
    jobs = []
    if not path.is_file():
        return jobs
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ("=" in line.split()[0] if line.split() else False):
            continue
        parts = line.split(None, 6)
        if len(parts) < 7:
            continue
        jobs.append({"schedule": " ".join(parts[:5]), "user": parts[5], "command": parts[6]})
    return jobs


def _cron_write(path, d, jobs):
    if not CRON_DIR.is_dir():
        raise BMError("Chưa có thư mục /etc/cron.d.")
    lines = ["# Managed by BM-OLS cron for " + domain(d),
             "SHELL=/bin/bash",
             "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"]
    for j in jobs:
        lines.append(j["schedule"] + " " + j["user"] + " " + j["command"])
    atomic(path, ("\n".join(lines) + "\n").encode("utf-8"), 0o644)
    try:
        os.chown(path, 0, 0)
        os.chmod(path, 0o644)
    except OSError:
        pass


def site_cron_add(m, d, schedule, command):
    if os.geteuid() != 0:
        raise BMError("Thêm cron job yêu cầu root.")
    d = domain(d)
    s = m.site(d)
    sched = _valid_schedule(schedule)
    cmd = str(command).strip()
    if not cmd or len(cmd) > 500 or "\n" in cmd or "\r" in cmd or "\x00" in cmd:
        raise BMError("Lệnh cron không hợp lệ (1 dòng, tối đa 500 ký tự).")
    path = _cron_file(d)
    jobs = _cron_jobs(path)
    jobs.append({"schedule": sched, "user": s["owner"], "command": cmd})
    _cron_write(path, d, jobs)
    m.event("site-cron-add", d + ":" + sched + ":" + cmd[:80])
    return {"domain": d, "file": str(path), "jobs": len(jobs), "added": jobs[-1]}


def site_cron_list(m, d):
    d = domain(d)
    m.site(d)
    path = _cron_file(d)
    jobs = _cron_jobs(path)
    return [dict(j, index=i) for i, j in enumerate(jobs, 1)]


def site_cron_remove(m, d, index):
    if os.geteuid() != 0:
        raise BMError("Xóa cron job yêu cầu root.")
    d = domain(d)
    m.site(d)
    try:
        index = int(index)
    except (TypeError, ValueError):
        raise BMError("Số thứ tự cron job không hợp lệ.")
    path = _cron_file(d)
    jobs = _cron_jobs(path)
    if not 1 <= index <= len(jobs):
        raise BMError("Không có cron job số " + str(index) + ".")
    removed = jobs.pop(index - 1)
    _cron_write(path, d, jobs)
    if not jobs:
        path.unlink(missing_ok=True)
    m.event("site-cron-remove", d + ":" + str(index))
    return {"domain": d, "removed": removed, "jobs": len(jobs)}


# --- source management --------------------------------------------------------

def site_source_size(m, d):
    d = domain(d)
    s = m.site(d)
    root = Path(s["path"])
    files = dirs = 0
    total = 0
    for base, dnames, fnames in os.walk(root):
        dirs += len(dnames)
        for f in fnames:
            files += 1
            try:
                st = os.lstat(os.path.join(base, f))
                total += st.st_size
            except OSError:
                pass
    return {"domain": d, "bytes": total, "size": sv._size(total), "files": files, "dirs": dirs,
            "path": str(root)}


def site_source_clear(m, d):
    if os.geteuid() != 0:
        raise BMError("Xóa mã nguồn yêu cầu root.")
    d = domain(d)
    s, docroot = _safe_docroot(m, d)
    removed_files = removed_dirs = 0
    for child in list(docroot.iterdir()):
        if child.is_symlink() or child.is_file():
            child.unlink()
            removed_files += 1
        elif child.is_dir():
            for base, dnames, fnames in os.walk(child):
                removed_files += len(fnames)
                removed_dirs += len(dnames) + 1
            shutil.rmtree(child)
        else:
            child.unlink()
            removed_files += 1
    m.event("site-source-clear", d)
    return {"domain": d, "docroot": str(docroot), "files_removed": removed_files,
            "dirs_removed": removed_dirs, "note": "Giữ lại thư mục docroot và database."}


# --- log search ---------------------------------------------------------------

def _site_log_path(d, kind):
    return Path("/var/log/bm-ols") / domain(d) / (kind + ".log")


def site_log_query(m, d, query="", kind="access", lines=100):
    d = domain(d)
    if kind not in ("error", "access") or not 1 <= int(lines) <= 1000:
        raise BMError("Log website không hợp lệ.")
    query = str(query or "").strip()
    if len(query) > 200 or "\n" in query or "\r" in query:
        raise BMError("Từ khóa lọc log không hợp lệ.")
    p = _site_log_path(d, kind)
    if not p.is_file() or p.is_symlink():
        raise BMError("Chưa có file log: " + str(p))
    size = p.stat().st_size
    start = max(0, size - 4 * 1024 * 1024)
    with p.open("rb") as f:
        f.seek(start)
        text = f.read().decode("utf-8", "replace")
    all_lines = text.splitlines()
    if query:
        q = query.lower()
        matched = [l for l in all_lines if q in l.lower()]
    else:
        matched = all_lines
    tail = matched[-int(lines):]
    return {"domain": d, "kind": kind, "query": query, "matched": len(matched),
            "lines": tail}


# --- database user password ---------------------------------------------------

def db_user_password(m, user, host, password, defaults="/root/bm-db.cnf"):
    if os.geteuid() != 0:
        raise BMError("Đổi mật khẩu database yêu cầu root.")
    user = str(user).strip()
    host = str(host).strip() or "localhost"
    if not re.fullmatch(r"[A-Za-z0-9_]{1,32}", user):
        raise BMError("Tên user database không hợp lệ.")
    if not re.fullmatch(r"[A-Za-z0-9_.%:\-]{1,60}", host):
        raise BMError("Host database không hợp lệ.")
    if not isinstance(password, str) or not 12 <= len(password) <= 128 or any(c in password for c in "\n\r\x00"):
        raise BMError("Mật khẩu database phải 12-128 ký tự, không xuống dòng.")
    esc = password.replace("\\", "\\\\").replace("'", "''")
    sql = ("ALTER USER '" + user + "'@'" + host + "' IDENTIFIED BY '" + esc + "';\nFLUSH PRIVILEGES;\n")
    op.db_cmd(defaults, [], input=sql.encode("utf-8"))
    m.event("db-user-password", user + "@" + host)
    return {"user": user, "host": host, "changed": True}


# --- expiry checks (SSL + domain) ---------------------------------------------

def _parse_cert_date(text):
    txt = " ".join(str(text).split())
    for fmt in ("%b %d %H:%M:%S %Y %Z", "%b %d %H:%M:%S %Y %z", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d"):
        try:
            d = dt.datetime.strptime(txt, fmt)
            if d.tzinfo is None:
                d = d.replace(tzinfo=dt.timezone.utc)
            return d
        except ValueError:
            continue
    return None


def _rdap_expiry(domain_name):
    url = "https://rdap.org/domain/" + domain_name
    req = urllib.request.Request(url, headers={"Accept": "application/rdap+json",
                                               "User-Agent": "BM-OLS/expiry-check"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8", "replace"))
    for ev in data.get("events", []) or []:
        action = str(ev.get("eventAction", "")).lower()
        if "expir" in action and ev.get("eventDate"):
            return ev["eventDate"], "rdap"
    raise BMError("Không đọc được ngày hết hạn từ RDAP.")


def _domain_expiry(domain_name):
    if str(domain_name).lower().endswith((".test", ".local", ".localhost", ".invalid", ".example")):
        return None, "skip"
    if shutil.which("whois"):
        try:
            r = run([exe("whois"), domain_name], check=False, timeout=20)
            txt = (r.stdout + r.stderr).decode("utf-8", "replace")
            mm = re.search(r"(?mi)^\s*(?:Registry Expiry Date|Expiry Date|Expiration Date|paid-till|renewal date)\s*:\s*(.+)$", txt)
            if mm:
                return mm.group(1).strip(), "whois"
        except BMError:
            pass
    try:
        return _rdap_expiry(domain_name)
    except Exception as e:
        raise BMError(str(e)[:160])


def expiry_check(m, extra_domains=None, notify=True):
    if os.geteuid() != 0:
        raise BMError("Kiểm tra hết hạn yêu cầu root.")
    st = _settings(m)["expiry"]
    ssl_days = int(st.get("ssl_days", 14) or 14)
    domain_days = int(st.get("domain_days", 30) or 30)
    now_dt = dt.datetime.now(dt.timezone.utc)
    certs = []
    live = Path("/etc/letsencrypt/live")
    if live.is_dir():
        for dpath in sorted(live.iterdir()):
            pem = dpath / "fullchain.pem"
            if not pem.is_file():
                continue
            r = run([exe("openssl"), "x509", "-in", str(pem), "-noout", "-enddate"], check=False, timeout=15)
            txt = (r.stdout + r.stderr).decode("utf-8", "replace")
            mm = re.search(r"notAfter=(.+)", txt)
            when = _parse_cert_date(mm.group(1)) if mm else None
            if not when:
                certs.append({"domain": dpath.name, "error": "không đọc được ngày hết hạn"})
                continue
            days = (when - now_dt).days
            row = {"domain": dpath.name, "expires": when.isoformat(timespec="seconds"), "days_left": days}
            certs.append(row)
            if notify and days <= ssl_days and sec._mark_once(m, "expiry:ssl:" + dpath.name, 86400):
                sec.send_alert(m, "[BM-OLS GUARD] SSL sắp hết hạn: " + dpath.name,
                               "Chứng chỉ SSL của " + dpath.name + " hết hạn sau " + str(days) +
                               " ngày (" + row["expires"] + ").\nServer: " + sec._hostname() +
                               "\nThời điểm: " + now())
    names = []
    for row in m.rows("sites"):
        names.append(row["domain"])
    for extra in extra_domains or []:
        try:
            names.append(domain(extra))
        except BMError:
            continue
    seen = set()
    domains = []
    for name in names:
        if name in seen:
            continue
        seen.add(name)
        try:
            when_txt, source = _domain_expiry(name)
            if source == "skip":
                continue
            when = _parse_cert_date(str(when_txt)[:40]) or _parse_cert_date(str(when_txt)[:10])
            if not when:
                domains.append({"domain": name, "raw": when_txt, "source": source})
                continue
            days = (when - now_dt).days
            row = {"domain": name, "expires": when.isoformat(timespec="seconds"), "days_left": days,
                   "source": source}
            domains.append(row)
            if notify and days <= domain_days and sec._mark_once(m, "expiry:domain:" + name, 86400):
                sec.send_alert(m, "[BM-OLS GUARD] Tên miền sắp hết hạn: " + name,
                               "Tên miền " + name + " hết hạn sau " + str(days) + " ngày (" +
                               row["expires"] + ").\nNguồn: " + source + "\nServer: " + sec._hostname() +
                               "\nThời điểm: " + now())
        except BMError as e:
            domains.append({"domain": name, "error": str(e)})
    return {"time": now(), "certificates": certs, "domains": domains}


def expiry_schedule(m, action):
    if action not in ("on", "off", "status"):
        raise BMError("Hành động phải là on, off hoặc status.")
    path = CRON_DIR / "bm-ols-expiry"
    if action == "status":
        return {"enabled": path.is_file(), "file": str(path), "settings": _settings(m)["expiry"]}
    if os.geteuid() != 0:
        raise BMError("Đặt lịch cảnh báo hết hạn yêu cầu root.")
    st = _settings(m)
    if action == "on":
        Path("/var/log/bm-ols").mkdir(parents=True, exist_ok=True)
        text = ("# Managed by BM-OLS expiry alerts\n"
                "30 8 * * * root /usr/bin/bm-ols expiry-check >> /var/log/bm-ols/expiry.log 2>&1\n")
        atomic(path, text.encode("utf-8"), 0o644)
        try:
            os.chown(path, 0, 0)
            os.chmod(path, 0o644)
        except OSError:
            pass
        st["expiry"]["enabled"] = True
    else:
        path.unlink(missing_ok=True)
        st["expiry"]["enabled"] = False
    _save_settings(m, st)
    m.event("expiry-schedule-" + action, str(path))
    return {"enabled": action == "on", "file": str(path)}
