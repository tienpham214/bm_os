from __future__ import annotations
import argparse, json, os, sys, sqlite3
from . import __version__
from .core import Manager, BMError, system
from . import operations as op
from . import extra as ex

ERRORS = (BMError, OSError, sqlite3.Error, ValueError, KeyError)

def render(data):
    if isinstance(data,str): print(data)
    else: print(json.dumps(data,indent=2,ensure_ascii=False))

class PlainConsole:
    def print(self,text): print(text)
    def header(self,s):
        print("="*68)
        print("BM-OLS MANAGER PRO  ·  INDEPENDENT  ·  SSH ADMIN CONSOLE  "+__version__)
        print(f"CPU {s['cpu']} core | RAM {s['ram_used']/2**20:.0f}/{s['ram_total']/2**20:.0f} MB | DISK {s['disk_used']/2**30:.1f}/{s['disk_total']/2**30:.1f} GiB")
        print("="*68)
    def options(self,title,items,cols=2):
        print("")
        print("== "+title+" ==")
        rows=(len(items)+cols-1)//cols
        for r in range(rows):
            parts=[]
            for ci in range(cols):
                i=ci*rows+r
                if i<len(items): parts.append((items[i][0]+" "+items[i][1]).ljust(36))
            print("  ".join(parts).rstrip())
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
        self.c.print(self.Panel(f"BM-OLS  [bold cyan]MANAGER PRO[/]  ·  INDEPENDENT\n[dim]{__version__}  /  SSH ADMIN CONSOLE[/]",border_style="cyan"))
        t=self.Table.grid(expand=True); t.add_column(); t.add_column(); t.add_column()
        t.add_row(f"CPU  {s['cpu']} core",f"RAM  {s['ram_used']/2**20:.0f}/{s['ram_total']/2**20:.0f} MB",f"DISK  {s['disk_used']/2**30:.1f}/{s['disk_total']/2**30:.1f} GiB")
        self.c.print(self.Panel(t,title="Tài nguyên",border_style="blue"))
    def options(self,title,items,cols=2):
        t=self.Table(box=self.box.ROUNDED,expand=True,header_style="bold cyan",title=title,title_style="bold yellow")
        for _ in range(cols):
            t.add_column("Mã",width=4); t.add_column("Chức năng")
        rows=(len(items)+cols-1)//cols
        for r in range(rows):
            row=[]
            for ci in range(cols):
                i=ci*rows+r
                if i<len(items):
                    code,label=items[i]; row+=[f"[cyan]{code}[/]",label]
                else: row+=["",""]
            t.add_row(*row)
        self.c.print(t)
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
        if password:
            shown=prompt+(f" [{default}]" if default else "")
            v=self.c.input(shown+": ",password=True)
            return v if v else default
        d=default if (not choices or default in choices) else None
        return self.Prompt.ask(prompt,choices=choices,default=d,show_choices=False)
    def confirm(self,prompt): return self.Confirm.ask(prompt,default=False)

MAIN_ITEMS=[
 ("01","Thông tin server"),
 ("02","Danh sách website"),
 ("03","Tạo website WordPress"),
 ("04","Tạo website HTML/PHP"),
 ("05","Chi tiết website"),
 ("06","Kiểm tra HTTP website"),
 ("07","Xóa website"),
 ("08","Quản lý WordPress"),
 ("09","WordPress: thay URL"),
 ("10","Danh sách vhost OLS"),
 ("11","Kiểm tra cấu hình OLS"),
 ("12","Tạo vhost cho site"),
 ("13","Đăng ký site có sẵn"),
 ("14","SSL: cấp chứng chỉ"),
 ("15","SSL: danh sách chứng chỉ"),
 ("16","SSL: xem / gia hạn"),
 ("17","DB: danh sách & dung lượng"),
 ("18","DB: tạo database + user"),
 ("19","DB: đổi mật khẩu site"),
 ("20","Backup: danh sách"),
 ("21","Backup: files"),
 ("22","Backup: database"),
 ("23","Backup: phục hồi staging"),
 ("24","Transfer: Rsync/Restic/SFTP"),
 ("25","Dịch vụ: trạng thái"),
 ("26","Dịch vụ: start/stop/restart"),
 ("27","Log: OpenLiteSpeed"),
 ("28","Log: website"),
 ("29","Log: hệ thống (journal)"),
 ("30","Chẩn đoán hệ thống"),
 ("31","Checkpoint / rollback"),
 ("32","Web panel snapshot"),
]

