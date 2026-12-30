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
    if action=="restart" and s=="lsws": run([exe("/usr/local/lsws/bin/openlitespeed"),"-t"])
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
