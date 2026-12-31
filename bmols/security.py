"""Security guard: webshell/virus scan, quarantine, honeypot, IP blocking, alerts, watch daemon."""
from .core import *
import ipaddress, smtplib, socket
from email.message import EmailMessage

GUARD_HONEYPOT = "BM-OLS-GUARD-HONEYPOT"
HONEYPOT_FILES = ["wp-config.bak.php", "backup_db.php", "db-backup.php", "adminer.php",
                  "filemanager.php", "cpanel.php", "xmlrpc-old.php"]
CORE_VERIFY_BAD = ("Checksums do not match", "File should not exist")
CORE_ROOT_HINT = ("wp-config.php", "index.php", "wp-load.php", "wp-login.php", "xmlrpc.php")
UNIT_PATH = Path("/etc/systemd/system/bm-ols-guard.service")

# Strong indicators that are very likely a webshell / malware payload.
STRONG_PATTERNS = [
    ("eval + decode", re.compile(r"\beval\s*\(\s*(?:base64_decode|gzinflate|gzuncompress|str_rot13|rawurldecode|stripslashes|hex2bin)\s*\(", re.I)),
    ("eval + input", re.compile(r"\beval\s*\(\s*\$_(?:POST|GET|REQUEST|COOKIE|SERVER)\b", re.I)),
    ("assert + input", re.compile(r"\bassert\s*\(\s*\$_(?:POST|GET|REQUEST|COOKIE)\b", re.I)),
    ("create_function", re.compile(r"\bcreate_function\s*\(\s*['\"]", re.I)),
    ("preg_replace /e", re.compile(r"\bpreg_replace\s*\(\s*['\"][^'\"]*/[a-z]*e[a-z]*['\"]", re.I)),
    ("shell + input", re.compile(r"\b(?:system|shell_exec|passthru|exec|popen|proc_open)\s*\(\s*\$_(?:POST|GET|REQUEST|COOKIE)")),
    ("move uploaded", re.compile(r"\bmove_uploaded_file\s*\([^;]{0,200}\$_(?:FILES|POST)")),
    ("eval base64 blob", re.compile(r"\beval\s*\(\s*base64_decode\s*\(\s*['\"][A-Za-z0-9+/=]{60,}")),
    ("remote include", re.compile(r"\b(?:include|require)(?:_once)?\s*\(?\s*['\"]https?://")),
    ("callable from request", re.compile(r"\$_(?:POST|GET|REQUEST|COOKIE)\s*\[[^\]]+\]\s*\(")),
    ("chr chain", re.compile(r"(?:\bchr\s*\(\s*\d+\s*\)\s*\.\s*){4,}")),
    ("hex escaped decode", re.compile(r"(?:\\x[0-9a-fA-F]{2}){15,}.*\b(?:eval|assert|base64_decode)")),
    ("known shell", re.compile(r"(?:FilesMan|WSO\s+\d|r57shell|c99shell|b374k|IndoXploit|priv8\s+shell)", re.I)),
    ("miner", re.compile(r"(?:stratum\+(?:tcp|ssl)://|minerd|xmrig|coinhive|cryptonight)", re.I)),
    ("seo spam inject", re.compile(r"(?:eval\s*\(.*?document\.write|<script[^>]+src=[\"']https?://[^\"']+\.top/)", re.I)),
]
WEAK_PATTERNS = [
    ("eval", re.compile(r"\beval\s*\(", re.I)),
    ("assert", re.compile(r"\bassert\s*\(", re.I)),
    ("shell exec", re.compile(r"\b(?:shell_exec|system|passthru|exec|popen|proc_open)\s*\(", re.I)),
    ("base64_decode", re.compile(r"\bbase64_decode\s*\(", re.I)),
    ("gzinflate", re.compile(r"\bgzinflate\s*\(", re.I)),
    ("str_rot13", re.compile(r"\bstr_rot13\s*\(", re.I)),
    ("write from request", re.compile(r"\bfile_put_contents\s*\([^;]{0,200}\$_(?:POST|GET|REQUEST)", re.I)),
    ("callable from request", re.compile(r"\$_(?:POST|GET|REQUEST|COOKIE)\s*\[[^\]]+\]\s*\(")),
]
WEBSHELL_NAMES = {"c99.php", "r57.php", "wso.php", "shell.php", "cmd.php", "webshell.php", "b374k.php",
                  "indoxploit.php", "priv8.php", "up.php", "uploader.php", "fm.php", "symlink.php",
                  "shany.php", "madspot.php"}

ATTACK_PATTERNS = [
    ("file .env", re.compile(r"/\.env(?:\b|$)", re.I), 1440),
    ("file backup wp-config", re.compile(r"/wp-config\.(?:php\.)?(?:bak|old|save|txt|zip|swp)|/wp-config\.php~", re.I), 1440),
    ("truy cập .git", re.compile(r"/\.git(?:/|$)", re.I), 1440),
    ("phpunit eval-stdin", re.compile(r"/vendor/phpunit/.*eval-stdin\.php", re.I), 4320),
    ("tên webshell", re.compile(r"/(?:c99|r57|wso|b374k|shell|webshell|indoxploit)\.php\b", re.I), 1440),
    ("path traversal", re.compile(r"(?:\.\./|%2e%2e%2f|/etc/passwd)", re.I), 1440),
    ("query chứa mã thực thi", re.compile(r"(?:base64_decode|eval|system|passthru|shell_exec)\s*\(", re.I), 1440),
    ("PHP trong uploads", re.compile(r"/wp-content/uploads/.*\.(?:php|phtml|phar)\b", re.I), 1440),
]


# --- state helpers ------------------------------------------------------------

def _hostname():
    try:
        return os.uname().nodename
    except Exception:
        return socket.gethostname() if hasattr(socket, "gethostname") else "server"


def _sec_root(m):
    p = m.root / "security"
    p.mkdir(mode=0o700, exist_ok=True)
    try:
        os.chmod(p, 0o700)
    except OSError:
        pass
    for sub in ("baseline", "quarantine"):
        q = p / sub
        q.mkdir(mode=0o700, exist_ok=True)
    return p