WP_ITEMS=[
 ("01","Thông tin WordPress"),
 ("02","Kiểm tra toàn vẹn core"),
 ("03","Cập nhật core/plugin/theme/DB"),
 ("04","Danh sách plugin"),
 ("05","Cài plugin (slug, tự bật)"),
 ("06","Bật plugin"),
 ("07","Tắt plugin"),
 ("08","Xóa plugin"),
 ("09","Đổi mật khẩu admin"),
 ("10","Đổi ngôn ngữ site"),
 ("11","Tìm-thay URL"),
 ("12","Xóa transient + flush cache"),
 ("13","Purge LSCache"),
 ("14","Bật/tắt bảo trì"),
 ("15","Bật/tắt WP_DEBUG"),
 ("16","Bật/tắt sửa file admin"),
 ("17","Bật/tắt WP-Cron"),
 ("18","Làm mới muối (salts)"),
 ("19","Tối ưu database"),
]

TRANSFER_ITEMS=[
 ("01","Rsync backup ra thư mục"),
 ("02","Rsync backup lên server xa"),
 ("03","Restic: backup/snapshots/check/init"),
 ("04","Restic: restore ra staging"),
 ("05","SFTP upload backup"),
]

def _pause(c): c.ask("Enter để tiếp tục",default="")
def _ask_text(c,prompt,default=""):
    while True:
        v=c.ask(prompt,default=default).strip()
        if v: return v
def _ask_domain(c,prompt="Domain (vd: example.com)"): return _ask_text(c,prompt).lower().rstrip(".")
def _ask_lines(c):
    return int(c.ask("Số dòng",default="100").strip() or "100")
def _defaults(c): return c.ask("File client DB (mode 600)",default="/root/bm-db.cnf").strip() or "/root/bm-db.cnf"
def _pick_site(m,c):
    rows=m.rows("sites")
    if not rows:
        c.print("Chưa có website nào. Hãy tạo website ở mục 03 hoặc 04."); return None
    if len(rows)==1: return rows[0]["domain"]
    c.show([{"domain":r["domain"],"owner":r["owner"],"docroot":r["path"]} for r in rows])
    while True:
        d=c.ask("Domain (trống = "+rows[0]["domain"]+")",default=rows[0]["domain"]).strip().lower()
        if d: return d
def _pick_backup(m,c):
    rows=m.rows("backups")
    if not rows: raise BMError("Chưa có backup nào.")
    c.show([{"id":r["id"],"domain":r["domain"],"kind":r["kind"],"created":r["created"]} for r in rows[:15]])
    return _ask_text(c,"Backup ID")

def h_server(m,c): c.show(ex.server_info(m))
def h_sites(m,c):
    rows=m.rows("sites")
    if not rows: c.print("Chưa có website nào."); return
    c.show([{"domain":r["domain"],"owner":r["owner"],"docroot":r["path"],"created":r["created"]} for r in rows])
def h_create_wp(m,c):
    d=_ask_domain(c)
    title=c.ask("Tiêu đề website",default=d).strip() or d
    email=_ask_text(c,"Email admin WP")
    user=c.ask("Username WP admin",default="admin").strip() or "admin"
    pw=c.ask("Mật khẩu WP admin (trống = tự tạo)",default="",password=True)
    owner=c.ask("Linux owner (trống = tự tạo)",default="").strip()
    if not c.confirm("Tạo website WordPress cho "+d+"?"): return
    res=op.wp_site_create(m,d,title=title,email=email,admin_user=user,admin_password=pw or None,owner=owner or None)
    c.show(res)
    c.print("Hãy lưu mật khẩu WP admin và DB ở trên.")
def h_create_static(m,c):
    d=_ask_domain(c); owner=c.ask("Linux owner (trống = tự tạo)",default="").strip()
    if not c.confirm("Tạo website HTML cho "+d+"?"): return
    c.show(ex.site_create_static(m,d,owner or None))
