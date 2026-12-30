"""Menu and handler simulation tests.

Run on Linux (real modules) or Windows (minimal stubs for fcntl/pwd/grp).
All system operations are mocked; this checks the console logic and wiring,
not the real OLS/MariaDB/WP-CLI execution.
"""
import os, sys, types, tempfile, unittest, io, contextlib, sqlite3
from pathlib import Path
from unittest.mock import patch

if os.name == "nt":
    if "fcntl" not in sys.modules:
        fcntl = types.ModuleType("fcntl")
        fcntl.LOCK_EX = 2
        fcntl.flock = lambda *a, **k: None
        sys.modules["fcntl"] = fcntl
    if "pwd" not in sys.modules:
        pwd = types.ModuleType("pwd")

        class _Pw:
            def __init__(self, name="root", uid=0, gid=0, home="/root"):
                self.pw_name, self.pw_uid, self.pw_gid, self.pw_dir = name, uid, gid, home
                self.pw_passwd = "x"

            def __getitem__(self, i):
                return (self.pw_name, self.pw_passwd, self.pw_uid, self.pw_gid, "", self.pw_dir, "")[i]

        def _getpwnam(n):
            if n == "root":
                return _Pw()
            if n == "demo":
                return _Pw("demo", 1001, 1001, "/home/demo")
            raise KeyError(n)

        pwd.getpwnam = _getpwnam
        pwd.getpwuid = lambda u: _Pw() if u == 0 else _Pw("demo", u, u, "/home/demo")
        sys.modules["pwd"] = pwd
    if "grp" not in sys.modules:
        grp = types.ModuleType("grp")

        class _Gr:
            gr_name = "root"

            def __getitem__(self, i):
                return (self.gr_name, "x", 0)[i]

        grp.getgrgid = lambda g: _Gr()
        sys.modules["grp"] = grp
    for fn, val in (("geteuid", 0), ("getegid", 0)):
        if not hasattr(os, fn):
            setattr(os, fn, lambda v=val: v)
    if not hasattr(os, "chown"):
        os.chown = lambda *a, **k: None

from bmols import cli
from bmols.core import Manager, BMError
from bmols import operations as op
from bmols import extra as ex
from bmols import more as mo
from bmols import server as sv

SYS = {"time": "now", "hostname": "sim", "os": 'PRETTY_NAME="Sim"', "virtualization": "none",
       "cpu": 1, "load": [0.0, 0.0, 0.0], "ram_total": 2 * 2**30, "ram_used": 2**29,
       "disk_total": 10 * 2**30, "disk_used": 2 * 2**30,
       "services": {"lsws": "active", "mariadb": "active", "sshd": "active"}, "versions": {}}


class FakeConsole:
    def __init__(self, answers=()):
        self.answers = list(answers)
        self.out = []
        self.prompts = []

    def print(self, text): self.out.append(str(text))
    def header(self, s): pass
    def options(self, *a, **k): pass
    def show(self, data): self.out.append(data)

    def ask(self, prompt, choices=None, default="", password=False):
        self.prompts.append(prompt)
        if not self.answers:
            return default
        v = self.answers.pop(0)
        return default if v is None else str(v)

    def confirm(self, prompt):
        self.prompts.append(prompt)
        if not self.answers:
            return False
        v = self.answers.pop(0)
        return str(v).strip().lower() in ("y", "yes", "co", "có", "1", "true")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        state = Path(self.tmp.name) / "state"
        if os.name == "nt":
            # Windows has no Unix mode bits; present the state dir as 0700 for the check.
            orig_stat = Path.stat

            def fake_stat(p, *a, **k):
                st = orig_stat(p, *a, **k)
                if str(p) == str(state):
                    vals = list(st)
                    vals[0] = 0o40700
                    return os.stat_result(vals)
                return st

            with patch.object(Path, "stat", fake_stat):
                self.m = Manager(state)
        else:
            self.m = Manager(state)
        with self.m.connect() as c:
            c.execute("INSERT INTO sites VALUES(?,?,?,?)", ("demo.example", "/home/demo/public_html", "demo", "2026-01-01"))
            c.execute("INSERT INTO backups VALUES(?,?,?,?,?,?)", ("20260101T000000-abcd1234", "demo.example", "files", "/tmp/none.tar.gz", "x", "2026-01-01"))
        self.sys_patch = patch.object(cli, "system", return_value=SYS)
        self.sys_patch.start()

    def tearDown(self):
        self.sys_patch.stop()
        self.tmp.cleanup()

    def run_handler(self, fn, answers):
        c = FakeConsole(answers)
        try:
            fn(self.m, c)
        except Exception as e:
            self.fail(f"{fn.__name__} raised {type(e).__name__}: {e}\noutput={c.out}\nprompts={c.prompts}")
        return c