def _read_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(path, data, mode=0o600):
    atomic(Path(path), json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"), mode)


def _settings(m):
    p = _sec_root(m) / "settings.json"
    d = _read_json(p, {})
    if not isinstance(d, dict):
        d = {}
    d.setdefault("blocks", {})
    d.setdefault("honeypot", {})
    d.setdefault("watch", {"offsets": {}, "counters": {}, "last_scan": {}})
    d["watch"].setdefault("offsets", {})
    d["watch"].setdefault("counters", {})
    d["watch"].setdefault("last_scan", {})
    d.setdefault("alerted", {})
    d.setdefault("incidents", {})
    d.setdefault("alert", {"enabled": True, "to": "", "host": "smtp.gmail.com", "port": 587,
                           "user": "", "password": "", "from": "", "tls": True})
    d.setdefault("auto", True)
    d.setdefault("hardening", {})
    d.setdefault("telegram", {"enabled": False, "token": "", "chat_id": "", "base": "https://api.telegram.org"})
    d.setdefault("ssh_alert", False)
    d.setdefault("service_state", {})
    d["watch"].setdefault("ssh_last", 0)
    return d


def _save_settings(m, d):
    _write_json(_sec_root(m) / "settings.json", d)


# --- IP blocking (nftables additive table) ------------------------------------

def _valid_ip(ip):
    try:
        return str(ipaddress.ip_address(str(ip).strip()))
    except ValueError:
        raise BMError("Địa chỉ IP không hợp lệ.")


def _is_public_ip(ip):
    try:
        a = ipaddress.ip_address(str(ip))
    except ValueError:
        return False
    return not (a.is_private or a.is_loopback or a.is_link_local or a.is_multicast or a.is_reserved or a.is_unspecified)


def _nft_bin():
    for p in ("/usr/sbin/nft", "/sbin/nft"):
        if os.access(p, os.X_OK):
            return p
    w = shutil.which("nft")
    if w:
        return w
    raise BMError("Thiếu công cụ nft (nftables) để chặn IP.")


def _nft(args, input=None):
    return run([_nft_bin(), *args], input=input, check=False, timeout=20)


def _nft_ready():
    r = _nft(["list", "table", "inet", "bm_guard"])
    if r.returncode == 0:
        return True
    batch = (
        "add table inet bm_guard\n"
        "add set inet bm_guard v4 { type ipv4_addr; }\n"
        "add set inet bm_guard v6 { type ipv6_addr; }\n"
        "add chain inet bm_guard input { type filter hook input priority -10; policy accept; }\n"
        "add rule inet bm_guard input ip saddr @v4 drop\n"
        "add rule inet bm_guard input ip6 saddr @v6 drop\n"
    )
    r2 = _nft(["-f", "-"], input=batch.encode())
    if r2.returncode != 0:
        txt = ((r2.stdout or b"") + (r2.stderr or b"")).decode("utf-8", "replace").strip()
        raise BMError("Không tạo được bảng nftables bm_guard: " + txt[-300:])
    return True


def _nft_sync(blocks):
    _nft_ready()
    for fam in ("v4", "v6"):
        _nft(["flush", "set", "inet", "bm_guard", fam])
    for ip in blocks:
        fam = "v4" if ":" not in ip else "v6"
        _nft(["add", "element", "inet", "bm_guard", fam, "{", ip, "}"])


def _purge_expired(blocks, now_ts=None):
    ts = time.time() if now_ts is None else now_ts
    changed = False
    for ip in list(blocks):
        until = blocks[ip].get("until", 0)
        if until and until <= ts:
            del blocks[ip]
            changed = True
    return changed


def _block_add(m, ip, reason, minutes, apply_nft=True):
    ip = _valid_ip(ip)
    minutes = int(minutes)
    if minutes < 0:
        raise BMError("Số phút phải >= 0 (0 = vĩnh viễn).")
    with m.lock():
        st = _settings(m)
        _purge_expired(st["blocks"])
        until = (time.time() + minutes * 60) if minutes else 0
        st["blocks"][ip] = {"reason": (reason or "manual")[:200], "at": now(),
                            "until": until, "minutes": minutes}
        if apply_nft:
            _nft_sync(st["blocks"].keys())
        _save_settings(m, st)
    m.event("ip-block", ip + ":" + (reason or "manual")[:60])
    return {"ip": ip, "reason": reason, "minutes": minutes, "until": until}


def ip_block(m, ip, reason="manual", minutes=1440, notify=True):
    if os.geteuid() != 0:
        raise BMError("Chặn IP yêu cầu root.")
    ip = _valid_ip(ip)
    res = _block_add(m, ip, reason, minutes)
    if notify and _is_public_ip(ip):
        body = (f"BM-OLS GUARD đã chặn IP {ip}\n"
                f"Lý do: {reason}\n"
                f"Thời hạn: {'vĩnh viễn' if not minutes else str(minutes) + ' phút'}\n"
                f"Thời điểm: {now()}\nServer: {_hostname()}\n")
        send_alert(m, "[BM-OLS GUARD] Đã chặn IP " + ip, body)
    return res


def ip_unblock(m, ip):
    if os.geteuid() != 0:
        raise BMError("Mở khóa IP yêu cầu root.")
    ip = _valid_ip(ip)
    with m.lock():
        st = _settings(m)
        st["blocks"].pop(ip, None)
        _nft_sync(st["blocks"].keys())
        _save_settings(m, st)
    m.event("ip-unblock", ip)
    return {"ip": ip, "unblocked": True}


def ip_unblock_all(m):
    if os.geteuid() != 0:
        raise BMError("Mở khóa IP yêu cầu root.")
    with m.lock():
        st = _settings(m)
        count = len(st["blocks"])
        st["blocks"] = {}
        _nft_sync({})
        _save_settings(m, st)
    m.event("ip-unblock-all", str(count))
    return {"unblocked": count}


def ip_list(m):
    st = _settings(m)
    changed = _purge_expired(st["blocks"])
    if changed:
        with m.lock():
            st2 = _settings(m)
            if _purge_expired(st2["blocks"]):
                try:
                    if os.geteuid() == 0:
                        _nft_sync(st2["blocks"].keys())
                except BMError:
                    pass
                _save_settings(m, st2)
        st = st2
    rows = []
    for ip, info in st["blocks"].items():
        rows.append({"ip": ip, "reason": info.get("reason", ""), "at": info.get("at", ""),
                     "minutes": info.get("minutes", 0),
                     "until": dt_from_ts(info.get("until", 0))})
    return sorted(rows, key=lambda x: x["at"], reverse=True)


def dt_from_ts(ts):
    if not ts:
        return "vĩnh viễn"
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).isoformat(timespec="seconds")


# --- email alerts -------------------------------------------------------------

def alert_mask(cfg):
    out_cfg = dict(cfg or {})
    if out_cfg.get("password"):
        out_cfg["password"] = "********"
    return out_cfg


def alert_get(m):
    return alert_mask(_settings(m).get("alert"))


def alert_set(m, *, to=None, host=None, port=None, user=None, password=None, sender=None,
              enabled=None, tls=None):
    if os.geteuid() != 0:
        raise BMError("Cấu hình cảnh báo yêu cầu root.")
    with m.lock():
        st = _settings(m)
        cfg = st["alert"]
        if to is not None:
            to = str(to).strip()
            if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", to):
                raise BMError("Email nhận không hợp lệ.")
            cfg["to"] = to
        if host is not None:
            host = str(host).strip()
            if host and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}", host):
                raise BMError("SMTP host không hợp lệ.")
            cfg["host"] = host
        if port is not None:
            port = int(port)
            if not 1 <= port <= 65535:
                raise BMError("Cổng SMTP không hợp lệ.")
            cfg["port"] = port
        if user is not None:
            cfg["user"] = str(user).strip()
            if not cfg.get("from"):
                cfg["from"] = str(sender or user).strip()
        if sender is not None:
            sender = str(sender).strip()
            if sender and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", sender):
                raise BMError("Email gửi không hợp lệ.")
            cfg["from"] = sender
        if password is not None:
            cfg["password"] = str(password)
        if enabled is not None:
            cfg["enabled"] = bool(enabled)
        if tls is not None:
            cfg["tls"] = bool(tls)
        _save_settings(m, st)
    m.event("guard-alert-set", cfg.get("to", ""))
    return alert_get(m)


def _smtp_send(cfg, subject, body):
    to = cfg.get("to", "").strip()
    if not to:
        raise BMError("Chưa cấu hình email nhận cảnh báo.")
    sender = cfg.get("from") or cfg.get("user") or "bm-ols@localhost"
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = to
    msg.set_content(body)
    host = cfg.get("host") or ""
    if host:
        port = int(cfg.get("port") or 587)
        with smtplib.SMTP(host, port, timeout=25) as s:
            s.ehlo()
            if cfg.get("tls", True):
                s.starttls()
                s.ehlo()
            if cfg.get("user"):
                s.login(cfg["user"], cfg.get("password", ""))
            s.send_message(msg)
        return "smtp"
    sm = shutil.which("sendmail") or ("/usr/sbin/sendmail" if os.access("/usr/sbin/sendmail", os.X_OK) else "")
    if sm:
        r = run([sm, "-t"], input=msg.as_bytes(), check=False, timeout=30)
        if r.returncode:
            raise BMError("sendmail thất bại (exit " + str(r.returncode) + ").")
        return "sendmail"
    raise BMError("Chưa cấu hình SMTP (host/user/password) và không có sendmail.")