def h_info(m,c):
    d=_pick_site(m,c)
    if d: c.show(ex.site_info(m,d))
def h_check(m,c):
    d=_pick_site(m,c)
    if d: c.show(ex.site_check(m,d))
def h_delete(m,c):
    d=_pick_site(m,c)
    if not d: return
    c.show(ex.site_info(m,d))
    if not c.confirm("Xóa vhost OLS và bỏ đăng ký "+d+"? (mặc định giữ file và DB)"): return
    pf=c.confirm("Xóa luôn toàn bộ file web?")
    pd=c.confirm("Xóa luôn database của website?")
    if (pf or pd) and not c.confirm("XÁC NHẬN LẦN CUỐI: "+d+" sẽ mất "+("file " if pf else "")+("database " if pd else "")+"vĩnh viễn?"): return
    c.show(ex.site_delete(m,d,purge_files=pf,purge_db=pd))

def _wp_search(c,m,d):
    old=_ask_text(c,"Chuỗi cũ"); new=_ask_text(c,"Chuỗi mới")
    c.show(op.wp_search(m,d,old,new,False))
    if c.confirm("Áp dụng thay thế?"): c.show(op.wp_search(m,d,old,new,True))

def menu_wp(m,c):
    d=_pick_site(m,c)
    if not d: return
    while True:
        c.options("WORDPRESS · "+d,WP_ITEMS,2)
        ch=c.ask("Chọn",choices=[x[0] for x in WP_ITEMS]+["00"],default="00")
        if ch=="00": return
        try:
            if ch=="01":
                res={}
                for k in ("version","home","siteurl","db-size","cache-status"):
                    try: res[k]=op.wp_action(m,d,k)
                    except BMError: res[k]="?"
                c.show(res)
            elif ch=="02": c.show(op.wp_action(m,d,"check"))
            elif ch=="03":
                a=c.ask("Cập nhật",choices=["core-update","plugins-update","themes-update","db-update"],default="core-update")
                if c.confirm("Cập nhật "+a+" cho "+d+"?"): c.show(op.wp_action(m,d,a,True))
            elif ch=="04": c.print(op.wp_plugin(m,d,"list"))
            elif ch in ("05","06","07","08"):
                act={"05":"install","06":"activate","07":"deactivate","08":"delete"}[ch]
                slug=_ask_text(c,"Slug plugin (vd: akismet, litespeed-cache)")
                if c.confirm(act+" plugin "+slug+"?"): c.print(op.wp_plugin(m,d,act,slug))
            elif ch=="09": c.show(ex.wp_reset_password(m,d))
            elif ch=="10":
                loc=_ask_text(c,"Mã ngôn ngữ (vd: vi, en_US)")
                if c.confirm("Đổi ngôn ngữ site sang "+loc+"?"): c.print(ex.wp_language(m,d,loc))
            elif ch=="11": _wp_search(c,m,d)
            elif ch=="12":
                if c.confirm("Xóa transient và flush cache?"):
                    c.print(op.wp_action(m,d,"transients",True)); c.print(op.wp_action(m,d,"object-cache-flush",True))
            elif ch=="13":
                if c.confirm("Purge toàn bộ LSCache?"): c.print(op.wp_action(m,d,"lscache-purge",True))
            elif ch in ("14","15","16","17"):
                on=c.ask("Bật hay tắt",choices=["on","off"],default="on")
                act=({"14":"maintenance","15":"debug","16":"file-edit","17":"cron"}[ch])+"-"+on
                if c.confirm("Chạy "+act+"?"): c.print(op.wp_action(m,d,act,True))
            elif ch=="18":
                if c.confirm("Làm mới salts?"): c.print(op.wp_action(m,d,"salt",True))
            elif ch=="19":
                if c.confirm("Tối ưu database?"): c.print(op.wp_action(m,d,"db-optimize",True))
        except ERRORS as e: c.print("Lỗi: "+str(e))
        _pause(c)

def h_search(m,c):
    d=_pick_site(m,c)
    if d: _wp_search(c,m,d)
def h_vhost_list(m,c): c.show(ex.vhost_list())
def h_ols_test(m,c): c.show(ex.ols_test())
def h_vhost_create(m,c):
    d=_pick_site(m,c)
    if not d: return
    if not c.confirm("Tạo vhost OLS cho "+d+"? (bỏ qua nếu đã có)"): return
    c.print("Đã tạo vhost: "+str(op.create_vhost(m,d)))
