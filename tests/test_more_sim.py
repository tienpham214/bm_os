"""Tests for bmols.more adapters (mocked system calls / temp docroots)."""
import os, tempfile, types, unittest
from pathlib import Path
from unittest.mock import patch

from tests.test_menu_sim import Base
from bmols import more as mo
from bmols.core import BMError


class More(Base):
    def make_docroot(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = Path(tmp.name)
        (p / "wp-content").mkdir()
        return p

    def site_patch(self, docroot):
        s = {"domain": "demo.example", "path": str(docroot), "owner": "demo", "created": "2026"}
        return patch.object(self.m, "site", return_value=s)

    def test_heartbeat_toggle(self):
        doc = self.make_docroot()
        with self.site_patch(doc):
            res = mo.wp_heartbeat(self.m, "demo.example", "on")
            f = doc / "wp-content" / "mu-plugins" / "bm-ols-heartbeat.php"
            self.assertTrue(f.is_file())
            self.assertIn("heartbeat_settings", f.read_text())
            self.assertEqual(res["state"], "on")
            mo.wp_heartbeat(self.m, "demo.example", "off")
            self.assertFalse(f.exists())
            with self.assertRaises(BMError):
                mo.wp_heartbeat(self.m, "demo.example", "maybe")

    def test_xmlrpc_toggle(self):
        doc = self.make_docroot()
        with self.site_patch(doc):
            mo.wp_xmlrpc(self.m, "demo.example", "on")
            f = doc / "wp-content" / "mu-plugins" / "bm-ols-xmlrpc.php"
            self.assertIn("xmlrpc_enabled", f.read_text())
            mo.wp_xmlrpc(self.m, "demo.example", "off")
            self.assertFalse(f.exists())

    def test_mu_requires_wp_content(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with self.site_patch(tmp.name), self.assertRaises(BMError):
            mo.wp_heartbeat(self.m, "demo.example", "on")

    def test_wp_update_all(self):
        with patch.object(self.m, "wp", return_value="ok") as f:
            res = mo.wp_update_all(self.m, "demo.example")
        self.assertEqual([c.args[1] for c in f.call_args_list],
                         [["core", "update"], ["plugin", "update", "--all"], ["theme", "update", "--all"], ["core", "update-db"]])
        self.assertEqual(set(res), {"core", "plugins", "themes", "db"})

    def test_downgrade_validation(self):
        with self.assertRaises(BMError):
            mo.wp_downgrade_core(self.m, "demo.example", "latest;rm")
        with self.assertRaises(BMError):
            mo.wp_downgrade_core(self.m, "demo.example", "abc")
        with self.assertRaises(BMError):
            mo.wp_downgrade_plugin(self.m, "demo.example", "bad slug", "1.2.3")
        with self.assertRaises(BMError):
            mo.wp_downgrade_plugin(self.m, "demo.example", "akismet", "1.2.3;id")

    def test_downgrade_core_calls(self):
        with patch.object(self.m, "wp", return_value="ok") as f:
            mo.wp_downgrade_core(self.m, "demo.example", "6.7.2")
        self.assertEqual(f.call_args_list[0].args[1], ["core", "update", "--version=6.7.2", "--force"])
        self.assertEqual(f.call_args_list[1].args[1], ["core", "update-db"])

    def test_downgrade_plugin_calls(self):
        with patch.object(self.m, "wp", return_value="ok") as f:
            mo.wp_downgrade_plugin(self.m, "demo.example", "akismet", "5.3")
        self.assertEqual(f.call_args.args[1], ["plugin", "install", "akismet", "--version=5.3", "--force"])

    def test_reinstall_core(self):
        with patch.object(self.m, "wp", return_value="ok") as f:
            mo.wp_reinstall_core(self.m, "demo.example")
        self.assertEqual(f.call_args.args[1], ["core", "download", "--force"])

    def test_set_url(self):
        with self.assertRaises(BMError):
            mo.wp_set_url(self.m, "demo.example", "ftp://x")
        with self.assertRaises(BMError):
            mo.wp_set_url(self.m, "demo.example", "https://bad domain")
        vals = {"home": "http://demo.example", "siteurl": "http://demo.example"}
        calls = []

        def fake_wp(d, args, **kw):
            calls.append(args)
            if args[:2] == ["option", "get"]:
                return vals[args[2]]
            return "ok"

        with patch.object(self.m, "wp", side_effect=fake_wp):
            res = mo.wp_set_url(self.m, "demo.example", "https://demo.example/")
        self.assertIn(["option", "update", "home", "https://demo.example"], calls)
        self.assertIn(["option", "update", "siteurl", "https://demo.example"], calls)
        self.assertEqual(res["home"], "https://demo.example")

    def test_delete_spam(self):
        with patch.object(self.m, "wp") as f:
            f.side_effect = ["", "ok"]
            res = mo.wp_delete_spam(self.m, "demo.example")
            self.assertEqual(res["deleted"], 0)
        with patch.object(self.m, "wp") as f:
            f.side_effect = ["12 34 56", "ok"]
            res = mo.wp_delete_spam(self.m, "demo.example")
            self.assertEqual(res["deleted"], 3)
            self.assertEqual(f.call_args.args[1], ["comment", "delete", "12", "34", "56", "--force"])
        with patch.object(self.m, "wp") as f:
            f.side_effect = ["12;bad", "ok"]
            with self.assertRaises(BMError):
                mo.wp_delete_spam(self.m, "demo.example")

    def test_memory_limit(self):
        with self.assertRaises(BMError):
            mo.wp_memory_limit(self.m, "demo.example", "lots")
        with patch.object(self.m, "wp", return_value="ok") as f:
            mo.wp_memory_limit(self.m, "demo.example", "256m")
        self.assertEqual(f.call_args_list[0].args[1], ["config", "set", "WP_MEMORY_LIMIT", "256M", "--quiet"])

    def test_db_socket(self):
        with self.assertRaises(BMError):
            mo.wp_db_socket(self.m, "demo.example", "on")  # no real socket in this test env
        with patch("bmols.more.Path.exists", return_value=True), patch.object(self.m, "wp", return_value="ok") as f:
            res = mo.wp_db_socket(self.m, "demo.example", "on")
        self.assertEqual(res["DB_HOST"], "localhost:/var/lib/mysql/mysql.sock")
        self.assertEqual(f.call_args.args[1], ["config", "set", "DB_HOST", "localhost:/var/lib/mysql/mysql.sock", "--quiet"])
        with patch.object(self.m, "wp", return_value="ok") as f:
            res = mo.wp_db_socket(self.m, "demo.example", "off")
        self.assertEqual(res["DB_HOST"], "localhost")

    def test_base64_scan(self):
        doc = self.make_docroot()
        (doc / "wp-content" / "evil.php").write_text("<?php eval(base64_decode('abc')); ?>")
        (doc / "wp-content" / "clean.php").write_text("<?php echo 'hi'; ?>")
        (doc / "wp-includes").mkdir()
        (doc / "wp-includes" / "core.php").write_text("<?php eval($x); ?>")
        with self.site_patch(doc):
            res = mo.wp_base64_scan(self.m, "demo.example")
        self.assertEqual(res["scanned"], 2)
        self.assertEqual(len(res["matches"]), 1)
        self.assertEqual(res["matches"][0]["file"], "wp-content/evil.php")
        self.assertIn("base64_decode", res["matches"][0]["patterns"])

    def test_db_helpers_validation(self):
        with self.assertRaises(BMError):
            mo.db_drop(self.m, "/root/bm-db.cnf", "mysql")
        with self.assertRaises(BMError):
            mo.db_exec(self.m, "/root/bm-db.cnf", "")
        with patch("bmols.more.db_cmd", return_value="") as f:
            self.assertEqual(mo.db_exec(self.m, "/root/bm-db.cnf", "SELECT 1"), "OK")
        self.assertEqual(f.call_args.args[1], ["-e", "SELECT 1"])

    def test_optimize_all(self):
        wp = self.make_docroot()
        (wp / "wp-config.php").write_text("<?php")
        (wp / "wp-includes").mkdir()
        other = self.make_docroot()
        import sqlite3
        with self.m.connect() as c:
            c.execute("INSERT INTO sites VALUES(?,?,?,?)", ("wp.example", str(wp), "demo", "2026"))
            c.execute("INSERT INTO sites VALUES(?,?,?,?)", ("html.example", str(other), "demo", "2026"))
        with patch.object(self.m, "wp", return_value="ok") as f:
            res = mo.db_optimize_all(self.m)
        self.assertEqual([r["domain"] for r in res], ["wp.example"])
        self.assertEqual(f.call_args.args[1], ["db", "optimize"])
        with patch.object(self.m, "wp", return_value="ok") as f:
            mo.db_repair_all(self.m)
        self.assertEqual(f.call_args.args[1], ["db", "repair"])

    def test_delete_backup(self):
        bid = "20260101T000000-abcd1234"
        p = self.m.root / "backups" / "x.tar.gz"
        p.write_bytes(b"data")
        with self.m.connect() as c:
            c.execute("DELETE FROM backups")
            c.execute("INSERT INTO backups VALUES(?,?,?,?,?,?)", (bid, "demo.example", "files", str(p), "x", "2026"))
        res = mo.delete_backup(self.m, bid)
        self.assertFalse(p.exists())
        self.assertEqual(res["deleted"], bid)
        self.assertEqual(self.m.rows("backups"), [])
        with self.assertRaises(BMError):
            mo.delete_backup(self.m, "bad-id")

    def test_log_clear_validation(self):
        with self.assertRaises(BMError):
            mo.truncate_log("bad")
        with self.assertRaises(BMError):
            mo.clear_site_log(self.m, "demo.example", "bad")
        with self.assertRaises(BMError):
            mo.site_log_follow(self.m, "demo.example", "bad")

    def test_sites_check_all(self):
        from bmols import extra as ex
        with patch.object(ex, "site_check", side_effect=[{"domain": "demo.example", "http_code": "200", "ok": True, "https_cert": "chưa có"}]):
            res = mo.sites_check_all(self.m)
        self.assertEqual(res[0]["http_code"], "200")


class More2(Base):
    def docroot(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name)

    def site_patch(self, docroot):
        s = {"domain": "demo.example", "path": str(docroot), "owner": "demo", "created": "2026"}
        return patch.object(self.m, "site", return_value=s)

    def test_wp_reinstall_all(self):
        with patch.object(self.m, "wp", side_effect=["core", "plug", "theme"]) as f:
            res = mo.wp_reinstall_all(self.m, "demo.example")
        self.assertEqual(f.call_args_list[0].args[1], ["core", "download", "--force"])
        self.assertEqual(f.call_args_list[1].args[1], ["plugin", "update", "--all"])
        self.assertEqual(f.call_args_list[2].args[1], ["theme", "update", "--all"])
        self.assertEqual(res["plugins"], "plug")

    def test_wp_multisite(self):
        with patch.object(self.m, "wp", return_value="ok") as f:
            mo.wp_multisite(self.m, "demo.example", True)
        self.assertEqual(f.call_args_list[0].args[1], ["core", "is-installed"])
        self.assertEqual(f.call_args_list[1].args[1], ["core", "multisite-convert", "--subdomains"])

    def test_wp_change_prefix(self):
        doc = self.docroot()
        (doc / "wp-config.php").write_text("<?php $table_prefix = 'wp_';")
        calls = []

        def fake_wp(d, args, **kw):
            calls.append(args)
            if args[0] == "eval":
                return "wp_options\nwp_posts\nother_table\n"
            return ""

        with self.site_patch(doc), patch.object(self.m, "wp", side_effect=fake_wp):
            res = mo.wp_change_prefix(self.m, "demo.example", "wp2_")
        self.assertEqual(res["tables"], 2)
        self.assertIn(["db", "query", "RENAME TABLE `wp_options` TO `wp2_options`"], calls)
        self.assertIn(["db", "query", "RENAME TABLE `wp_posts` TO `wp2_posts`"], calls)
        self.assertIn(["config", "set", "table_prefix", "wp2_", "--type=variable", "--quiet"], calls)
        with self.assertRaises(BMError):
            mo.wp_change_prefix(self.m, "demo.example", "bad prefix")
        with self.site_patch(doc):
            with self.assertRaises(BMError):
                mo.wp_change_prefix(self.m, "demo.example", "wp_")

    def test_wp_db_connect_and_wipe(self):
        with self.assertRaises(BMError):
            mo.wp_db_connect(self.m, "demo.example", "bad db", "u", "p")
        with self.assertRaises(BMError):
            mo.wp_db_connect(self.m, "demo.example", "dbname", "u", "p", "bad host!")
        with patch.object(self.m, "wp", return_value="") as f:
            res = mo.wp_db_connect(self.m, "demo.example", "dbname", "dbuser", "pw123", "localhost")
        self.assertEqual(res["DB_NAME"], "dbname")
        args = [c.args[1] for c in f.call_args_list]
        self.assertIn(["config", "set", "DB_NAME", "dbname", "--quiet"], args)
        self.assertIn(["config", "set", "DB_PASSWORD", "pw123", "--quiet"], args)
        with patch.object(self.m, "wp", return_value="ok") as f:
            mo.wp_db_wipe(self.m, "demo.example")
        self.assertEqual(f.call_args.args[1], ["db", "reset", "--yes"])

    def test_vhost_aliases(self):
        lsws = self.docroot()
        (lsws / "conf" / "vhosts" / "demo.example").mkdir(parents=True)
        (lsws / "conf" / "httpd_config.conf").write_text("virtualHost other.example {\n}\n")
        vh = lsws / "conf" / "vhosts" / "demo.example" / "vhconf.conf"
        vh.write_text("# Managed by BM-OLS\ndocRoot /x\nvhAliases                 www.demo.example\n")
        ns = types.SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
        with patch.object(mo, "LSWS", lsws), patch("bmols.more.run", return_value=ns), \
             patch("bmols.more.out", return_value="active"):
            res = mo.domain_alias_add(self.m, "demo.example", "cdn.demo.example")
            self.assertTrue(res["changed"])
            txt = vh.read_text()
            self.assertIn("www.demo.example", txt)
            self.assertIn("cdn.demo.example", txt)
            mo.domain_alias_remove(self.m, "demo.example", "www.demo.example")
            self.assertNotIn("www.demo.example", vh.read_text())
            mo.domain_alias_remove(self.m, "demo.example", "cdn.demo.example")
            self.assertNotIn("vhAliases", vh.read_text())
            with self.assertRaises(BMError):
                mo.domain_alias_add(self.m, "demo.example", "other.example")
            vh.write_text("not managed\nvhAliases x.demo.example\n")
            with self.assertRaises(BMError):
                mo.domain_alias_add(self.m, "demo.example", "cdn.demo.example")

    def test_ssl_validation(self):
        with self.assertRaises(BMError):
            mo.ssl_expand(self.m, "demo.example", "bad-email")
        with self.assertRaises(BMError):
            mo.ssl_delete(self.m, "bad domain")

    def test_db_schedule_validation(self):
        with self.assertRaises(BMError):
            mo.db_optimize_schedule(self.m, "maybe")
        with self.assertRaises(BMError):
            mo.db_optimize_schedule(self.m, "on", "25", "0")
        with self.assertRaises(BMError):
            mo.db_optimize_schedule(self.m, "on", "3", "99")

    def test_db_convert_engine(self):
        calls = []

        def fake_db(defaults, argv, input=None):
            calls.append((argv, input))
            if argv and argv[0] == "-e":
                return "table_name\tengine\nwp_options\tMyISAM\nwp_posts\tInnoDB\n"
            return ""

        with patch("bmols.more.db_cmd", side_effect=fake_db):
            res = mo.db_convert_engine(self.m, "/root/bm-db.cnf", "demo_db", "InnoDB")
        self.assertEqual(res["converted"], 1)
        self.assertIn(b"ALTER TABLE `demo_db`.`wp_options` ENGINE=InnoDB;", calls[1][1])
        with self.assertRaises(BMError):
            mo.db_convert_engine(self.m, "/root/bm-db.cnf", "demo_db", "TokuDB")

    def test_restore_live_db(self):
        p = self.m.root / "backups" / "x.sql"
        p.write_bytes(b"sql")
        with patch("bmols.operations.trusted_backup", return_value=p), \
             patch("bmols.more._backup_row", return_value={"kind": "db", "domain": "demo.example"}), \
             patch.object(self.m, "site", return_value={"domain": "demo.example", "owner": "demo", "path": "/home/demo/public_html"}), \
             patch.object(self.m, "backup", return_value="safety") as fb, \
             patch.object(self.m, "wp", return_value="ok") as fw:
            res = mo.restore_live_db(self.m, "20260101T000000-abcd1234")
        self.assertEqual(res["safety_backup"], "safety")
        fb.assert_called_with("demo.example", "db")
        imp = fw.call_args.args[1]
        self.assertEqual(imp[:2], ["db", "import"])
        self.assertTrue(imp[2].replace("\\", "/").endswith("/database.sql"))
        with patch("bmols.operations.trusted_backup", return_value=p), \
             patch("bmols.more._backup_row", return_value={"kind": "files", "domain": "demo.example"}):
            with self.assertRaises(BMError):
                mo.restore_live_db(self.m, "20260101T000000-abcd1234")

    def test_restore_live_files_rejects_unsafe(self):
        doc = self.docroot()
        arch = self.docroot() / "bad.tar.gz"
        import tarfile, io
        with tarfile.open(arch, "w:gz") as t:
            info = tarfile.TarInfo("../evil.php")
            content = b"x"
            info.size = len(content)
            t.addfile(info, io.BytesIO(content))
        with patch("bmols.operations.trusted_backup", return_value=arch), \
             patch("bmols.more._backup_row", return_value={"kind": "files", "domain": "demo.example"}), \
             patch.object(self.m, "backup", return_value="safety") as fb:
            with self.assertRaises(BMError):
                mo.restore_live_files(self.m, "20260101T000000-abcd1234")
            fb.assert_not_called()

    def test_restore_live_files_runs_tar(self):
        doc = self.docroot()
        (doc / "index.php").write_text("hi")
        arch = self.docroot() / "good.tar.gz"
        import tarfile
        with tarfile.open(arch, "w:gz") as t:
            t.add(doc / "index.php", arcname="index.php")
        ns = types.SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
        with patch("bmols.operations.trusted_backup", return_value=arch), \
             patch("bmols.more._backup_row", return_value={"kind": "files", "domain": "demo.example"}), \
             patch.object(self.m, "backup", return_value="safety"), \
             self.site_patch(doc), patch("bmols.more.exe", return_value="/usr/bin/tar"), \
             patch("bmols.more.run", return_value=ns) as fr:
            res = mo.restore_live_files(self.m, "20260101T000000-abcd1234")
        self.assertEqual(res["safety_backup"], "safety")
        self.assertIn("-xzf", fr.call_args.args[0])

    def test_backup_schedule_validation(self):
        with self.assertRaises(BMError):
            mo.backup_schedule(self.m, "on", None)
        with self.assertRaises(BMError):
            mo.backup_schedule(self.m, "on", "demo.example", "bad")

    def test_backup_prune(self):
        old = self.m.root / "backups" / "old.tar.gz"
        new = self.m.root / "backups" / "new.tar.gz"
        old.write_bytes(b"old")
        new.write_bytes(b"new")
        import sqlite3
        with self.m.connect() as c:
            c.execute("DELETE FROM backups")
            c.execute("INSERT INTO backups VALUES(?,?,?,?,?,?)", ("20200101T000000-aaaaaaaa", "demo.example", "files", str(old), "x", "2020-01-01T00:00:00+00:00"))
            c.execute("INSERT INTO backups VALUES(?,?,?,?,?,?)", ("29990101T000000-bbbbbbbb", "demo.example", "files", str(new), "x", "2999-01-01T00:00:00+00:00"))
        res = mo.backup_prune(self.m, "30")
        self.assertEqual(res["deleted"], ["20200101T000000-aaaaaaaa"])
        self.assertFalse(old.exists())
        self.assertTrue(new.exists())
        self.assertEqual([r["id"] for r in self.m.rows("backups")], ["29990101T000000-bbbbbbbb"])
        with self.assertRaises(BMError):
            mo.backup_prune(self.m, "0")

    def test_rclone(self):
        p = self.m.root / "backups" / "b.tar.gz"
        p.write_bytes(b"data")
        with patch.object(mo, "rclone_remotes", return_value=["gdrive"]), \
             patch("bmols.more.out", return_value="ok") as fo:
            with patch("bmols.operations.trusted_backup", return_value=p):
                res = mo.rclone_upload(self.m, "20260101T000000-abcd1234", "gdrive")
            self.assertEqual(res["remote"], "gdrive")
            self.assertEqual(fo.call_args.args[0][:3], [fo.call_args.args[0][0], "copyto", str(p)])
        with patch.object(mo, "rclone_remotes", return_value=["gdrive"]), \
             patch("bmols.more.out", return_value="a.tar.gz\nb.sql\n"):
            self.assertEqual(mo.rclone_cloud_list("gdrive")["files"], ["a.tar.gz", "b.sql"])
            out_calls = []

            def fake_out(argv, **kw):
                out_calls.append(argv)
                if argv[1] == "copyto" and argv[2].startswith("gdrive:"):
                    Path(argv[3]).write_bytes(b"cloud")
                return "ok"

            with patch("bmols.more.out", side_effect=fake_out):
                res = mo.rclone_download(self.m, "gdrive", "a.tar.gz")
                self.assertTrue(Path(res["saved"]).is_file())
                mo.rclone_delete(self.m, "gdrive", "a.tar.gz")
                self.assertIn(["rclone", "deletefile", "gdrive:bm-ols-backups/a.tar.gz"], [[Path(c[0]).stem] + c[1:] for c in out_calls])
        with patch.object(mo, "rclone_remotes", return_value=[]):
            with self.assertRaises(BMError):
                mo.rclone_cloud_list("missing")
            with self.assertRaises(BMError):
                mo.rclone_delete(self.m, "gdrive", "../evil")


if __name__ == "__main__":
    unittest.main(verbosity=2)