def send_alert(m, subject, body, *, force=False):
    st = _settings(m)
    cfg = st.get("alert", {})
    tg = st.get("telegram", {})
    email_on = bool(cfg.get("enabled", True) and cfg.get("to"))
    tg_on = bool(tg.get("enabled") and tg.get("token") and tg.get("chat_id"))
    if not email_on and not tg_on:
        m.event("guard-alert-skip", subject[:120])
        return False
    email_ok = tg_ok = False
    errors = []
    if email_on:
        try:
            via = _smtp_send(cfg, subject, body)
            email_ok = True
            m.event("guard-alert-sent", via + ":" + subject[:80])
        except Exception as e:
            errors.append("email: " + str(e)[:120])
    if tg_on:
        try:
            _telegram_send(tg, subject + "\n\n" + body)
            tg_ok = True
            m.event("guard-telegram-sent", subject[:80])
        except Exception as e:
            errors.append("telegram: " + str(e)[:120])
    if email_ok or tg_ok:
        return True
    m.event("guard-alert-fail", subject[:80] + ": " + "; ".join(errors)[:160])
    return False


def telegram_mask(cfg):
    out_cfg = dict(cfg or {})
    if out_cfg.get("token"):
        out_cfg["token"] = "********"
    return out_cfg


def telegram_get(m):
    return telegram_mask(_settings(m).get("telegram"))


def telegram_set(m, *, token=None, chat_id=None, base=None, enabled=None):
    if os.geteuid() != 0:
        raise BMError("Cấu hình Telegram yêu cầu root.")
    with m.lock():
        st = _settings(m)
        cfg = st["telegram"]
        if token is not None:
            token = str(token).strip()
            if token and not re.fullmatch(r"[0-9A-Za-z:_\-]{10,200}", token):
                raise BMError("Bot token Telegram không hợp lệ.")
            cfg["token"] = token
        if chat_id is not None:
            chat_id = str(chat_id).strip()
            if chat_id and not re.fullmatch(r"-?\d{1,20}|@[A-Za-z0-9_]{3,64}", chat_id):
                raise BMError("Chat ID Telegram không hợp lệ (vd 123456789 hoặc @kenh).")
            cfg["chat_id"] = chat_id
        if base is not None:
            base = str(base).strip().rstrip("/")
            if not re.fullmatch(r"https?://[A-Za-z0-9.\-]+(?::\d{1,5})?", base):
                raise BMError("API base Telegram không hợp lệ (vd https://api.telegram.org).")
            cfg["base"] = base
        if enabled is not None:
            cfg["enabled"] = bool(enabled)
        _save_settings(m, st)
    m.event("guard-telegram-set", cfg.get("chat_id", ""))
    return telegram_get(m)


def _telegram_send(cfg, text):
    import urllib.request
    token = str(cfg.get("token", "")).strip()
    chat_id = str(cfg.get("chat_id", "")).strip()
    if not token or not chat_id:
        raise BMError("Chưa cấu hình bot token/chat ID Telegram.")
    base = str(cfg.get("base") or "https://api.telegram.org").rstrip("/")
    payload = json.dumps({"chat_id": chat_id, "text": str(text)[:4000],
                          "disable_web_page_preview": True}).encode("utf-8")
    req = urllib.request.Request(base + "/bot" + token + "/sendMessage", data=payload,
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=15) as resp:
        raw = resp.read().decode("utf-8", "replace")
    try:
        data = json.loads(raw)
    except ValueError:
        data = {}
    if not data.get("ok"):
        raise BMError("Telegram từ chối: " + str(data.get("description", raw[:120]))[:160])
    return True


def telegram_test(m):
    if os.geteuid() != 0:
        raise BMError("Gửi thử Telegram yêu cầu root.")
    cfg = _settings(m).get("telegram", {})
    if not (cfg.get("enabled") and cfg.get("token") and cfg.get("chat_id")):
        raise BMError("Telegram chưa bật hoặc chưa đủ token/chat ID.")
    host = _hostname() if hasattr(os, "uname") else "server"
    try:
        _telegram_send(cfg, "[BM-OLS GUARD] Telegram cảnh báo hoạt động\nServer: " + host +
                       "\nThời điểm: " + now())
    except Exception as e:
        m.event("guard-telegram-fail", str(e)[:160])
        raise BMError("Gửi Telegram thất bại: " + str(e)[:160])
    m.event("guard-telegram-sent", "test")
    return {"sent": True, "chat_id": cfg.get("chat_id", "")}


def alert_test(m):
    if os.geteuid() != 0:
        raise BMError("Gửi thử cảnh báo yêu cầu root.")
    host = _hostname() if hasattr(os, "uname") else "server"
    ok = send_alert(m, "[BM-OLS GUARD] Email cảnh báo hoạt động",
                    "Đây là email thử từ BM-OLS GUARD.\nServer: " + host + "\nThời điểm: " + now() + "\n")
    return {"sent": ok, "to": _settings(m)["alert"].get("to", "")}


def _mark_once(m, key, cooldown=3600):
    """Return True when an alert for key should be sent (rate limited)."""
    ts = time.time()
    with m.lock():
        st = _settings(m)
        al = st["alerted"]
        last = al.get(key, 0)
        if last and ts - last < cooldown:
            return False
        al[key] = ts
        cutoff = ts - 7 * 86400
        for k in [k for k, v in al.items() if isinstance(v, (int, float)) and v < cutoff]:
            del al[k]
        _save_settings(m, st)
    return True


# --- honeypot -----------------------------------------------------------------

def _honeypot_body(d):
    safe_d = d.replace("'", "")
    return f"""<?php
// {GUARD_HONEYPOT}
$__bm_dir = dirname(__DIR__) . '/.bm-honeypot';
@mkdir($__bm_dir, 0700, true);
$__bm_hit = [
  'time' => gmdate('c'),
  'ip' => isset($_SERVER['REMOTE_ADDR']) ? (string)$_SERVER['REMOTE_ADDR'] : '',
  'uri' => isset($_SERVER['REQUEST_URI']) ? substr((string)$_SERVER['REQUEST_URI'], 0, 300) : '',
  'ua' => isset($_SERVER['HTTP_USER_AGENT']) ? substr((string)$_SERVER['HTTP_USER_AGENT'], 0, 300) : '',
  'domain' => '{safe_d}',
];
@file_put_contents($__bm_dir . '/hits.log', json_encode($__bm_hit) . "\\n", FILE_APPEND | LOCK_EX);
http_response_code(404);
header('Content-Type: text/plain; charset=utf-8');
echo 'Not Found';
"""


def _honeypot_log(m, d, s):
    u = pwd.getpwnam(s["owner"])
    return Path(u.pw_dir) / ".bm-honeypot" / "hits.log", Path(u.pw_dir) / ".bm-honeypot"


