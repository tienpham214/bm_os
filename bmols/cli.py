from __future__ import annotations
import argparse, json, os, sys, sqlite3
from pathlib import Path
from . import __version__
from .core import Manager, BMError, atomic, system, out, exe
from . import operations as op

def render(data):
    if isinstance(data,str): print(data)
    else: print(json.dumps(data,indent=2,ensure_ascii=False))

class PlainConsole:
    def print(self,text): print(text)
    def header(self,s):
        print("="*68)
        print("BM-OLS MANAGER PRO  ·  INDEPENDENT  ·  SSH ADMIN CONSOLE")
        print(f"CPU {s['cpu']} core | RAM {s['ram_used']/2**20:.0f}/{s['ram_total']/2**20:.0f} MB | DISK {s['disk_used']/2**30:.1f}/{s['disk_total']/2**30:.1f} GiB")
        print("="*68)
    def menu(self):
        print("01 Tổng quan / tiếp quản        07 SSL / dịch vụ")
        print("02 Danh sách website            08 Cơ sở dữ liệu")
        print("03 Tạo website WordPress        09 Checkpoint hệ quản trị")
        print("04 WordPress (site có sẵn)      10 Nhật ký / chẩn đoán")
        print("05 Sao lưu / staging restore    11 Kết xuất web panel")
        print("06 Rsync / Restic / SFTP        12 Đăng ký site có sẵn")
        print("00 Thoát")
    def show(self,data):
        if isinstance(data,list):
            if not data: print("Chưa có dữ liệu"); return
            keys=list(data[0].keys())
            print(" | ".join(keys))
            print("-"*72)
            for row in data: print(" | ".join(str(row.get(k,"")) for k in keys))
        elif isinstance(data,dict):
            for k,v in data.items():
                if isinstance(v,(dict,list)): print(f"{k}: {json.dumps(v,ensure_ascii=False)}")
                else: print(f"{k}: {v}")
        else: print(data)
    def ask(self,prompt,choices=None,default="",password=False):
        if password and sys.stdin.isatty():
            import getpass
            v=getpass.getpass(prompt+": ")
            return v if v else default
        suffix=(f" [{default}]" if default else "")
        while True:
            v=input(prompt+suffix+": ").strip()
            if not v: v=default
            if choices and v not in choices:
                print("Chọn một trong: "+", ".join(choices)); continue
            return v
    def confirm(self,prompt):
        return input(prompt+" [y/N]: ").strip().lower() in ("y","yes","co","có")