def h_register(m,c):
    d=_ask_domain(c); path=_ask_text(c,"Docroot tuyệt đối"); owner=_ask_text(c,"Linux owner")
    m.register(d,path,owner); c.print("Đã đăng ký "+d+" (không đổi cấu hình OLS).")
def h_ssl_issue(m,c):
    d=_ask_domain(c); email=_ask_text(c,"Email Let's Encrypt")
    if not c.confirm("Cấp chứng chỉ cho "+d+"?"): return
    c.show(op.cert(m,d,"issue",email))
def h_ssl_list(m,c): c.show(ex.cert_list())
def h_ssl_manage(m,c):
    a=c.ask("Hành động SSL",choices=["inspect","renew-test","renew"],default="inspect")
    d=_ask_domain(c)
    if a!="inspect" and not c.confirm("Thực hiện "+a+" cho "+d+"?"): return
    c.show(op.cert(m,d,a))
def h_db_list(m,c):
    defaults=_defaults(c)
    c.show(op.database(m,defaults,"list")); c.print("Dung lượng:")
    c.show(op.database(m,defaults,"sizes"))
def h_db_create(m,c):
    defaults=_defaults(c); db=_ask_text(c,"Tên database mới")
    if not c.confirm("Tạo database "+db+"?"): return
    c.show(op.database(m,defaults,"create",db) or "Đã tạo "+db)
def h_db_pass(m,c):
    d=_pick_site(m,c)
    if not d: return
    if not c.confirm("Đổi mật khẩu DB cho "+d+"? (wp-config.php sẽ được cập nhật)"): return
    c.show(ex.db_reset_password(m,d))
def h_backups(m,c): c.show(m.rows("backups"))
def _backup(c,m,kind):
    d=_pick_site(m,c)
    if not d: return
    if not c.confirm("Sao lưu "+kind+" của "+d+"?"): return
    bid=m.backup(d,kind); c.show({"backup_id":bid,"domain":d,"kind":kind})
def h_backup_files(m,c): _backup(c,m,"files")
def h_backup_db(m,c): _backup(c,m,"db")
def h_restore_stage(m,c):
    rows=m.rows("backups")
    if not rows: c.print("Chưa có backup nào."); return
    c.show([{"id":r["id"],"domain":r["domain"],"kind":r["kind"],"created":r["created"]} for r in rows[:15]])
    bid=_ask_text(c,"Backup ID"); dest=_ask_text(c,"Thư mục staging mới (tuyệt đối, chưa tồn tại)")
    c.show(m.restore_stage(bid,dest))

def menu_transfer(m,c):
    while True:
        c.options("TRANSFER",TRANSFER_ITEMS,1)
        ch=c.ask("Chọn",choices=[x[0] for x in TRANSFER_ITEMS]+["00"],default="00")
        if ch=="00": return
        try:
            if ch=="01":
                bid=_pick_backup(m,c); dest=_ask_text(c,"Thư mục đích (tuyệt đối, riêng tư)")
                c.print(op.rsync_copy(m,bid,dest))
            elif ch=="02":
                bid=_pick_backup(m,c); host=_ask_text(c,"Host"); user=_ask_text(c,"User SSH"); remote=_ask_text(c,"Thư mục remote")
                port=int(c.ask("Port",default="22").strip() or "22")
                c.print(op.rsync_remote(m,bid,host,user,remote,port))
            elif ch=="03":
                act=c.ask("Restic",choices=["backup","snapshots","check","init"],default="snapshots")
                if act=="init" and not c.confirm("Init restic repository?"): pass
                else:
                    bid=_pick_backup(m,c) if act=="backup" else None
                    c.print(op.restic(m,act,bid))
            elif ch=="04":
                snap=_ask_text(c,"Snapshot ID"); dest=_ask_text(c,"Thư mục staging mới (tuyệt đối)")
                c.print(op.restic_restore(m,snap,dest))
            elif ch=="05":
                bid=_pick_backup(m,c); host=_ask_text(c,"Host"); user=_ask_text(c,"User SSH"); remote=_ask_text(c,"Thư mục remote")
                port=int(c.ask("Port",default="22").strip() or "22")
                c.print(op.sftp_upload(m,bid,host,user,remote,port))
        except ERRORS as e: c.print("Lỗi: "+str(e))
        _pause(c)