def honeypot_set(m, d, action):
    d = domain(d)
    if action not in ("on", "off"):
        raise BMError("Hành động phải là on hoặc off.")
    if os.geteuid() != 0:
        raise BMError("Bật/tắt honeypot yêu cầu root.")
    s = m.site(d)
    if action == "off":
        removed = []
        for fname in HONEYPOT_FILES:
            p = Path(s["path"]) / fname
            if p.is_symlink() or not p.is_file():
                continue
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if GUARD_HONEYPOT in txt:
                p.unlink()
                removed.append(fname)
        with m.lock():
            st = _settings(m)
            st["honeypot"].pop(d, None)
            _save_settings(m, st)
        m.event("guard-honeypot-off", d)
        return {"domain": d, "honeypot": "off", "removed": removed}
    u = pwd.getpwnam(s["owner"])
    root = Path(s["path"])
    logfile, logdir = _honeypot_log(m, d, s)
    logdir.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        os.chown(logdir, u.pw_uid, u.pw_gid)
        os.chmod(logdir, 0o700)
    except OSError:
        pass
    created = []
    body = _honeypot_body(d).encode("utf-8")
    for fname in HONEYPOT_FILES:
        p = root / fname
        if p.exists() or p.is_symlink():
            continue
        atomic(p, body, 0o644)
        try:
            os.chown(p, u.pw_uid, u.pw_gid)
            os.chmod(p, 0o644)
        except OSError:
            pass
        created.append(fname)
    with m.lock():
        st = _settings(m)
        st["honeypot"][d] = {"files": HONEYPOT_FILES[:], "at": now()}
        _save_settings(m, st)
    m.event("guard-honeypot-on", d)
    return {"domain": d, "honeypot": "on", "created": created, "files": HONEYPOT_FILES}


def _is_honeypot(p):
    try:
        if p.stat().st_size > 20000:
            return False
        return GUARD_HONEYPOT in p.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False


def process_honeypot(m, d, notify=True):
    """Read new honeypot hits, block public attacker IPs, alert."""
    d = domain(d)
    try:
        s = m.site(d)
        logfile, _ = _honeypot_log(m, d, s)
    except (BMError, KeyError):
        return []
    if logfile.is_symlink() or not logfile.is_file():
        return []
    key = "hp:" + d
    hits = []
    try:
        with m.lock():
            st = _settings(m)
            off = int(st["watch"]["offsets"].get(key, 0))
            size = logfile.stat().st_size
            if size < off:
                off = 0
            with logfile.open("rb") as f:
                if off:
                    f.seek(off)
                raw = f.read(200000)
            new_off = off + len(raw)
            text = raw.decode("utf-8", "replace")
            lines = text.splitlines()
            # Only consume complete lines; keep partial tail for next read.
            if raw and not raw.endswith(b"\n"):
                raw2 = lines[-1] if lines else ""
                if raw2:
                    new_off -= len(raw2.encode("utf-8"))
            st["watch"]["offsets"][key] = max(0, new_off)
            _save_settings(m, st)
    except OSError:
        return []
    for line in lines:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        ip = str(rec.get("ip", "")).strip()
        try:
            _valid_ip(ip)
        except BMError:
            continue
        hits.append(rec)
        if _is_public_ip(ip):
            try:
                _block_add(m, ip, "honeypot:" + str(rec.get("uri", ""))[:100], 1440)
                m.event("guard-honeypot-hit", d + ":" + ip)
            except BMError as e:
                m.event("guard-honeypot-hit", d + ":" + ip + ":block-fail:" + str(e)[:60])
            if notify and _mark_once(m, "hp:" + d + ":" + ip, 1800):
                body = (f"Honeypot của website {d} vừa bị kẻ tấn công chạm tới.\n"
                        f"IP: {ip}\nURI: {rec.get('uri', '')}\nUser-Agent: {rec.get('ua', '')}\n"
                        f"Thời gian (ghi bởi PHP): {rec.get('time', '')}\n"
                        f"Hành động: đã chặn IP 1440 phút.\nServer: {_hostname()}\n")
                send_alert(m, "[BM-OLS GUARD] Honeypot bị chạm - " + d, body)
    return hits


def honeypot_status(m, d=None):
    st = _settings(m)
    if d:
        return {"domain": domain(d), "honeypot": st["honeypot"].get(domain(d))}
    return st["honeypot"]


# --- file scanner -------------------------------------------------------------

def _walk_php(docroot):
    for base, dirs, files in os.walk(docroot):
        bp = Path(base)
        dirs[:] = [x for x in dirs if not (bp / x).is_symlink()]
        for f in sorted(files):
            lp = f.lower()
            if lp.endswith((".php", ".phtml", ".phar")):
                p = bp / f
                if p.is_symlink() or not p.is_file():
                    continue
                yield p


def _scan_tree(docroot, max_file=5 * 1024 * 1024, max_files=30000):
    findings = []
    scanned = 0
    uploads = docroot / "wp-content" / "uploads"
    for p in _walk_php(docroot):
        if scanned >= max_files:
            break
        try:
            st = p.stat()
            if st.st_size > max_file:
                continue
            if _is_honeypot(p):
                continue
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        scanned += 1
        rel = p.relative_to(docroot).as_posix()
        in_core = rel.startswith(("wp-admin/", "wp-includes/"))
        reasons = []
        for label, rx in STRONG_PATTERNS:
            if rx.search(text):
                reasons.append(label)
        if reasons:
            findings.append({"file": rel, "severity": "critical",
                             "reason": "mã độc/webshell (" + ", ".join(reasons) + ")"})
            continue
        if not in_core and p.name.lower() in WEBSHELL_NAMES:
            findings.append({"file": rel, "severity": "critical",
                             "reason": "tên file webshell phổ biến"})
            continue
        try:
            in_uploads = p.is_relative_to(uploads)
        except ValueError:
            in_uploads = False
        if in_uploads and p.name.lower() != "index.php":
            findings.append({"file": rel, "severity": "critical",
                             "reason": "file PHP thực thi trong wp-content/uploads"})
            continue
        if in_core:
            continue
        weak = []
        for label, rx in WEAK_PATTERNS:
            if rx.search(text):
                weak.append(label)
        if weak:
            findings.append({"file": rel, "severity": "warning",
                             "reason": "mã đáng ngờ (" + ", ".join(weak) + ")"})
    return scanned, findings


def _sha_or_none(p):
    try:
        if p.is_symlink() or not p.is_file():
            return None
        return sha(p)
    except OSError:
        return None


def _scope_files(docroot):
    """Files tracked for tamper detection: root files, wp-content PHP, mu-plugins, uploads PHP."""
    out_files = {}
    try:
        entries = list(docroot.iterdir())
    except OSError:
        return out_files
    for p in entries:
        if p.is_symlink() or not p.is_file():
            continue
        if p.suffix.lower() in (".php", ".phtml", ".phar") or p.name in (".htaccess",):
            if _is_honeypot(p):
                continue
            out_files[p.name] = p
    wc = docroot / "wp-content"
    for rel_root in ("wp-content", "wp-content/mu-plugins", "wp-content/uploads"):
        root = docroot / rel_root
        if not root.is_dir() or root.is_symlink():
            continue
        for base, dirs, files in os.walk(root):
            bp = Path(base)
            dirs[:] = [x for x in dirs if not (bp / x).is_symlink()]
            for f in files:
                p = bp / f
                if p.is_symlink() or not p.is_file():
                    continue
                lp = f.lower()
                if rel_root == "wp-content/uploads":
                    if not lp.endswith((".php", ".phtml", ".phar")):
                        continue
                elif rel_root == "wp-content":
                    if base != str(root) or not lp.endswith((".php", ".phtml", ".phar")):
                        continue
                elif rel_root == "wp-content/mu-plugins":
                    if not lp.endswith((".php", ".phtml", ".phar")):
                        continue
                out_files[p.relative_to(docroot).as_posix()] = p
                if len(out_files) > 20000:
                    return out_files
    return out_files


def _hash_scope(docroot):
    return {rel: _sha_or_none(p) for rel, p in _scope_files(docroot).items()}


def _baseline_paths(m, d):
    base = _sec_root(m) / "baseline"
    return base / (d + ".json"), base / d


