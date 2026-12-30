import hashlib,io,json,os,pwd,sqlite3,tarfile,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from bmols.core import Manager,BMError,domain,name,sha,atomic,run,system
from bmols import operations as op

class Core(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.base=Path(self.temp.name); self.m=Manager(self.base/"state")
        own=pwd.getpwuid(os.getuid());self.owner=own.pw_name
        # Test registry below a permitted path, when writable.
        self.site_tmp=None
        if os.getuid()>=1000 and os.access(own.pw_dir,os.W_OK) and Path(own.pw_dir).is_relative_to("/home"):
            self.site_tmp=tempfile.TemporaryDirectory(dir=own.pw_dir)
            self.site_path=Path(self.site_tmp.name)
    def tearDown(self):
        if self.site_tmp:self.site_tmp.cleanup()
        self.temp.cleanup()
    def register(self):
        if not self.site_tmp:self.skipTest("No non-root /home path available")
        self.m.register("demo.example",self.site_path,self.owner)
    def fake_backup(self,unsafe=False):
        p=self.m.root/"backups"/"example.tar.gz"
        with tarfile.open(p,"w:gz") as t:
            info=tarfile.TarInfo("../evil" if unsafe else "index.php");content=b"hello";info.size=len(content);t.addfile(info,io.BytesIO(content))
        with self.m.connect() as c:c.execute("INSERT INTO backups VALUES(?,?,?,?,?,?)",("abc","demo.example","files",str(p),sha(p),"2026"))
        return p
    def test_domain(self):
        self.assertEqual(domain("Demo.Example."),"demo.example")
        for x in ("", "-ab.com","localhost","x..com","a.com;id","a.com/..","a.com\n"): 
            with self.assertRaises(BMError):domain(x)
    def test_db_name(self):
        self.assertEqual(name("abc_01"),"abc_01")
        for x in ("a b","a;drop","1a","a"*33):
            with self.assertRaises(BMError):name(x)
    def test_register_unregister(self):
        self.register();self.assertEqual(self.m.site("DEMO.EXAMPLE")["owner"],self.owner)
        with self.assertRaises(sqlite3.IntegrityError):self.register()
        self.m.unregister("demo.example");self.assertTrue(self.site_path.exists())
    def test_registry_refuses_non_site_path(self):
        with self.assertRaises(BMError):self.m.register("demo.example",self.base,self.owner)
    def test_registry_refuses_symlink(self):
        p=self.base/"alias";p.symlink_to(self.base)
        with self.assertRaises(BMError):self.m.register("demo.example",p,self.owner)
    def test_checkpoint_rollback(self):
        self.register();cid=self.m.checkpoint();self.m.unregister("demo.example")
        safety=self.m.rollback(cid)
        self.assertEqual(len(self.m.rows("sites")),1);self.assertTrue((self.m.root/"checkpoints"/safety).is_dir())
        self.assertGreaterEqual(len(self.m.rows("events")),4)
    def test_checkpoint_tamper(self):
        cid=self.m.checkpoint();p=self.m.root/"checkpoints"/cid/"state.sqlite";p.write_bytes(b"bad")
        with self.assertRaises(BMError):self.m.rollback(cid)
    def test_stage_restore_real_archive(self):
        self.fake_backup();dest=self.base/"new"
        self.m.restore_stage("abc",dest);self.assertEqual((dest/"index.php").read_bytes(),b"hello")
    def test_restore_reject_traversal(self):
        self.fake_backup(True);dest=self.base/"new"
        with self.assertRaises(tarfile.FilterError):self.m.restore_stage("abc",dest)
        self.assertFalse(dest.exists());self.assertFalse((self.base/"evil").exists())
    def test_restore_reject_tamper(self):
        p=self.fake_backup();p.write_bytes(b"changed")
        with self.assertRaises(BMError):self.m.restore_stage("abc",self.base/"new")
    def test_restore_no_overwrite(self):
        self.fake_backup()
        with self.assertRaises(BMError):self.m.restore_stage("abc",self.base)
    def test_snapshot_no_private_metadata(self):
        self.register();d=self.m.snapshot()
        self.assertEqual(d["sites"][0]["domain"],"demo.example")
        self.assertNotIn("path",d["sites"][0]);self.assertNotIn("owner",d["sites"][0])
    def test_vhost_draft(self):
        self.register();p=Path(op.vhost_draft(self.m,"demo.example"))
        self.assertIn("not active",p.read_text());self.assertIn(str(self.site_path),p.read_text())
    def test_real_subprocess(self):
        self.assertEqual(run(["/bin/echo","abc"]).stdout,b"abc\n")
        with self.assertRaises(BMError):run(["/bin/false"])
    def test_status_real(self):
        s=system();self.assertGreater(s["cpu"],0);self.assertGreater(s["disk_total"],0)
    def test_adopt_readonly(self):
        before=self.m.rows("sites");a=self.m.adopt();self.assertEqual(a["mode"],"read-only");self.assertEqual(before,self.m.rows("sites"))
    def test_wp_confirmation(self):
        with self.assertRaises(BMError):op.wp_action(self.m,"demo.example","core-update")
    def test_wp_dispatch_mock(self):
        with patch.object(self.m,"wp",return_value="ok") as f:
            op.wp_action(self.m,"demo.example","core-update",True)
            f.assert_called_once_with("demo.example",["core","update"],timeout=7200)
    def test_wp_search_preview_mock(self):
        with patch.object(self.m,"wp",return_value="ok") as f:
            op.wp_search(self.m,"demo.example","old","new");self.assertIn("--dry-run",f.call_args.args[1])
    def test_remote_reject_injection(self):
        self.fake_backup()
        with self.assertRaises(BMError):op.sftp_upload(self.m,"abc","a;id","user","/safe")
        with self.assertRaises(BMError):op.rsync_remote(self.m,"abc","host","user","/a;id")
    def test_sftp_argv_mock(self):
        self.fake_backup()
        with patch.object(op,"exe",return_value="/usr/bin/sftp"),patch.object(op,"out",return_value="ok") as f:
            op.sftp_upload(self.m,"abc","host.example","backup","/archives")
            self.assertIn("-oStrictHostKeyChecking=yes",f.call_args.args[0]);self.assertIn(b"rename",f.call_args.kwargs["input"])
    def test_rsync_remote_mock(self):
        self.fake_backup()
        with patch.object(op,"exe",return_value="/usr/bin/rsync"),patch.object(op,"out",return_value="ok") as f:
            op.rsync_remote(self.m,"abc","host.example","backup","/archives")
            self.assertIn("--ignore-existing",f.call_args.args[0]);self.assertNotIn("--delete",f.call_args.args[0])
    def test_restic_credentials_permissions(self):
        password=self.base/"pw";password.write_text("not-a-real-secret");password.chmod(0o644)
        with patch.dict(os.environ,{"RESTIC_REPOSITORY":"test","RESTIC_PASSWORD_FILE":str(password)}):
            with self.assertRaises(BMError):op.restic(self.m,"snapshots")
    def test_db_credentials_permissions(self):
        p=self.base/"config";p.write_text("[client]");p.chmod(0o644)
        with self.assertRaises(BMError):op.database(self.m,str(p),"list")
    def test_db_system_protection(self):
        with self.assertRaises(BMError):op.database(self.m,"/nonexistent","create","mysql")
    def test_atomic(self):
        p=self.base/"output";atomic(p,b"one");atomic(p,b"two");self.assertEqual(p.read_bytes(),b"two");self.assertEqual(p.stat().st_mode&0o777,0o600)

class API(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        from bmols.api import create_app
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/"snap.json";self.path.write_text('{"sites":[],"services":{}}')
        self.token="x"*40;self.client=TestClient(create_app(self.path,self.token))
    def tearDown(self):self.client.close();self.tmp.cleanup()
    def test_auth(self):
        self.assertEqual(self.client.get("/api/status").status_code,401)
        self.assertEqual(self.client.get("/api/status",headers={"Authorization":"Bearer wrong"}).status_code,401)
    def test_snapshot(self):
        r=self.client.get("/api/status",headers={"Authorization":"Bearer "+self.token});self.assertEqual(r.status_code,200);self.assertEqual(r.json()["sites"],[]);self.assertEqual(r.headers["cache-control"],"no-store")
    def test_read_only(self):
        self.assertEqual(self.client.post("/api/status").status_code,405)
    def test_no_snapshot(self):
        self.path.unlink();self.assertEqual(self.client.get("/api/status",headers={"Authorization":"Bearer "+self.token}).status_code,503)
    def test_no_openapi(self):
        self.assertEqual(self.client.get("/openapi.json").status_code,404)
if __name__=="__main__":unittest.main()