class RichConsole:
    def __init__(self):
        from rich.console import Console
        from rich.panel import Panel
        from rich.table import Table
        from rich.prompt import Prompt, Confirm
        from rich.text import Text
        from rich import box
        self.Console=Console; self.Panel=Panel; self.Table=Table
        self.Prompt=Prompt; self.Confirm=Confirm; self.Text=Text; self.box=box
        self.c=Console()
    def print(self,text): self.c.print(self.Text(str(text)))
    def header(self,s):
        self.c.print(self.Panel("BM-OLS  [bold cyan]MANAGER PRO[/]  ·  INDEPENDENT\n[dim]2.0 RC1  /  SSH ADMIN CONSOLE[/]",border_style="cyan"))
        t=self.Table.grid(expand=True); t.add_column(); t.add_column(); t.add_column()
        t.add_row(f"CPU  {s['cpu']} core",f"RAM  {s['ram_used']/2**20:.0f}/{s['ram_total']/2**20:.0f} MB",f"DISK  {s['disk_used']/2**30:.1f}/{s['disk_total']/2**30:.1f} GiB")
        self.c.print(self.Panel(t,title="Tài nguyên",border_style="blue"))
    def menu(self):
        menu=self.Table(box=self.box.ROUNDED,expand=True,header_style="bold cyan")
        menu.add_column("Mã",width=5); menu.add_column("Chức năng"); menu.add_column("Mã",width=5); menu.add_column("Chức năng")
        rows=[("01","Tổng quan / tiếp quản","07","SSL / dịch vụ"),("02","Danh sách website","08","Cơ sở dữ liệu"),
              ("03","Tạo website WordPress","09","Checkpoint hệ quản trị"),("04","WordPress (site có sẵn)","10","Nhật ký / chẩn đoán"),
              ("05","Sao lưu / staging restore","11","Kết xuất web panel"),("06","Rsync / Restic / SFTP","12","Đăng ký site có sẵn"),
              ("00","Thoát","","")]
        for row in rows: menu.add_row(*row)
        self.c.print(menu)
    def show(self,data):
        if isinstance(data,list):
            if not data: self.c.print("[dim]Chưa có dữ liệu[/]"); return
            t=self.Table(box=self.box.SIMPLE_HEAVY,header_style="bold cyan",expand=True)
            for k in data[0]: t.add_column(k)
            for row in data: t.add_row(*(self.Text(str(v)) for v in row.values()))
            self.c.print(t)
        elif isinstance(data,dict):
            for k,v in data.items():
                if isinstance(v,(dict,list)): self.c.print(self.Text(f"{k}: {json.dumps(v,ensure_ascii=False)}"))
                else: self.c.print(self.Text(f"{k}: {v}"))
        else: self.c.print(self.Text(str(data)))
    def ask(self,prompt,choices=None,default="",password=False):
        d=default if (not choices or default in choices) else None
        return self.Prompt.ask(prompt,choices=choices,default=d,password=password)
    def confirm(self,prompt): return self.Confirm.ask(prompt,default=False)

def _menu(m,c):
    while True:
        c.header(system()); c.menu()
        choice=c.ask("Chọn",choices=[f"{i:02d}" for i in range(13)],default="00")
        try:
            if choice=="00": return
            if choice=="01": c.show(m.adopt())
            elif choice=="02": c.show(m.rows("sites"))
            elif choice=="03":
                d=c.ask("Domain (vd: example.com)")
                title=c.ask("Tiêu đề website",default=d)
                email=c.ask("Email admin WP")
                user=c.ask("Username WP admin",default="admin")
                pw=c.ask("Mật khẩu WP admin (trống = tự tạo >=16 ký tự)",default="",password=True)
                owner=c.ask("Linux owner (trống = tự tạo)",default="")
                if c.confirm("Tạo website WordPress cho "+d+"?"):
                    res=op.wp_site_create(m,d,title=title,email=email,admin_user=user,admin_password=pw or None,owner=owner or None)
                    c.show(res)
            elif choice=="04":
                d=c.ask("Domain"); action=c.ask("Tác vụ WP",choices=list(op.WP_READ)+list(op.WP_WRITE))
                if action in op.WP_READ: c.show(op.wp_action(m,d,action))
                elif c.confirm("Thay đổi website?"): c.show(op.wp_action(m,d,action,True))
            elif choice=="05":
                a=c.ask("Backup",choices=["list","files","db","stage"])
                if a=="list": c.show(m.rows("backups"))
                elif a=="stage": c.show(m.restore_stage(c.ask("Backup ID"),c.ask("Thư mục staging mới tuyệt đối")))
                else: c.show(m.backup(c.ask("Domain"),a))
            elif choice=="06":
                a=c.ask("Transfer",choices=["rsync","restic","sftp"])
                if a=="rsync": c.show(op.rsync_copy(m,c.ask("Backup ID"),c.ask("Thư mục đích")))
                elif a=="restic":
                    act=c.ask("Restic",choices=["backup","snapshots","check","init"])
                    c.show(op.restic(m,act,c.ask("Backup ID") if act=="backup" else None))
                else: c.show(op.sftp_upload(m,c.ask("Backup ID"),c.ask("Host"),c.ask("User"),c.ask("Remote directory"),int(c.ask("Port",default="22"))))
            elif choice=="07":
                a=c.ask("Chức năng",choices=["service","inspect","issue","renew-test","renew","log"])
                if a=="service":
                    s=c.ask("Service",choices=["lsws","mariadb"]); action=c.ask("Action",choices=["status","start","stop","restart"])
                    if action=="status" or c.confirm("Thay đổi dịch vụ?"): c.show(op.service(m,s,action))
                elif a=="log":
                    which=c.ask("Log",choices=["ols-error","ols-access"]); c.show(op.log(which,int(c.ask("Số dòng",default="100"))))
                else: c.show(op.cert(m,c.ask("Domain"),a,c.ask("Email") if a=="issue" else None))
            elif choice=="08":
                a=c.ask("DB",choices=["list","sizes","create"]); defaults=c.ask("File client mode 600",default="/root/bm-db.cnf")
                c.show(op.database(m,defaults,a,c.ask("Database mới") if a=="create" else None))
            elif choice=="09":
                a=c.ask("Checkpoint",choices=["create","rollback"])
                if a=="create": c.show(m.checkpoint())
                elif c.confirm("Chỉ rollback registry, không rollback website/config?"): c.show(m.rollback(c.ask("Checkpoint ID")))
            elif choice=="10":
                a=c.ask("Xem",choices=["events","ols-error","ols-access"])
                if a=="events": c.show(m.rows("events"))
                else: c.show(op.log(a,int(c.ask("Số dòng",default="100"))))
            elif choice=="11": c.print("Dùng lệnh bm-ols publish-panel --help để chọn đường dẫn export an toàn.")
            elif choice=="12":
                d=c.ask("Domain"); path=c.ask("Docroot tuyệt đối"); owner=c.ask("Linux owner")
                m.register(d,path,owner); c.print("Đã đăng ký, không đổi OLS")
        except (BMError,OSError,sqlite3.Error,ValueError,KeyError) as e:
            c.print("Lỗi: "+str(e))
        c.ask("Enter để tiếp tục",default="")

