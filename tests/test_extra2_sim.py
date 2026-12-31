"""Tests for advanced system features: preload, OPCache, PHP benchmark,
open_basedir, backup prune schedule, hostname, SSH, slow log, speed, config views."""
import json, tempfile, types, unittest
from pathlib import Path
from unittest.mock import patch

from tests.test_menu_sim import Base, FakeConsole
from bmols import extra2 as ex2
from bmols import more as mo
from bmols import server as sv
from bmols import cli
from bmols.core import BMError


class ObjBase(Base):
    def make_site(self, name="demo.example"):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        doc = Path(tmp.name) / "public_html"
        doc.mkdir()
        site = {"domain": name, "path": str(doc), "owner": "demo", "created": "2026"}
        p = patch.object(self.m, "site", return_value=site)
        p.start()
        self.addCleanup(p.stop)
        return doc, site

    def root(self):
        return patch.object(ex2.os, "geteuid", return_value=0)


class PreloadTests(ObjBase):
    def test_preload_site_from_sitemap(self):
        self.make_site()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with self.root(), patch.object(ex2, "PRELOAD_LOG_DIR", Path(tmp.name)), \
             patch.object(ex2, "_sitemap_paths", return_value=["/a", "/b"]), \
             patch.object(ex2, "_fetch", side_effect=[("200", "0.1"), ("200", "0.1"), ("404", "0.2")]):
            res = ex2.preload_site(self.m, "demo.example", 10)
        self.assertEqual(res["urls"], 3)
        self.assertEqual(res["ok"], 2)
        self.assertEqual(res["failed"], 1)
        log = Path(tmp.name) / "preload-demo.example.log"
        self.assertTrue(log.is_file())
        self.assertIn("/a", log.read_text(encoding="utf-8"))

    def test_preload_schedule_toggle(self):
        self.make_site()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with self.root(), patch.object(ex2, "CRON_DIR", Path(tmp.name)), \
             patch.object(ex2, "PRELOAD_LOG_DIR", Path(tmp.name)):
            res = ex2.preload_schedule(self.m, "demo.example", "on", "4", "30")
            self.assertTrue(res["enabled"])
            txt = Path(res["file"]).read_text(encoding="utf-8")
            self.assertIn("30 4 * * * root /usr/bin/bm-ols preload demo.example", txt)
            self.assertTrue(ex2.preload_schedule(self.m, "demo.example", "status")["enabled"])
            ex2.preload_schedule(self.m, "demo.example", "off")
            self.assertFalse(Path(res["file"]).exists())
        with patch.object(ex2, "CRON_DIR", Path(tmp.name)):
            with self.assertRaises(BMError):
                ex2.preload_schedule(self.m, "demo.example", "on", "99", "0")