class Codes(Base):
    def test_norm(self):
        codes = [x[0] for x in cli.MAIN_ITEMS] + ["00"]
        self.assertEqual(cli._norm_code("1", codes), "01")
        self.assertEqual(cli._norm_code("01", codes), "01")
        self.assertEqual(cli._norm_code(" 32 ", codes), "32")
        self.assertEqual(cli._norm_code("0", codes), "00")
        self.assertEqual(cli._norm_code("00", codes), "00")
        self.assertEqual(cli._norm_code("", codes), "00")
        for bad in ("51", "-1", "abc", "1.5", "99"):
            self.assertIsNone(cli._norm_code(bad, codes), bad)

    def test_choose_accepts_short_and_long(self):
        c = FakeConsole(["abc", "999", "1", "0"])
        c.print = lambda t: c.out.append(t)
        self.assertEqual(cli._choose(c, "Chọn", cli.MAIN_ITEMS), "01")
        self.assertEqual(len(c.prompts), 3)
        self.assertEqual(cli._choose(c, "Chọn", cli.MAIN_ITEMS), "00")

    def test_menu_dispatch_short_number(self):
        calls = []
        orig = dict(cli.MAIN_ACTIONS)
        try:
            for k in orig:
                cli.MAIN_ACTIONS[k] = (lambda code: (lambda m, c: calls.append(code)))(k)
            c = FakeConsole(["1", "", "2", "", "32", "", "7", "", "0"])
            cli._menu(self.m, c)
        finally:
            cli.MAIN_ACTIONS.clear(); cli.MAIN_ACTIONS.update(orig)
        self.assertEqual(calls, ["01", "02", "32", "07"])

    def test_all_main_items_have_action(self):
        self.assertEqual(set(cli.MAIN_ACTIONS), {x[0] for x in cli.MAIN_ITEMS})
        self.assertEqual(set(cli.WP_ITEMS[0]), {"01", "Thông tin WordPress"})