def security_baseline(m, d):
    d = domain(d)
    if os.geteuid() != 0:
        raise BMError("Tạo baseline yêu cầu root.")
    s = m.site(d)
    docroot = Path(s["path"])
    hashes = _hash_scope(docroot)
    bfile, bdir = _baseline_paths(m, d)
    bdir.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name in ("wp-config.php", ".htaccess"):
        p = docroot / name
        if p.is_file() and not p.is_symlink():
            dst = bdir / (name + ".bak")
            atomic(dst, p.read_bytes(), 0o600)
    _write_json(bfile, {"domain": d, "created": now(), "files": hashes})
    m.event("guard-baseline", d)
    return {"domain": d, "files": len(hashes), "created_at": now()}


def _baseline_check(m, d, docroot):
    bfile, _ = _baseline_paths(m, d)
    data = _read_json(bfile, None)
    if not data or not isinstance(data.get("files"), dict):
        return None
    old = data["files"]
    cur = _hash_scope(docroot)
    findings = []
    uploads = "wp-content/uploads/"
    for rel, h in cur.items():
        if rel not in old:
            if rel.startswith(uploads):
                findings.append({"file": rel, "severity": "critical",
                                 "reason": "file PHP mới trong wp-content/uploads"})
            elif "/" not in rel and rel.lower().endswith((".php", ".phtml", ".phar")):
                findings.append({"file": rel, "severity": "warning",
                                 "reason": "file PHP mới ở thư mục gốc website"})
            elif rel.startswith("wp-content/mu-plugins/") or (rel.startswith("wp-content/") and rel.count("/") == 1):
                findings.append({"file": rel, "severity": "warning",
                                 "reason": "file PHP mới trong wp-content"})
        elif h != old[rel] and h and old[rel]:
            if rel == "wp-config.php":
                findings.append({"file": rel, "severity": "critical",
                                 "reason": "wp-config.php bị thay đổi so với baseline"})
            elif rel == ".htaccess":
                findings.append({"file": rel, "severity": "warning",
                                 "reason": ".htaccess bị thay đổi so với baseline"})
            elif "/" not in rel:
                findings.append({"file": rel, "severity": "warning",
                                 "reason": "file PHP gốc website bị thay đổi so với baseline"})
            elif rel.startswith("wp-content/mu-plugins/"):
                findings.append({"file": rel, "severity": "warning",
                                 "reason": "mu-plugin bị thay đổi so với baseline"})
    return findings


def _quick_diff(docroot):
    return _hash_scope(docroot)


def _wp_raw(m, d, args, timeout=900):
    s = m.site(d)
    binary = exe("/usr/local/bin/wp", "/usr/bin/wp")
    php = exe("/usr/local/lsws/lsphp83/bin/php", "/usr/bin/php")
    home = pwd.getpwnam(s["owner"]).pw_dir
    r = run([exe("/usr/sbin/runuser", "/usr/bin/runuser"), "-u", s["owner"], "--", php, binary,
             "--path=" + s["path"], "--skip-plugins", "--skip-themes", *args],
            check=False, timeout=timeout,
            env={"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": home}, umask=0o022)
    txt = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace")
    return r.returncode, txt


def _core_integrity(m, d):
    if not (Path(m.site(d)["path"]) / "wp-includes").is_dir():
        return {"checked": False, "bad": [], "message": "không phải WordPress"}
    try:
        rc, txt = _wp_raw(m, d, ["core", "verify-checksums"])
    except BMError as e:
        return {"checked": False, "bad": [], "message": str(e)[:200]}
    docroot = Path(m.site(d)["path"])
    bad = []
    for line in txt.splitlines():
        if any(x in line for x in CORE_VERIFY_BAD):
            sq = line.strip()[:300]
            if "File should not exist:" in sq:
                rel = sq.split("File should not exist:", 1)[1].strip()
                if rel in HONEYPOT_FILES and _is_honeypot(docroot / rel):
                    continue
            bad.append(sq)
    if rc != 0 and not bad:
        bad.append((txt.strip() or "checksum lỗi").splitlines()[-1][:300])
    return {"checked": True, "bad": bad, "message": "ổn" if not bad else str(len(bad)) + " sai khác"}


def security_scan(m, d, fix=False, notify=True):
    """Scan one WordPress/PHP website for malware; with fix=True quarantine and repair."""
    d = domain(d)
    s = m.site(d)
    docroot = Path(s["path"])
    scanned, findings = _scan_tree(docroot)
    base_findings = _baseline_check(m, d, docroot)
    if base_findings:
        findings.extend(base_findings)
    core = _core_integrity(m, d)
    # Deduplicate by file keeping the most severe reason.
    uniq = {}
    for f in findings:
        rel = f["file"]
        if rel not in uniq or (uniq[rel]["severity"] != "critical" and f["severity"] == "critical"):
            uniq[rel] = f
    findings = list(uniq.values())
    crit = [f for f in findings if f["severity"] == "critical"]
    suspicious = [f for f in findings if f["severity"] == "warning"]
    infected = bool(crit) or bool(core.get("bad"))
    initial_status = "infected" if infected else ("suspicious" if suspicious else "clean")
    detected = {"status": initial_status, "critical": [dict(f) for f in crit],
                "warnings": [dict(f) for f in suspicious], "core_bad": list(core.get("bad", []))}
    actions = {"quarantined": [], "core_repaired": False, "wp_config_restored": False,
               "php_killed": False, "baseline_updated": False}
    if fix and infected:
        qdir = _sec_root(m) / "quarantine" / d / key()
        qmanifest = []
        for f in crit:
            rel = f["file"]
            src = docroot / rel
            if src.is_symlink() or not src.is_file():
                continue
            try:
                relp = Path(rel)
                if relp.is_absolute() or ".." in relp.parts:
                    continue
                dst = qdir / relp
                dst.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                chk = _sha_or_none(src)
                shutil.move(str(src), str(dst))
                try:
                    os.chown(dst, 0, 0)
                    os.chmod(dst, 0o600)
                except OSError:
                    pass
                qmanifest.append({"file": rel, "reason": f["reason"], "sha256": chk, "at": now()})
                actions["quarantined"].append(rel)
            except OSError:
                pass
        if any(x in actions["quarantined"] for x in ("wp-config.php",)):
            _, bdir = _baseline_paths(m, d)
            bak = bdir / "wp-config.php.bak"
            if bak.is_file() and not bak.is_symlink():
                try:
                    u = pwd.getpwnam(s["owner"])
                    dst = docroot / "wp-config.php"
                    atomic(dst, bak.read_bytes(), 0o600)
                    os.chown(dst, u.pw_uid, u.pw_gid)
                    actions["wp_config_restored"] = True
                    if "wp-config.php" in actions["quarantined"]:
                        actions["quarantined"].remove("wp-config.php")
                except (OSError, KeyError):
                    pass
        if core.get("bad"):
            try:
                with m.lock():
                    m.wp(d, ["core", "download", "--force"], timeout=1800)
                actions["core_repaired"] = True
            except BMError:
                actions["core_repaired"] = False
        if crit:
            try:
                run(["pkill", "-u", s["owner"], "-x", "lsphp"], check=False, timeout=10)
                actions["php_killed"] = True
            except BMError:
                pass
        if qmanifest:
            qdir.mkdir(parents=True, exist_ok=True, mode=0o700)
            _write_json(qdir / "manifest.json", {"domain": d, "at": now(), "files": qmanifest})
        # Re-scan after cleanup; refresh baseline when clean.
        scanned2, findings2 = _scan_tree(docroot)
        base2 = _baseline_check(m, d, docroot) or []
        uniq2 = {}
        for f in list(findings2) + list(base2):
            if f["file"] not in uniq2 or f["severity"] == "critical":
                uniq2[f["file"]] = f
        findings = list(uniq2.values())
        crit = [f for f in findings if f["severity"] == "critical"]
        suspicious = [f for f in findings if f["severity"] == "warning"]
        core2 = _core_integrity(m, d)
        if core.get("bad") and core2.get("bad") and not actions["core_repaired"]:
            core["bad"] = core2["bad"]
            core["message"] = core2["message"]
        elif core.get("bad"):
            core["bad"] = core2["bad"]
            core["message"] = core2["message"]
        if not crit and not core.get("bad"):
            security_baseline_silent(m, d, docroot)
            actions["baseline_updated"] = True
        infected = bool(crit) or bool(core.get("bad"))
    elif not crit and not core.get("bad"):
        # First clean scan creates the baseline (also refreshes when no baseline existed).
        bfile, _ = _baseline_paths(m, d)
        if not bfile.is_file():
            security_baseline_silent(m, d, docroot)
            actions["baseline_updated"] = True
    result = {
        "domain": d, "path": s["path"], "scanned_php": scanned,
        "status": "infected" if infected else ("suspicious" if suspicious else "clean"),
        "detected": detected,
        "critical": crit, "warnings": suspicious,
        "core": core, "actions": actions,
    }
    fp_src = json.dumps({"crit": [(f["file"], f["reason"]) for f in detected["critical"]],
                         "core": detected["core_bad"],
                         "warn": [(f["file"], f["reason"]) for f in detected["warnings"]]}, sort_keys=True)
    fp = hashlib.sha256(fp_src.encode()).hexdigest()[:16]
    if notify and initial_status != "clean":
        st = _settings(m)
        old = st.get("incidents", {}).get(d, {})
        should = (old.get("fp") != fp) or fix
        if should and _mark_once(m, "scan:" + d + ":" + fp, 1800 if initial_status != "infected" else 600):
            result["alerted"] = _send_scan_alert(m, d, result, fp)
        else:
            result["alerted"] = False
    with m.lock():
        st2 = _settings(m)
        inc = st2["incidents"].setdefault(d, {})
        inc["at"] = now()
        inc["status"] = result["status"]
        if initial_status != "clean":
            inc["fp"] = fp
            inc["detected"] = initial_status
        _save_settings(m, st2)
    m.event("guard-scan", d + ":" + result["status"] + (":fix" if fix else ""))
    return result