class PhpTests(ObjBase):
    def test_opcache_status_and_reset(self):
        payload = json.dumps({"available": True, "enabled": "1", "status": {
            "memory_usage": {"used_memory": 1048576, "free_memory": 2 * 1048576},
            "opcache_statistics": {"num_cached_scripts": 5, "hits": 10, "misses": 2},
            "restart_pending": False}})
        with patch.object(ex2, "_php_exec", return_value=(0, payload, "")):
            res = ex2.php_opcache(self.m, "status")
        self.assertTrue(res["available"])
        self.assertEqual(res["cached_scripts"], 5)
        with self.root(), patch.object(mo, "_reload_ols") as reload:
            self.assertTrue(ex2.php_opcache(self.m, "reset")["reset"])
        self.assertTrue(reload.called)

    def test_php_speed(self):
        with patch.object(ex2, "_php_exec", return_value=(0, '{"ms": 12.5, "checksum": 3.4}', "")), \
             patch.object(ex2, "_php_version", return_value="PHP 8.3"):
            res = ex2.php_speed(20000)
        self.assertEqual(res["ms"], 12.5)
        with patch.object(ex2, "_php_exec", return_value=(1, "", "err")):
            with self.assertRaises(BMError):
                ex2.php_speed(20000)

    def test_open_basedir_add_remove_keep_other_ini(self):
        self.make_site()
        p = Path("/tmp/vhconf.conf")
        old = ("# Managed by BM-OLS\n"
               "phpIniOverride {\n  php_admin_value memory_limit 256M\n}\n")
        with patch.object(mo, "_vhost_conf", return_value=(p, old)), \
             patch.object(mo, "_write_vhost", return_value=True) as write:
            ex2.php_open_basedir(self.m, "demo.example", "on")
        new = write.call_args.args[4]
        self.assertIn("memory_limit 256M", new)
        self.assertIn("open_basedir", new)
        self.assertEqual(new.count("phpIniOverride"), 1)
        with patch.object(mo, "_vhost_conf", return_value=(p, new)):
            self.assertTrue(ex2.php_open_basedir(self.m, "demo.example", "status")["open_basedir"])
        with patch.object(mo, "_vhost_conf", return_value=(p, new)), \
             patch.object(mo, "_write_vhost", return_value=True) as write:
            ex2.php_open_basedir(self.m, "demo.example", "off")
        out = write.call_args.args[4]
        self.assertNotIn("open_basedir", out)
        self.assertIn("memory_limit 256M", out)
        self.assertEqual(out.count("phpIniOverride"), 1)

    def test_open_basedir_creates_and_removes_block(self):
        self.make_site()
        p = Path("/tmp/vhconf.conf")
        old = "# Managed by BM-OLS\ndocRoot /home/demo.example/public_html\n"
        with patch.object(mo, "_vhost_conf", return_value=(p, old)), \
             patch.object(mo, "_write_vhost", return_value=True) as write:
            ex2.php_open_basedir(self.m, "demo.example", "on")
        new = write.call_args.args[4]
        self.assertIn("phpIniOverride {", new)
        with patch.object(mo, "_vhost_conf", return_value=(p, new)), \
             patch.object(mo, "_write_vhost", return_value=True) as write:
            ex2.php_open_basedir(self.m, "demo.example", "off")
        self.assertNotIn("phpIniOverride", write.call_args.args[4])