class Handlers(Base):
    def test_server_sites_info_check(self):
        with patch.object(ex, "server_info", return_value={"os": "x"}):
            self.assertEqual(self.run_handler(cli.h_server, []).out, [{"os": "x"}])
        with patch.object(cli, "_pick_site", return_value="demo.example"):
            with patch.object(ex, "site_info", return_value={"domain": "demo.example"}) as f:
                self.run_handler(cli.h_info, []); f.assert_called_once()
            with patch.object(ex, "site_check", return_value={"http_code": "200", "ok": True}) as f:
                self.run_handler(cli.h_check, []); f.assert_called_once()

    def test_create_wp(self):
        with patch.object(op, "wp_site_create", return_value={"ok": 1}) as f:
            c = self.run_handler(cli.h_create_wp, ["demo.example", "Title", "a@b.co", "admin", "secretpassword1", "", "y"])
            kw = f.call_args.kwargs
            self.assertEqual(kw["email"], "a@b.co")
            self.assertEqual(kw["admin_user"], "admin")
            self.assertEqual(kw["admin_password"], "secretpassword1")
            self.assertIsNone(kw["owner"])

    def test_create_static(self):
        with patch.object(ex, "site_create_static", return_value={"ok": 1}) as f:
            self.run_handler(cli.h_create_static, ["demo.example", "", "y"]); f.assert_called_once()

    def test_delete_with_all_confirmations(self):
        with patch.object(cli, "_pick_site", return_value="demo.example"), \
             patch.object(ex, "site_info", return_value={"domain": "demo.example"}), \
             patch.object(ex, "site_delete", return_value={"files": "đã xóa"}) as f:
            self.run_handler(cli.h_delete, ["y", "y", "y", "y"])
            self.assertEqual(f.call_args.kwargs, {"purge_files": True, "purge_db": True})

    def test_delete_default_keeps_data(self):
        with patch.object(cli, "_pick_site", return_value="demo.example"), \
             patch.object(ex, "site_info", return_value={}), \
             patch.object(ex, "site_delete", return_value={}) as f:
            self.run_handler(cli.h_delete, ["y", "n", "n"])
            self.assertEqual(f.call_args.kwargs, {"purge_files": False, "purge_db": False})

    def test_search(self):
        with patch.object(cli, "_pick_site", return_value="demo.example"), \
             patch.object(op, "wp_search", return_value="ok") as f:
            self.run_handler(cli.h_search, ["old", "new", "y"])
            self.assertEqual(f.call_args.args[2:], ("old", "new", True))

    def test_wp_menu_all_items(self):
        cases = {
            "1": ([], "op.wp_action"),
            "2": ([], "op.wp_action"),
            "3": ["core-update", "y"],
            "4": ([], "ex.wp_plugin"),
            "5": (["akismet", "y"], "ex.wp_plugin"),
            "6": (["akismet", "y"], "ex.wp_plugin"),
            "7": (["akismet", "y"], "ex.wp_plugin"),
            "8": (["akismet", "y"], "ex.wp_plugin"),
            "9": ([], "ex.wp_reset_password"),
            "10": (["vi", "y"], "ex.wp_language"),
            "11": (["old", "new", "y"], "op.wp_search"),
            "12": (["y"], "op.wp_action"),
            "13": (["y"], "op.wp_action"),
            "14": (["on", "y"], "op.wp_action"),
            "15": (["off", "y"], "op.wp_action"),
            "16": (["on", "y"], "op.wp_action"),
            "17": (["on", "y"], "op.wp_action"),
            "18": (["y"], "op.wp_action"),
            "19": (["y"], "op.wp_action"),
            "20": (["y"], "mo.wp_update_all"),
            "21": (["6.7.2", "y"], "mo.wp_downgrade_core"),
            "22": (["akismet", "5.3", "y"], "mo.wp_downgrade_plugin"),
            "23": (["y"], "mo.wp_reinstall_core"),
            "24": (["https://demo.example", "y"], "mo.wp_set_url"),
            "25": (["on", "y"], "mo.wp_heartbeat"),
            "26": (["y"], "mo.wp_delete_spam"),
            "27": (["off", "y"], "mo.wp_db_socket"),
            "28": (["256M", "y"], "mo.wp_memory_limit"),
            "29": ([], "mo.wp_base64_scan"),
            "30": (["on", "y"], "mo.wp_xmlrpc"),
            "31": (["y"], "mo.wp_reinstall_all"),
            "32": (["subdir", "y"], "mo.wp_multisite"),
            "33": (["wp2_", "y"], "mo.wp_change_prefix"),
        }
        cases["3"] = (["core-update", "y"], "op.wp_action")
        for code, (answers, target) in cases.items():
            with self.subTest(code=code):
                mod, fn = target.split(".")
                ctx = patch.object(getattr(cli, mod), fn, return_value="ok")
                with patch.object(cli, "_pick_site", return_value="demo.example"), ctx as f:
                    c = FakeConsole([code] + answers + ["", "00"])
                    cli.menu_wp(self.m, c)
                    self.assertTrue(f.called, f"item {code} did not call {target}")
                    print(f"wp item {code} ok")

    def test_vhost_and_ols(self):
        with patch.object(ex, "vhost_list", return_value=[]), patch.object(ex, "ols_test", return_value={"status": "OK"}):
            self.run_handler(cli.h_vhost_list, [])
            self.run_handler(cli.h_ols_test, [])
        with patch.object(cli, "_pick_site", return_value="demo.example"), patch.object(op, "create_vhost", return_value="/x") as f:
            self.run_handler(cli.h_vhost_create, ["y"]); f.assert_called_once()
        with patch.object(self.m, "register") as f:
            self.run_handler(cli.h_register, ["demo.example", "/home/demo/public_html", "demo"]); f.assert_called_once_with("demo.example", "/home/demo/public_html", "demo")

    def test_ssl(self):
        with patch.object(op, "cert", return_value="ok") as f:
            self.run_handler(cli.h_ssl_issue, ["demo.example", "a@b.co", "y"])
            self.assertEqual(f.call_args.args[2:], ("issue", "a@b.co"))
            self.run_handler(cli.h_ssl_manage, ["inspect", "demo.example"])
            self.run_handler(cli.h_ssl_manage, ["renew", "demo.example", "y"])
            self.assertEqual(f.call_args.args[2:], ("renew",))
        with patch.object(ex, "cert_list", return_value=[]):
            self.run_handler(cli.h_ssl_list, [])

    def test_db_handlers(self):
        with patch.object(op, "database", return_value="ok") as f:
            self.run_handler(cli.h_db_list, [""]); self.assertEqual(f.call_count, 2)
            self.run_handler(cli.h_db_create, ["", "my_db", "y"]); self.assertEqual(f.call_args.args[2:], ("create", "my_db"))
        with patch.object(cli, "_pick_site", return_value="demo.example"), patch.object(ex, "db_reset_password", return_value={"password": "x"}) as f:
            self.run_handler(cli.h_db_pass, ["y"]); f.assert_called_once()

    def test_backups(self):
        c = self.run_handler(cli.h_backups, [])
        self.assertTrue(c.out)
        with patch.object(cli, "_pick_site", return_value="demo.example"), patch.object(self.m, "backup", return_value="bid") as f:
            self.run_handler(cli.h_backup_files, ["y"]); self.assertEqual(f.call_args.args, ("demo.example", "files"))
            self.run_handler(cli.h_backup_db, ["y"]); self.assertEqual(f.call_args.args, ("demo.example", "db"))
        with patch.object(self.m, "restore_stage", return_value="/stage") as f:
            self.run_handler(cli.h_restore_stage, ["20260101T000000-abcd1234", "/stage"]); f.assert_called_once()

    def test_transfer_menu(self):
        cases = {
            "1": (["1", "20260101T000000-abcd1234", "/dest"], "rsync_copy"),
            "2": (["2", "20260101T000000-abcd1234", "host.example", "user", "/remote", "22"], "rsync_remote"),
            "3": (["3", "snapshots"], "restic"),
            "4": (["4", "abcdef12", "/stage"], "restic_restore"),
            "5": (["5", "20260101T000000-abcd1234", "host.example", "user", "/remote", "22"], "sftp_upload"),
        }
        for code, (answers, fn) in cases.items():
            with self.subTest(code=code), patch.object(cli.op, fn, return_value="ok") as f:
                c = FakeConsole(answers + ["", "0"])
                cli.menu_transfer(self.m, c)
                self.assertTrue(f.called, f"transfer {code} did not call {fn}")
                print(f"transfer item {code} ok")

    def test_service_and_logs(self):
        with patch.object(op, "service", return_value="active") as f:
            self.run_handler(cli.h_service_status, [])
            self.run_handler(cli.h_service, ["lsws", "restart", "y"]); f.assert_called_with(self.m, "lsws", "restart")
        with patch.object(op, "log", return_value="lines") as f:
            self.run_handler(cli.h_log_ols, ["ols-error", "10"]); f.assert_called_with("ols-error", 10)
        with patch.object(cli, "_pick_site", return_value="demo.example"), patch.object(ex, "site_log", return_value="lines") as f:
            self.run_handler(cli.h_log_site, ["error", "10"]); f.assert_called_with(self.m, "demo.example", "error", 10)
        with patch.object(ex, "journal", return_value="lines") as f:
            self.run_handler(cli.h_log_journal, ["lsws", "10"]); f.assert_called_with("lsws", 10)

    def test_diagnose_checkpoint_panel(self):
        with patch.object(ex, "diagnose", return_value=[]):
            self.run_handler(cli.h_diagnose, [])
        with patch.object(self.m, "checkpoint", return_value="cid"):
            c = self.run_handler(cli.h_checkpoint, ["create"]); self.assertIn("cid", str(c.out))
        with patch.object(self.m, "rollback", return_value="safety") as f:
            self.run_handler(cli.h_checkpoint, ["rollback", "y", "20260101T000000-abcd1234"]); f.assert_called_once()
        with patch.object(ex, "publish_panel", return_value="/root/bm-ols-panel.json"):
            self.run_handler(cli.h_panel, ["", "y"])

    def test_new_main_handlers(self):
        with patch.object(mo, "sites_check_all", return_value=[{"domain": "demo.example", "ok": True}]) as f:
            self.run_handler(cli.h_sites_check_all, ["y"]); f.assert_called_once()
        with patch.object(mo, "db_drop", return_value="ok") as f:
            self.run_handler(cli.h_db_drop, ["", "my_db", "y"])
            self.assertEqual(f.call_args.args[1:], ("/root/bm-db.cnf", "my_db"))
        with patch.object(mo, "db_users", return_value="u") as f:
            self.run_handler(cli.h_db_users, [""]); f.assert_called_once()
        with patch.object(mo, "db_optimize_all", return_value=[]) as f:
            self.run_handler(cli.h_db_opt_all, ["y"]); f.assert_called_once()
        with patch.object(mo, "db_repair_all", return_value=[]) as f:
            self.run_handler(cli.h_db_repair_all, ["y"]); f.assert_called_once()
        with patch.object(mo, "db_exec", return_value="OK") as f:
            self.run_handler(cli.h_db_exec, ["", "SELECT 1", "y"])
            self.assertEqual(f.call_args.args[1:], ("/root/bm-db.cnf", "SELECT 1"))
        with patch.object(mo, "delete_backup", return_value={}) as f:
            self.run_handler(cli.h_backup_delete, ["20260101T000000-abcd1234", "y"])
            self.assertEqual(f.call_args.args[1], "20260101T000000-abcd1234")
        with patch.object(mo, "truncate_log", return_value={}) as f:
            self.run_handler(cli.h_log_clear, ["ols-error", "y"]); f.assert_called_with("ols-error")
        with patch.object(cli, "_pick_site", return_value="demo.example"), patch.object(mo, "site_log_follow", return_value=None) as f:
            self.run_handler(cli.h_log_follow, ["access", "20"]); f.assert_called_with(self.m, "demo.example", "access", 20)

    def test_ssl_delete_expand_handlers(self):
        with patch.object(mo, "ssl_delete", return_value={}) as f:
            self.run_handler(cli.h_ssl_delete, ["demo.example", "y"]); f.assert_called_once()
        with patch.object(mo, "ssl_expand", return_value={}) as f:
            self.run_handler(cli.h_ssl_expand, ["demo.example", "a@b.co", "y"])
            self.assertEqual(f.call_args.args[1:], ("demo.example", "a@b.co"))

    def test_submenus(self):
        cases = [
            (cli.menu_domain, "1", ["www.demo.example", "y"], "mo.domain_alias_add"),
            (cli.menu_domain, "2", ["www.demo.example", "y"], "mo.domain_alias_remove"),
            (cli.menu_domain, "3", ["https://new.example", "y"], "sv.domain_redirect_set"),
            (cli.menu_domain, "4", ["y"], "sv.domain_redirect_remove"),
            (cli.menu_domain, "5", ["on", "y"], "sv.ssl_redirect"),
            (cli.menu_dbx, "1", ["demo_db", "demo_user", "pw", "", "y"], "mo.wp_db_connect"),
            (cli.menu_dbx, "2", ["on", "3", "15", "y"], "mo.db_optimize_schedule"),
            (cli.menu_dbx, "3", ["y", "y"], "mo.wp_db_wipe"),
            (cli.menu_dbx, "4", ["", "demo_db", "InnoDB", "y"], "mo.db_convert_engine"),
            (cli.menu_backx, "1", ["20260101T000000-abcd1234", "y"], "mo.restore_live_db"),
            (cli.menu_backx, "2", ["20260101T000000-abcd1234", "y"], "mo.restore_live_files"),
            (cli.menu_backx, "3", ["files", "on", "2", "0", "y"], "mo.backup_schedule"),
            (cli.menu_backx, "4", ["30", "", "y"], "mo.backup_prune"),
            (cli.menu_backx, "5", ["20260101T000000-abcd1234", "gdrive", "y"], "mo.rclone_upload"),
            (cli.menu_backx, "6", ["gdrive", "n", "n"], "mo.rclone_cloud_list"),
            (cli.menu_disk, "1", [], "sv.disk_info"),
            (cli.menu_disk, "2", ["y"], "sv.large_files"),
            (cli.menu_disk, "3", ["y"], "sv.server_large_dirs"),
            (cli.menu_disk, "4", [], "sv.large_files"),
            (cli.menu_disk, "5", [], "sv.site_large_dirs"),
            (cli.menu_res, "1", ["10"], "sv.top_snapshot"),
            (cli.menu_res, "2", [], "sv.bandwidth"),
            (cli.menu_res, "3", ["1.1.1.1"], "sv.ping_test"),
            (cli.menu_sec, "1", ["on", "y"], "sv.hotlink_set"),
            (cli.menu_sec, "2", ["google.com"], "sv.hotlink_bypass_add"),
            (cli.menu_sec, "3", ["on", "y"], "sv.ssl_redirect"),
            (cli.menu_sec, "4", ["y"], "sv.site_fix_perms"),
        ]
        for fn, code, answers, target in cases:
            with self.subTest(menu=fn.__name__, code=code):
                mod, name = target.split(".")
                with patch.object(getattr(cli, mod), name, return_value="ok") as f:
                    c = FakeConsole([code] + answers + ["", "0"])
                    fn(self.m, c)
                    self.assertTrue(f.called, f"{fn.__name__} item {code} did not call {target}")

    def test_phpx_menu(self):
        cases = [
            ("1", ["64M", "y"], "sv.php_set"),
            ("2", ["256M", "y"], "sv.php_set"),
            ("3", ["300", "y"], "sv.php_set"),
            ("4", ["120", "y"], "sv.php_set"),
            ("5", ["5000", "y"], "sv.php_set"),
            ("6", ["on", "y"], "sv.php_set"),
            ("7", ["on", "y"], "sv.php_jit"),
            ("8", ["exec,passthru", "y"], "sv.php_set"),
            ("9", ["redis", "y"], "sv.php_extension"),
            ("10", ["redis", "y"], "sv.php_extension"),
            ("11", ["y"], "sv.php_reset"),
        ]
        for code, answers, target in cases:
            with self.subTest(code=code):
                mod, name = target.split(".")
                with patch.object(sv, "php_get", return_value={"values": {}, "override": {}}), \
                     patch.object(getattr(cli, mod), name, return_value="ok") as f:
                    c = FakeConsole([code] + answers + ["", "0"])
                    cli.menu_phpx(self.m, c)
                    self.assertTrue(f.called, f"menu_phpx item {code} did not call {target}")

    def test_pick_site_by_index(self):
        with self.m.connect() as c:
            c.execute("INSERT INTO sites VALUES(?,?,?,?)", ("two.example", "/home/two/public_html", "demo", "2026-01-01"))
        c = FakeConsole(["2"])
        self.assertEqual(cli._pick_site(self.m, c), "two.example")
        c = FakeConsole(["0"])
        self.assertIsNone(cli._pick_site(self.m, c))


