"""Explicitly scoped system adapters. Commands use argv, never shell=True."""
from .core import *
import getpass

WP_READ={
 "version": ["core","version"], "check": ["core","verify-checksums"], "plugins":["plugin","list"], "themes":["theme","list"],
 "db-size":["db","size","--size_format=mb"],"cron-list":["cron","event","list"],"cache-status":["plugin","status","litespeed-cache"],
 "home":["option","get","home"],"siteurl":["option","get","siteurl"],"autoload":["option","list","--autoload=on","--format=count"],
}
WP_WRITE={
 "core-update":["core","update"],"plugins-update":["plugin","update","--all"],"themes-update":["theme","update","--all"],
 "db-update":["core","update-db"],"rewrite":["rewrite","flush"],"maintenance-on":["maintenance-mode","activate"],
 "maintenance-off":["maintenance-mode","deactivate"],"transients":["transient","delete","--all"],"salt":["config","shuffle-salts"],
 "debug-on":["config","set","WP_DEBUG","true","--raw"],"debug-off":["config","set","WP_DEBUG","false","--raw"],
 "file-edit-off":["config","set","DISALLOW_FILE_EDIT","true","--raw"],"file-edit-on":["config","set","DISALLOW_FILE_EDIT","false","--raw"],
 "cron-off":["config","set","DISABLE_WP_CRON","true","--raw"],"cron-on":["config","set","DISABLE_WP_CRON","false","--raw"],
 "object-cache-flush":["cache","flush"],"lscache-on":["plugin","activate","litespeed-cache"],"lscache-purge":["litespeed-purge","all"],
 "db-optimize":["db","optimize"],"db-repair":["db","repair"],"download":["core","download"],
 "thumbnail":["media","regenerate","--yes"],
}
def wp_action(m,d,action,confirm=False):
    if action in WP_READ: return m.wp(d,WP_READ[action])
    if not confirm or action not in WP_WRITE: raise BMError("Thao tác thay đổi cần --yes; hoặc lệnh chưa hỗ trợ.")
    if action=="lscache-purge":
        try: m.wp(d,["plugin","is-active","litespeed-cache"])
        except BMError: raise BMError("Plugin litespeed-cache chưa cài hoặc chưa bật; không thể purge LSCache.")
    with m.lock(): result=m.wp(d,WP_WRITE[action],timeout=7200)
    m.event("wp-"+action,d); return result

def wp_install(m,d,email,user,title):
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email) or not re.fullmatch(r"[A-Za-z0-9_.-]{3,40}",user): raise BMError("Email / username không hợp lệ.")
    s=m.site(d); p=Path(s["path"])
    if not (p/"wp-config.php").is_file(): raise BMError("Tạo wp-config.php với DB riêng trước; không tự dùng root DB.")
    pw=getpass.getpass("Mật khẩu WP admin (>=16 ký tự): ")
    if len(pw)<16 or "\n" in pw: raise BMError("Mật khẩu quá ngắn.")
    with m.lock():
        result=m.wp(d,["core","install","--url=https://"+d,"--title="+title,"--admin_user="+user,"--admin_email="+email,"--skip-email","--prompt=admin_password"],input=(pw+"\n").encode())
    m.event("wp-install",d); return result

def wp_search(m,d,old,new,apply=False):
    if not old or old.startswith("-") or new.startswith("-"): raise BMError("Chuỗi không hợp lệ.")
    args=["search-replace",old,new,"--precise","--skip-columns=guid"]
    if not apply: args.append("--dry-run")
    result=m.wp(d,args)
    m.event("wp-search-apply" if apply else "wp-search-preview",d); return result

def vhost_draft(m,d):
    s=m.site(d); p=s["path"]
    if not re.fullmatch(r"/[A-Za-z0-9_./-]+",p): raise BMError("Đường dẫn không phù hợp cú pháp OLS.")
    draft=m.root/"drafts"/(d+".conf")
    atomic(draft, f"""# BM-OLS draft: review manually, not active
docRoot                   {p}/
vhDomain                  {d}
enableGzip                1
index {{
  useServer               0
  indexFiles              index.php, index.html
}}
rewrite {{
  enable                  1
  autoLoadHtaccess        1
}}
# Configure LSAPI/suEXEC under {s['owner']} and map listeners manually.
""".encode())
    m.event("vhost-draft",d); return str(draft)