def ui(m):
    try:
        c=RichConsole()
    except ImportError:
        c=PlainConsole()
    _menu(m,c)

def parser():
    p=argparse.ArgumentParser(prog="bm-ols",description="BM-OLS Manager Pro · Independent Edition")
    p.add_argument("--version",action="version",version=__version__)
    p.add_argument("--state",default="/var/lib/bm-ols")
    s=p.add_subparsers(dest="cmd")
    def cmd(n,*args):
        q=s.add_parser(n)
        for a in args:q.add_argument(a)
        return q
    for n in ["status","adopt","sites","backups","events","checkpoint","menu"]:cmd(n)
    cmd("register","domain","path","owner")
    cmd("unregister","domain").add_argument("--yes",action="store_true")
    cmd("draft-vhost","domain")
    cmd("create-vhost","domain")
    q=cmd("site-create","domain")
    q.add_argument("--title"); q.add_argument("--email",required=True)
    q.add_argument("--admin-user",default="admin"); q.add_argument("--admin-password")
    q.add_argument("--owner"); q.add_argument("--locale",default="vi")
    q.add_argument("--yes",action="store_true")
    q=cmd("wp","domain","action");q.add_argument("--yes",action="store_true")
    q=cmd("wp-install","domain","email","user","title");q.add_argument("--yes",action="store_true")
    q=cmd("wp-search","domain","old","new");q.add_argument("--apply",action="store_true")
    q=cmd("backup","domain");q.add_argument("kind",choices=["files","db"])
    cmd("restore-stage","id","destination")
    cmd("rollback","id").add_argument("--yes",action="store_true")
    q=cmd("service","service","action");q.add_argument("--yes",action="store_true")
    q=cmd("ssl","domain","action");q.add_argument("--email");q.add_argument("--yes",action="store_true")
    q=cmd("database","defaults","action");q.add_argument("--db");q.add_argument("--yes",action="store_true")
    q=cmd("log","which");q.add_argument("--lines",type=int,default=100)
    cmd("rsync","id","destination")
    q=cmd("rsync-remote","id","host","user","remote");q.add_argument("--port",type=int,default=22)
    cmd("restic-restore-stage","snapshot","destination")
    q=cmd("sftp","id","host","user","remote");q.add_argument("--port",type=int,default=22)
    q=cmd("restic","action");q.add_argument("--id");q.add_argument("--yes",action="store_true")
    cmd("publish-panel","destination")
    return p