def security_baseline_silent(m, d, docroot):
    hashes = _hash_scope(docroot)
    bfile, bdir = _baseline_paths(m, d)
    bdir.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name in ("wp-config.php", ".htaccess"):
        p = docroot / name
        if p.is_file() and not p.is_symlink():
            try:
                atomic(bdir / (name + ".bak"), p.read_bytes(), 0o600)
            except OSError:
                pass
    _write_json(bfile, {"domain": d, "created": now(), "files": hashes})


def _send_scan_alert(m, d, result, fp):
    det = result.get("detected") or {}
    critical = det.get("critical", result["critical"])
    core_bad = det.get("core_bad", result["core"].get("bad", []))
    warnings = det.get("warnings", result["warnings"])
    det_status = det.get("status", result["status"])
    lines = [f"Website: {d}",
             f"Trạng thái phát hiện: {det_status}",
             f"Trạng thái sau xử lý: {result['status']}",
             f"Đường dẫn: {result['path']}",
             f"Thời điểm: {now()}",
             f"Server: {_hostname()}",
             f"File PHP đã quét: {result['scanned_php']}",
             ""]
    if critical:
        lines.append("FILE NGUY HIỂM:")
        for f in critical[:30]:
            lines.append(" - " + f["file"] + ": " + f["reason"])
        if len(critical) > 30:
            lines.append(f" ... và {len(critical) - 30} file khác")
    if core_bad:
        lines.append("LỖI TOÀN VẸN WORDPRESS CORE:")
        for b in core_bad[:15]:
            lines.append(" - " + b)
    if warnings:
        lines.append("CẢNH BÁO (cần kiểm tra thủ công):")
        for f in warnings[:20]:
            lines.append(" - " + f["file"] + ": " + f["reason"])
    a = result["actions"]
    lines.append("")
    lines.append("HÀNH ĐỘNG TỰ ĐỘNG:")
    lines.append(" - File đã cách ly: " + (", ".join(a["quarantined"]) if a["quarantined"] else "không"))
    lines.append(" - Sửa lại WordPress core: " + ("có" if a["core_repaired"] else "không"))
    lines.append(" - Khôi phục wp-config từ baseline: " + ("có" if a["wp_config_restored"] else "không"))
    lines.append(" - Dừng tiến trình PHP của site: " + ("có" if a["php_killed"] else "không"))
    if a["quarantined"]:
        lines.append(" - Thư mục cách ly: /var/lib/bm-ols/security/quarantine/" + d)
    lines.append("")
    lines.append("Khuyến nghị: kiểm tra plugin/theme, đổi mật khẩu admin/DB, bật backup định kỳ và xem lại log website.")
    subj = ("[BM-OLS GUARD] Website " + d + " nhiễm mã độc" if det_status == "infected"
            else "[BM-OLS GUARD] Cảnh báo mã đáng ngờ - " + d)
    return send_alert(m, subj, "\n".join(lines))


def security_scan_all(m, fix=False, notify=True):
    rows = []
    for s in m.rows("sites"):
        rows.append(security_scan(m, s["domain"], fix=fix, notify=notify))
    summary = {"clean": sum(1 for r in rows if r["status"] == "clean"),
               "suspicious": sum(1 for r in rows if r["status"] == "suspicious"),
               "infected": sum(1 for r in rows if r["status"] == "infected")}
    return {"summary": summary, "sites": rows}


def quarantine_list(m, d=None):
    root = _sec_root(m) / "quarantine"
    rows = []
    if not root.is_dir():
        return rows
    domains = [domain(d)] if d else [p.name for p in root.iterdir() if p.is_dir()]
    for dd in domains:
        base = root / dd
        if not base.is_dir():
            continue
        for b in sorted(base.iterdir(), reverse=True):
            man = b / "manifest.json"
            data = _read_json(man, {})
            for f in data.get("files", []):
                rows.append({"domain": dd, "batch": b.name, "file": f.get("file"),
                             "reason": f.get("reason"), "sha256": f.get("sha256"), "at": f.get("at")})
            if data.get("files") is None and b.is_dir():
                rows.append({"domain": dd, "batch": b.name, "file": "(không có manifest)", "reason": "",
                             "sha256": "", "at": ""})
    return rows


# --- access log intrusion detection -------------------------------------------

def _parse_access_line(line):
    mm = re.match(r'^(\S+)\s+\S+\s+\S+\s+\[[^\]]*\]\s+"([^"]*)"\s+(\d{3})', line)
    if not mm:
        return None
    ip = mm.group(1)
    req = mm.group(2)
    parts = req.split()
    method = parts[0] if parts else ""
    uri = parts[1] if len(parts) > 1 else ""
    return ip, method, uri, mm.group(3)


def _access_log_path(m, d):
    return Path("/var/log/bm-ols") / d / "access.log"


