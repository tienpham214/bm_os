"""Tests for bmols.server adapters with mocked system calls and temp docroots."""
import os, tempfile, types, json, unittest
from pathlib import Path
from unittest.mock import patch

from tests.test_menu_sim import Base
from bmols import server as sv
from bmols.core import BMError


class Server(Base):
    def docroot(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name)

    def site_patch(self, docroot, domain_name="demo.example", owner="demo"):
        s = {"domain": domain_name, "path": str(docroot), "owner": owner, "created": "2026"}

        def fake_site(d):
            if d != domain_name:
                raise BMError("Site chưa đăng ký.")
            return s

        return patch.object(self.m, "site", side_effect=fake_site)

    def test_disk_info(self):
        d = sv.disk_info()
        self.assertEqual(d["mount"], "/")
        self.assertIn("total", d)

    def test_large_files_site(self):
        doc = self.docroot()
        (doc / "big.bin").write_bytes(b"x" * (1024 * 1024 + 10))
        (doc / "small.bin").write_bytes(b"x" * 10)
        with self.site_patch(doc):
            res = sv.large_files(self.m, "demo.example")
        self.assertEqual(len(res["files"]), 1)
        self.assertTrue(res["files"][0]["path"].endswith("big.bin"))

    def test_large_dirs(self):
        doc = self.docroot()
        ns = types.SimpleNamespace(returncode=0, stdout=b"1024\t/a\n2048\t/b\n", stderr=b"")
        with patch("bmols.server.run", return_value=ns):
            rows = sv.large_dirs(doc, limit=5)
        self.assertEqual(rows[0]["path"], "/b")
        self.assertEqual(rows[1]["path"], "/a")

    def test_php_settings(self):
        conf = self.docroot()
        ns = types.SimpleNamespace(returncode=0, stdout=b'{"memory_limit":"256M"}', stderr=b"")
        with patch("bmols.server._php_scan_dir", return_value=conf), \
             patch("bmols.server._php_bin", return_value="/usr/bin/php"), \
             patch("bmols.server.run", return_value=ns), \
             patch("bmols.server._reload_lsws") as fr:
            res = sv.php_set(self.m, "memory_limit", "256M")
            self.assertEqual(res["value"], "256M")
            self.assertIn("memory_limit=256M", (conf / "99-bm-ols.ini").read_text())
            self.assertTrue(fr.called)
            sv.php_set(self.m, "upload_max_filesize", "64M")
            txt = (conf / "99-bm-ols.ini").read_text()
            self.assertIn("post_max_size=64M", txt)
            data = sv.php_get(["memory_limit"])
            self.assertEqual(data["values"]["memory_limit"], "256M")
            self.assertEqual(data["override"]["memory_limit"], "256M")
            sv.php_jit(self.m, "on")
            txt = (conf / "99-bm-ols.ini").read_text()
            self.assertIn("opcache.jit=1255", txt)
            self.assertIn("opcache.jit_buffer_size=64M", txt)
            sv.php_jit(self.m, "off")
            self.assertIn("opcache.jit=0", (conf / "99-bm-ols.ini").read_text())
            sv.php_set(self.m, "disable_functions", "")
            self.assertIn("disable_functions=", (conf / "99-bm-ols.ini").read_text())
            sv.php_reset(self.m)
            self.assertFalse((conf / "99-bm-ols.ini").exists())
        with patch("bmols.server._php_scan_dir", return_value=conf), \
             patch("bmols.server._php_bin", return_value="/usr/bin/php"), \
             patch("bmols.server.run", return_value=ns):
            for key, val in (("bad.key", "1"), ("memory_limit", "lots"), ("max_input_vars", "abc"),
                             ("opcache.enable", "maybe"), ("max_input_vars", "1;id")):
                with self.subTest(key=key, val=val), self.assertRaises(BMError):
                    sv.php_set(self.m, key, val)
        with patch("bmols.server._php_scan_dir", return_value=conf), \
             patch("bmols.server._php_bin", return_value="/usr/bin/php"), \
             patch("bmols.server.run", return_value=ns), \
             patch("bmols.server._reload_lsws"):
            with self.assertRaises(BMError):
                sv.php_jit(self.m, "maybe")

    def test_php_extension(self):
        ns = types.SimpleNamespace(returncode=0, stdout=b"installed", stderr=b"")
        with patch("bmols.server.exe", return_value="/usr/bin/dnf"), \
             patch("bmols.server.run", return_value=ns) as fr, \
             patch("bmols.server._reload_lsws") as fl:
            res = sv.php_extension(self.m, "install", "redis")
            self.assertEqual(res["package"], "lsphp83-php-redis")
            self.assertIn("install", fr.call_args.args[0])
            sv.php_extension(self.m, "remove", "redis")
            self.assertIn("remove", fr.call_args.args[0])
            self.assertTrue(fl.called)
            with self.assertRaises(BMError):
                sv.php_extension(self.m, "install", "bad;name")
            with self.assertRaises(BMError):
                sv.php_extension(self.m, "bogus", "redis")

    def test_redirect_htaccess(self):
        doc = self.docroot()
        p = doc / ".htaccess"
        p.write_text("# hello\n")
        with self.site_patch(doc):
            sv.domain_redirect_set(self.m, "demo.example", "https://x.example/")
            txt = p.read_text()
            self.assertIn("# BEGIN BM-OLS REDIRECT", txt)
            self.assertIn("RewriteRule ^(.*)$ https://x.example/$1 [R=301,L]", txt)
            self.assertIn("# hello", txt)
            self.assertEqual(sv.domain_redirect_get(self.m, "demo.example")["redirect"], "https://x.example")
            sv.domain_redirect_set(self.m, "demo.example", "https://y.example")
            txt = p.read_text()
            self.assertEqual(txt.count("# BEGIN BM-OLS REDIRECT"), 1)
            self.assertIn("https://y.example/$1", txt)
            sv.domain_redirect_remove(self.m, "demo.example")
            txt = p.read_text()
            self.assertNotIn("BM-OLS REDIRECT", txt)
            self.assertIn("# hello", txt)
            with self.assertRaises(BMError):
                sv.domain_redirect_set(self.m, "demo.example", "ftp://bad")
        with self.site_patch(doc):
            with self.assertRaises(BMError):
                sv.domain_redirect_set(self.m, "other.example", "https://x.example")

    def test_ssl_redirect_and_hotlink(self):
        doc = self.docroot()
        p = doc / ".htaccess"
        with self.site_patch(doc):
            sv.ssl_redirect(self.m, "demo.example", "on")
            txt = p.read_text()
            self.assertIn("BM-OLS HTTPS", txt)
            self.assertIn("https://%{HTTP_HOST}/$1", txt)
            sv.ssl_redirect(self.m, "demo.example", "off")
            self.assertNotIn("BM-OLS HTTPS", p.read_text())
            with self.assertRaises(BMError):
                sv.ssl_redirect(self.m, "demo.example", "maybe")
            sv.hotlink_set(self.m, "demo.example", "on")
            txt = p.read_text()
            self.assertIn("BM-OLS HOTLINK", txt)
            self.assertIn("demo\\.example", txt)
            sv.hotlink_bypass_add(self.m, "demo.example", "google.com")
            txt = p.read_text()
            self.assertIn("google\\.com", txt)
            st = json.loads((self.m.root / "settings.json").read_text())
            self.assertEqual(st["hotlink"]["demo.example"]["bypass"], ["google.com"])
            sv.hotlink_set(self.m, "demo.example", "off")
            self.assertNotIn("BM-OLS HOTLINK", p.read_text())
            with self.assertRaises(BMError):
                sv.hotlink_set(self.m, "demo.example", "maybe")
            with self.assertRaises(BMError):
                sv.hotlink_bypass_add(self.m, "demo.example", "bad domain")

    def test_site_fix_perms(self):
        doc = self.docroot()
        (doc / "sub").mkdir()
        (doc / "index.php").write_text("<?php echo 1;")
        (doc / "sub" / "a.txt").write_text("x")
        with self.site_patch(doc):
            res = sv.site_fix_perms(self.m, "demo.example")
        self.assertEqual(res["directories"], 2)
        self.assertEqual(res["files"], 2)

    def test_resources(self):
        ns = types.SimpleNamespace(returncode=0, stdout=b"PID USER %CPU\n1 root 1.0\n", stderr=b"")
        with patch("bmols.server.exe", return_value="ps"), patch("bmols.server.run", return_value=ns):
            self.assertIn("PID USER", sv.top_snapshot(5))
        dev = "Inter-|   Receive\n face |bytes packets errs drop fifo frame compressed multicast|bytes packets errs drop fifo colls carrier compressed\n  eth0: 1000 1 0 0 0 0 0 0 2000 2 0 0 0 0 0 0\n"
        with patch.object(Path, "read_text", return_value=dev):
            rows = sv.bandwidth()
        self.assertEqual(rows[0]["interface"], "eth0")
        self.assertEqual(rows[0]["rx_bytes"], 1000)
        self.assertEqual(rows[0]["tx_bytes"], 2000)
        ns = types.SimpleNamespace(returncode=0, stdout=b"4 packets transmitted, 4 received\n", stderr=b"")
        with patch("bmols.server.exe", return_value="ping"), patch("bmols.server.run", return_value=ns):
            self.assertIn("4 received", sv.ping_test("1.1.1.1"))
            with self.assertRaises(BMError):
                sv.ping_test("bad host;id")


if __name__ == "__main__":
    unittest.main(verbosity=2)