def service(m,s,action):
    if s not in ("lsws","mariadb") or action not in ("start","stop","restart","status"): raise BMError("Service/action không được phép.")
    if action=="restart" and s=="lsws":
        t=run([exe("/usr/local/lsws/bin/openlitespeed"),"-t"],check=False,timeout=60)
        txt=((t.stdout or b"")+(t.stderr or b"")).decode("utf-8","replace")
        if t.returncode not in (0,1) or "[ERROR]" in txt: raise BMError("Cấu hình OLS không hợp lệ: "+txt[-700:])
    r=out(["systemctl",action,s],check=action!="status",timeout=90)
    m.event("service-"+action,s); return r

def log(which,lines=100):
    logs={"ols-error":"/usr/local/lsws/logs/error.log","ols-access":"/usr/local/lsws/logs/access.log"}
    if which not in logs or not 1<=lines<=1000: raise BMError("Log không hợp lệ.")
    return out([exe("/usr/bin/tail"),"-n",str(lines),"--",logs[which]])

def db_cmd(defaults,argv,input=None):
    p=Path(defaults)
    if not p.is_absolute() or p.resolve()!=p or not p.is_file() or p.stat().st_uid!=os.geteuid() or p.stat().st_mode & 0o077:
        raise BMError("File client phải absolute, không symlink, thuộc admin, mode 600.")
    return out([exe("mariadb","mysql"),"--defaults-file="+str(p),"--batch","--raw",*argv],input=input,timeout=300)
def database(m,defaults,action,db=None):
    if action=="list": return db_cmd(defaults,["-e","SHOW DATABASES"])
    if action=="sizes": return db_cmd(defaults,["-e","SELECT table_schema,ROUND(SUM(data_length+index_length)/1024/1024,2) AS MiB FROM information_schema.tables GROUP BY table_schema"])
    n=name(db or "")
    if n.lower() in ("mysql","sys","information_schema","performance_schema"): raise BMError("Không thao tác DB hệ thống.")
    if action=="create":
        result=db_cmd(defaults,[],input=f"CREATE DATABASE `{n}` CHARACTER SET utf8mb4;\n".encode())
    else: raise BMError("Hành động DB không hỗ trợ.")
    m.event("db-"+action,n); return result

def cert(m,d,action,email=None):
    d=domain(d)
    if action=="inspect":
        p=Path("/etc/letsencrypt/live")/d/"fullchain.pem"
        return out([exe("openssl"),"x509","-in",str(p),"-noout","-subject","-issuer","-dates"])
    s=m.site(d)
    if action=="issue":
        if not email or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email): raise BMError("Email không hợp lệ.")
        args=["certonly","--webroot","-w",s["path"],"-d",d,"--cert-name",d,"--non-interactive","--agree-tos","-m",email]
    elif action=="renew-test": args=["renew","--cert-name",d,"--dry-run"]
    elif action=="renew": args=["renew","--cert-name",d]
    else: raise BMError("SSL action không hợp lệ.")
    result=out([exe("certbot"),*args],timeout=1800)
    m.event("ssl-"+action,d); return result

def trusted_backup(m,bid):
    with m.connect() as c: b=c.execute("SELECT * FROM backups WHERE id=?",(bid,)).fetchone()
    if not b: raise BMError("Backup không tồn tại.")
    p=Path(b["path"])
    if p.parent!=m.root/"backups" or p.is_symlink() or sha(p)!=b["sha256"]: raise BMError("Backup SHA256 không khớp.")
    return p

