"""Tests for site operations: HSTS/bot blocks, trash, cron, source, logs, expiry,
Telegram, SSH/service watch and menu wiring."""
import io, json, tempfile, types, unittest
from pathlib import Path
from unittest.mock import patch

from tests.test_menu_sim import Base, FakeConsole
from bmols import siteops as so
from bmols import security as sec
from bmols import server as sv
from bmols import more as mo
from bmols import operations as op
from bmols import extra as ex
from bmols import cli
from bmols.core import BMError


class OpsBase(Base):
    def make_doc(self, name="demo.example"):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        doc = Path(tmp.name) / "public_html"
        doc.mkdir()
        site = {"domain": name, "path": str(doc), "owner": "demo", "created": "2026"}
        patcher = patch.object(self.m, "site", return_value=site)
        patcher.start()
        self.addCleanup(patcher.stop)
        return doc, site

    def root(self):
        return patch.object(so.os, "geteuid", return_value=0)


class SecurityBlocks(OpsBase):
    def test_hsts_add_update_remove(self):
        self.make_doc()
        p = Path("/tmp/vhconf.conf")
        old = "# Managed by BM-OLS\ndocRoot /home/demo.example/public_html\n"
        with patch.object(mo, "_vhost_conf", return_value=(p, old)), \
             patch.object(mo, "_write_vhost", return_value=True) as write, self.root():
            res = so.hsts_set(self.m, "demo.example", "on")
        self.assertTrue(res["hsts"])
        new = write.call_args.args[4]
        self.assertIn("context / {", new)
        self.assertIn("Strict-Transport-Security", new)
        self.assertIn("max-age=31536000", new)
        with patch.object(mo, "_vhost_conf", return_value=(p, old)), \
             patch.object(mo, "_write_vhost", return_value=True) as write, self.root():
            so.hsts_set(self.m, "demo.example", "off")
        self.assertNotIn("Strict-Transport-Security", write.call_args.args[4])
        with patch.object(mo, "_vhost_conf", return_value=(p, new)):
            self.assertTrue(so.hsts_set(self.m, "demo.example", "status")["hsts"])

    def test_hsts_replaces_existing_line(self):
        p = Path("/tmp/vhconf.conf")
        old = "context / {\n  location /home/demo.example/public_html/\n  extraHeaders Set Strict-Transport-Security \"max-age=1\"\n}\n"
        with patch.object(mo, "_vhost_conf", return_value=(p, old)), \
             patch.object(mo, "_write_vhost", return_value=True) as write, self.root():
            so.hsts_set(self.m, "demo.example", "on")
        out = write.call_args.args[4]
        self.assertEqual(out.count("Strict-Transport-Security"), 1)
        self.assertIn("max-age=31536000", out)
        self.assertEqual(out.count("context / {"), 1)

    def test_bot_ai_directip_lock_toggles(self):
        cases = [(so.badbot_set, "semrushbot"), (so.aicrawler_set, "gptbot"),
                 (so.direct_ip_block, "HTTP_HOST"), (so.site_lock, "R=503")]
        for fn, needle in cases:
            with self.subTest(fn=fn.__name__), \
                 patch.object(sv, "_htaccess_set", return_value=True) as ht, \
                 patch.object(mo, "_reload_ols") as reload, self.root():
                res = fn(self.m, "demo.example", "on")
                self.assertEqual(res["changed"], True)
                self.assertIn(needle, ht.call_args.args[3])
                self.assertTrue(reload.called)
                fn(self.m, "demo.example", "off")
                self.assertIsNone(ht.call_args.args[3])

    def test_invalid_action(self):
        with self.assertRaises(BMError):
            so.badbot_set(self.m, "demo.example", "maybe")


class LogsAndSource(OpsBase):
    def test_log_query_filters(self):
        doc, _ = self.make_doc()
        log = doc / "access.log"
        lines = ['1.1.1.1 "GET /a HTTP/1.1" 200', '2.2.2.2 "GET /wp-login.php?x=1 HTTP/1.1" 200',
                 '3.3.3.3 "GET /b HTTP/1.1" 404']
        log.write_text("\n".join(lines) + "\n", encoding="utf-8")
        with patch.object(so, "_site_log_path", return_value=log):
            res = so.site_log_query(self.m, "demo.example", "WP-LOGIN", "access", 10)
        self.assertEqual(res["matched"], 1)
        self.assertIn("2.2.2.2", res["lines"][0])

    def test_source_size_and_clear(self):
        doc, _ = self.make_doc()
        (doc / "a.txt").write_text("x" * 100, encoding="utf-8")
        (doc / "sub").mkdir()
        (doc / "sub" / "b.php").write_text("<?php", encoding="utf-8")
        res = so.site_source_size(self.m, "demo.example")
        self.assertEqual(res["files"], 2)
        self.assertGreaterEqual(res["bytes"], 100)
        with self.root(), patch.object(so, "TRASH_ALLOWED", (str(doc.parent),)):
            cleared = so.site_source_clear(self.m, "demo.example")
        self.assertEqual(cleared["files_removed"], 2)
        self.assertTrue(doc.is_dir())
        self.assertEqual(list(doc.iterdir()), [])

    def test_source_clear_rejects_unsafe_path(self):
        doc, _ = self.make_doc()
        with self.root(), patch.object(so, "TRASH_ALLOWED", ("/home",)):
            with self.assertRaises(BMError):
                so.site_source_clear(self.m, "demo.example")