class RealConsole(Base):
    def test_plain_console_short_choice(self):
        out = io.StringIO()
        with patch("builtins.input", side_effect=["1", "", "0", ""]):
            with contextlib.redirect_stdout(out):
                c = cli.PlainConsole()
                with patch.dict(cli.MAIN_ACTIONS, {"01": lambda m, c: c.print("server-info-called")}):
                    cli._menu(self.m, c)
        txt = out.getvalue()
        self.assertIn("server-info-called", txt)

    def test_main_menu_via_argv(self):
        out = io.StringIO()
        state = str(Path(self.tmp.name) / "state")
        with patch.object(sys, "argv", ["tienpv", "--state", state, "menu"]), \
             patch.object(cli, "Manager", return_value=self.m), \
             patch.object(cli, "RichConsole", side_effect=ImportError), \
             patch("builtins.input", side_effect=["1", "", "0", ""]), \
             patch.object(ex, "server_info", return_value={"os": "sim"}):
            with contextlib.redirect_stdout(out):
                rc = cli.main()
        self.assertEqual(rc, 0)
        self.assertIn("MENU CHÍNH", out.getvalue())

    def test_main_tienpv_no_args_opens_menu(self):
        out = io.StringIO()
        state = str(Path(self.tmp.name) / "state")
        answers = iter(["0", ""])
        with patch.object(sys, "argv", ["tienpv", "--state", state]), \
             patch.object(cli, "Manager", return_value=self.m), \
             patch.object(cli, "RichConsole", side_effect=ImportError), \
             patch("builtins.input", side_effect=lambda *a: next(answers)):
            with contextlib.redirect_stdout(out):
                rc = cli.main()
        self.assertEqual(rc, 0)
        self.assertIn("MENU CHÍNH", out.getvalue())

    def test_installer_has_tienpv(self):
        text = (Path(__file__).resolve().parent.parent / "install.sh").read_text(encoding="utf-8")
        for needle in ("/usr/bin/tienpv", "/usr/local/bin/tienpv", "ln -sfn \"$prefix/launcher\" /usr/bin/tienpv"):
            self.assertIn(needle, text)
        self.assertIn("version=" + cli.__version__, text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