def process_access_log(m, d, notify=True):
    """Detect attack probes / brute force in new access log lines; block IPs."""
    d = domain(d)
    log = _access_log_path(m, d)
    if log.is_symlink() or not log.is_file():
        return {"blocked": [], "hits": []}
    key = "log:" + d
    try:
        with m.lock():
            st = _settings(m)
            off = int(st["watch"]["offsets"].get(key, 0))
            size = log.stat().st_size
            if size < off:
                off = 0
            with log.open("rb") as f:
                if off:
                    f.seek(off)
                raw = f.read(500000)
            new_off = off + len(raw)
            lines = raw.decode("utf-8", "replace").splitlines()
            if raw and not raw.endswith(b"\n") and lines:
                new_off -= len(lines[-1].encode("utf-8"))
            st["watch"]["offsets"][key] = max(0, new_off)
            _save_settings(m, st)
    except OSError:
        return {"blocked": [], "hits": []}
    ts = time.time()
    blocked = []
    hits = []
    counters = {}
    st = _settings(m)
    with m.lock():
        st = _settings(m)
        counters = st["watch"]["counters"]
        # Drop stale counters.
        for k in [k for k, v in counters.items() if not isinstance(v, list) or ts - v[0] > 900]:
            del counters[k]
        for line in lines:
            parsed = _parse_access_line(line)
            if not parsed:
                continue
            ip, method, uri, status = parsed
            try:
                _valid_ip(ip)
            except BMError:
                continue
            if not _is_public_ip(ip):
                continue
            reason = None
            minutes = 1440
            decoded_uri = urllib_unquote(uri)
            for label, rx, mins in ATTACK_PATTERNS:
                if rx.search(decoded_uri):
                    reason, minutes = label, mins
                    break
            if not reason and method.upper() == "POST":
                if "wp-login.php" in uri:
                    ck = "bf:login:" + d + ":" + ip
                    c = counters.get(ck)
                    if not c or ts - c[0] > 300:
                        c = [ts, 0]
                    c[1] += 1
                    counters[ck] = c
                    if c[1] >= 8:
                        reason, minutes = "brute force wp-login (" + str(c[1]) + " lần/5 phút)", 1440
                elif "xmlrpc.php" in uri:
                    ck = "bf:xmlrpc:" + d + ":" + ip
                    c = counters.get(ck)
                    if not c or ts - c[0] > 300:
                        c = [ts, 0]
                    c[1] += 1
                    counters[ck] = c
                    if c[1] >= 5:
                        reason, minutes = "lạm dụng xmlrpc (" + str(c[1]) + " lần/5 phút)", 1440
            if reason:
                hits.append({"domain": d, "ip": ip, "reason": reason, "uri": decoded_uri[:300],
                             "status": status})
                akey = "atk:" + d + ":" + ip + ":" + reason[:30]
                if not (st["alerted"].get(akey) and ts - st["alerted"][akey] < 1800):
                    st["alerted"][akey] = ts
                    blocked.append({"domain": d, "ip": ip, "reason": reason, "minutes": minutes,
                                    "uri": decoded_uri[:300]})
        st["watch"]["counters"] = counters
        _save_settings(m, st)
    for b in blocked:
        try:
            _block_add(m, b["ip"], b["reason"], b["minutes"])
            m.event("guard-attack-block", d + ":" + b["ip"] + ":" + b["reason"][:60])
        except BMError:
            pass
    if notify and blocked:
        lines2 = ["Phát hiện tấn công và đã chặn IP:", ""]
        for b in blocked:
            lines2.append(f"- IP {b['ip']} | website {b['domain']} | lý do: {b['reason']} | {b['minutes']} phút")
            lines2.append(f"  URI: {b['uri']}")
        lines2 += ["", f"Thời điểm: {now()}", f"Server: {_hostname()}"]
        send_alert(m, "[BM-OLS GUARD] Đã chặn " + str(len(blocked)) + " IP tấn công",
                   "\n".join(lines2))
    return {"blocked": blocked, "hits": hits}


def urllib_unquote(s):
    try:
        from urllib.parse import unquote
        return unquote(s)
    except Exception:
        return s


# --- watch daemon -------------------------------------------------------------

def _quick_urgent(m, d, docroot):
    """Fast check for urgent changes; returns True if a full scan is needed."""
    bfile, _ = _baseline_paths(m, d)
    data = _read_json(bfile, None)
    if not data or not isinstance(data.get("files"), dict):
        return True
    old = data["files"]
    cur = _hash_scope(docroot)
    for rel, h in cur.items():
        if rel not in old:
            if rel.startswith("wp-content/uploads/") and rel.lower().endswith((".php", ".phtml", ".phar")):
                return True
        elif h != old.get(rel) and rel == "wp-config.php":
            return True
    return False


def guard_status(m):
    st = _settings(m)
    rows = []
    for s in m.rows("sites"):
        d = s["domain"]
        bfile, _ = _baseline_paths(m, d)
        last_ts = st["watch"]["last_scan"].get(d, "")
        rows.append({"domain": d, "honeypot": bool(st["honeypot"].get(d)),
                     "baseline": bfile.is_file(),
                     "last_scan": dt_from_ts(float(last_ts)) if last_ts else "",
                     "last_status": st["incidents"].get(d, {}).get("status", "")})
    unit = "missing"
    try:
        r = run(["systemctl", "is-active", "bm-ols-guard"], check=False, timeout=8)
        unit = (r.stdout or b"").decode("utf-8", "replace").strip() or "inactive"
    except BMError:
        pass
    return {"daemon": unit, "auto_fix": bool(st.get("auto", True)),
            "alert": alert_get(m), "telegram": telegram_get(m),
            "ssh_alert": bool(st.get("ssh_alert", False)),
            "blocked_ips": len(st["blocks"]), "sites": rows,
            "quarantine_files": len(quarantine_list(m))}


def service_watch(m):
    """Alert when lsws/mariadb stops or recovers."""
    if os.geteuid() != 0:
        raise BMError("Theo dõi dịch vụ yêu cầu root.")
    results = {}
    alerts = []
    old_state = dict(_settings(m).get("service_state", {}))
    for svc in ("lsws", "mariadb"):
        r = run(["systemctl", "is-active", svc], check=False, timeout=8)
        state = (r.stdout or b"").decode("utf-8", "replace").strip() or "unknown"
        results[svc] = state
        prev = old_state.get(svc)
        if prev and prev == "active" and state != "active":
            alerts.append({"service": svc, "event": "down", "state": state})
            if _mark_once(m, "svc:" + svc + ":down", 1800):
                send_alert(m, "[BM-OLS GUARD] Dịch vụ ngừng hoạt động: " + svc,
                           "Dịch vụ " + svc + " trên " + _hostname() + " đang ở trạng thái: " +
                           state + ".\nThời điểm: " + now())
        elif prev and prev != "active" and state == "active":
            alerts.append({"service": svc, "event": "recovered", "state": state})
            if _mark_once(m, "svc:" + svc + ":up", 600):
                send_alert(m, "[BM-OLS GUARD] Dịch vụ đã hoạt động lại: " + svc,
                           "Dịch vụ " + svc + " trên " + _hostname() + " đã hoạt động lại." +
                           "\nThời điểm: " + now())
    with m.lock():
        st = _settings(m)
        st["service_state"] = results
        _save_settings(m, st)
    return {"services": results, "alerts": alerts}