class TrashTests(OpsBase):
    def test_trash_list_restore_purge(self):
        doc, _ = self.make_doc("trash.example")
        (doc / "index.html").write_text("hello", encoding="utf-8")
        trash = tempfile.TemporaryDirectory()
        self.addCleanup(trash.cleanup)
        with self.root(), patch.object(so, "TRASH_ALLOWED", (str(doc.parent),)), \
             patch.object(so, "_trash_root", return_value=Path(trash.name)), \
             patch.object(ex, "delete_vhost"), patch.object(self.m, "unregister") as unreg, \
             patch.object(self.m, "register") as reg, patch.object(op, "create_vhost", return_value="/vh") as cv:
            res = so.site_trash(self.m, "trash.example")
            self.assertFalse(doc.exists())
            self.assertTrue(unreg.called)
            rows = so.trash_list(self.m)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["domain"], "trash.example")
            restored = so.trash_restore(self.m, res["trash_id"])
            self.assertTrue(restored["restored"])
            self.assertTrue((doc / "index.html").is_file())
            self.assertTrue(reg.called)
            self.assertEqual(so.trash_list(self.m), [])
            res2 = so.site_trash(self.m, "trash.example")
            purged = so.trash_purge(self.m, res2["trash_id"])
        self.assertEqual(purged["purged"], ["trash.example"])
        self.assertEqual(so.trash_list(self.m), [])

    def test_trash_config(self):
        res = so.trash_config(self.m, "on", 15)
        self.assertEqual(res["trash"], {"enabled": True, "days": 15})
        with self.assertRaises(BMError):
            so.trash_config(self.m, "on", 0)
        res = so.trash_config(self.m, "off")
        self.assertFalse(res["trash"]["enabled"])

    def test_auto_purge_expired(self):
        trash = tempfile.TemporaryDirectory()
        self.addCleanup(trash.cleanup)
        root = Path(trash.name)
        target = root / "old-id"
        (target / "files").mkdir(parents=True)
        idx = [{"id": "old-id", "domain": "old.example", "path": "/home/old/public_html",
                "owner": "demo", "created": "", "trashed": "x", "trashed_ts": 1}]
        with patch.object(so, "_trash_root", return_value=root), \
             patch.object(so, "_settings", return_value={"trash": {"enabled": True, "days": 30}}):
            (root / "index.json").write_text(json.dumps(idx), encoding="utf-8")
            purged = so.trash_auto_purge(self.m)
        self.assertEqual(purged, ["old.example"])
        self.assertFalse(target.exists())


class CronAndDb(OpsBase):
    def test_cron_add_list_remove(self):
        cron = tempfile.TemporaryDirectory()
        self.addCleanup(cron.cleanup)
        doc, _ = self.make_doc()
        with self.root(), patch.object(so, "CRON_DIR", Path(cron.name)):
            res = so.site_cron_add(self.m, "demo.example", "*/5 * * * *", "echo hello")
            self.assertEqual(res["jobs"], 1)
            path = Path(res["file"])
            self.assertTrue(path.is_file())
            self.assertIn("*/5 * * * * demo echo hello", path.read_text(encoding="utf-8"))
            rows = so.site_cron_list(self.m, "demo.example")
            self.assertEqual(rows[0]["command"], "echo hello")
            removed = so.site_cron_remove(self.m, "demo.example", 1)
            self.assertEqual(removed["jobs"], 0)
            self.assertFalse(path.exists())
        with self.assertRaises(BMError):
            with self.root(), patch.object(so, "CRON_DIR", Path(cron.name)):
                so.site_cron_add(self.m, "demo.example", "* * *", "echo x")
        with self.assertRaises(BMError):
            with self.root(), patch.object(so, "CRON_DIR", Path(cron.name)):
                so.site_cron_add(self.m, "demo.example", "* * * * *", "echo a\nrm -rf /")

    def test_db_user_password(self):
        with self.root(), patch.object(op, "db_cmd", return_value="") as db:
            res = so.db_user_password(self.m, "wp_user", "localhost", "Str0ng'Pass123", "/root/bm-db.cnf")
        self.assertTrue(res["changed"])
        sql = db.call_args.kwargs["input"].decode()
        self.assertIn("ALTER USER 'wp_user'@'localhost' IDENTIFIED BY 'Str0ng''Pass123'", sql)
        for bad in ("short", "a" * 200, "line\nbreak"):
            with self.assertRaises(BMError):
                with self.root(), patch.object(op, "db_cmd", return_value=""):
                    so.db_user_password(self.m, "wp_user", "localhost", bad)
        with self.assertRaises(BMError):
            with self.root(), patch.object(op, "db_cmd", return_value=""):
                so.db_user_password(self.m, "bad user", "localhost", "Str0ng'Pass123")