def h_service_status(m,c):
    c.show({"lsws":op.service(m,"lsws","status"),"mariadb":op.service(m,"mariadb","status")})
def h_service(m,c):
    s=c.ask("Service",choices=["lsws","mariadb"],default="lsws")
    a=c.ask("Action",choices=["start","stop","restart"],default="restart")
    if not c.confirm(a+" "+s+"?"): return
    c.print(op.service(m,s,a))
def h_log_ols(m,c):
    which=c.ask("Log",choices=["ols-error","ols-access"],default="ols-error")
    c.print(op.log(which,_ask_lines(c)))
def h_log_site(m,c):
    d=_pick_site(m,c)
    if not d: return
    kind=c.ask("Loại log",choices=["error","access"],default="error")
    c.print(ex.site_log(m,d,kind,_ask_lines(c)))
def h_log_journal(m,c):
    unit=c.ask("Unit",choices=["lsws","mariadb","sshd"],default="lsws")
    c.print(ex.journal(unit,_ask_lines(c)))
def h_diagnose(m,c): c.show(ex.diagnose(m))
def h_checkpoint(m,c):
    a=c.ask("Checkpoint",choices=["create","rollback"],default="create")
    if a=="create": c.show({"checkpoint_id":m.checkpoint()})
    elif c.confirm("Chỉ rollback registry, không rollback website/config?"):
        c.show({"safety_checkpoint_id":m.rollback(_ask_text(c,"Checkpoint ID"))})
def h_panel(m,c):
    dest=c.ask("File snapshot",default="/root/bm-ols-panel.json").strip()
    if not c.confirm("Ghi snapshot vào "+dest+"?"): return
    c.print("Đã ghi: "+ex.publish_panel(m,dest))

MAIN_ACTIONS={
 "01":h_server,"02":h_sites,"03":h_create_wp,"04":h_create_static,"05":h_info,"06":h_check,"07":h_delete,
 "08":menu_wp,"09":h_search,"10":h_vhost_list,"11":h_ols_test,"12":h_vhost_create,"13":h_register,
 "14":h_ssl_issue,"15":h_ssl_list,"16":h_ssl_manage,"17":h_db_list,"18":h_db_create,"19":h_db_pass,
 "20":h_backups,"21":h_backup_files,"22":h_backup_db,"23":h_restore_stage,"24":menu_transfer,
 "25":h_service_status,"26":h_service,"27":h_log_ols,"28":h_log_site,"29":h_log_journal,
 "30":h_diagnose,"31":h_checkpoint,"32":h_panel,
}

def _menu(m,c):
    while True:
        c.header(system())
        c.options("MENU CHÍNH",MAIN_ITEMS,2)
        ch=c.ask("Chọn",choices=[x[0] for x in MAIN_ITEMS]+["00"],default="00")
        if ch=="00": return
        try:
            MAIN_ACTIONS[ch](m,c)
        except ERRORS as e: c.print("Lỗi: "+str(e))
        _pause(c)