def main():
    p=parser();a=p.parse_args()
    try:
        os.umask(0o077)
        if a.cmd=="status":render(system());return 0
        m=Manager(a.state)
        if a.cmd in (None,"menu"):ui(m);return 0
        c=a.cmd
        if c=="adopt": v=m.adopt()
        elif c in ("sites","backups","events"):v=m.rows(c)
        elif c=="register":v=m.register(a.domain,a.path,a.owner)
        elif c=="unregister":
            if not a.yes:raise BMError("Cần --yes (chỉ bỏ đăng ký).")
            v=m.unregister(a.domain)
        elif c=="draft-vhost":v=op.vhost_draft(m,a.domain)
        elif c=="create-vhost":v=str(op.create_vhost(m,a.domain))
        elif c=="site-create":
            if not a.yes:raise BMError("Cần --yes.")
            v=op.wp_site_create(m,a.domain,title=a.title,email=a.email,admin_user=a.admin_user,admin_password=a.admin_password,owner=a.owner,locale=a.locale)
        elif c=="wp":v=op.wp_action(m,a.domain,a.action,a.yes)
        elif c=="wp-install":
            if not a.yes:raise BMError("Cần --yes.")
            v=op.wp_install(m,a.domain,a.email,a.user,a.title)
        elif c=="wp-search":v=op.wp_search(m,a.domain,a.old,a.new,a.apply)
        elif c=="backup":v=m.backup(a.domain,a.kind)
        elif c=="restore-stage":v=m.restore_stage(a.id,a.destination)
        elif c=="checkpoint":v=m.checkpoint()
        elif c=="rollback":
            if not a.yes:raise BMError("Cần --yes.")
            v=m.rollback(a.id)
        elif c=="service":
            if a.action!="status" and not a.yes:raise BMError("Cần --yes.")
            v=op.service(m,a.service,a.action)
        elif c=="ssl":
            if a.action not in ("inspect","renew-test") and not a.yes:raise BMError("Cần --yes.")
            v=op.cert(m,a.domain,a.action,a.email)
        elif c=="database":
            if a.action=="create" and not a.yes:raise BMError("Cần --yes.")
            v=op.database(m,a.defaults,a.action,a.db)
        elif c=="log":v=op.log(a.which,a.lines)
        elif c=="rsync":v=op.rsync_copy(m,a.id,a.destination)
        elif c=="rsync-remote":v=op.rsync_remote(m,a.id,a.host,a.user,a.remote,a.port)
        elif c=="restic-restore-stage":v=op.restic_restore(m,a.snapshot,a.destination)
        elif c=="sftp":v=op.sftp_upload(m,a.id,a.host,a.user,a.remote,a.port)
        elif c=="restic":
            if a.action=="init" and not a.yes:raise BMError("Cần --yes.")
            v=op.restic(m,a.action,a.id)
        elif c=="publish-panel":
            dest=Path(a.destination)
            if not dest.is_absolute() or dest.parent.resolve()!=dest.parent or dest.parent.stat().st_uid!=os.geteuid() or dest.parent.stat().st_mode & 0o022:raise BMError("Thư mục snapshot không an toàn.")
            atomic(dest,json.dumps(m.snapshot(),ensure_ascii=False).encode(),0o644);v=str(dest)
        else:raise BMError("Lệnh không hỗ trợ.")
        if v is not None:render(v)
        return 0
    except (BMError,OSError,sqlite3.Error,ValueError,KeyError) as e:print("BM-OLS: "+str(e),file=sys.stderr);return 1
    except KeyboardInterrupt:return 130
if __name__=="__main__":raise SystemExit(main())