def ssh_login_watch(m):
    """Parse new successful SSH logins from journald; alert each unique login."""
    if os.geteuid() != 0:
        raise BMError("Theo dõi đăng nhập SSH yêu cầu root.")
    logins = []
    with m.lock():
        st = _settings(m)
    last = float(st["watch"].get("ssh_last", 0) or 0)
    if not last:
        last = time.time() - 120
    r = run(["journalctl", "-u", "sshd", "--since", "@" + str(int(last)),
             "--no-pager", "-o", "short-iso"], check=False, timeout=15)
    txt = (r.stdout or b"").decode("utf-8", "replace")
    for line in txt.splitlines():
        mm = re.search(r"Accepted\s+(\S+)\s+for\s+(\S+)\s+from\s+(\S+)\s+port\s+(\d+)", line)
        if not mm:
            continue
        method, user, ip, port = mm.groups()
        if not _mark_once(m, "ssh:" + user + ":" + ip, 3600):
            continue
        logins.append({"user": user, "ip": ip, "port": port, "method": method})
        m.event("guard-ssh-login", user + "@" + ip)
        send_alert(m, "[BM-OLS GUARD] Đăng nhập SSH mới: " + user + "@" + ip,
                   "Phát hiện đăng nhập SSH thành công.\nUser: " + user + "\nIP: " + ip +
                   "\nCổng: " + port + "\nPhương thức: " + method + "\nServer: " + _hostname() +
                   "\nThời điểm: " + now())
    with m.lock():
        st2 = _settings(m)
        st2["watch"]["ssh_last"] = time.time()
        _save_settings(m, st2)
    return logins


def ssh_alert_set(m, action):
    if action not in ("on", "off", "status"):
        raise BMError("Hành động phải là on, off hoặc status.")
    if action == "status":
        return {"ssh_alert": bool(_settings(m).get("ssh_alert", False))}
    if os.geteuid() != 0:
        raise BMError("Bật/tắt cảnh báo SSH yêu cầu root.")
    with m.lock():
        st = _settings(m)
        st["ssh_alert"] = action == "on"
        if action == "on" and not float(st["watch"].get("ssh_last", 0) or 0):
            st["watch"]["ssh_last"] = time.time()
        _save_settings(m, st)
    m.event("guard-ssh-alert", action)
    return {"ssh_alert": action == "on"}


def guard_watch_tick(m, full_scan_interval=300):
    if os.geteuid() != 0:
        raise BMError("Giám sát nền yêu cầu root.")
    actions = {"honeypot_hits": 0, "scan": [], "blocked": 0}
    # expire blocks
    try:
        with m.lock():
            st = _settings(m)
            if _purge_expired(st["blocks"]):
                _nft_sync(st["blocks"].keys())
                _save_settings(m, st)
    except BMError:
        pass
    for s in m.rows("sites"):
        d = s["domain"]
        docroot = Path(s["path"])
        hits = process_honeypot(m, d)
        actions["honeypot_hits"] += len(hits)
        res = process_access_log(m, d)
        actions["blocked"] += len(res.get("blocked", []))
        st = _settings(m)
        last = float(st["watch"]["last_scan"].get(d, 0) or 0)
        need = _quick_urgent(m, d, docroot) or (time.time() - last >= full_scan_interval)
        if need:
            try:
                r = security_scan(m, d, fix=bool(st.get("auto", True)), notify=True)
                actions["scan"].append({"domain": d, "status": r["status"],
                                        "critical": len(r["critical"]),
                                        "warnings": len(r["warnings"]),
                                        "quarantined": r["actions"]["quarantined"]})
                with m.lock():
                    st2 = _settings(m)
                    st2["watch"]["last_scan"][d] = time.time()
                    _save_settings(m, st2)
            except BMError as e:
                actions["scan"].append({"domain": d, "error": str(e)[:200]})
    try:
        actions["services"] = service_watch(m)
    except BMError as e:
        actions["services"] = {"error": str(e)[:200]}
    try:
        if _settings(m).get("ssh_alert"):
            actions["ssh_logins"] = ssh_login_watch(m)
    except BMError as e:
        actions["ssh_logins_error"] = str(e)[:200]
    try:
        from . import siteops
        actions["trash_purged"] = siteops.trash_auto_purge(m)
    except Exception:
        pass
    return actions


def guard_auto_set(m, enabled):
    if os.geteuid() != 0:
        raise BMError("Cấu hình tự xử lý yêu cầu root.")
    with m.lock():
        st = _settings(m)
        st["auto"] = bool(enabled)
        _save_settings(m, st)
    m.event("guard-auto", "on" if enabled else "off")
    return {"auto": bool(enabled)}


def daemon_set(m, action):
    if action not in ("on", "off", "status"):
        raise BMError("Hành động phải là on, off hoặc status.")
    if action == "status":
        return {"daemon": guard_status(m)["daemon"], "unit": str(UNIT_PATH)}
    if os.geteuid() != 0:
        raise BMError("Bật/tắt giám sát nền yêu cầu root.")
    if action == "on":
        unit = f"""[Unit]
Description=BM-OLS Guard - hidden malware and intrusion monitor
After=network.target lsws.service
ConditionPathExists=/usr/bin/bm-ols

[Service]
Type=simple
ExecStart=/usr/bin/bm-ols guard-watch --loop --interval 15
Restart=always
RestartSec=5
Nice=10
StandardOutput=null
NoNewPrivileges=yes
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
"""
        atomic(UNIT_PATH, unit.encode("utf-8"), 0o644)
        run(["systemctl", "daemon-reload"], check=False, timeout=30)
        r = run(["systemctl", "enable", "--now", "bm-ols-guard"], check=False, timeout=30)
        if r.returncode:
            err = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace").strip()
            raise BMError("Không bật được dịch vụ giám sát: " + err[-300:])
        m.event("guard-daemon-on", "bm-ols-guard")
        return {"daemon": "enabled", "unit": str(UNIT_PATH), "interval_seconds": 15}
    run(["systemctl", "disable", "--now", "bm-ols-guard"], check=False, timeout=30)
    try:
        UNIT_PATH.unlink(missing_ok=True)
    except OSError:
        pass
    run(["systemctl", "daemon-reload"], check=False, timeout=30)
    m.event("guard-daemon-off", "bm-ols-guard")
    return {"daemon": "disabled", "unit": str(UNIT_PATH)}


def guard_watch(m, *, loop=False, once=False, interval=15):
    if os.geteuid() != 0:
        raise BMError("Giám sát yêu cầu root.")
    interval = max(3, min(int(interval), 3600))
    if once or not loop:
        return guard_watch_tick(m)
    last = 0
    while True:
        try:
            res = guard_watch_tick(m)
            if res.get("scan") or res.get("honeypot_hits") or res.get("blocked"):
                print(json.dumps({"time": now(), **res}, ensure_ascii=False), flush=True)
        except Exception as e:
            print("BM-OLS guard-watch: " + str(e), flush=True)
        time.sleep(interval)


# --- hardening ----------------------------------------------------------------

GUARD_HTACCESS = """RewriteEngine On
RewriteRule ^wp-content/uploads/.*\\.(php|phtml|phar|php[0-9])$ - [F,L,NC]
RewriteRule (^|/)\\.(env|git|svn|hg)(/|$) - [F,L,NC]
RewriteRule ^wp-config\\.(bak|old|save|txt|zip|swp)$ - [F,L,NC]
"""


def harden_set(m, d, action):
    d = domain(d)
    if action not in ("on", "off", "status"):
        raise BMError("Hành động phải là on, off hoặc status.")
    if action == "status":
        from . import server as sv
        p = Path(m.site(d)["path"]) / ".htaccess"
        txt = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
        return {"domain": d, "guard_htaccess": "# BEGIN BM-OLS GUARD" in txt}
    if os.geteuid() != 0:
        raise BMError("Cấu hình bảo vệ .htaccess yêu cầu root.")
    from . import server as sv
    body = GUARD_HTACCESS.strip("\n") if action == "on" else None
    changed = sv._htaccess_set(m, d, "GUARD", body)
    if changed:
        from . import more as mo
        mo._reload_ols()
    with m.lock():
        st = _settings(m)
        st["hardening"][d] = action == "on"
        _save_settings(m, st)
    m.event("guard-harden-" + action, d)
    return {"domain": d, "guard_htaccess": action == "on", "changed": changed}