def ui(m):
    try: c=RichConsole()
    except ImportError: c=PlainConsole()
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
    for n in ["status","adopt","sites","backups","events","checkpoint","menu","cert-list","vhost-list","ols-test","diagnose","server-info"]:cmd(n)
    cmd("register","domain","path","owner")
    cmd("unregister","domain").add_argument("--yes",action="store_true")
    cmd("draft-vhost","domain")
    cmd("create-vhost","domain")
    cmd("site-info","domain")
    cmd("site-check","domain")
    q=cmd("site-static","domain");q.add_argument("--owner");q.add_argument("--yes",action="store_true")
    q=cmd("site-delete","domain");q.add_argument("--purge-files",action="store_true");q.add_argument("--purge-db",action="store_true")
    q.add_argument("--defaults",default="/root/bm-db.cnf");q.add_argument("--yes",action="store_true")
    q=cmd("site-log","domain");q.add_argument("kind",choices=["error","access"]);q.add_argument("--lines",type=int,default=100)
    q=cmd("site-create","domain")
    q.add_argument("--title"); q.add_argument("--email",required=True)
    q.add_argument("--admin-user",default="admin"); q.add_argument("--admin-password")
    q.add_argument("--owner"); q.add_argument("--locale",default="vi")
    q.add_argument("--yes",action="store_true")
    q=cmd("wp","domain","action");q.add_argument("--yes",action="store_true")
    q=cmd("wp-plugin","domain","action");q.add_argument("slug",nargs="?");q.add_argument("--yes",action="store_true")
    q=cmd("wp-passwd","domain");q.add_argument("--user");q.add_argument("--password");q.add_argument("--yes",action="store_true")
    q=cmd("wp-lang","domain","locale");q.add_argument("--yes",action="store_true")
    q=cmd("db-passwd","domain");q.add_argument("--defaults",default="/root/bm-db.cnf");q.add_argument("--yes",action="store_true")
    q=cmd("wp-install","domain","email","user","title");q.add_argument("--yes",action="store_true")
    q=cmd("wp-search","domain","old","new");q.add_argument("--apply",action="store_true")
    q=cmd("backup","domain");q.add_argument("kind",choices=["files","db"])
    cmd("restore-stage","id","destination")
    cmd("rollback","id").add_argument("--yes",action="store_true")
    q=cmd("service","service","action");q.add_argument("--yes",action="store_true")
    q=cmd("ssl","domain","action");q.add_argument("--email");q.add_argument("--yes",action="store_true")
    q=cmd("database","defaults","action");q.add_argument("--db");q.add_argument("--yes",action="store_true")
    q=cmd("log","which");q.add_argument("--lines",type=int,default=100)
    q=cmd("journal","unit");q.add_argument("--lines",type=int,default=100)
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
        elif c=="site-info":v=ex.site_info(m,a.domain)
        elif c=="site-check":v=ex.site_check(m,a.domain)
        elif c=="site-static":
            if not a.yes:raise BMError("Cần --yes.")
            v=ex.site_create_static(m,a.domain,a.owner)
        elif c=="site-delete":
            if not a.yes:raise BMError("Cần --yes.")
            v=ex.site_delete(m,a.domain,purge_files=a.purge_files,purge_db=a.purge_db,defaults=a.defaults)
        elif c=="site-log":v=ex.site_log(m,a.domain,a.kind,a.lines)
        elif c=="site-create":
            if not a.yes:raise BMError("Cần --yes.")
            v=op.wp_site_create(m,a.domain,title=a.title,email=a.email,admin_user=a.admin_user,admin_password=a.admin_password,owner=a.owner,locale=a.locale)
        elif c=="wp":v=op.wp_action(m,a.domain,a.action,a.yes)
        elif c=="wp-plugin":
            if a.action!="list" and not a.yes:raise BMError("Cần --yes.")
            v=ex.wp_plugin(m,a.domain,a.action,a.slug)
        elif c=="wp-passwd":
            if not a.yes:raise BMError("Cần --yes.")
            v=ex.wp_reset_password(m,a.domain,a.user,a.password)
        elif c=="wp-lang":
            if not a.yes:raise BMError("Cần --yes.")
            v=ex.wp_language(m,a.domain,a.locale)
        elif c=="db-passwd":
            if not a.yes:raise BMError("Cần --yes.")
            v=ex.db_reset_password(m,a.domain,a.defaults)
        elif c=="cert-list":v=ex.cert_list()
        elif c=="vhost-list":v=ex.vhost_list()
        elif c=="ols-test":v=ex.ols_test()
        elif c=="diagnose":v=ex.diagnose(m)
        elif c=="server-info":v=ex.server_info(m)
        elif c=="journal":v=ex.journal(a.unit,a.lines)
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
        elif c=="publish-panel":v=ex.publish_panel(m,a.destination)
        else:raise BMError("Lệnh không hỗ trợ.")
        if v is not None:render(v)
        return 0
    except (BMError,OSError,sqlite3.Error,ValueError,KeyError) as e:print("BM-OLS: "+str(e),file=sys.stderr);return 1
    except KeyboardInterrupt:return 130
if __name__=="__main__":raise SystemExit(main())
