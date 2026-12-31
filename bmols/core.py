"""Independent administration core. No upstream implementation imported."""
from __future__ import annotations
import contextlib, datetime as dt, fcntl, hashlib, json, os, pwd, re, secrets, shutil, sqlite3, stat, subprocess, tarfile, tempfile, time
from pathlib import Path

class BMError(RuntimeError): pass

def now(): return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
def key(): return dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S")+"-"+secrets.token_hex(4)
def sha(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024*1024), b""): h.update(chunk)
    return h.hexdigest()
def domain(value):
    value=value.lower().rstrip(".")
    if len(value)>253 or not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+",value):
        raise BMError("Tên miền ASCII không hợp lệ.")
    return value
def name(value):
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,31}",value): raise BMError("Tên DB/user không hợp lệ (tối đa 32 ký tự).")
    return value
def realdir(value):
    p=Path(value)
    if not p.is_absolute() or p.resolve()!=p or not p.is_dir(): raise BMError("Cần thư mục tuyệt đối, tồn tại, không qua symlink.")
    return p
def atomic(path, data, mode=0o600):
    path=Path(path)
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix=".bm-")
    try:
        os.fchmod(fd,mode)
        with os.fdopen(fd,"wb") as f: f.write(data); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
def run(argv, *, input=None, timeout=120, output=None, check=True, env=None, umask=None):
    kwargs={}
    if umask is not None: kwargs["preexec_fn"]=lambda: os.umask(umask)
    try:
        result=subprocess.run([str(x) for x in argv],input=input,stdout=output if output is not None else subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,env=env,check=False,**kwargs)
    except (OSError,subprocess.TimeoutExpired) as e: raise BMError(f"Không chạy được {argv[0]}: {e.__class__.__name__}") from e
    if check and result.returncode:
        err=(result.stderr or b"").decode("utf-8","replace").strip().splitlines()
        detail=(" Chi tiết: "+" | ".join(err[-3:])) if err else ""
        raise BMError(f"{Path(argv[0]).name} thất bại (exit {result.returncode}); kiểm tra trực tiếp dưới đúng tài khoản.{detail}")
    return result

def out(argv, **kw): return run(argv,**kw).stdout.decode("utf-8","replace").strip()
def exe(*names):
    for n in names:
        if os.path.isabs(n) and os.access(n,os.X_OK): return n
        if not os.path.isabs(n) and shutil.which(n): return shutil.which(n)
    raise BMError("Thiếu công cụ: "+", ".join(names))
def readtext(p, default=""):
    try: return Path(p).read_text(errors="replace").strip()
    except OSError: return default