class ExpiryTests(OpsBase):
    def test_parse_date(self):
        self.assertIsNotNone(so._parse_cert_date("Jan  5 12:00:00 2027 GMT"))
        self.assertIsNotNone(so._parse_cert_date("2027-01-05T12:00:00Z"))
        self.assertIsNone(so._parse_cert_date("not a date"))

    def test_rdap_expiry(self):
        payload = json.dumps({"events": [{"eventAction": "expiration",
                                           "eventDate": "2027-03-01T00:00:00Z"}]}).encode()

        class Resp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return payload

        with patch.object(so.urllib.request, "urlopen", return_value=Resp()) as uo:
            when, src = so._rdap_expiry("example.com")
        self.assertEqual(src, "rdap")
        self.assertTrue(when.startswith("2027-03-01"))
        self.assertIn("/domain/example.com", uo.call_args.args[0].full_url)

    def test_expiry_check_reports_domains(self):
        with self.root(), patch.object(self.m, "rows", return_value=[{"domain": "demo.example"}]), \
             patch.object(so, "_domain_expiry", return_value=("2027-01-10T00:00:00Z", "rdap")), \
             patch.object(sec, "_mark_once", return_value=False), \
             patch.object(sec, "send_alert") as mail:
            res = so.expiry_check(self.m, ["extra.example"])
        self.assertEqual(len(res["domains"]), 2)
        self.assertTrue(all("days_left" in x for x in res["domains"]))
        self.assertFalse(mail.called)

    def test_expiry_schedule_toggle(self):
        cron = tempfile.TemporaryDirectory()
        self.addCleanup(cron.cleanup)
        with self.root(), patch.object(so, "CRON_DIR", Path(cron.name)), patch.object(Path, "mkdir"):
            res = so.expiry_schedule(self.m, "on")
            self.assertTrue(res["enabled"])
            path = Path(res["file"])
            self.assertTrue(path.is_file())
            self.assertIn("expiry-check", path.read_text(encoding="utf-8"))
            res = so.expiry_schedule(self.m, "off")
            self.assertFalse(res["enabled"])
            self.assertFalse(path.exists())


