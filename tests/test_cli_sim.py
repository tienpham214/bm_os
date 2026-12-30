"""CLI end-to-end dispatch tests with mocked system adapters.

These tests check argument parsing, confirmation gates, and the call wiring of
every bm-ols subcommand. Real OLS/MariaDB/WP-CLI execution is not covered here.
"""
import os, sys, io, unittest, contextlib, tempfile
from pathlib import Path
from unittest.mock import patch

from tests.test_menu_sim import Base, FakeConsole, SYS
from bmols import cli, operations as op, extra as ex, more as mo, server as sv
from bmols.core import BMError


class Cli(Base):
    def call(self, argv, target, ret="ok"):
        mod_name, fn = target.split(".")
        mod = self.m if mod_name == "m" else getattr(cli, mod_name)
        out = io.StringIO()
        with patch.object(sys, "argv", ["bm-ols", "--state", str(self.m.root)] + argv), \
             patch.object(cli, "Manager", return_value=self.m), \
             patch.object(cli, "RichConsole", side_effect=ImportError), \
             patch.object(mod, fn, return_value=ret) as f:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                rc = cli.main()
        self.assertEqual(rc, 0, out.getvalue())
        self.assertTrue(f.called, target)
        return f, out.getvalue()

    def call_fail(self, argv):
        out = io.StringIO()
        stderr = io.StringIO()
        with patch.object(sys, "argv", ["bm-ols", "--state", str(self.m.root)] + argv), \
             patch.object(cli, "Manager", return_value=self.m):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(stderr):
                rc = cli.main()
        return rc, stderr.getvalue()

    def test_status(self):
        out = io.StringIO()
        with patch.object(sys, "argv", ["bm-ols", "status"]), \
             patch.object(cli, "system", return_value=SYS):
            with contextlib.redirect_stdout(out):
                rc = cli.main()
        self.assertEqual(rc, 0)
        self.assertIn("hostname", out.getvalue())

    def test_read_commands(self):
        cases = [
            (["adopt"], "m.adopt"),
            (["sites"], "m.rows"),
            (["backups"], "m.rows"),
            (["events"], "m.rows"),
            (["checkpoint"], "m.checkpoint"),
            (["draft-vhost", "demo.example"], "op.vhost_draft"),
            (["create-vhost", "demo.example"], "op.create_vhost"),
            (["site-info", "demo.example"], "ex.site_info"),
            (["site-check", "demo.example"], "ex.site_check"),
            (["site-log", "demo.example", "error"], "ex.site_log"),
            (["wp", "demo.example", "version"], "op.wp_action"),
            (["wp-plugin", "demo.example", "list"], "ex.wp_plugin"),
            (["cert-list"], "ex.cert_list"),
            (["vhost-list"], "ex.vhost_list"),
            (["ols-test"], "ex.ols_test"),
            (["diagnose"], "ex.diagnose"),
            (["server-info"], "ex.server_info"),
            (["journal", "lsws"], "ex.journal"),
            (["log", "ols-error"], "op.log"),
            (["wp-search", "demo.example", "old", "new"], "op.wp_search"),
            (["database", "/root/bm-db.cnf", "list"], "op.database"),
            (["ssl", "demo.example", "inspect"], "op.cert"),
            (["ssl", "demo.example", "renew-test"], "op.cert"),
            (["service", "lsws", "status"], "op.service"),
            (["register", "demo.example", "/home/demo/public_html", "demo"], "m.register"),
            (["publish-panel", "/root/bm-ols-panel.json"], "ex.publish_panel"),
            (["site-check-all"], "mo.sites_check_all"),
            (["db-users"], "mo.db_users"),
            (["db-optimize-all"], "mo.db_optimize_all"),
            (["db-repair-all"], "mo.db_repair_all"),
            (["wp-scan-base64", "demo.example"], "mo.wp_base64_scan"),
            (["site-log-follow", "demo.example", "access"], "mo.site_log_follow"),
            (["disk-info"], "sv.disk_info"),
            (["disk-files"], "sv.large_files"),
            (["disk-files", "demo.example"], "sv.large_files"),
            (["disk-dirs"], "sv.server_large_dirs"),
            (["disk-dirs", "demo.example"], "sv.site_large_dirs"),
            (["php-get"], "sv.php_get"),
            (["top"], "sv.top_snapshot"),
            (["bandwidth"], "sv.bandwidth"),
            (["ping"], "sv.ping_test"),
            (["rclone-list", "gdrive"], "mo.rclone_cloud_list"),
        ]
        for argv, target in cases:
            with self.subTest(argv=argv):
                self.call(argv, target)

    def test_write_commands_with_yes(self):
        cases = [
            (["unregister", "demo.example", "--yes"], "m.unregister"),
            (["site-static", "demo.example", "--yes"], "ex.site_create_static"),
            (["site-delete", "demo.example", "--yes"], "ex.site_delete"),
            (["site-create", "demo.example", "--email", "a@b.co", "--yes"], "op.wp_site_create"),
            (["wp", "demo.example", "core-update", "--yes"], "op.wp_action"),
            (["wp-plugin", "demo.example", "install", "akismet", "--yes"], "ex.wp_plugin"),
            (["wp-passwd", "demo.example", "--yes"], "ex.wp_reset_password"),
            (["wp-lang", "demo.example", "vi", "--yes"], "ex.wp_language"),
            (["db-passwd", "demo.example", "--yes"], "ex.db_reset_password"),
            (["wp-install", "demo.example", "a@b.co", "admin", "Title", "--yes"], "op.wp_install"),
            (["backup", "demo.example", "files"], "m.backup"),
            (["backup", "demo.example", "db"], "m.backup"),
            (["restore-stage", "bid", "/stage"], "m.restore_stage"),
            (["rollback", "20260101T000000-abcd1234", "--yes"], "m.rollback"),
            (["service", "lsws", "restart", "--yes"], "op.service"),
            (["ssl", "demo.example", "issue", "--email", "a@b.co", "--yes"], "op.cert"),
            (["ssl", "demo.example", "renew", "--yes"], "op.cert"),
            (["database", "/root/bm-db.cnf", "create", "--db", "x_db", "--yes"], "op.database"),
            (["rsync", "bid", "/dest"], "op.rsync_copy"),
            (["rsync-remote", "bid", "host.example", "user", "/remote"], "op.rsync_remote"),
            (["restic-restore-stage", "abcdef12", "/stage"], "op.restic_restore"),
            (["sftp", "bid", "host.example", "user", "/remote"], "op.sftp_upload"),
            (["restic", "snapshots"], "op.restic"),
            (["restic", "init", "--yes"], "op.restic"),
            (["db-drop", "x_db", "--yes"], "mo.db_drop"),
            (["db-exec", "SELECT 1", "--yes"], "mo.db_exec"),
            (["backup-delete", "20260101T000000-abcd1234", "--yes"], "mo.delete_backup"),
            (["log-clear", "ols-error", "--yes"], "mo.truncate_log"),
            (["site-log-clear", "demo.example", "error", "--yes"], "mo.clear_site_log"),
            (["wp-update-all", "demo.example", "--yes"], "mo.wp_update_all"),
            (["wp-downgrade-core", "demo.example", "6.7.2", "--yes"], "mo.wp_downgrade_core"),
            (["wp-downgrade-plugin", "demo.example", "akismet", "5.3", "--yes"], "mo.wp_downgrade_plugin"),
            (["wp-reinstall-core", "demo.example", "--yes"], "mo.wp_reinstall_core"),
            (["wp-url", "demo.example", "https://demo.example", "--yes"], "mo.wp_set_url"),
            (["wp-heartbeat", "demo.example", "on", "--yes"], "mo.wp_heartbeat"),
            (["wp-xmlrpc", "demo.example", "off", "--yes"], "mo.wp_xmlrpc"),
            (["wp-spam", "demo.example", "--yes"], "mo.wp_delete_spam"),
            (["wp-socket", "demo.example", "on", "--yes"], "mo.wp_db_socket"),
            (["wp-memory", "demo.example", "256M", "--yes"], "mo.wp_memory_limit"),
            (["domain-alias-add", "demo.example", "www.demo.example", "--yes"], "mo.domain_alias_add"),
            (["domain-alias-remove", "demo.example", "www.demo.example", "--yes"], "mo.domain_alias_remove"),
            (["domain-redirect-set", "demo.example", "https://x.example", "--yes"], "sv.domain_redirect_set"),
            (["domain-redirect-remove", "demo.example", "--yes"], "sv.domain_redirect_remove"),
            (["ssl-redirect", "demo.example", "on", "--yes"], "sv.ssl_redirect"),
            (["ssl-delete", "demo.example", "--yes"], "mo.ssl_delete"),
            (["ssl-expand", "demo.example", "--email", "a@b.co", "--yes"], "mo.ssl_expand"),
            (["wp-reinstall-all", "demo.example", "--yes"], "mo.wp_reinstall_all"),
            (["wp-multisite", "demo.example", "--yes"], "mo.wp_multisite"),
            (["wp-db-prefix", "demo.example", "wp2_", "--yes"], "mo.wp_change_prefix"),
            (["wp-db-connect", "demo.example", "--db", "d", "--user", "u", "--password", "p", "--yes"], "mo.wp_db_connect"),
            (["db-optimize-schedule", "on", "--yes"], "mo.db_optimize_schedule"),
            (["wp-db-wipe", "demo.example", "--yes"], "mo.wp_db_wipe"),
            (["db-engine", "d", "InnoDB", "--yes"], "mo.db_convert_engine"),
            (["restore-live-db", "20260101T000000-abcd1234", "--yes"], "mo.restore_live_db"),
            (["restore-live-files", "20260101T000000-abcd1234", "--yes"], "mo.restore_live_files"),
            (["backup-schedule", "demo.example", "on", "--yes"], "mo.backup_schedule"),
            (["backup-prune", "30", "--yes"], "mo.backup_prune"),
            (["rclone-upload", "20260101T000000-abcd1234", "gdrive", "--yes"], "mo.rclone_upload"),
            (["rclone-download", "gdrive", "f.tar.gz", "--yes"], "mo.rclone_download"),
            (["rclone-delete", "gdrive", "f.tar.gz", "--yes"], "mo.rclone_delete"),
            (["php-set", "memory_limit", "256M", "--yes"], "sv.php_set"),
            (["php-jit", "on", "--yes"], "sv.php_jit"),
            (["php-reset", "--yes"], "sv.php_reset"),
            (["php-extension", "install", "redis", "--yes"], "sv.php_extension"),
            (["hotlink", "demo.example", "on", "--yes"], "sv.hotlink_set"),
            (["hotlink-bypass", "demo.example", "google.com", "--yes"], "sv.hotlink_bypass_add"),
            (["site-fix-perms", "demo.example", "--yes"], "sv.site_fix_perms"),
        ]
        for argv, target in cases:
            with self.subTest(argv=argv):
                self.call(argv, target)

    def test_write_commands_require_yes(self):
        for argv in (
            ["unregister", "demo.example"],
            ["site-static", "demo.example"],
            ["site-delete", "demo.example"],
            ["site-create", "demo.example", "--email", "a@b.co"],
            ["wp", "demo.example", "core-update"],
            ["wp-plugin", "demo.example", "install", "akismet"],
            ["wp-passwd", "demo.example"],
            ["wp-lang", "demo.example", "vi"],
            ["db-passwd", "demo.example"],
            ["wp-install", "demo.example", "a@b.co", "admin", "Title"],
            ["rollback", "20260101T000000-abcd1234"],
            ["service", "lsws", "restart"],
            ["ssl", "demo.example", "issue", "--email", "a@b.co"],
            ["database", "/root/bm-db.cnf", "create", "--db", "x_db"],
            ["restic", "init"],
            ["db-drop", "x_db"],
            ["db-exec", "SELECT 1"],
            ["backup-delete", "20260101T000000-abcd1234"],
            ["log-clear", "ols-error"],
            ["site-log-clear", "demo.example", "error"],
            ["wp-update-all", "demo.example"],
            ["wp-downgrade-core", "demo.example", "6.7.2"],
            ["wp-downgrade-plugin", "demo.example", "akismet", "5.3"],
            ["wp-reinstall-core", "demo.example"],
            ["wp-url", "demo.example", "https://demo.example"],
            ["wp-heartbeat", "demo.example", "on"],
            ["wp-xmlrpc", "demo.example", "off"],
            ["wp-spam", "demo.example"],
            ["wp-socket", "demo.example", "on"],
            ["wp-memory", "demo.example", "256M"],
            ["domain-alias-add", "demo.example", "www.demo.example"],
            ["domain-alias-remove", "demo.example", "www.demo.example"],
            ["domain-redirect-set", "demo.example", "https://x.example"],
            ["domain-redirect-remove", "demo.example"],
            ["ssl-redirect", "demo.example", "on"],
            ["ssl-delete", "demo.example"],
            ["ssl-expand", "demo.example", "--email", "a@b.co"],
            ["wp-reinstall-all", "demo.example"],
            ["wp-multisite", "demo.example"],
            ["wp-db-prefix", "demo.example", "wp2_"],
            ["wp-db-connect", "demo.example", "--db", "d", "--user", "u", "--password", "p"],
            ["db-optimize-schedule", "on"],
            ["wp-db-wipe", "demo.example"],
            ["db-engine", "d", "InnoDB"],
            ["restore-live-db", "20260101T000000-abcd1234"],
            ["restore-live-files", "20260101T000000-abcd1234"],
            ["backup-schedule", "demo.example", "on"],
            ["backup-prune", "30"],
            ["rclone-upload", "20260101T000000-abcd1234", "gdrive"],
            ["rclone-download", "gdrive", "f.tar.gz"],
            ["rclone-delete", "gdrive", "f.tar.gz"],
            ["php-set", "memory_limit", "256M"],
            ["php-jit", "on"],
            ["php-reset"],
            ["php-extension", "install", "redis"],
            ["hotlink", "demo.example", "on"],
            ["hotlink-bypass", "demo.example", "google.com"],
            ["site-fix-perms", "demo.example"],
        ):
            with self.subTest(argv=argv):
                rc, err = self.call_fail(argv)
                self.assertEqual(rc, 1)
                self.assertIn("--yes", err)

    def test_restic_checks_snapshots_without_yes(self):
        self.call(["restic", "backup", "--id", "bid"], "op.restic")
        self.call(["restic", "check"], "op.restic")

    def test_no_args_opens_menu(self):
        out = io.StringIO()
        with patch.object(sys, "argv", ["bm-ols", "--state", str(self.m.root)]), \
             patch.object(cli, "Manager", return_value=self.m), \
             patch.object(cli, "ui") as ui:
            with contextlib.redirect_stdout(out):
                rc = cli.main()
        self.assertEqual(rc, 0)
        ui.assert_called_once()
