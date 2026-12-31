"""Security guard tests: scan, quarantine, honeypot, IP blocks, alerts, access log."""
import tempfile, types, unittest
from pathlib import Path
from unittest.mock import patch

from tests.test_menu_sim import Base
from bmols import security as sec
from bmols import server as sv
from bmols import cli
from bmols.core import BMError


class SecurityBase(Base):
    def make_site(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        doc = Path(tmp.name)
        (doc / "wp-content" / "uploads").mkdir(parents=True)
        (doc / "wp-content" / "plugins").mkdir(parents=True)
        (doc / "wp-config.php").write_text("<?php define('DB_NAME','x');\n", encoding="utf-8")
        (doc / "index.php").write_text("<?php // index\n", encoding="utf-8")
        site = {"domain": "demo.example", "path": str(doc), "owner": "demo", "created": "2026"}
        patcher = patch.object(self.m, "site", return_value=site)
        patcher.start()
        self.addCleanup(patcher.stop)
        return doc

    def root(self):
        return patch.object(sec.os, "geteuid", return_value=0)


class ScanTests(SecurityBase):
    def test_clean_scan_creates_baseline(self):
        doc = self.make_site()
        with self.root(), patch.object(sec, "_core_integrity", return_value={"checked": False, "bad": [], "message": "none"}):
            res = sec.security_scan(self.m, "demo.example", fix=False, notify=False)
        self.assertEqual(res["status"], "clean")
        self.assertEqual(res["actions"]["baseline_updated"], True)
        self.assertTrue(sec._baseline_paths(self.m, "demo.example")[0].is_file())
        self.assertEqual(res["scanned_php"], 2)

    def test_detect_and_quarantine_uploads_shell(self):
        doc = self.make_site()
        sec.security_baseline_silent(self.m, "demo.example", doc)
        shell = doc / "wp-content" / "uploads" / "evil.php"
        shell.write_text("<?php eval(base64_decode($_POST['x'])); ?>", encoding="utf-8")
        with self.root(), patch.object(sec, "_core_integrity", return_value={"checked": False, "bad": [], "message": "none"}), \
             patch.object(sec, "send_alert", return_value=True) as mail:
            res = sec.security_scan(self.m, "demo.example", fix=False, notify=True)
            self.assertEqual(res["status"], "infected")
            self.assertTrue(any(f["file"] == "wp-content/uploads/evil.php" for f in res["critical"]))
            self.assertTrue(shell.is_file())
            self.assertTrue(mail.called)
            res2 = sec.security_scan(self.m, "demo.example", fix=True, notify=True)
        self.assertEqual(res2["status"], "clean")
        self.assertEqual(res2["detected"]["status"], "infected")
        self.assertFalse(shell.exists())
        self.assertIn("wp-content/uploads/evil.php", res2["actions"]["quarantined"])
        rows = sec.quarantine_list(self.m, "demo.example")
        self.assertTrue(any(r["file"] == "wp-content/uploads/evil.php" for r in rows))

    def test_wp_config_tamper_restored_from_baseline(self):
        doc = self.make_site()
        original = (doc / "wp-config.php").read_text(encoding="utf-8")
        sec.security_baseline(self.m, "demo.example")
        (doc / "wp-config.php").write_text("<?php // hacked\n", encoding="utf-8")
        with self.root(), patch.object(sec, "_core_integrity", return_value={"checked": False, "bad": [], "message": "none"}), \
             patch.object(sec, "send_alert", return_value=True):
            res = sec.security_scan(self.m, "demo.example", fix=True, notify=True)
        self.assertEqual(res["actions"]["wp_config_restored"], True)
        self.assertEqual((doc / "wp-config.php").read_text(encoding="utf-8"), original)

    def test_core_mismatch_repaired(self):
        doc = self.make_site()
        (doc / "wp-includes").mkdir()
        sec.security_baseline_silent(self.m, "demo.example", doc)
        bad = {"checked": True, "bad": ["Error: Checksums do not match: wp-includes/x.php"], "message": "1"}
        clean = {"checked": True, "bad": [], "message": "ổn"}
        with self.root(), patch.object(sec, "_core_integrity", side_effect=[bad, clean]), \
             patch.object(self.m, "wp", return_value="ok") as wp, patch.object(sec, "send_alert", return_value=True):
            res = sec.security_scan(self.m, "demo.example", fix=True, notify=True)
        self.assertEqual(res["status"], "clean")
        self.assertEqual(res["actions"]["core_repaired"], True)
        self.assertEqual(wp.call_args.args[1], ["core", "download", "--force"])

    def test_webshell_name_detected(self):
        doc = self.make_site()
        (doc / "wp-content" / "plugins" / "x").mkdir()
        (doc / "wp-content" / "plugins" / "x" / "shell.php").write_text("<?php echo 1;\n", encoding="utf-8")
        with self.root(), patch.object(sec, "_core_integrity", return_value={"checked": False, "bad": [], "message": "none"}):
            res = sec.security_scan(self.m, "demo.example", fix=False, notify=False)
        self.assertEqual(res["status"], "infected")

    def test_wordpress_core_files_not_flagged(self):
        doc = self.make_site()
        core = doc / "wp-includes" / "Text" / "Diff" / "Engine"
        core.mkdir(parents=True)
        (core / "shell.php").write_text("<?php echo 1;\n", encoding="utf-8")
        (doc / "wp-includes" / "class-json.php").write_text("<?php eval('return;');\n", encoding="utf-8")
        with self.root(), patch.object(sec, "_core_integrity", return_value={"checked": True, "bad": [], "message": "ổn"}):
            res = sec.security_scan(self.m, "demo.example", fix=False, notify=False)
        self.assertEqual(res["status"], "clean")
        self.assertEqual(res["critical"], [])
        self.assertEqual(res["warnings"], [])

    def test_honeypot_files_not_in_baseline_or_scan(self):
        doc = self.make_site()
        home = doc.parent / "home"
        home.mkdir(exist_ok=True)
        with self.root(), patch.object(sec, "_honeypot_log", return_value=(home / "hits.log", home)):
            sec.honeypot_set(self.m, "demo.example", "on")
            sec.security_baseline(self.m, "demo.example")
        with self.root(), patch.object(sec, "_core_integrity", return_value={"checked": True, "bad": [], "message": "ok"}):
            res = sec.security_scan(self.m, "demo.example", fix=False, notify=False)
        self.assertEqual(res["status"], "clean")
        self.assertEqual(res["warnings"], [])


class HoneypotTests(SecurityBase):
    def test_honeypot_install_remove(self):
        doc = self.make_site()
        home = doc.parent / "home"
        home.mkdir(exist_ok=True)
        with self.root(), patch.object(sec, "_honeypot_log", return_value=(home / "hits.log", home)):
            res = sec.honeypot_set(self.m, "demo.example", "on")
            self.assertIn("adminer.php", res["created"])
            lure = doc / "adminer.php"
            self.assertTrue(lure.is_file())
            self.assertIn(sec.GUARD_HONEYPOT, lure.read_text(encoding="utf-8"))
            res2 = sec.honeypot_set(self.m, "demo.example", "off")
        self.assertIn("adminer.php", res2["removed"])
        self.assertFalse(lure.exists())

    def test_honeypot_hit_blocks_public_ip(self):
        doc = self.make_site()
        home = doc.parent / "home"
        home.mkdir(exist_ok=True)
        log = home / "hits.log"
        log.write_text('{"time":"2026","ip":"8.8.8.8","uri":"/adminer.php","ua":"x","domain":"demo.example"}\n', encoding="utf-8")
        blocked = []
        with self.root(), patch.object(sec, "_honeypot_log", return_value=(log, home)), \
             patch.object(sec, "_block_add", side_effect=lambda m, ip, r, mins: blocked.append((ip, r, mins))), \
             patch.object(sec, "send_alert", return_value=True) as mail:
            hits = sec.process_honeypot(self.m, "demo.example")
            self.assertEqual(len(hits), 1)
            self.assertEqual(blocked[0][0], "8.8.8.8")
            self.assertTrue(mail.called)
            self.assertEqual(sec.process_honeypot(self.m, "demo.example"), [])

    def test_honeypot_private_ip_not_blocked(self):
        doc = self.make_site()
        home = doc.parent / "home"
        home.mkdir(exist_ok=True)
        log = home / "hits.log"
        log.write_text('{"ip":"127.0.0.1","uri":"/adminer.php"}\n', encoding="utf-8")
        with self.root(), patch.object(sec, "_honeypot_log", return_value=(log, home)), \
             patch.object(sec, "_block_add") as blk:
            hits = sec.process_honeypot(self.m, "demo.example")
        self.assertEqual(len(hits), 1)
        self.assertFalse(blk.called)


class BlockTests(SecurityBase):
    def test_block_list_unblock(self):
        synced = []
        with self.root(), patch.object(sec, "_nft_sync", side_effect=lambda keys: synced.append(list(keys))), \
             patch.object(sec, "send_alert", return_value=True):
            res = sec.ip_block(self.m, "8.8.8.8", "test", 60)
            self.assertEqual(res["ip"], "8.8.8.8")
            self.assertEqual(len(sec.ip_list(self.m)), 1)
            sec.ip_unblock(self.m, "8.8.8.8")
            self.assertEqual(sec.ip_list(self.m), [])
        self.assertTrue(any("8.8.8.8" in k for k in synced))

    def test_invalid_ip_rejected(self):
        with self.assertRaises(BMError):
            sec.ip_block(self.m, "not-an-ip", "x", 5)

    def test_private_ip_no_mail(self):
        with self.root(), patch.object(sec, "_nft_sync"), patch.object(sec, "send_alert") as mail:
            sec.ip_block(self.m, "10.0.0.1", "x", 5)
        self.assertFalse(mail.called)


class AlertTests(SecurityBase):
    def test_set_masks_password_and_sends(self):
        sent = {}

        class FakeSMTP:
            def __init__(self, host, port, timeout=None):
                sent["host"] = host; sent["port"] = port
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def ehlo(self): pass
            def starttls(self): sent["tls"] = True
            def login(self, u, p): sent["login"] = (u, p)
            def send_message(self, msg): sent["subject"] = msg["Subject"]; sent["to"] = msg["To"]

        with self.root(), patch.object(sec.smtplib, "SMTP", FakeSMTP):
            cfg = sec.alert_set(self.m, to="viettienpham.90@gmail.com", host="smtp.gmail.com", port=587,
                                user="viettienpham.90@gmail.com", password="apppass")
            self.assertEqual(cfg["password"], "********")
            ok = sec.send_alert(self.m, "[BM-OLS GUARD] Test", "hello")
        self.assertTrue(ok)
        self.assertEqual(sent["host"], "smtp.gmail.com")
        self.assertEqual(sent["login"], ("viettienpham.90@gmail.com", "apppass"))
        self.assertEqual(sent["to"], "viettienpham.90@gmail.com")


class AccessLogTests(SecurityBase):
    def test_probe_and_bruteforce_block_public_ip(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        log = Path(tmp.name) / "access.log"
        lines = ["8.8.8.8 - - [31/Dec/2026:07:00:00 +0200] \"GET /.env HTTP/1.1\" 404 10 \"-\" \"curl\""]
        lines += [f"8.9.9.9 - - [31/Dec/2026:07:00:00 +0200] \"POST /wp-login.php HTTP/1.1\" 200 10 \"-\" \"curl\""] * 8
        log.write_text("\n".join(lines) + "\n", encoding="utf-8")
        blocked = []
        with self.root(), patch.object(sec, "_access_log_path", return_value=log), \
             patch.object(sec, "_block_add", side_effect=lambda m, ip, r, mins: blocked.append((ip, r, mins))), \
             patch.object(sec, "send_alert", return_value=True) as mail:
            res = sec.process_access_log(self.m, "demo.example")
            self.assertEqual(len(res["blocked"]), 2)
            self.assertEqual({b[0] for b in blocked}, {"8.8.8.8", "8.9.9.9"})
            self.assertTrue(mail.called)
            self.assertEqual(sec.process_access_log(self.m, "demo.example")["blocked"], [])

    def test_parse_line(self):
        p = sec._parse_access_line('1.2.3.4 - - [x] "GET /a?b=1 HTTP/1.1" 200 10 "-" "ua"')
        self.assertEqual(p, ("1.2.3.4", "GET", "/a?b=1", "200"))


class HardenAndCliTests(SecurityBase):
    def test_harden_calls_htaccess(self):
        doc = self.make_site()
        with self.root(), patch.object(sv, "_htaccess_set", return_value=True) as f, \
             patch("bmols.more._reload_ols") as reload:
            res = sec.harden_set(self.m, "demo.example", "on")
        self.assertTrue(reload.called)
        self.assertTrue(res["guard_htaccess"])
        body = f.call_args.args[3]
        self.assertIn("wp-content/uploads", body)
        self.assertIn("wp-config", body)

    def test_cli_parses_guard_commands(self):
        p = cli.parser()
        a = p.parse_args(["security-scan", "demo.example", "--fix", "--yes"])
        self.assertEqual((a.cmd, a.domain, a.fix, a.yes), ("security-scan", "demo.example", True, True))
        a = p.parse_args(["ip-block", "8.8.8.8", "--minutes", "0", "--reason", "x", "--yes"])
        self.assertEqual((a.cmd, a.ip, a.minutes, a.reason), ("ip-block", "8.8.8.8", 0, "x"))
        a = p.parse_args(["guard-alert-set", "--to", "a@b.co", "--user", "u", "--password", "p", "--yes"])
        self.assertEqual(a.cmd, "guard-alert-set")
        a = p.parse_args(["guard-harden", "demo.example", "on", "--yes"])
        self.assertEqual(a.action, "on")

    def test_guard_status_shape(self):
        self.make_site()
        with patch.object(sec, "run", return_value=types.SimpleNamespace(returncode=0, stdout=b"active\n", stderr=b"")):
            st = sec.guard_status(self.m)
        self.assertEqual(st["daemon"], "active")
        self.assertIn("sites", st)
        self.assertIn("alert", st)


if __name__ == "__main__":
    unittest.main(verbosity=2)