class ScheduleAndHostTests(ObjBase):
    def test_backup_prune_schedule(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with self.root(), patch.object(ex2, "CRON_DIR", Path(tmp.name)), \
             patch.object(ex2, "PRELOAD_LOG_DIR", Path(tmp.name)):
            res = ex2.backup_prune_schedule(self.m, "on", 14)
            self.assertTrue(res["enabled"])
            self.assertIn("backup-prune 14 --yes", Path(res["file"]).read_text(encoding="utf-8"))
            st = ex2.backup_prune_schedule(self.m, "status")
            self.assertTrue(st["enabled"])
            ex2.backup_prune_schedule(self.m, "off")
            self.assertFalse(Path(res["file"]).exists())
        with self.root(), patch.object(ex2, "CRON_DIR", Path(tmp.name)):
            with self.assertRaises(BMError):
                ex2.backup_prune_schedule(self.m, "on", 0)

    def test_hostname_validation_and_set(self):
        with patch.object(ex2, "hostname_get", return_value={"hostname": "x"}), \
             self.root(), patch.object(ex2, "run") as run, \
             patch.object(ex2, "exe", return_value="hostnamectl"):
            ex2.hostname_set(self.m, "vps.Example.com")
        self.assertIn("vps.example.com", run.call_args.args[0])
        for bad in ("-bad", "bad name", "a" * 300, "bad..name"):
            with self.assertRaises(BMError):
                with self.root(), patch.object(ex2, "run"):
                    ex2.hostname_set(self.m, bad)


class SshTests(ObjBase):
    def test_ssh_password(self):
        with self.root(), patch.object(ex2, "run") as run, \
             patch.object(ex2, "exe", return_value="chpasswd"):
            res = ex2.ssh_password(self.m, "root", "VeryStrongPass123")
        self.assertTrue(res["changed"])
        self.assertEqual(run.call_args.kwargs["input"], b"root:VeryStrongPass123\n")
        for bad in ("short", "a" * 200, "line\nbreak"):
            with self.assertRaises(BMError):
                with self.root(), patch.object(ex2, "run"):
                    ex2.ssh_password(self.m, "root", bad)
        with self.assertRaises(BMError):
            with self.root(), patch.object(ex2, "run"):
                ex2.ssh_password(self.m, "nosuchuser", "VeryStrongPass123")
        with self.assertRaises(BMError):
            with self.root(), patch.object(ex2, "run"):
                ex2.ssh_password(self.m, "bad user", "VeryStrongPass123")

    def test_sshd_set_reload_and_rollback(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        conf = Path(tmp.name) / "sshd_config"
        conf.write_text("#Port 22\n#ClientAliveInterval 0\n", encoding="utf-8")
        captured = {}

        def fake_atomic(path, data, mode=0o600):
            captured[str(path)] = data
            Path(path).write_bytes(data)

        okrun = types.SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
        with self.root(), patch.object(ex2, "SSHD_CONF", conf), \
             patch.object(ex2, "atomic", fake_atomic), \
             patch.object(ex2, "_sshd_test"), patch.object(ex2, "run", return_value=okrun) as run:
            res = ex2.ssh_timeout(self.m, "set", 120)
            self.assertEqual(res["client_alive_interval"], 120)
            self.assertIn("ClientAliveInterval 120", conf.read_text(encoding="utf-8"))
            self.assertEqual(ex2.ssh_timeout(self.m, "show")["client_alive_interval"], 120)
            self.assertTrue(run.called)
            ex2.ssh_timeout(self.m, "off")
            self.assertEqual(ex2.ssh_timeout(self.m, "show")["client_alive_interval"], 0)
            self.assertNotRegex(conf.read_text(encoding="utf-8"), r"(?m)^\s*ClientAliveInterval")

        # invalid sshd config triggers rollback
        conf.write_text("Port 22\n", encoding="utf-8")
        with self.root(), patch.object(ex2, "SSHD_CONF", conf), \
             patch.object(ex2, "atomic", fake_atomic), \
             patch.object(ex2, "_sshd_test", side_effect=BMError("bad")), \
             patch.object(ex2, "run", return_value=okrun):
            with self.assertRaises(BMError):
                ex2.ssh_timeout(self.m, "set", 60)
        self.assertEqual(conf.read_text(encoding="utf-8"), "Port 22\n")

    def test_ssh_port_show_set_off(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        conf = Path(tmp.name) / "sshd_config"
        conf.write_text("Port 22\n", encoding="utf-8")

        def fake_atomic(path, data, mode=0o600):
            Path(path).write_bytes(data)

        okrun = types.SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
        with self.root(), patch.object(ex2, "SSHD_CONF", conf), \
             patch.object(ex2, "atomic", fake_atomic), \
             patch.object(ex2, "_sshd_test"), patch.object(ex2, "run", return_value=okrun):
            ex2.ssh_port(self.m, "set", 2222)
            self.assertIn("Port 2222\n", conf.read_text(encoding="utf-8"))
            self.assertEqual(ex2.ssh_port(self.m, "show")["port"], 2222)
            ex2.ssh_port(self.m, "off")
            self.assertEqual(ex2.ssh_port(self.m, "show")["port"], 22)
            self.assertNotIn("\n2\n", conf.read_text(encoding="utf-8"))
            self.assertEqual(conf.read_text(encoding="utf-8").strip(), "")
        with self.root(), patch.object(ex2, "SSHD_CONF", conf), patch.object(ex2, "run"):
            for bad in ("0", "70000", "abc"):
                with self.assertRaises(BMError):
                    ex2.ssh_port(self.m, "set", bad)


class DbAndSpeedTests(ObjBase):
    def test_db_slowlog(self):
        vars_txt = ("Variable_name\tValue\n"
                    "slow_query_log\tON\nslow_query_log_file\tslow.log\n"
                    "long_query_time\t2.000000\nlog_output\tFILE\ndatadir\t/tmp\n")
        with self.root(), patch.object(ex2.op, "db_cmd", return_value=vars_txt):
            st = ex2.db_slowlog(self.m, "status")
            self.assertEqual(st["variables"]["slow_query_log"], "ON")
        with self.root(), patch.object(ex2.op, "db_cmd", return_value="") as db:
            res = ex2.db_slowlog(self.m, "on", 1.5)
        self.assertEqual(res["slow_query_log"], "ON")
        sql = db.call_args.kwargs["input"].decode()
        self.assertIn("SET GLOBAL slow_query_log=ON", sql)
        self.assertIn("long_query_time=1.5", sql)
        with self.root(), patch.object(ex2.op, "db_cmd", return_value="") as db:
            ex2.db_slowlog(self.m, "off")
        self.assertIn("slow_query_log=OFF", db.call_args.kwargs["input"].decode())

    def test_db_slowlog_view(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        logf = Path(tmp.name) / "slow.log"
        logf.write_text("line1\nline2\nline3\n", encoding="utf-8")
        vars_txt = ("Variable_name\tValue\nslow_query_log\tON\n"
                    "slow_query_log_file\t" + str(logf) + "\ndatadir\t/tmp\n")
        with self.root(), patch.object(ex2.op, "db_cmd", return_value=vars_txt), \
             patch.object(ex2, "exe", return_value="/usr/bin/tail"), \
             patch.object(ex2, "run", return_value=types.SimpleNamespace(returncode=0,
                        stdout=b"line2\nline3\n", stderr=b"")):
            res = ex2.db_slowlog(self.m, "view", lines=2)
        self.assertTrue(res["exists"])
        self.assertEqual(res["lines"], ["line2", "line3"])

    def test_net_speed(self):
        fake = types.SimpleNamespace(returncode=0, stdout=b"200 1250000 4.2", stderr=b"")
        with patch.object(ex2, "run", return_value=fake):
            res = ex2.net_speed(size_mb=5)
        self.assertEqual(res["mbps"], 10.0)
        self.assertEqual(res["seconds"], 4.2)
        bad = types.SimpleNamespace(returncode=0, stdout=b"000 0 0", stderr=b"")
        with patch.object(ex2, "run", return_value=bad):
            with self.assertRaises(BMError):
                ex2.net_speed()
        with self.assertRaises(BMError):
            ex2.net_speed(size_mb=500)

    def test_htaccess_and_config_views(self):
        doc, _ = self.make_site()
        (doc / ".htaccess").write_text("# rule\n", encoding="utf-8")
        res = ex2.htaccess_show(self.m, "demo.example")
        self.assertTrue(res["exists"])
        self.assertIn("# rule", res["content"])
        with patch.object(ex2, "_db_vars", return_value={"version": "10.11", "max_connections": "100"}):
            res = ex2.db_config_show()
        self.assertEqual(res["runtime"]["version"], "10.11")
        with patch.object(sv, "php_get", return_value={"values": {"memory_limit": "256M"}}), \
             patch.object(ex2, "run", return_value=types.SimpleNamespace(returncode=0,
                        stdout=b"Loaded Configuration File: /etc/php.ini", stderr=b"")), \
             patch.object(ex2, "_php_version", return_value="PHP 8.3"):
            res = ex2.php_ini_show()
        self.assertEqual(res["ini"]["memory_limit"], "256M")


class WiringTests(ObjBase):
    def test_menu_54_wiring(self):
        self.assertIn("54", cli.MAIN_ACTIONS)
        self.assertEqual(len({x[0] for x in cli.SYS2_ITEMS}), len(cli.SYS2_ITEMS))
        self.assertEqual(set(cli.MAIN_ACTIONS), {x[0] for x in cli.MAIN_ITEMS})

    def test_cli_parses_extra2_commands(self):
        p = cli.parser()
        self.assertEqual(p.parse_args(["preload", "a.example", "--yes"]).cmd, "preload")
        self.assertEqual(p.parse_args(["php-opcache", "reset", "--yes"]).action, "reset")
        self.assertEqual(p.parse_args(["ssh-timeout", "set", "--seconds", "120", "--yes"]).seconds, 120)
        self.assertEqual(p.parse_args(["ssh-port", "set", "--port", "2222", "--yes"]).port, 2222)
        self.assertEqual(p.parse_args(["db-slowlog", "on", "--seconds", "1.5", "--yes"]).seconds, 1.5)
        self.assertEqual(p.parse_args(["backup-prune-schedule", "on", "--days", "14", "--yes"]).days, 14)
        self.assertEqual(p.parse_args(["php-ini-show"]).cmd, "php-ini-show")

    def test_menu_sys2_smoke(self):
        with patch.object(ex2, "php_speed", return_value={"ms": 1}) as sp:
            c = FakeConsole(["4", "y", "", "0"])
            cli.menu_sys2(self.m, c)
        self.assertTrue(sp.called)


if __name__ == "__main__":
    unittest.main(verbosity=2)