def system():
    mem={}
    for line in readtext("/proc/meminfo").splitlines():
        a=line.split()
        if len(a)>1 and a[1].isdigit(): mem[a[0].rstrip(":")]=int(a[1])*1024
    limits=[]
    for p in ("/sys/fs/cgroup/memory.max","/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        v=readtext(p)
        if v.isdigit() and 0<int(v)<2**60: limits.append(int(v))
    host_total=mem.get("MemTotal",0)
    total=min([host_total]+limits) if host_total else (min(limits) if limits else 0)
    usage=None
    if limits:
        for p in ("/sys/fs/cgroup/memory.current","/sys/fs/cgroup/memory/memory.usage_in_bytes"):
            v=readtext(p)
            if v.isdigit(): usage=int(v); break
    if usage is None: usage=max(0,host_total-mem.get("MemAvailable",host_total))
    disk=shutil.disk_usage("/")
    try: virt=out(["systemd-detect-virt"],check=False,timeout=3)
    except BMError: virt="unknown"
    services={}
    for s in ("lsws","mariadb","sshd"):
        try: services[s]=out(["systemctl","is-active",s],check=False,timeout=3) or "unknown"
        except BMError: services[s]="unknown"
    versions={}
    for k,cmd in {"OLS":["/usr/local/lsws/bin/openlitespeed","-v"],"PHP":["/usr/local/lsws/lsphp83/bin/php","-v"],"MariaDB":["mariadb","--version"]}.items():
        try: versions[k]=out(cmd,check=False,timeout=5).splitlines()[0]
        except (BMError,IndexError): versions[k]="không phát hiện"
    return dict(time=now(),hostname=os.uname().nodename,os=readtext("/etc/os-release"),virtualization=virt,cpu=len(os.sched_getaffinity(0)),load=list(os.getloadavg()),ram_total=total,ram_used=min(usage,total),disk_total=disk.total,disk_used=disk.used,services=services,versions=versions)

class Manager:
    def __init__(self, root="/var/lib/bm-ols"):
        self.root=Path(root).absolute()
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        if self.root.resolve()!=self.root or self.root.stat().st_uid!=os.geteuid() or self.root.stat().st_mode & 0o077: raise BMError("State phải thuộc người chạy và chỉ owner truy cập.")
        for d in ("backups","checkpoints","drafts"): (self.root/d).mkdir(exist_ok=True,mode=0o700)
        self.db=self.root/"state.sqlite"
        with self.connect() as c:
            c.executescript("""CREATE TABLE IF NOT EXISTS sites(domain TEXT PRIMARY KEY,path TEXT NOT NULL UNIQUE,owner TEXT NOT NULL,created TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,at TEXT NOT NULL,action TEXT NOT NULL,target TEXT NOT NULL,result TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS backups(id TEXT PRIMARY KEY,domain TEXT NOT NULL,kind TEXT NOT NULL,path TEXT NOT NULL,sha256 TEXT NOT NULL,created TEXT NOT NULL);""")
        self.db.chmod(0o600)
    @contextlib.contextmanager
    def connect(self):
        c=sqlite3.connect(self.db,timeout=15); c.row_factory=sqlite3.Row
        try:
            with c: yield c
        finally: c.close()
    @contextlib.contextmanager
    def lock(self):
        with (self.root/"lock").open("a") as f:
            fcntl.flock(f,fcntl.LOCK_EX)
            yield
    def event(self,a,t,r="ok"):
        with self.connect() as c: c.execute("INSERT INTO events(at,action,target,result) VALUES(?,?,?,?)",(now(),a,t,r))
    def rows(self,table):
        if table not in ("sites","events","backups"): raise BMError("Bảng không hợp lệ.")
        with self.connect() as c:
            order="id DESC LIMIT 50" if table=="events" else "created DESC"
            return [dict(x) for x in c.execute(f"SELECT * FROM {table} ORDER BY {order}")]
    def register(self,d,p,owner):
        d=domain(d); p=realdir(p)
        try: u=pwd.getpwnam(owner)
        except KeyError: raise BMError("Tài khoản Linux không tồn tại.")
        if u.pw_uid<1000 or p.stat().st_uid!=u.pw_uid or not any(p.is_relative_to(Path(x)) and p!=Path(x) for x in ("/home","/var/www","/srv/www","/usr/local/lsws")):
            raise BMError("Docroot phải thuộc user site (UID >=1000), dưới /home, /srv/www, /var/www hoặc /usr/local/lsws.")
        with self.lock(),self.connect() as c:
            c.execute("INSERT INTO sites VALUES(?,?,?,?)",(d,str(p),owner,now()))
        self.event("register",d)
    def site(self,d):
        with self.connect() as c: s=c.execute("SELECT * FROM sites WHERE domain=?",(domain(d),)).fetchone()
        if not s: raise BMError("Site chưa đăng ký.")
        s=dict(s); p=realdir(s["path"])
        if p.stat().st_uid!=pwd.getpwnam(s["owner"]).pw_uid: raise BMError("Owner đã đổi.")
        return s
    def unregister(self,d):
        self.site(d)
        with self.lock(),self.connect() as c: c.execute("DELETE FROM sites WHERE domain=?",(domain(d),))
        self.event("unregister",d)
    def adopt(self):
        root=Path("/usr/local/lsws")
        return {"mode":"read-only","ols_config":(root/"conf/httpd_config.conf").is_file(),"php83":(root/"lsphp83/bin/php").is_file(),"vhost_configs":[str(p) for p in sorted((root/"conf/vhosts").glob("*/vhconf.conf"))],"system":system()}
    def wp(self,d,args,*,input=None,timeout=900):
        s=self.site(d)
        if os.geteuid()!=0: raise BMError("WP operations require root manager; execution drops to site owner.")
        binary=exe("/usr/local/bin/wp","/usr/bin/wp")
        php=exe("/usr/local/lsws/lsphp83/bin/php","/usr/bin/php")
        # Never execute a site-controlled PHP or executable as root.
        for b in (binary,php):
            bp=Path(b).resolve()
            if bp.stat().st_uid!=0 or bp.stat().st_mode & 0o022 or any(q.stat().st_uid!=0 or q.stat().st_mode & 0o022 for q in bp.parents):
                raise BMError("WP/PHP executable or parent not trusted.")
        home=pwd.getpwnam(s["owner"]).pw_dir
        return out([exe("/usr/sbin/runuser","/usr/bin/runuser"),"-u",s["owner"],"--",php,binary,"--path="+s["path"],*([] if args[0]=="litespeed-purge" else ["--skip-plugins","--skip-themes"]),*args],input=input,timeout=timeout,
                   env={"PATH":"/usr/local/bin:/usr/bin:/bin","LANG":"C.UTF-8","HOME":home},umask=0o022)
    def backup(self,d,kind):
        s=self.site(d); bid=key(); target=self.root/"backups"/(bid+(".tar.gz" if kind=="files" else ".sql"))
        tmp=target.with_suffix(".partial")
        with self.lock():
            try:
                if kind=="files":
                    # GNU tar under the site UID: no root read of files controlled by site owner.
                    if os.geteuid()!=0: raise BMError("Backup website yêu cầu root manager.")
                    with tmp.open("xb") as f:
                        run([exe("/usr/sbin/runuser","/usr/bin/runuser"),"-u",s["owner"],"--",exe("/usr/bin/tar"),"--one-file-system","-czf","-","-C",s["path"],"."],output=f,timeout=7200)
                elif kind=="db":
                    # export to stdout under owner; no root use of site DB credentials
                    s=self.site(d)
                    if os.geteuid()!=0: raise BMError("Backup DB yêu cầu root.")
                    binary=exe("/usr/local/bin/wp","/usr/bin/wp"); php=exe("/usr/local/lsws/lsphp83/bin/php","/usr/bin/php")
                    for b in (binary,php):
                        bp=Path(b).resolve()
                        if any(q.stat().st_uid!=0 or q.stat().st_mode & 0o022 for q in (bp,*bp.parents)): raise BMError("Executable không tin cậy.")
                    with tmp.open("xb") as f: run([exe("/usr/sbin/runuser","/usr/bin/runuser"),"-u",s["owner"],"--",php,binary,"--path="+s["path"],"--skip-plugins","--skip-themes","db","export","-","--single-transaction","--quick"],output=f,timeout=7200,env={"PATH":"/usr/local/bin:/usr/bin:/bin","LANG":"C.UTF-8"},umask=0o022)
                else: raise BMError("Loại backup không hợp lệ.")
                if tmp.stat().st_size==0: raise BMError("Backup rỗng.")
                tmp.chmod(0o600); checksum=sha(tmp); os.replace(tmp,target)
                with self.connect() as c: c.execute("INSERT INTO backups VALUES(?,?,?,?,?,?)",(bid,s["domain"],kind,str(target),checksum,now()))
            finally: tmp.unlink(missing_ok=True)
        self.event("backup-"+kind,d); return bid
    def restore_stage(self,bid,destination):
        with self.connect() as c: b=c.execute("SELECT * FROM backups WHERE id=?",(bid,)).fetchone()
        if not b: raise BMError("Không có backup.")
        p=Path(b["path"])
        if p.parent!=self.root/"backups" or p.is_symlink() or sha(p)!=b["sha256"]: raise BMError("Checksum không khớp.")
        dest=Path(destination)
        if not dest.is_absolute() or dest.parent.resolve()!=dest.parent or dest.exists(): raise BMError("Đích phải tuyệt đối, chưa tồn tại, parent không symlink.")
        if dest.parent.stat().st_uid!=os.geteuid() or dest.parent.stat().st_mode & 0o022: raise BMError("Parent của staging không an toàn.")
        dest.mkdir(mode=0o700)
        try:
            if b["kind"]=="files":
                with tarfile.open(p) as t:
                    base=dest.resolve()
                    for m in t.getmembers():
                        mp=Path(m.name)
                        if mp.is_absolute() or ".." in mp.parts or not (m.isfile() or m.isdir()) or not (base/mp).resolve().is_relative_to(base):
                            raise BMError("Backup chứa đường dẫn không an toàn.")
                    try: t.extractall(dest,filter="data")
                    except TypeError: t.extractall(dest)
            else: shutil.copyfile(p,dest/"database.sql"); (dest/"database.sql").chmod(0o600)
        except Exception:
            shutil.rmtree(dest); raise
        self.event("restore-stage",bid); return str(dest)
    def checkpoint(self):
        cid=key(); dest=self.root/"checkpoints"/cid; dest.mkdir(mode=0o700)
        with self.lock():
            with self.connect() as src, sqlite3.connect(dest/"state.sqlite") as target: src.backup(target)
            (dest/"state.sqlite").chmod(0o600)
            atomic(dest/"manifest.json",json.dumps({"created":now(),"sha256":sha(dest/"state.sqlite"),"scope":"manager registry only"}).encode())
        self.event("checkpoint",cid); return cid
    def rollback(self,cid):
        if not re.fullmatch(r"\d{8}T\d{6}-[a-f0-9]{8}",cid): raise BMError("Checkpoint ID không hợp lệ.")
        p=self.root/"checkpoints"/cid
        m=json.loads((p/"manifest.json").read_text())
        if sha(p/"state.sqlite")!=m["sha256"]: raise BMError("Checkpoint hỏng.")
        safety=self.checkpoint()
        # Registry only; retain audit events and backup index.
        with self.lock(),sqlite3.connect(p/"state.sqlite") as src,self.connect() as dst:
            dst.execute("DELETE FROM sites")
            dst.executemany("INSERT INTO sites VALUES(?,?,?,?)",src.execute("SELECT * FROM sites").fetchall())
        self.event("rollback-registry",cid); return safety
    def snapshot(self):
        # No user, path, credential or log detail in panel snapshot.
        data=system()
        data.pop("os",None)
        data["sites"]=[{"domain":s["domain"],"created":s["created"]} for s in self.rows("sites")]
        data["backups"]=[{k:b[k] for k in ("id","domain","kind","created")} for b in self.rows("backups")]
        data["events"]=[{k:e[k] for k in ("at","action","result")} for e in self.rows("events")[:12]]
        return data