class TelegramAndWatch(OpsBase):
    def test_telegram_set_mask_and_send(self):
        sent = {}

        class Resp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b'{"ok": true}'

        def fake_urlopen(req, timeout=None):
            sent["url"] = req.full_url
            sent["body"] = json.loads(req.data.decode("utf-8"))
            return Resp()

        with patch.object(sec.os, "geteuid", return_value=0), \
             patch("urllib.request.urlopen", fake_urlopen):
            cfg = sec.telegram_set(self.m, token="123456:ABCDEF_test-token", chat_id="987654",
                                   base="https://api.telegram.org", enabled=True)
            self.assertEqual(cfg["token"], "********")
            self.assertTrue(cfg["enabled"])
            self.assertTrue(sec.telegram_test(self.m)["sent"])
            ok = sec.send_alert(self.m, "[BM-OLS GUARD] Test TG", "hello")
        self.assertTrue(ok)
        self.assertIn("/bot123456:ABCDEF_test-token/sendMessage", sent["url"])
        self.assertEqual(sent["body"]["chat_id"], "987654")
        actions = [r["action"] for r in self.m.rows("events")]
        self.assertIn("guard-telegram-sent", actions)

    def test_telegram_validation(self):
        with patch.object(sec.os, "geteuid", return_value=0):
            with self.assertRaises(BMError):
                sec.telegram_set(self.m, token="x", chat_id="abc")
            with self.assertRaises(BMError):
                sec.telegram_set(self.m, chat_id="not a chat id")
            with self.assertRaises(BMError):
                sec.telegram_set(self.m, base="ftp://bad")

    def test_service_watch_alerts_on_down_and_recovery(self):
        def res(txt):
            return types.SimpleNamespace(returncode=0, stdout=(txt + "\n").encode(), stderr=b"")

        with patch.object(sec.os, "geteuid", return_value=0), \
             patch.object(sec, "run", side_effect=[res("active"), res("active")]), \
             patch.object(sec, "send_alert") as mail:
            r1 = sec.service_watch(self.m)
        self.assertEqual(r1["alerts"], [])
        self.assertFalse(mail.called)
        with patch.object(sec.os, "geteuid", return_value=0), \
             patch.object(sec, "run", side_effect=[res("active"), res("inactive")]), \
             patch.object(sec, "send_alert") as mail:
            r2 = sec.service_watch(self.m)
        self.assertEqual(r2["alerts"][0]["event"], "down")
        self.assertTrue(mail.called)
        with patch.object(sec.os, "geteuid", return_value=0), \
             patch.object(sec, "run", side_effect=[res("active"), res("active")]), \
             patch.object(sec, "send_alert") as mail:
            r3 = sec.service_watch(self.m)
        self.assertEqual(r3["alerts"][0]["event"], "recovered")
        self.assertTrue(mail.called)

    def test_ssh_login_watch_alerts(self):
        line = "2026-12-31T10:17:55+0000 host sshd[1]: Accepted password for root from 1.2.3.4 port 22 ssh2\n"
        fake = types.SimpleNamespace(returncode=0, stdout=line.encode(), stderr=b"")
        with patch.object(sec.os, "geteuid", return_value=0), \
             patch.object(sec, "run", return_value=fake), \
             patch.object(sec, "send_alert") as mail:
            logins = sec.ssh_login_watch(self.m)
        self.assertEqual(len(logins), 1)
        self.assertEqual(logins[0]["user"], "root")
        self.assertEqual(logins[0]["ip"], "1.2.3.4")
        self.assertTrue(mail.called)
        actions = [r["action"] for r in self.m.rows("events")]
        self.assertIn("guard-ssh-login", actions)

    def test_ssh_alert_toggle(self):
        with patch.object(sec.os, "geteuid", return_value=0):
            self.assertTrue(sec.ssh_alert_set(self.m, "on")["ssh_alert"])
            self.assertTrue(sec.ssh_alert_set(self.m, "status")["ssh_alert"])
            self.assertFalse(sec.ssh_alert_set(self.m, "off")["ssh_alert"])


class CliWiring(OpsBase):
    def test_all_main_items_and_site_items(self):
        self.assertEqual(set(cli.MAIN_ACTIONS), {x[0] for x in cli.MAIN_ITEMS})
        self.assertIn("53", cli.MAIN_ACTIONS)
        self.assertEqual(len({x[0] for x in cli.SITE_ITEMS}), len(cli.SITE_ITEMS))
        self.assertEqual(len({x[0] for x in cli.GUARD_ITEMS}), len(cli.GUARD_ITEMS))

    def test_cli_parses_new_commands(self):
        p = cli.parser()
        self.assertEqual(p.parse_args(["hsts", "demo.example", "on", "--yes"]).cmd, "hsts")
        self.assertEqual(p.parse_args(["badbot", "demo.example", "off", "--yes"]).action, "off")
        self.assertEqual(p.parse_args(["site-cron-add", "demo.example", "*/5 * * * *", "echo hi", "--yes"]).command, "echo hi")
        self.assertEqual(p.parse_args(["trash-restore", "abc", "--yes"]).id, "abc")
        self.assertEqual(p.parse_args(["guard-telegram-set", "--token", "x", "--chat-id", "1", "--yes"]).cmd, "guard-telegram-set")
        self.assertEqual(p.parse_args(["expiry-check", "--domain", "a.com"]).domain, ["a.com"])

    def test_siteops_menu_smoke(self):
        with patch.object(so, "trash_list", return_value=[]), patch.object(so, "site_cron_list", return_value=[]) as cl:
            c = FakeConsole(["1", "", "7", "demo.example", "", "0"])
            cli.menu_siteops(self.m, c)
        self.assertTrue(cl.called)

    def test_guard_menu_new_items(self):
        with patch.object(cli, "_pick_site", return_value="demo.example"), \
             patch.object(so, "hsts_set", return_value={"hsts": True}) as f:
            c = FakeConsole(["17", "on", "y", "", "0"])
            cli.h_guard(self.m, c)
        self.assertTrue(f.called)


if __name__ == "__main__":
    unittest.main(verbosity=2)