def rsync_copy(m,bid,destination):
    p=trusted_backup(m,bid); dest=realdir(destination)
    if dest.stat().st_uid!=os.geteuid() or dest.stat().st_mode & 0o022 or dest==p.parent or dest.is_relative_to(m.root): raise BMError("Đích phải riêng tư, thuộc admin, ngoài state.")
    if (dest/p.name).exists(): raise BMError("Không ghi đè file.")
    result=out([exe("rsync"),"-a","--ignore-existing","--",str(p),str(dest)+"/"],timeout=7200)
    if sha(dest/p.name)!=sha(p): raise BMError("Rsync checksum không khớp.")
    m.event("rsync",bid); return result

def ssh_target(host,user):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}",host) or not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}",user): raise BMError("Host/user SSH không hợp lệ.")
    return user+"@"+host

def sftp_upload(m,bid,host,user,remote,port=22):
    p=trusted_backup(m,bid); target=ssh_target(host,user)
    if not (1<=port<=65535) or not re.fullmatch(r"/[A-Za-z0-9_./-]+",remote) or ".." in Path(remote).parts or ".." in str(p) or not re.fullmatch(r"/[A-Za-z0-9_./-]+",str(p)):
        raise BMError("Remote path/port không hợp lệ.")
    # Unique temp remote filename, then rename. Remote verification is manual.
    final=remote.rstrip("/")+"/"+p.name; temp=final+".partial-"+secrets.token_hex(4)
    script=f"put {p} {temp}\nrename {temp} {final}\n"
    result=out([exe("sftp"),"-oBatchMode=yes","-oStrictHostKeyChecking=yes","-P",str(port),"-b","-",target],input=script.encode(),timeout=7200)
    m.event("sftp-upload",bid); return result

def restic(m,action,bid=None):
    # RESTIC_REPOSITORY and RESTIC_PASSWORD_FILE configured by admin; no secrets stored by BM.
    repo=os.environ.get("RESTIC_REPOSITORY","")
    pw=os.environ.get("RESTIC_PASSWORD_FILE","")
    if not repo or not pw: raise BMError("Cần RESTIC_REPOSITORY và RESTIC_PASSWORD_FILE.")
    p=Path(pw)
    if not p.is_absolute() or p.resolve()!=p or not p.is_file() or p.stat().st_uid!=os.geteuid() or p.stat().st_mode & 0o077: raise BMError("RESTIC_PASSWORD_FILE phải riêng tư.")
    if action=="backup": args=["backup","--",str(trusted_backup(m,bid))]
    elif action in ("snapshots","check","init"): args=[action]
    else: raise BMError("Restic action không hỗ trợ.")
    result=out([exe("restic"),*args],timeout=7200)
    m.event("restic-"+action,"repository"); return result

def rsync_remote(m,bid,host,user,remote,port=22):
    p=trusted_backup(m,bid); target=ssh_target(host,user)
    if not 1<=port<=65535 or not re.fullmatch(r"/[A-Za-z0-9_./-]+",remote) or ".." in Path(remote).parts:raise BMError("Remote path/port không hợp lệ.")
    result=out([exe("rsync"),"-a","--ignore-existing","-e",f"ssh -oBatchMode=yes -oStrictHostKeyChecking=yes -p {port}","--",str(p),target+":"+remote.rstrip("/")+"/"],timeout=7200)
    m.event("rsync-remote",bid);return result

def restic_restore(m,snapshot,destination):
    if not re.fullmatch(r"[a-f0-9]{8,64}",snapshot):raise BMError("Snapshot ID không hợp lệ.")
    if not os.environ.get("RESTIC_REPOSITORY") or not os.environ.get("RESTIC_PASSWORD_FILE"):raise BMError("Cần thiết lập RESTIC_*.")
    pw=Path(os.environ["RESTIC_PASSWORD_FILE"])
    if not pw.is_absolute() or pw.resolve()!=pw or not pw.is_file() or pw.stat().st_uid!=os.geteuid() or pw.stat().st_mode & 0o077:raise BMError("Password file không an toàn.")
    dest=Path(destination)
    if not dest.is_absolute() or dest.exists() or dest.parent.resolve()!=dest.parent or dest.parent.stat().st_uid!=os.geteuid() or dest.parent.stat().st_mode & 0o022:raise BMError("Đích staging không an toàn.")
    dest.mkdir(mode=0o700)
    # Failed restore remains staged for inspection; never writes to a live site.
    result=out([exe("restic"),"restore",snapshot,"--target",str(dest)],timeout=7200)
    m.event("restic-restore-stage",snapshot); return result

