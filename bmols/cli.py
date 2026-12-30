from __future__ import annotations
import argparse, json, os, sys, sqlite3
from pathlib import Path
from . import __version__
from .core import Manager, BMError, atomic, system, out, exe
from . import operations as op

def render(data):
    if isinstance(data,str): print(data)
    else: print(json.dumps(data,indent=2,ensure_ascii=False))

def ui(m):
    try:
        from rich.console import Console
        from rich.panel import Panel
        from rich.table import Table
        from rich.prompt import Prompt, Confirm
        from rich.text import Text
        from rich import box
    except ImportError:
        print("Rich chưa cài. Dùng bm-ols --help hoặc cài requirements-tui.txt."); return
    c=Console()
    def show(data):
        if isinstance(data,list):
            if not data: c.print("[dim]Chưa có dữ liệu[/]"); return
            t=Table(box=box.SIMPLE_HEAVY,header_style="bold cyan",expand=True)
            for k in data[0]: t.add_column(k)
            for row in data: t.add_row(*(Text(str(v)) for v in row.values()))
            c.print(t)
        elif isinstance(data,str): c.print(Text(data))
        else: c.print_json(data=data,ensure_ascii=False)
    while True:
        s=system()
        c.print(Panel("BM-OLS  [bold cyan]MANAGER PRO[/]  ·  INDEPENDENT\n[dim]2.0 RC1  /  SSH ADMIN CONSOLE[/]",border_style="cyan"))
        t=Table.grid(expand=True); t.add_column();t.add_column();t.add_column()
        t.add_row(f"CPU  {s['cpu']} core",f"RAM  {s['ram_used']/2**20:.0f}/{s['ram_total']/2**20:.0f} MB",f"DISK  {s['disk_used']/2**30:.1f}/{s['disk_total']/2**30:.1f} GiB")
        c.print(Panel(t,title="Tài nguyên",border_style="blue"))
        menu=Table(box=box.ROUNDED,expand=True,header_style="bold cyan"); menu.add_column("Mã",width=5);menu.add_column("Chức năng");menu.add_column("Mã",width=5);menu.add_column("Chức năng")
        rows=[("01","Tổng quan / tiếp quản","07","SSL / dịch vụ"),("02","Danh sách website","08","Cơ sở dữ liệu"),("03","Đăng ký website","09","Checkpoint hệ quản trị"),("04","WordPress","10","Nhật ký / chẩn đoán"),("05","Sao lưu / staging restore","11","Kết xuất web panel"),("06","Rsync / Restic / SFTP","00","Thoát")]
        for row in rows: menu.add_row(*row)
        c.print(menu)
        choice=Prompt.ask("Chọn",choices=[f"{i:02d}" for i in range(12)],default="00")
        try:
            if choice=="00": return
            if choice=="01": show(m.adopt())
            if choice=="02": show(m.rows("sites"))
            if choice=="03": m.register(Prompt.ask("Domain"),Prompt.ask("Docroot tuyệt đối"),Prompt.ask("Linux owner")); c.print("[green]Đã đăng ký, không đổi OLS[/]")
            if choice=="04":
                d=Prompt.ask("Domain"); action=Prompt.ask("Tác vụ WP",choices=list(op.WP_READ)+list(op.WP_WRITE))
                show(op.wp_action(m,d,action,action in op.WP_READ or Confirm.ask("Thay đổi website?")))
            if choice=="05":
                a=Prompt.ask("Backup",choices=["list","files","db","stage"])
                if a=="list":show(m.rows("backups"))
                elif a=="stage":show(m.restore_stage(Prompt.ask("Backup ID"),Prompt.ask("Thư mục staging mới tuyệt đối")))
                else:show(m.backup(Prompt.ask("Domain"),a))
            if choice=="06":
                a=Prompt.ask("Transfer",choices=["rsync","restic","sftp"])
                if a=="rsync":show(op.rsync_copy(m,Prompt.ask("Backup ID"),Prompt.ask("Thư mục đích")))
                elif a=="restic":
                    act=Prompt.ask("Restic",choices=["backup","snapshots","check","init"])
                    show(op.restic(m,act,Prompt.ask("Backup ID") if act=="backup" else None))
                else:show(op.sftp_upload(m,Prompt.ask("Backup ID"),Prompt.ask("Host"),Prompt.ask("User"),Prompt.ask("Remote directory"),int(Prompt.ask("Port",default="22"))))
            if choice=="07":
                a=Prompt.ask("Chức năng",choices=["service","inspect","issue","renew-test","renew"])
                if a=="service":
                    s=Prompt.ask("Service",choices=["lsws","mariadb"]); action=Prompt.ask("Action",choices=["status","start","stop","restart"])
                    if action=="status" or Confirm.ask("Thay đổi dịch vụ?"): show(op.service(m,s,action))
                else:show(op.cert(m,Prompt.ask("Domain"),a,Prompt.ask("Email") if a=="issue" else None))
            if choice=="08":
                a=Prompt.ask("DB",choices=["list","sizes","create"]); defaults=Prompt.ask("File client mode 600")
                show(op.database(m,defaults,a,Prompt.ask("Database mới") if a=="create" else None))
            if choice=="09":
                a=Prompt.ask("Checkpoint",choices=["create","rollback"])
                if a=="create":show(m.checkpoint())
                elif Confirm.ask("Chỉ rollback registry, không rollback website/config?"):show(m.rollback(Prompt.ask("Checkpoint ID")))
            if choice=="10":show(m.rows("events"))
            if choice=="11":c.print("Dùng lệnh bm-ols publish-panel --help để chọn đường dẫn export an toàn.")
        except (BMError,OSError,sqlite3.Error,ValueError) as e: c.print(Text("Lỗi: "+str(e),style="bold red"))
        Prompt.ask("Enter để tiếp tục",default="")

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