# --- One-step site and WordPress provisioning ---------------------------------
import grp

def _site_slug(d):
    s=re.sub(r"[^a-z0-9]","",d.split(".")[0].lower())
    if not s:s="site"
    if not s[0].isalpha():s="wp"+s
    return s[:18]

def _account(m,d,owner=None):
    if owner:
        try:u=pwd.getpwnam(owner)
        except KeyError:raise BMError("Tài khoản Linux không tồn tại: "+owner)
        if u.pw_uid<1000:raise BMError("Tài khoản Linux phải có UID >= 1000.")
        return u
    with m.connect() as c:row=c.execute("SELECT owner FROM sites WHERE domain=?",(domain(d),)).fetchone()
    if row:
        try:u=pwd.getpwnam(row["owner"])
        except KeyError:raise BMError("Tài khoản Linux của site đã đăng ký không tồn tại: "+row["owner"])
        if u.pw_uid<1000:raise BMError("Tài khoản Linux phải có UID >= 1000.")
        return u
    base=_site_slug(d); cand=base; i=1
    with m.connect() as c:used={r["path"] for r in c.execute("SELECT path FROM sites")}
    home="/home/"+d
    while True:
        try:
            u=pwd.getpwnam(cand)
            if u.pw_uid>=1000 and Path(u.pw_dir)==Path(home) and str(Path(u.pw_dir)/"public_html") not in used:return u
        except KeyError:break
        i+=1; cand=(base+str(i))[:32]
    if Path(home).exists():raise BMError("Thư mục home đã tồn tại: "+home)
    run([exe("useradd","/usr/sbin/useradd"),"-m","-s","/sbin/nologin","-d",home,cand])
    try: os.chmod(home,0o711)
    except OSError: pass
    u=pwd.getpwnam(cand)
    if u.pw_uid<1000:raise BMError("UID tài khoản mới không hợp lệ.")
    return u

def _prepare_docroot(m,d,u,path=None):
    if path:
        p=Path(path)
        if not p.is_absolute() or p.resolve()!=p.absolute():raise BMError("Docroot phải tuyệt đối, không qua symlink.")
    else:
        p=Path(u.pw_dir)/"public_html"
        allowed=any(p.is_relative_to(Path(x)) and p!=Path(x) for x in ("/home","/var/www","/srv/www","/usr/local/lsws"))
        if not allowed:p=Path("/var/www")/d/"public_html"
    p.mkdir(parents=True,exist_ok=True,mode=0o755)
    if p.resolve()!=p.absolute() or not p.is_dir():raise BMError("Docroot không hợp lệ.")
    os.chown(p,u.pw_uid,u.pw_gid);os.chmod(p,0o755)
    home=Path(u.pw_dir)
    if p.is_relative_to(home) and home.is_dir():
        try: os.chmod(home,0o711)
        except OSError: pass
    parent=p.parent
    if str(parent).startswith("/var/www/"):
        os.chown(parent,u.pw_uid,u.pw_gid)
    return p

def _ensure_registered(m,d,u,docroot):
    with m.connect() as c:row=c.execute("SELECT * FROM sites WHERE domain=?",(d,)).fetchone()
    if row:
        if Path(row["path"])!=docroot or row["owner"]!=u.pw_name:
            raise BMError("Domain đã đăng ký với docroot/owner khác.")
        return dict(row)
    m.register(d,docroot,u.pw_name);return m.site(d)

def _db_name(d):
    base=re.sub(r"[^a-z0-9]+","_",d.split(".")[0].lower()).strip("_") or "site"
    suffix=hashlib.sha256(d.encode()).hexdigest()[:4]
    return "wp_"+base[:24]+"_"+suffix

def _read_wp_config(path):
    text=Path(path).read_text(errors="replace")
    def get(k):
        m=re.search(r"define\(\s*['\"]"+k+r"['\"]\s*,\s*['\"]([^'\"]*)['\"]\s*\)",text)
        return m.group(1) if m else None
    return get("DB_NAME"),get("DB_USER"),get("DB_PASSWORD")

def create_wp_db(m,d,defaults="/root/bm-db.cnf"):
    if os.geteuid()!=0:raise BMError("Tạo database yêu cầu root.")
    n=name(_db_name(d));pw=secrets.token_urlsafe(24)
    sql=(f"CREATE DATABASE IF NOT EXISTS `{n}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;\n"
         f"CREATE USER IF NOT EXISTS '{n}'@'localhost' IDENTIFIED BY '{pw}';\n"
         f"ALTER USER '{n}'@'localhost' IDENTIFIED BY '{pw}';\n"
         f"GRANT ALL PRIVILEGES ON `{n}`.* TO '{n}'@'localhost';\nFLUSH PRIVILEGES;\n")
    db_cmd(defaults,[],input=sql.encode())
    m.event("db-create",n)
    return {"database":n,"user":n,"password":pw,"host":"localhost"}

def _parse_listeners(lines):
    blocks=[]
    for i,l in enumerate(lines):
        mm=re.match(r"^\s*listener\s+(\S+)\s*\{",l,re.I)
        if mm:
            depth=0;end=None
            for j in range(i,len(lines)):
                depth+=lines[j].count("{")-lines[j].count("}")
                if depth<=0:end=j;break
            if end is None:continue
            body="".join(lines[i:end+1])
            am=re.search(r"(?mi)^\s*address\s+(\S+)",body)
            sm=re.search(r"(?mi)^\s*secure\s+(\S+)",body)
            port=None
            if am:
                pm=re.search(r":(\d+)\s*$",am.group(1))
                if pm:port=int(pm.group(1))
            blocks.append({"name":mm.group(1),"start":i,"end":end,"address":am.group(1) if am else "","port":port,"secure":bool(sm and sm.group(1)!="0")})
    return blocks

def _listener_add_map(lines,d):
    blocks=_parse_listeners(lines)
    chosen=None
    for b in blocks:
        if b["port"]==80 and not b["secure"]:
            if chosen is None or b["name"].lower()=="default":chosen=b
    if chosen is None:
        # No plain HTTP listener on port 80: add one so websites are reachable on http://domain.
        block=["listener BM-HTTP {\n","    address                 *:80\n","    secure                  0\n","}\n","\n"]
        idx=None
        for i,l in enumerate(lines):
            if re.match(r"^\s*(module|vhTemplate)\s+",l,re.I):idx=i;break
        if idx is None:
            if lines and not lines[-1].endswith("\n"):lines[-1]+="\n"
            idx=len(lines)
        lines[idx:idx]=block
        blocks=_parse_listeners(lines)
        chosen=[b for b in blocks if b["name"]=="BM-HTTP"][-1]
    for l in lines[chosen["start"]:chosen["end"]+1]:
        mm=re.match(r"^\s*map\s+\S+\s+(.+?)\s*$",l,re.I)
        if mm and d in [x.strip().lower() for x in re.split(r"[,\s]+",mm.group(1))]:
            return lines
    end=chosen["end"]
    if not lines[end].endswith("\n"):lines[end]+="\n"
    lines.insert(end,f"    map                      {d} {d}\n")
    return lines

def create_vhost(m,d):
    d=domain(d)
    if os.geteuid()!=0:raise BMError("Tạo vhost yêu cầu root.")
    s=m.site(d);u=pwd.getpwnam(s["owner"]);gname=grp.getgrgid(u.pw_gid).gr_name
    root=Path("/usr/local/lsws");conf=root/"conf/httpd_config.conf"
    if not conf.is_file():raise BMError("Chưa có OpenLiteSpeed config /usr/local/lsws/conf/httpd_config.conf.")
    if not (root/"lsphp83/bin/lsphp").is_file():raise BMError("Chưa có lsphp83 tại /usr/local/lsws/lsphp83/bin/lsphp.")
    vhdir=root/"conf/vhosts"/d;vhconf=vhdir/"vhconf.conf"
    old=conf.read_text()
    marker="# Managed by BM-OLS"
    exists=re.search(r"(?mi)^\s*virtualHost\s+"+re.escape(d)+r"\s*\{",old)
    if exists:
        if vhconf.is_file() and marker in vhconf.read_text(errors="replace"):
            return vhconf
        raise BMError("Vhost "+d+" đã tồn tại trong OLS; không ghi đè.")
    docroot=str(Path(s["path"]));vhroot=str(Path(s["path"]).parent)
    (root/"extapp-sock").mkdir(exist_ok=True);os.chmod(root/"extapp-sock",0o755)
    sock="bm-"+hashlib.sha256(d.encode()).hexdigest()[:16]+".sock"
    logs=Path("/var/log/bm-ols")/d
    logs.mkdir(parents=True,exist_ok=True);os.chmod(logs.parent,0o755)
    # OLS workers run as lswrkr, not the site owner; the log dir must stay traversable for them.
    os.chmod(logs,0o755)
    created_dir=not vhdir.exists();vhdir.mkdir(parents=True,exist_ok=True);os.chmod(vhdir,0o755)
    old_vhconf=vhconf.read_bytes() if vhconf.is_file() else None
    vh_text=f"""{marker}
docRoot                   {docroot}
vhDomain                  {d}
vhAliases                 www.{d}
enableGzip                1
index {{
  useServer               0
  indexFiles              index.php, index.html
  autoIndex               0
}}
errorlog {logs}/error.log {{
  useServer               0
  logLevel                ERROR
  rollingSize             10M
}}
accesslog {logs}/access.log {{
  useServer               0
  rollingSize             10M
  keepDays                10
  compressArchive         1
}}
rewrite {{
  enable                  1
  autoLoadHtaccess        1
}}
extProcessor lsphp83 {{
  type                    lsapi
  address                 uds://usr/local/lsws/extapp-sock/{sock}
  maxConns                10
  env                     PHP_LSAPI_CHILDREN=10
  env                     LSAPI_AVOID_FORK=200M
  initTimeout             60
  retryTimeout            0
  persistConn             1
  respBuffer              0
  autoStart               1
  path                    /usr/local/lsws/lsphp83/bin/lsphp
  backlog                 100
  instances               1
  runOnStartUp            1
  extUser                 {u.pw_name}
  extGroup                {gname}
  memSoftLimit            2047M
  memHardLimit            2047M
  procSoftLimit           1400
  procHardLimit           1500
}}
scriptHandler {{
  add                     lsapi:lsphp83 php
}}
"""
    atomic(vhconf,vh_text.encode(),0o644)
    block=f"""virtualHost {d} {{
    vhRoot                  {vhroot}
    configFile              conf/vhosts/{d}/vhconf.conf
    allowSymbolLink         1
    enableScript            1
    restrained              1
    setUIDMode              0
    user                    {u.pw_name}
    group                   {gname}
}}
"""
    lines=old.splitlines(keepends=True);idx=None
    for i,l in enumerate(lines):
        if re.match(r"^\s*(listener|vhTemplate|module)\s+",l,re.I):idx=i;break
    if idx is None:
        if lines and not lines[-1].endswith("\n"):lines[-1]+="\n"
        lines.append("\n"+block+"\n")
    else:lines.insert(idx,block+"\n")
    lines=_listener_add_map(lines,d)
    backup=m.root/"drafts"/("httpd_config.conf."+secrets.token_hex(4)+".bak")
    atomic(backup,old.encode(),0o600)
    new="".join(lines)
    atomic(conf,new.encode(),0o644)
    res=run([str(root/"bin/openlitespeed"),"-t"],check=False,timeout=60)
    txt=(res.stdout+res.stderr).decode("utf-8","replace")
    if res.returncode not in (0,1) or "[ERROR]" in txt:
        atomic(conf,old.encode(),0o644)
        if old_vhconf is not None:atomic(vhconf,old_vhconf,0o644)
        else:
            vhconf.unlink(missing_ok=True)
            if created_dir:
                try:vhdir.rmdir()
                except OSError:pass
        raise BMError("Cấu hình OLS không hợp lệ; đã hoàn tác. "+txt[-700:])
    r=run([str(root/"bin/lswsctrl"),"reload"],check=False,timeout=60)
    if r.returncode:run(["systemctl","restart","lsws"],check=False,timeout=90)
    for _ in range(10):
        if out(["systemctl","is-active","lsws"],check=False).strip()=="active":break
        time.sleep(1)
    else:raise BMError("lsws không active sau khi cập nhật vhost. Xem: journalctl -u lsws -n 50")
    m.event("vhost-create",d)
    return vhconf

def wp_site_create(m,d,*,title=None,email=None,admin_user="admin",admin_password=None,owner=None,locale="vi",defaults="/root/bm-db.cnf"):
    if os.geteuid()!=0:raise BMError("Tạo website WordPress yêu cầu root.")
    d=domain(d)
    title=(title or d).strip()
    if not title:raise BMError("Tiêu đề không được trống.")
    if not email or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email):raise BMError("Email admin không hợp lệ.")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,40}",admin_user):raise BMError("Username admin không hợp lệ (3-40 ký tự).")
    if admin_password is not None and (len(admin_password)<12 or "\n" in admin_password):
        raise BMError("Mật khẩu admin quá ngắn (>=12 ký tự).")
    if not admin_password:admin_password=secrets.token_urlsafe(15)
    if not re.fullmatch(r"[A-Za-z0-9_.-]+",locale):locale="vi"
    u=_account(m,d,owner)
    docroot=_prepare_docroot(m,d,u,None)
    if any(docroot.iterdir()) and not (docroot/"wp-includes").is_dir():
        raise BMError("Docroot không trống và không phải WordPress; chọn domain khác hoặc dọn thư mục.")
    _ensure_registered(m,d,u,docroot)
    cfg=docroot/"wp-config.php"
    if cfg.is_file():
        dbn,dbu,dbp=_read_wp_config(cfg)
        if not (dbn and dbu and dbp):raise BMError("Không đọc được DB trong wp-config.php hiện có.")
        db={"database":dbn,"user":dbu,"password":dbp,"host":"localhost"}
    else:
        db=create_wp_db(m,d,defaults)
    if not (docroot/"wp-includes").is_dir():
        if locale!="en_US":
            try:m.wp(d,["core","download","--locale="+locale],timeout=1800)
            except BMError:locale="en_US"
        if locale=="en_US" or not (docroot/"wp-includes").is_dir():
            m.wp(d,["core","download","--locale=en_US"],timeout=1800)
    if not cfg.is_file():
        m.wp(d,["config","create","--dbname="+db["database"],"--dbuser="+db["user"],"--dbpass="+db["password"],"--dbhost=localhost","--dbprefix=wp_","--locale="+locale])
        m.wp(d,["config","shuffle-salts"])
    try: os.chown(cfg,u.pw_uid,u.pw_gid); os.chmod(cfg,0o600)
    except OSError: pass
    installed=False
    try:
        m.wp(d,["core","is-installed"]);installed=True
    except BMError:installed=False
    if not installed:
        m.wp(d,["core","install","--url=http://"+d,"--title="+title,"--admin_user="+admin_user,"--admin_password="+admin_password,"--admin_email="+email,"--skip-email"],timeout=1800)
        try:m.wp(d,["rewrite","structure","/%postname%/","--hard"])
        except BMError:pass
    vh=create_vhost(m,d)
    m.event("wp-site-create",d)
    return {"domain":d,"url":"http://"+d,"docroot":str(docroot),"linux_user":u.pw_name,"database":db["database"],"db_user":db["user"],"db_password":db["password"],"admin_user":admin_user,"admin_password":admin_password if not installed else "(giữ mật khẩu đã đặt trước đó)","vhost_config":str(vh),"next":"Trỏ DNS về IP server và mở TCP 80 nếu firewall ngoài chặn. Đăng nhập http://"+d+"/wp-admin"}

