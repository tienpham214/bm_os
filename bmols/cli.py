from __future__ import annotations
import argparse, json, os, sys, sqlite3
from . import __version__
from .core import Manager, BMError, system
from . import operations as op
from . import extra as ex
from . import more as mo
from . import server as sv
from . import security as sec
from . import siteops as so
from . import extra2 as ex2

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
 ("33","Kiểm tra tất cả website"),
 ("34","DB: xóa database"),
 ("35","DB: tài khoản database"),
 ("36","DB: tối ưu database ALL"),
 ("37","DB: sửa chữa database ALL"),
 ("38","DB: chạy SQL"),
 ("39","Backup: xóa file backup"),
 ("40","Log: xóa log"),
 ("41","Log: xem realtime (tail -f)"),
 ("42","SSL: xóa chứng chỉ LE"),
 ("43","SSL: mở rộng cert (www)"),
 ("44","Domain: alias & redirect"),
 ("45","DB: nối nguồn / wipe / engine"),
 ("46","Backup nâng cao (live/auto/cloud)"),
 ("47","Disk: dung lượng & file lớn"),
 ("48","PHP: cấu hình & extension"),
 ("49","Tài nguyên: TOP / mạng"),
 ("50","Bảo mật: hotlink & quyền"),
 ("51","Website: giới hạn dung lượng (quota)"),
 ("52","Bảo mật: diệt virus, IP, honeypot, cảnh báo"),
 ("53","Website: thùng rác, cron, mã nguồn, log"),
 ("54","Hệ thống: preload, PHP, SSH, DB, tốc độ"),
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
 ("20","Cập nhật toàn bộ WP"),
 ("21","Hạ cấp WordPress core"),
 ("22","Hạ cấp plugin"),
 ("23","Cài lại WordPress core"),
 ("24","Cập nhật home/siteurl"),
 ("25","Tối ưu Heartbeat API"),
 ("26","Xóa bình luận spam"),
 ("27","DB: Unix socket"),
 ("28","Giới hạn RAM WordPress"),
 ("29","Quét code base64/mã hóa"),
 ("30","Bật/tắt XML-RPC"),
 ("31","Cài lại WordPress (ALL)"),
 ("32","Thiết lập Multisite"),
 ("33","Đổi tiền tố database"),
]

TRANSFER_ITEMS=[
 ("01","Rsync backup ra thư mục"),
 ("02","Rsync backup lên server xa"),
 ("03","Restic: backup/snapshots/check/init"),
 ("04","Restic: restore ra staging"),
 ("05","SFTP upload backup"),
]

DOMAIN_ITEMS=[
 ("01","Thêm alias domain"),
 ("02","Xóa alias domain"),
 ("03","Thêm chuyển hướng 301"),
 ("04","Xóa chuyển hướng"),
 ("05","Bật/tắt redirect HTTPS"),
]

DBX_ITEMS=[
 ("01","Nối DB vào wp-config"),
 ("02","Bật/tắt auto tối ưu (cron)"),
 ("03","Xóa trắng DB site"),
 ("04","Đổi storage engine"),
]

BACKX_ITEMS=[
 ("01","Phục hồi DB live"),
 ("02","Phục hồi files live"),
 ("03","Bật/tắt backup tự động"),
 ("04","Xóa backup cũ"),
 ("05","Upload backup lên cloud"),
 ("06","Cloud: liệt kê/tải/xóa"),
]

DISK_ITEMS=[
 ("01","Dung lượng ổ đĩa"),
 ("02","File lớn nhất (toàn server)"),
 ("03","Thư mục lớn nhất (toàn server)"),
 ("04","File lớn nhất (website)"),
 ("05","Thư mục lớn nhất (website)"),
]

PHPX_ITEMS=[
 ("01","upload_max_filesize"),
 ("02","memory_limit"),
 ("03","max_execution_time"),
 ("04","max_input_time"),
 ("05","max_input_vars"),
 ("06","Bật/tắt OPCache"),
 ("07","Bật/tắt JIT"),
 ("08","disable_functions"),
 ("09","Cài PHP extension"),
 ("10","Xóa PHP extension"),
 ("11","Reset php.ini (BM override)"),
]

RES_ITEMS=[
 ("01","Xem TOP tiến trình"),
 ("02","Băng thông mạng"),
 ("03","Ping internet"),
]

SEC_ITEMS=[
 ("01","Bật/tắt hotlink"),
 ("02","Thêm domain bypass hotlink"),
 ("03","Redirect HTTPS (on/off)"),
 ("04","Sửa quyền docroot"),
]

GUARD_ITEMS=[
 ("01","Quét virus/webshell tất cả website"),
 ("02","Quét + tự xử lý (cách ly/sửa core)"),
 ("03","Bật/tắt honeypot website"),
 ("04","Chặn IP thủ công"),
 ("05","Mở khóa IP"),
 ("06","Danh sách IP đang chặn"),
 ("07","Mở khóa tất cả IP"),
 ("08","Cấu hình email cảnh báo"),
 ("09","Gửi email cảnh báo thử"),
 ("10","Bật/tắt giám sát nền (daemon)"),
 ("11","Trạng thái bảo mật"),
 ("12","Tạo baseline file sạch"),
 ("13","Bật/tắt bảo vệ .htaccess"),
 ("14","Xem file đã cách ly"),
 ("15","Bật/tắt tự động xử lý"),
 ("16","Xem sự cố bảo mật gần đây"),
 ("17","Bật/tắt HSTS"),
 ("18","Bật/tắt chặn bad bot"),
 ("19","Bật/tắt chặn AI crawlers"),
 ("20","Bật/tắt chặn truy cập IP trực tiếp"),
 ("21","Khóa website (bảo trì 503)"),
 ("22","Cấu hình Telegram cảnh báo"),
 ("23","Gửi thử Telegram"),
 ("24","Bật/tắt cảnh báo đăng nhập SSH"),
 ("25","Kiểm tra hết hạn SSL/domain"),
 ("26","Bật/tắt lịch cảnh báo hết hạn"),
]

SITE_ITEMS=[
 ("01","Xem thùng rác website"),
 ("02","Chuyển website vào thùng rác"),
 ("03","Phục hồi website từ thùng rác"),
 ("04","Dọn sạch thùng rác"),
 ("05","Bật/tắt thùng rác & số ngày lưu"),
 ("06","Thêm cron job cho website"),
 ("07","Danh sách cron job website"),
 ("08","Xóa cron job website"),
 ("09","Dung lượng mã nguồn website"),
 ("10","Xóa sạch mã nguồn (giữ thư mục)"),
 ("11","Tìm trong access/error log"),
 ("12","Đổi mật khẩu user database"),
]

SYS2_ITEMS=[
 ("01","Preload cache website"),
 ("02","Bật/tắt lịch preload (cron)"),
 ("03","OPCache: trạng thái / xóa cache"),
 ("04","Kiểm tra tốc độ PHP"),
 ("05","Bật/tắt open_basedir theo website"),
 ("06","Bật/tắt lịch tự xóa backup hết hạn"),
 ("07","Xem/đổi hostname"),
 ("08","Đổi mật khẩu user SSH/SFTP"),
 ("09","Xem/đặt timeout SSH"),
 ("10","Xem/đặt port SSH"),
 ("11","Slow query log database"),
 ("12","Kiểm tra tốc độ internet"),
 ("13","Xem .htaccess website"),
 ("14","Xem cấu hình MariaDB"),
 ("15","Xem cấu hình PHP"),
]

def _pause(c): c.ask("Enter để tiếp tục",default="")

def _norm_code(raw, codes):
    v=str(raw).strip()
    if not v: v="00"
    if v.isdigit():
        n=int(v)
        for code in codes:
            if code.isdigit() and int(code)==n: return code
    if v in codes: return v
    if v.lower() in ("q","quit","exit","thoat","thoát"): return "00" if "00" in codes else None
    return None

def _choose(c, prompt, items, default="00"):
    codes=[x[0] for x in items]
    if "00" not in codes: codes=codes+["00"]
    while True:
        raw=c.ask(prompt, default=default)
        ch=_norm_code(raw, codes)
        if ch is not None: return ch
        c.print("Lựa chọn không hợp lệ. Nhập số trong menu (ví dụ 1 hoặc 01), 0 để quay lại.")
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
    c.show([{"#":i,"domain":r["domain"],"owner":r["owner"],"docroot":r["path"]} for i,r in enumerate(rows,1)])
    while True:
        d=c.ask("Domain hoặc số thứ tự (trống = "+rows[0]["domain"]+")",default=rows[0]["domain"]).strip().lower()
        if d in ("0","q","quit","exit"): return None
        if d.isdigit():
            if 1<=int(d)<=len(rows): return rows[int(d)-1]["domain"]
            c.print("Số thứ tự không hợp lệ (1-"+str(len(rows))+")."); continue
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
def h_quota(m,c):
    d=_pick_site(m,c)
    if not d: return
    c.show(sv.site_quota(m,d))
    lim=c.ask("Giới hạn mới (vd 500M, 2G, 0 = bỏ giới hạn; trống = giữ nguyên)",default="").strip()
    if not lim: return
    if c.confirm("Đặt quota "+lim+" cho "+d+"?"): c.show(sv.site_quota(m,d,lim))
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
        ch=_choose(c,"Chọn (vd 1)",WP_ITEMS)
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
            elif ch=="04": c.print(ex.wp_plugin(m,d,"list"))
            elif ch in ("05","06","07","08"):
                act={"05":"install","06":"activate","07":"deactivate","08":"delete"}[ch]
                slug=_ask_text(c,"Slug plugin (vd: akismet, litespeed-cache)")
                if c.confirm(act+" plugin "+slug+"?"): c.print(ex.wp_plugin(m,d,act,slug))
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
            elif ch=="20":
                if c.confirm("Cập nhật core, plugin, theme và DB cho "+d+"?"): c.show(mo.wp_update_all(m,d))
            elif ch=="21":
                v=_ask_text(c,"Phiên bản core (vd 6.7.2)")
                if c.confirm("Hạ cấp core "+d+" về "+v+"?"): c.show(mo.wp_downgrade_core(m,d,v))
            elif ch=="22":
                slug=_ask_text(c,"Slug plugin"); v=_ask_text(c,"Phiên bản plugin (vd 1.2.3)")
                if c.confirm("Hạ cấp plugin "+slug+" về "+v+"?"): c.show(mo.wp_downgrade_plugin(m,d,slug,v))
            elif ch=="23":
                if c.confirm("Tải lại và ghi đè core WordPress (giữ wp-config.php, wp-content)?"): c.show(mo.wp_reinstall_core(m,d))
            elif ch=="24":
                url=_ask_text(c,"URL mới (vd https://example.com)")
                if c.confirm("Đổi home/siteurl của "+d+" sang "+url+"?"): c.show(mo.wp_set_url(m,d,url))
            elif ch in ("25","27","30"):
                on=c.ask("Bật hay tắt",choices=["on","off"],default="on")
                label={"25":"Heartbeat API","27":"Unix socket DB","30":"XML-RPC"}[ch]
                if c.confirm("Chuyển "+label+" "+on+" cho "+d+"?"):
                    fn={"25":mo.wp_heartbeat,"27":mo.wp_db_socket,"30":mo.wp_xmlrpc}[ch]
                    c.show(fn(m,d,on))
            elif ch=="26":
                if c.confirm("Xóa toàn bộ bình luận spam của "+d+"?"): c.show(mo.wp_delete_spam(m,d))
            elif ch=="28":
                size=_ask_text(c,"Giới hạn RAM (vd 256M)")
                if c.confirm("Đặt WP_MEMORY_LIMIT="+size+" cho "+d+"?"): c.show(mo.wp_memory_limit(m,d,size))
            elif ch=="29":
                c.show(mo.wp_base64_scan(m,d))
            elif ch=="31":
                if c.confirm("Tải lại core, cập nhật plugin/theme cho "+d+"?"): c.show(mo.wp_reinstall_all(m,d))
            elif ch=="32":
                sub=c.ask("Kiểu multisite",choices=["subdir","subdomain"],default="subdir")
                if c.confirm("Chuyển "+d+" sang multisite "+sub+"?"): c.show(mo.wp_multisite(m,d,sub=="subdomain"))
            elif ch=="33":
                prefix=_ask_text(c,"Tiền tố mới (vd wp2_)")
                if c.confirm("Đổi tiền tố bảng của "+d+" sang "+prefix+"?"): c.show(mo.wp_change_prefix(m,d,prefix))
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
        ch=_choose(c,"Chọn (vd 1)",TRANSFER_ITEMS)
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
def h_sites_check_all(m,c):
    if not c.confirm("Kiểm tra HTTP tất cả website?"): return
    c.show(mo.sites_check_all(m))
def h_db_drop(m,c):
    defaults=_defaults(c); db=_ask_text(c,"Tên database cần xóa")
    if not c.confirm("XÓA VĨNH VIỄN database "+db+" (không thể hoàn tác)?"): return
    c.show(mo.db_drop(m,defaults,db))
def h_db_users(m,c):
    defaults=_defaults(c); c.show(mo.db_users(defaults))
def h_db_opt_all(m,c):
    if not c.confirm("Tối ưu database của tất cả website WordPress?"): return
    c.show(mo.db_optimize_all(m))
def h_db_repair_all(m,c):
    if not c.confirm("Sửa chữa database của tất cả website WordPress?"): return
    c.show(mo.db_repair_all(m))
def h_db_exec(m,c):
    defaults=_defaults(c); sql=_ask_text(c,"Câu lệnh SQL")
    if not c.confirm("Thực thi SQL trên MariaDB?"): return
    c.show(mo.db_exec(m,defaults,sql))
def h_backup_delete(m,c):
    bid=_pick_backup(m,c)
    if not c.confirm("Xóa file backup "+bid+" (không thể hoàn tác)?"): return
    c.show(mo.delete_backup(m,bid))
def h_log_clear(m,c):
    which=c.ask("Log OLS",choices=["ols-error","ols-access"],default="ols-error")
    if not c.confirm("Xóa (truncate) log "+which+"?"): return
    c.show(mo.truncate_log(which))
def h_log_follow(m,c):
    d=_pick_site(m,c)
    if not d: return
    kind=c.ask("Loại log",choices=["error","access"],default="access")
    lines=_ask_lines(c)
    c.print("Đang theo dõi log (Ctrl+C để dừng)...")
    try: mo.site_log_follow(m,d,kind,lines)
    except KeyboardInterrupt: c.print("Đã dừng theo dõi.")

def h_ssl_delete(m,c):
    d=_ask_domain(c)
    if c.confirm("Xóa chứng chỉ Let's Encrypt của "+d+"?"): c.show(mo.ssl_delete(m,d))
def h_ssl_expand(m,c):
    d=_ask_domain(c); email=_ask_text(c,"Email Let's Encrypt")
    if c.confirm("Cấp/mở rộng chứng chỉ cho "+d+" và www."+d+"?"): c.show(mo.ssl_expand(m,d,email))

def menu_domain(m,c):
    while True:
        c.options("DOMAIN · ALIAS & REDIRECT",DOMAIN_ITEMS,1)
        ch=_choose(c,"Chọn (vd 1)",DOMAIN_ITEMS)
        if ch=="00": return
        try:
            if ch=="01":
                d=_pick_site(m,c)
                if d:
                    alias=_ask_domain(c,"Alias domain (vd www.example.com)")
                    if c.confirm("Thêm alias "+alias+" cho "+d+"?"): c.show(mo.domain_alias_add(m,d,alias))
            elif ch=="02":
                d=_pick_site(m,c)
                if d:
                    alias=_ask_domain(c,"Alias cần xóa")
                    if c.confirm("Xóa alias "+alias+" khỏi "+d+"?"): c.show(mo.domain_alias_remove(m,d,alias))
            elif ch=="03":
                d=_pick_site(m,c)
                if d:
                    url=_ask_text(c,"URL đích (vd https://example.com)")
                    if c.confirm("Chuyển hướng "+d+" sang "+url+"?"): c.show(sv.domain_redirect_set(m,d,url))
            elif ch=="04":
                d=_pick_site(m,c)
                if d and c.confirm("Xóa chuyển hướng của "+d+"?"): c.show(sv.domain_redirect_remove(m,d))
            elif ch=="05":
                d=_pick_site(m,c)
                if d:
                    on=c.ask("Bật hay tắt",choices=["on","off"],default="on")
                    if c.confirm("Chuyển redirect HTTPS "+on+" cho "+d+"?"): c.show(sv.ssl_redirect(m,d,on))
        except ERRORS as e: c.print("Lỗi: "+str(e))
        _pause(c)

def menu_dbx(m,c):
    while True:
        c.options("DATABASE NÂNG CAO",DBX_ITEMS,1)
        ch=_choose(c,"Chọn (vd 1)",DBX_ITEMS)
        if ch=="00": return
        try:
            if ch=="01":
                d=_pick_site(m,c)
                if d:
                    dbn=_ask_text(c,"Tên database"); dbu=_ask_text(c,"DB user")
                    pw=c.ask("Mật khẩu DB",default="",password=True)
                    host=c.ask("DB host",default="localhost").strip() or "localhost"
                    if c.confirm("Ghi DB_* vào wp-config.php của "+d+"?"): c.show(mo.wp_db_connect(m,d,dbn,dbu,pw,host))
            elif ch=="02":
                on=c.ask("Bật hay tắt",choices=["on","off"],default="on")
                hour=c.ask("Giờ (0-23)",default="3").strip() or "3"
                minute=c.ask("Phút (0-59)",default="0").strip() or "0"
                if c.confirm("Đặt lịch tối ưu DB ALL lúc "+hour+":"+minute+" ("+on+")?"): c.show(mo.db_optimize_schedule(m,on,hour,minute))
            elif ch=="03":
                d=_pick_site(m,c)
                if d and c.confirm("XÓA TRẮNG toàn bộ bảng dữ liệu của "+d+"?"):
                    if c.confirm("XÁC NHẬN LẦN CUỐI: dữ liệu DB của "+d+" sẽ mất?"): c.show(mo.wp_db_wipe(m,d))
            elif ch=="04":
                defaults=_defaults(c); dbn=_ask_text(c,"Tên database")
                engine=c.ask("Storage engine",choices=["InnoDB","MyISAM","Aria"],default="InnoDB")
                if c.confirm("Đổi engine các bảng của "+dbn+" sang "+engine+"?"): c.show(mo.db_convert_engine(m,defaults,dbn,engine))
        except ERRORS as e: c.print("Lỗi: "+str(e))
        _pause(c)

def menu_backx(m,c):
    while True:
        c.options("BACKUP NÂNG CAO",BACKX_ITEMS,1)
        ch=_choose(c,"Chọn (vd 1)",BACKX_ITEMS)
        if ch=="00": return
        try:
            if ch=="01":
                bid=_pick_backup(m,c)
                if c.confirm("Phục hồi DB từ backup "+bid+"? (tự backup an toàn trước)"): c.show(mo.restore_live_db(m,bid))
            elif ch=="02":
                bid=_pick_backup(m,c)
                if c.confirm("Phục hồi files từ backup "+bid+"? (tự backup an toàn trước)"): c.show(mo.restore_live_files(m,bid))
            elif ch=="03":
                d=_pick_site(m,c)
                if d:
                    kind=c.ask("Loại backup",choices=["files","db"],default="files")
                    on=c.ask("Bật hay tắt lịch",choices=["on","off"],default="on")
                    hour=c.ask("Giờ (0-23)",default="2").strip() or "2"
                    minute=c.ask("Phút (0-59)",default="0").strip() or "0"
                    if c.confirm("Đặt lịch backup "+kind+" cho "+d+" lúc "+hour+":"+minute+" ("+on+")?"): c.show(mo.backup_schedule(m,on,d,kind,hour,minute))
            elif ch=="04":
                days=_ask_text(c,"Xóa backup cũ hơn bao nhiêu ngày?")
                d=c.ask("Domain (trống = tất cả)",default="").strip().lower() or None
                if c.confirm("Xóa backup cũ hơn "+days+" ngày"+(" của "+d if d else " (tất cả)")+"?"): c.show(mo.backup_prune(m,days,d))
            elif ch=="05":
                bid=_pick_backup(m,c); remote=_ask_text(c,"Tên remote rclone (vd gdrive)")
                if c.confirm("Upload backup "+bid+" lên "+remote+":bm-ols-backups?"): c.show(mo.rclone_upload(m,bid,remote))
            elif ch=="06":
                remote=_ask_text(c,"Tên remote rclone (vd gdrive)")
                c.show(mo.rclone_cloud_list(remote))
                if c.confirm("Tải một file từ cloud về?"):
                    fname=_ask_text(c,"Tên file trên cloud")
                    c.show(mo.rclone_download(m,remote,fname))
                if c.confirm("Xóa một file trên cloud?"):
                    fname=_ask_text(c,"Tên file cần xóa")
                    if c.confirm("Xóa file "+fname+" trên "+remote+"?"): c.show(mo.rclone_delete(m,remote,fname))
        except ERRORS as e: c.print("Lỗi: "+str(e))
        _pause(c)

def menu_disk(m,c):
    while True:
        c.options("DISK",DISK_ITEMS,1)
        ch=_choose(c,"Chọn (vd 1)",DISK_ITEMS)
        if ch=="00": return
        try:
            if ch=="01": c.show(sv.disk_info())
            elif ch=="02":
                if c.confirm("Quét file lớn nhất toàn server (có thể mất vài giây)?"): c.show(sv.large_files(m,None,20))
            elif ch=="03":
                if c.confirm("Quét thư mục lớn nhất toàn server (du /)?"): c.show(sv.server_large_dirs(15))
            elif ch=="04":
                d=_pick_site(m,c)
                if d: c.show(sv.large_files(m,d,20))
            elif ch=="05":
                d=_pick_site(m,c)
                if d: c.show(sv.site_large_dirs(m,d,15))
        except ERRORS as e: c.print("Lỗi: "+str(e))
        _pause(c)

def menu_phpx(m,c):
    while True:
        c.options("PHP: CẤU HÌNH & EXTENSION",PHPX_ITEMS,1)
        ch=_choose(c,"Chọn (vd 1)",PHPX_ITEMS)
        if ch=="00": return
        try:
            keys={"01":"upload_max_filesize","02":"memory_limit","03":"max_execution_time","04":"max_input_time","05":"max_input_vars"}
            if ch in keys:
                key=keys[ch]
                cur=sv.php_get([key])["values"].get(key,"")
                val=_ask_text(c,key+" hiện tại="+str(cur)+". Giá trị mới")
                if c.confirm("Đặt "+key+"="+val+" cho PHP 8.3?"): c.show(sv.php_set(m,key,val))
            elif ch=="06":
                on=c.ask("Bật hay tắt OPCache",choices=["on","off"],default="on")
                if c.confirm("Chuyển OPCache "+on+"?"): c.show(sv.php_set(m,"opcache.enable","1" if on=="on" else "0"))
            elif ch=="07":
                on=c.ask("Bật hay tắt JIT",choices=["on","off"],default="on")
                if c.confirm("Chuyển JIT "+on+"?"): c.show(sv.php_jit(m,on))
            elif ch=="08":
                val=c.ask("Danh sách hàm cấm (cách nhau dấu phẩy, trống = bỏ cấm)",default="").strip()
                if c.confirm("Đặt disable_functions="+val+"?"): c.show(sv.php_set(m,"disable_functions",val))
            elif ch in ("09","10"):
                name=_ask_text(c,"Tên PHP extension (vd redis, imagick)")
                act="install" if ch=="09" else "remove"
                if c.confirm(("Cài" if act=="install" else "Xóa")+" extension "+name+" (lsphp83-php-"+name+")?"): c.show(sv.php_extension(m,act,name))
            elif ch=="11":
                if c.confirm("Xóa file override 99-bm-ols.ini và khởi động lại lsws?"): c.show(sv.php_reset(m))
        except ERRORS as e: c.print("Lỗi: "+str(e))
        _pause(c)

def menu_res(m,c):
    while True:
        c.options("TÀI NGUYÊN",RES_ITEMS,1)
        ch=_choose(c,"Chọn (vd 1)",RES_ITEMS)
        if ch=="00": return
        try:
            if ch=="01":
                lines=c.ask("Số dòng",default="15").strip() or "15"
                c.print(sv.top_snapshot(int(lines)))
            elif ch=="02": c.show(sv.bandwidth())
            elif ch=="03":
                host=c.ask("Host ping",default="1.1.1.1").strip() or "1.1.1.1"
                c.print(sv.ping_test(host))
        except ERRORS as e: c.print("Lỗi: "+str(e))
        _pause(c)

def menu_sec(m,c):
    while True:
        c.options("BẢO MẬT: HOTLINK & QUYỀN",SEC_ITEMS,1)
        ch=_choose(c,"Chọn (vd 1)",SEC_ITEMS)
        if ch=="00": return
        try:
            if ch=="01":
                d=_pick_site(m,c)
                if d:
                    on=c.ask("Bật hay tắt hotlink",choices=["on","off"],default="on")
                    if c.confirm("Chuyển hotlink "+on+" cho "+d+"?"): c.show(sv.hotlink_set(m,d,on))
            elif ch=="02":
                d=_pick_site(m,c)
                if d:
                    alias=_ask_domain(c,"Domain được bypass (vd google.com)")
                    c.show(sv.hotlink_bypass_add(m,d,alias))
            elif ch=="03":
                d=_pick_site(m,c)
                if d:
                    on=c.ask("Bật hay tắt redirect HTTPS",choices=["on","off"],default="on")
                    if c.confirm("Chuyển redirect HTTPS "+on+" cho "+d+"?"): c.show(sv.ssl_redirect(m,d,on))
            elif ch=="04":
                d=_pick_site(m,c)
                if d and c.confirm("Đặt lại owner/group/quyền file cho "+d+"?"): c.show(sv.site_fix_perms(m,d))
        except ERRORS as e: c.print("Lỗi: "+str(e))
        _pause(c)

def h_guard(m,c):
    while True:
        c.options("BẢO MẬT: DIỆT VIRUS & CHẶN TẤN CÔNG",GUARD_ITEMS,2)
        ch=_choose(c,"Chọn (vd 1)",GUARD_ITEMS)
        if ch=="00": return
        try:
            if ch=="01":
                c.show(sec.security_scan_all(m,fix=False,notify=False))
            elif ch=="02":
                if c.confirm("Quét và TỰ XỬ LÝ tất cả website (cách ly file mã độc, sửa core, chặn IP)?"):
                    c.show(sec.security_scan_all(m,fix=True,notify=True))
            elif ch=="03":
                d=_pick_site(m,c)
                if d:
                    act=c.ask("Bật hay tắt honeypot",choices=["on","off"],default="on")
                    if c.confirm(("Bật" if act=="on" else "Tắt")+" honeypot cho "+d+"?"):
                        c.show(sec.honeypot_set(m,d,act))
            elif ch=="04":
                ip=c.ask("Địa chỉ IP cần chặn").strip()
                if ip:
                    mins=c.ask("Số phút (0 = vĩnh viễn)",default="1440").strip() or "1440"
                    reason=c.ask("Lý do",default="manual").strip() or "manual"
                    if c.confirm("Chặn IP "+ip+" trong "+mins+" phút?"):
                        c.show(sec.ip_block(m,ip,reason,int(mins)))
            elif ch=="05":
                ip=c.ask("Địa chỉ IP cần mở khóa").strip()
                if ip and c.confirm("Mở khóa IP "+ip+"?"): c.show(sec.ip_unblock(m,ip))
            elif ch=="06": c.show(sec.ip_list(m))
            elif ch=="07":
                if c.confirm("Mở khóa TẤT CẢ IP đang bị chặn?"): c.show(sec.ip_unblock_all(m))
            elif ch=="08":
                c.show(sec.alert_get(m))
                to=_ask_text(c,"Email nhận cảnh báo (vd viettienpham.90@gmail.com)")
                user=c.ask("Tài khoản Gmail/SMTP gửi",default=to).strip() or to
                pw=c.ask("Mật khẩu ứng dụng SMTP (trống = giữ nguyên)",default="",password=True)
                host=c.ask("SMTP host",default="smtp.gmail.com").strip() or "smtp.gmail.com"
                port=c.ask("SMTP port",default="587").strip() or "587"
                if c.confirm("Lưu cấu hình cảnh báo email tới "+to+"?"):
                    c.show(sec.alert_set(m,to=to,host=host,port=int(port),user=user,password=pw or None,sender=user,enabled=True))
            elif ch=="09": c.show(sec.alert_test(m))
            elif ch=="10":
                act=c.ask("Hành động",choices=["on","off","status"],default="status")
                if act=="on":
                    if c.confirm("Bật giám sát nền tự động (systemd bm-ols-guard)?"): c.show(sec.daemon_set(m,"on"))
                elif act=="off":
                    if c.confirm("Tắt giám sát nền?"): c.show(sec.daemon_set(m,"off"))
                else: c.show(sec.daemon_set(m,"status"))
            elif ch=="11": c.show(sec.guard_status(m))
            elif ch=="12":
                d=_pick_site(m,c)
                if d and c.confirm("Tạo baseline file sạch cho "+d+"?"): c.show(sec.security_baseline(m,d))
            elif ch=="13":
                d=_pick_site(m,c)
                if d:
                    act=c.ask("Bật hay tắt bảo vệ .htaccess",choices=["on","off","status"],default="on")
                    if act=="status": c.show(sec.harden_set(m,d,"status"))
                    elif c.confirm(("Bật" if act=="on" else "Tắt")+" bảo vệ .htaccess cho "+d+"?"):
                        c.show(sec.harden_set(m,d,act))
            elif ch=="14": c.show(sec.quarantine_list(m))
            elif ch=="15":
                act=c.ask("Tự động xử lý khi phát hiện mã độc",choices=["on","off"],default="on")
                if c.confirm("Chuyển tự động xử lý sang "+act+"?"): c.show(sec.guard_auto_set(m,act=="on"))
            elif ch=="16":
                rows=[r for r in m.rows("events") if r["action"].startswith(("guard","ip-"))][:30]
                c.show(rows)
            elif ch in ("17","18","19","20","21"):
                d=_pick_site(m,c)
                if d:
                    labels={"17":"HSTS","18":"chặn bad bot","19":"chặn AI crawler","20":"chặn truy cập IP trực tiếp","21":"khóa website (bảo trì 503)"}
                    act=c.ask("Bật hay tắt "+labels[ch],choices=["on","off","status"],default="on")
                    fn={"17":so.hsts_set,"18":so.badbot_set,"19":so.aicrawler_set,"20":so.direct_ip_block,"21":so.site_lock}[ch]
                    if act=="status": c.show(fn(m,d,"status"))
                    elif c.confirm(("Bật" if act=="on" else "Tắt")+" "+labels[ch]+" cho "+d+"?"):
                        c.show(fn(m,d,act))
            elif ch=="22":
                c.show(sec.telegram_get(m))
                token=c.ask("Bot token Telegram (trống = giữ nguyên)",default="",password=True).strip()
                chat_id=_ask_text(c,"Chat ID hoặc @kenh")
                base=c.ask("API base",default="https://api.telegram.org").strip() or "https://api.telegram.org"
                on=c.ask("Bật Telegram?",choices=["on","off"],default="on")
                if c.confirm("Lưu cấu hình Telegram?"):
                    c.show(sec.telegram_set(m,token=token or None,chat_id=chat_id,base=base,enabled=(on=="on")))
            elif ch=="23":
                if c.confirm("Gửi tin nhắn thử qua Telegram?"): c.show(sec.telegram_test(m))
            elif ch=="24":
                act=c.ask("Cảnh báo đăng nhập SSH",choices=["on","off","status"],default="status")
                if act=="status": c.show(sec.ssh_alert_set(m,"status"))
                elif c.confirm("Chuyển cảnh báo SSH sang "+act+"?"): c.show(sec.ssh_alert_set(m,act))
            elif ch=="25":
                if c.confirm("Kiểm tra hết hạn SSL và tên miền?"): c.show(so.expiry_check(m))
            elif ch=="26":
                act=c.ask("Lịch cảnh báo hết hạn",choices=["on","off","status"],default="status")
                if act=="status": c.show(so.expiry_schedule(m,"status"))
                elif c.confirm("Chuyển lịch cảnh báo hết hạn sang "+act+"?"): c.show(so.expiry_schedule(m,act))
        except ERRORS as e: c.print("Lỗi: "+str(e))
        _pause(c)

def menu_siteops(m,c):
    while True:
        c.options("WEBSITE: THÙNG RÁC, CRON, MÃ NGUỒN, LOG",SITE_ITEMS,1)
        ch=_choose(c,"Chọn (vd 1)",SITE_ITEMS)
        if ch=="00": return
        try:
            if ch=="01": c.show(so.trash_list(m))
            elif ch=="02":
                d=_pick_site(m,c)
                if d and c.confirm("Chuyển "+d+" vào thùng rác (giữ DB, có thể phục hồi)?"):
                    c.show(so.site_trash(m,d))
            elif ch=="03":
                rows=so.trash_list(m)
                if not rows: c.print("Thùng rác trống.")
                else:
                    tid=_ask_text(c,"Trash ID")
                    if c.confirm("Phục hồi website "+tid+"?"): c.show(so.trash_restore(m,tid))
            elif ch=="04":
                rows=so.trash_list(m)
                if not rows: c.print("Thùng rác trống.")
                else:
                    tid=c.ask("Trash ID (trống = tất cả)",default="").strip() or None
                    if c.confirm("XÓA VĨNH VIỄN "+("tất cả" if not tid else tid)+" trong thùng rác?"):
                        c.show(so.trash_purge(m,tid))
            elif ch=="05":
                c.show(so.trash_config(m,"status"))
                act=c.ask("Bật hay tắt thùng rác",choices=["on","off","skip"],default="skip")
                days=c.ask("Số ngày lưu trữ (trống = giữ nguyên)",default="").strip() or None
                if c.confirm("Lưu cấu hình thùng rác?"):
                    c.show(so.trash_config(m,act if act!="skip" else "status",days))
            elif ch=="06":
                d=_pick_site(m,c)
                if d:
                    sched=_ask_text(c,"Lịch cron 5 trường (vd: */5 * * * *)")
                    cmd=_ask_text(c,"Lệnh chạy")
                    if c.confirm("Thêm cron cho "+d+": "+sched+" | "+cmd+"?"): c.show(so.site_cron_add(m,d,sched,cmd))
            elif ch=="07":
                d=_pick_site(m,c)
                if d: c.show(so.site_cron_list(m,d))
            elif ch=="08":
                d=_pick_site(m,c)
                if d:
                    c.show(so.site_cron_list(m,d))
                    idx=_ask_text(c,"Số thứ tự cron job")
                    if c.confirm("Xóa cron job số "+idx+"?"): c.show(so.site_cron_remove(m,d,idx))
            elif ch=="09":
                d=_pick_site(m,c)
                if d: c.show(so.site_source_size(m,d))
            elif ch=="10":
                d=_pick_site(m,c)
                if d and c.confirm("XÓA SẠCH toàn bộ mã nguồn của "+d+" (giữ thư mục và DB)?"):
                    if c.confirm("XÁC NHẬN LẦN CUỐI: file của "+d+" sẽ mất?"):
                        c.show(so.site_source_clear(m,d))
            elif ch=="11":
                d=_pick_site(m,c)
                if d:
                    kind=c.ask("Loại log",choices=["access","error"],default="access")
                    q=c.ask("Từ khóa lọc (trống = xem tất cả)",default="").strip()
                    c.show(so.site_log_query(m,d,q,kind,_ask_lines(c)))
            elif ch=="12":
                user=_ask_text(c,"User database"); host=c.ask("Host",default="localhost").strip() or "localhost"
                pw=c.ask("Mật khẩu mới (>=12 ký tự)",default="",password=True)
                defaults=_defaults(c)
                if c.confirm("Đổi mật khẩu user "+user+"@"+host+"?"): c.show(so.db_user_password(m,user,host,pw,defaults))
        except ERRORS as e: c.print("Lỗi: "+str(e))
        _pause(c)

def menu_sys2(m,c):
    while True:
        c.options("HỆ THỐNG: PRELOAD, PHP, SSH, DB, TỐC ĐỘ",SYS2_ITEMS,1)
        ch=_choose(c,"Chọn (vd 1)",SYS2_ITEMS)
        if ch=="00": return
        try:
            if ch=="01":
                d=_pick_site(m,c)
                if d:
                    n=c.ask("Số URL tối đa",default="50").strip() or "50"
                    if c.confirm("Preload cache cho "+d+"?"): c.show(ex2.preload_site(m,d,n))
            elif ch=="02":
                d=_pick_site(m,c)
                if d:
                    c.show(ex2.preload_schedule(m,d,"status"))
                    act=c.ask("Hành động",choices=["on","off","status"],default="status")
                    if act=="status": c.show(ex2.preload_schedule(m,d,"status"))
                    else:
                        h=c.ask("Giờ chạy (0-23)",default="4"); mi=c.ask("Phút (0-59)",default="0")
                        if c.confirm(("Đặt" if act=="on" else "Tắt")+" lịch preload cho "+d+"?"):
                            c.show(ex2.preload_schedule(m,d,act,h,mi))
            elif ch=="03":
                c.show(ex2.php_opcache(m,"status"))
                if c.confirm("Xóa cache OPCache (reload OLS)?"): c.show(ex2.php_opcache(m,"reset"))
            elif ch=="04":
                if c.confirm("Chạy benchmark PHP?"): c.show(ex2.php_speed())
            elif ch=="05":
                d=_pick_site(m,c)
                if d:
                    c.show(ex2.php_open_basedir(m,d,"status"))
                    act=c.ask("Hành động",choices=["on","off","status"],default="status")
                    if act!="status" and c.confirm(("Bật" if act=="on" else "Tắt")+" open_basedir cho "+d+"?"):
                        c.show(ex2.php_open_basedir(m,d,act))
            elif ch=="06":
                c.show(ex2.backup_prune_schedule(m,"status"))
                act=c.ask("Hành động",choices=["on","off","status"],default="status")
                if act=="status": c.show(ex2.backup_prune_schedule(m,"status"))
                else:
                    days=c.ask("Xóa backup cũ hơn bao nhiêu ngày",default="30")
                    if c.confirm(("Bật" if act=="on" else "Tắt")+" lịch tự xóa backup?"):
                        c.show(ex2.backup_prune_schedule(m,act,days))
            elif ch=="07":
                c.show(ex2.hostname_get())
                name=c.ask("Hostname mới (trống = giữ nguyên)",default="").strip()
                if name and c.confirm("Đổi hostname thành "+name+"?"): c.show(ex2.hostname_set(m,name))
            elif ch=="08":
                user=_ask_text(c,"User SSH/SFTP")
                pw=c.ask("Mật khẩu mới (>=12 ký tự)",default="",password=True)
                if c.confirm("Đổi mật khẩu user "+user+"?"): c.show(ex2.ssh_password(m,user,pw))
            elif ch=="09":
                c.show(ex2.ssh_timeout(m,"show"))
                act=c.ask("Hành động",choices=["set","off","show"],default="show")
                if act=="show": c.show(ex2.ssh_timeout(m,"show"))
                elif act=="off":
                    if c.confirm("Tắt timeout SSH (xóa ClientAliveInterval)?"): c.show(ex2.ssh_timeout(m,"off"))
                else:
                    sec_=c.ask("Timeout giây (30-3600)",default="300")
                    if c.confirm("Đặt timeout SSH "+sec_+" giây?"): c.show(ex2.ssh_timeout(m,"set",sec_))
            elif ch=="10":
                c.show(ex2.ssh_port(m,"show"))
                act=c.ask("Hành động",choices=["set","off","show"],default="show")
                if act=="show": c.show(ex2.ssh_port(m,"show"))
                elif act=="off":
                    if c.confirm("Bỏ cấu hình Port riêng (về mặc định 22)?"): c.show(ex2.ssh_port(m,"off"))
                else:
                    port=c.ask("Port SSH (1-65535)",default="22")
                    if c.confirm("Đặt port SSH "+port+" (nhớ mở firewall trước khi đăng nhập lại)?"): c.show(ex2.ssh_port(m,"set",port))
            elif ch=="11":
                c.show(ex2.db_slowlog(m,"status"))
                act=c.ask("Hành động",choices=["status","on","off","view"],default="status")
                if act=="on":
                    sec_=c.ask("Ngưỡng giây",default="2")
                    if c.confirm("Bật slow query log (ngưỡng "+sec_+"s)?"): c.show(ex2.db_slowlog(m,"on",sec_))
                elif act=="off":
                    if c.confirm("Tắt slow query log?"): c.show(ex2.db_slowlog(m,"off"))
                elif act=="view": c.show(ex2.db_slowlog(m,"view",lines=_ask_lines(c)))
                else: c.show(ex2.db_slowlog(m,"status"))
            elif ch=="12":
                if c.confirm("Đo tốc độ internet (tải 5MB)?"): c.show(ex2.net_speed())
            elif ch=="13":
                d=_pick_site(m,c)
                if d: c.show(ex2.htaccess_show(m,d))
            elif ch=="14": c.show(ex2.db_config_show())
            elif ch=="15": c.show(ex2.php_ini_show())
        except ERRORS as e: c.print("Lỗi: "+str(e))
        _pause(c)

MAIN_ACTIONS={
 "01":h_server,"02":h_sites,"03":h_create_wp,"04":h_create_static,"05":h_info,"06":h_check,"07":h_delete,
 "08":menu_wp,"09":h_search,"10":h_vhost_list,"11":h_ols_test,"12":h_vhost_create,"13":h_register,
 "14":h_ssl_issue,"15":h_ssl_list,"16":h_ssl_manage,"17":h_db_list,"18":h_db_create,"19":h_db_pass,
 "20":h_backups,"21":h_backup_files,"22":h_backup_db,"23":h_restore_stage,"24":menu_transfer,
 "25":h_service_status,"26":h_service,"27":h_log_ols,"28":h_log_site,"29":h_log_journal,
 "30":h_diagnose,"31":h_checkpoint,"32":h_panel,"33":h_sites_check_all,
 "34":h_db_drop,"35":h_db_users,"36":h_db_opt_all,"37":h_db_repair_all,"38":h_db_exec,
 "39":h_backup_delete,"40":h_log_clear,"41":h_log_follow,
 "42":h_ssl_delete,"43":h_ssl_expand,"44":menu_domain,"45":menu_dbx,"46":menu_backx,
 "47":menu_disk,"48":menu_phpx,"49":menu_res,"50":menu_sec,"51":h_quota,"52":h_guard,"53":menu_siteops,
 "54":menu_sys2,
}

def _menu(m,c):
    while True:
        c.header(system())
        c.options("MENU CHÍNH",MAIN_ITEMS,2)
        ch=_choose(c,"Chọn (vd 1)",MAIN_ITEMS)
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
    for n in ["status","adopt","sites","backups","events","checkpoint","menu","cert-list","vhost-list","ols-test","diagnose","server-info","site-check-all","db-optimize-all","db-repair-all"]:cmd(n)
    q=cmd("db-users");q.add_argument("--defaults",default="/root/bm-db.cnf")
    q=cmd("db-drop","database");q.add_argument("--defaults",default="/root/bm-db.cnf");q.add_argument("--yes",action="store_true")
    q=cmd("db-exec","sql");q.add_argument("--defaults",default="/root/bm-db.cnf");q.add_argument("--yes",action="store_true")
    q=cmd("backup-delete","id");q.add_argument("--yes",action="store_true")
    q=cmd("log-clear","which");q.add_argument("--yes",action="store_true")
    q=cmd("site-log-clear","domain","kind");q.add_argument("--yes",action="store_true")
    q=cmd("site-log-follow","domain","kind");q.add_argument("--lines",type=int,default=50)
    q=cmd("wp-update-all","domain");q.add_argument("--yes",action="store_true")
    q=cmd("wp-downgrade-core","domain","version");q.add_argument("--yes",action="store_true")
    q=cmd("wp-downgrade-plugin","domain","slug","version");q.add_argument("--yes",action="store_true")
    q=cmd("wp-reinstall-core","domain");q.add_argument("--yes",action="store_true")
    q=cmd("wp-url","domain","url");q.add_argument("--yes",action="store_true")
    q=cmd("wp-heartbeat","domain","action");q.add_argument("--yes",action="store_true")
    q=cmd("wp-xmlrpc","domain","action");q.add_argument("--yes",action="store_true")
    q=cmd("wp-spam","domain");q.add_argument("--yes",action="store_true")
    q=cmd("wp-socket","domain","action");q.add_argument("--yes",action="store_true")
    q=cmd("wp-memory","domain","size");q.add_argument("--yes",action="store_true")
    cmd("wp-scan-base64","domain")
    q=cmd("domain-alias-add","domain","alias");q.add_argument("--yes",action="store_true")
    q=cmd("domain-alias-remove","domain","alias");q.add_argument("--yes",action="store_true")
    q=cmd("domain-redirect-set","domain","url");q.add_argument("--yes",action="store_true")
    q=cmd("domain-redirect-remove","domain");q.add_argument("--yes",action="store_true")
    q=cmd("ssl-redirect","domain","action");q.add_argument("--yes",action="store_true")
    q=cmd("ssl-delete","domain");q.add_argument("--yes",action="store_true")
    q=cmd("ssl-expand","domain");q.add_argument("--email");q.add_argument("--yes",action="store_true")
    q=cmd("wp-reinstall-all","domain");q.add_argument("--yes",action="store_true")
    q=cmd("wp-multisite","domain");q.add_argument("--subdomains",action="store_true");q.add_argument("--yes",action="store_true")
    q=cmd("wp-db-prefix","domain","prefix");q.add_argument("--yes",action="store_true")
    q=cmd("wp-db-connect","domain","--db","--user","--password");q.add_argument("--host",default="localhost");q.add_argument("--yes",action="store_true")
    q=cmd("db-optimize-schedule","action");q.add_argument("--hour",default="3");q.add_argument("--minute",default="0");q.add_argument("--yes",action="store_true")
    q=cmd("wp-db-wipe","domain");q.add_argument("--yes",action="store_true")
    q=cmd("db-engine","database","engine");q.add_argument("--defaults",default="/root/bm-db.cnf");q.add_argument("--yes",action="store_true")
    q=cmd("restore-live-db","id");q.add_argument("--yes",action="store_true")
    q=cmd("restore-live-files","id");q.add_argument("--yes",action="store_true")
    q=cmd("backup-schedule","domain","action");q.add_argument("--kind",choices=["files","db"],default="files");q.add_argument("--hour",default="2");q.add_argument("--minute",default="0");q.add_argument("--yes",action="store_true")
    q=cmd("backup-prune","days");q.add_argument("--domain");q.add_argument("--yes",action="store_true")
    q=cmd("rclone-upload","id","remote");q.add_argument("--yes",action="store_true")
    cmd("rclone-list","remote")
    q=cmd("rclone-download","remote","filename");q.add_argument("--yes",action="store_true")
    q=cmd("rclone-delete","remote","filename");q.add_argument("--yes",action="store_true")
    q=cmd("site-quota","domain");q.add_argument("--set",dest="limit");q.add_argument("--yes",action="store_true")
    cmd("disk-info")
    q=cmd("disk-files");q.add_argument("domain",nargs="?")
    q=cmd("disk-dirs");q.add_argument("domain",nargs="?")
    cmd("php-get")
    q=cmd("php-set","key","value");q.add_argument("--yes",action="store_true")
    q=cmd("php-jit","action");q.add_argument("--yes",action="store_true")
    q=cmd("php-reset");q.add_argument("--yes",action="store_true")
    q=cmd("php-extension","action","name");q.add_argument("--yes",action="store_true")
    q=cmd("top");q.add_argument("--lines",type=int,default=15)
    cmd("bandwidth")
    q=cmd("ping");q.add_argument("host",nargs="?",default="1.1.1.1")
    q.add_argument("--count",type=int,default=4)
    q=cmd("hotlink","domain","action");q.add_argument("--yes",action="store_true")
    q=cmd("hotlink-bypass","domain","alias");q.add_argument("--yes",action="store_true")
    q=cmd("site-fix-perms","domain");q.add_argument("--yes",action="store_true")
    q=cmd("security-scan");q.add_argument("domain",nargs="?");q.add_argument("--fix",action="store_true");q.add_argument("--yes",action="store_true")
    cmd("security-baseline","domain")
    q=cmd("security-honeypot","domain","action");q.add_argument("--yes",action="store_true")
    q=cmd("ip-block","ip");q.add_argument("--minutes",type=int,default=1440);q.add_argument("--reason",default="manual");q.add_argument("--yes",action="store_true")
    q=cmd("ip-unblock","ip");q.add_argument("--yes",action="store_true")
    q=cmd("ip-unblock-all");q.add_argument("--yes",action="store_true")
    cmd("ip-list")
    q=cmd("guard-alert-set");q.add_argument("--to");q.add_argument("--host");q.add_argument("--port",type=int);q.add_argument("--user");q.add_argument("--password");q.add_argument("--from",dest="sender");q.add_argument("--disable",action="store_true");q.add_argument("--enable",action="store_true");q.add_argument("--yes",action="store_true")
    cmd("guard-alert-test")
    q=cmd("guard-daemon","action");q.add_argument("--yes",action="store_true")
    q=cmd("guard-watch");q.add_argument("--loop",action="store_true");q.add_argument("--once",action="store_true");q.add_argument("--interval",type=int,default=15)
    cmd("guard-status")
    q=cmd("guard-auto","action");q.add_argument("--yes",action="store_true")
    q=cmd("guard-harden","domain","action");q.add_argument("--yes",action="store_true")
    q=cmd("guard-quarantine");q.add_argument("domain",nargs="?")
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
    for n in ("hsts","badbot","aicrawler","direct-ip-block","site-lock"):
        q=cmd(n,"domain","action");q.add_argument("--yes",action="store_true")
    q=cmd("site-log-query","domain");q.add_argument("--query",default="");q.add_argument("--kind",choices=["access","error"],default="access");q.add_argument("--lines",type=int,default=100)
    cmd("site-source-size","domain")
    q=cmd("site-source-clear","domain");q.add_argument("--yes",action="store_true")
    cmd("trash-list")
    q=cmd("trash-site","domain");q.add_argument("--yes",action="store_true")
    q=cmd("trash-restore","id");q.add_argument("--yes",action="store_true")
    q=cmd("trash-purge");q.add_argument("id",nargs="?");q.add_argument("--yes",action="store_true")
    q=cmd("trash-config","action");q.add_argument("--days",type=int);q.add_argument("--yes",action="store_true")
    q=cmd("site-cron-add","domain","schedule","command");q.add_argument("--yes",action="store_true")
    cmd("site-cron-list","domain")
    q=cmd("site-cron-remove","domain","index");q.add_argument("--yes",action="store_true")
    q=cmd("db-user-password","user","host");q.add_argument("--password",required=True);q.add_argument("--defaults",default="/root/bm-db.cnf");q.add_argument("--yes",action="store_true")
    q=cmd("guard-telegram-set");q.add_argument("--token");q.add_argument("--chat-id");q.add_argument("--base");q.add_argument("--enable",action="store_true");q.add_argument("--disable",action="store_true");q.add_argument("--yes",action="store_true")
    cmd("guard-telegram-get")
    q=cmd("guard-telegram-test");q.add_argument("--yes",action="store_true")
    q=cmd("guard-ssh-alert","action");q.add_argument("--yes",action="store_true")
    q=cmd("expiry-check");q.add_argument("--domain",action="append",default=[])
    q=cmd("expiry-schedule","action");q.add_argument("--yes",action="store_true")
    q=cmd("preload","domain");q.add_argument("--max-urls",type=int,default=50);q.add_argument("--yes",action="store_true")
    q=cmd("preload-schedule","domain","action");q.add_argument("--hour",default="4");q.add_argument("--minute",default="0");q.add_argument("--yes",action="store_true")
    q=cmd("php-opcache","action");q.add_argument("--yes",action="store_true")
    q=cmd("php-speed");q.add_argument("--iterations",type=int,default=1500000)
    q=cmd("php-open-basedir","domain","action");q.add_argument("--yes",action="store_true")
    q=cmd("backup-prune-schedule","action");q.add_argument("--days",type=int,default=30);q.add_argument("--yes",action="store_true")
    cmd("hostname-show")
    q=cmd("hostname-set","name");q.add_argument("--yes",action="store_true")
    q=cmd("ssh-password","user");q.add_argument("--password",required=True);q.add_argument("--yes",action="store_true")
    q=cmd("ssh-timeout","action");q.add_argument("--seconds",type=int);q.add_argument("--yes",action="store_true")
    q=cmd("ssh-port","action");q.add_argument("--port",type=int);q.add_argument("--yes",action="store_true")
    q=cmd("db-slowlog","action");q.add_argument("--seconds",type=float);q.add_argument("--lines",type=int,default=100);q.add_argument("--defaults",default="/root/bm-db.cnf");q.add_argument("--yes",action="store_true")
    q=cmd("net-speed");q.add_argument("--size-mb",type=int,default=5)
    cmd("htaccess-show","domain")
    q=cmd("db-config-show");q.add_argument("--defaults",default="/root/bm-db.cnf")
    cmd("php-ini-show")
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
        elif c=="security-scan":
            if a.fix and not a.yes:raise BMError("Cần --yes khi dùng --fix.")
            v=sec.security_scan(m,a.domain,fix=a.fix,notify=True) if a.domain else sec.security_scan_all(m,fix=a.fix,notify=True)
        elif c=="security-baseline":v=sec.security_baseline(m,a.domain)
        elif c=="security-honeypot":
            if not a.yes:raise BMError("Cần --yes.")
            v=sec.honeypot_set(m,a.domain,a.action)
        elif c=="ip-block":
            if not a.yes:raise BMError("Cần --yes.")
            v=sec.ip_block(m,a.ip,a.reason,a.minutes)
        elif c=="ip-unblock":
            if not a.yes:raise BMError("Cần --yes.")
            v=sec.ip_unblock(m,a.ip)
        elif c=="ip-unblock-all":
            if not a.yes:raise BMError("Cần --yes.")
            v=sec.ip_unblock_all(m)
        elif c=="ip-list":v=sec.ip_list(m)
        elif c=="guard-alert-set":
            if not a.yes:raise BMError("Cần --yes.")
            v=sec.alert_set(m,to=a.to,host=a.host,port=a.port,user=a.user,password=a.password,sender=a.sender,
                            enabled=(False if a.disable else (True if a.enable else None)))
        elif c=="guard-alert-test":v=sec.alert_test(m)
        elif c=="guard-daemon":
            if a.action in ("on","off") and not a.yes:raise BMError("Cần --yes.")
            v=sec.daemon_set(m,a.action)
        elif c=="guard-watch":v=sec.guard_watch(m,loop=a.loop,once=a.once,interval=a.interval)
        elif c=="guard-status":v=sec.guard_status(m)
        elif c=="guard-auto":
            if not a.yes:raise BMError("Cần --yes.")
            if a.action not in ("on","off"):raise BMError("Hành động phải là on/off.")
            v=sec.guard_auto_set(m,a.action=="on")
        elif c=="guard-harden":
            if a.action in ("on","off") and not a.yes:raise BMError("Cần --yes.")
            v=sec.harden_set(m,a.domain,a.action)
        elif c=="guard-quarantine":v=sec.quarantine_list(m,a.domain)
        elif c in ("hsts","badbot","aicrawler","direct-ip-block","site-lock"):
            fn={"hsts":so.hsts_set,"badbot":so.badbot_set,"aicrawler":so.aicrawler_set,"direct-ip-block":so.direct_ip_block,"site-lock":so.site_lock}[c]
            if a.action!="status" and not a.yes:raise BMError("Cần --yes.")
            v=fn(m,a.domain,a.action)
        elif c=="site-log-query":v=so.site_log_query(m,a.domain,a.query,a.kind,a.lines)
        elif c=="site-source-size":v=so.site_source_size(m,a.domain)
        elif c=="site-source-clear":
            if not a.yes:raise BMError("Cần --yes.")
            v=so.site_source_clear(m,a.domain)
        elif c=="trash-list":v=so.trash_list(m)
        elif c=="trash-site":
            if not a.yes:raise BMError("Cần --yes.")
            v=so.site_trash(m,a.domain)
        elif c=="trash-restore":
            if not a.yes:raise BMError("Cần --yes.")
            v=so.trash_restore(m,a.id)
        elif c=="trash-purge":
            if not a.yes:raise BMError("Cần --yes.")
            v=so.trash_purge(m,a.id)
        elif c=="trash-config":
            if a.action!="status" and not a.yes:raise BMError("Cần --yes.")
            v=so.trash_config(m,a.action,a.days)
        elif c=="site-cron-add":
            if not a.yes:raise BMError("Cần --yes.")
            v=so.site_cron_add(m,a.domain,a.schedule,a.command)
        elif c=="site-cron-list":v=so.site_cron_list(m,a.domain)
        elif c=="site-cron-remove":
            if not a.yes:raise BMError("Cần --yes.")
            v=so.site_cron_remove(m,a.domain,a.index)
        elif c=="db-user-password":
            if not a.yes:raise BMError("Cần --yes.")
            v=so.db_user_password(m,a.user,a.host,a.password,a.defaults)
        elif c=="guard-telegram-set":
            if not a.yes:raise BMError("Cần --yes.")
            v=sec.telegram_set(m,token=a.token,chat_id=a.chat_id,base=a.base,enabled=(False if a.disable else (True if a.enable else None)))
        elif c=="guard-telegram-get":v=sec.telegram_get(m)
        elif c=="guard-telegram-test":
            if not a.yes:raise BMError("Cần --yes.")
            v=sec.telegram_test(m)
        elif c=="guard-ssh-alert":
            if a.action!="status" and not a.yes:raise BMError("Cần --yes.")
            v=sec.ssh_alert_set(m,a.action)
        elif c=="expiry-check":v=so.expiry_check(m,a.domain)
        elif c=="expiry-schedule":
            if a.action!="status" and not a.yes:raise BMError("Cần --yes.")
            v=so.expiry_schedule(m,a.action)
        elif c=="preload":
            if not a.yes:raise BMError("Cần --yes.")
            v=ex2.preload_site(m,a.domain,a.max_urls)
        elif c=="preload-schedule":
            if a.action!="status" and not a.yes:raise BMError("Cần --yes.")
            v=ex2.preload_schedule(m,a.domain,a.action,a.hour,a.minute)
        elif c=="php-opcache":
            if a.action=="reset" and not a.yes:raise BMError("Cần --yes.")
            v=ex2.php_opcache(m,a.action)
        elif c=="php-speed":v=ex2.php_speed(a.iterations)
        elif c=="php-open-basedir":
            if a.action!="status" and not a.yes:raise BMError("Cần --yes.")
            v=ex2.php_open_basedir(m,a.domain,a.action)
        elif c=="backup-prune-schedule":
            if a.action!="status" and not a.yes:raise BMError("Cần --yes.")
            v=ex2.backup_prune_schedule(m,a.action,a.days)
        elif c=="hostname-show":v=ex2.hostname_get()
        elif c=="hostname-set":
            if not a.yes:raise BMError("Cần --yes.")
            v=ex2.hostname_set(m,a.name)
        elif c=="ssh-password":
            if not a.yes:raise BMError("Cần --yes.")
            v=ex2.ssh_password(m,a.user,a.password)
        elif c=="ssh-timeout":
            if a.action in ("set","off") and not a.yes:raise BMError("Cần --yes.")
            v=ex2.ssh_timeout(m,a.action,a.seconds)
        elif c=="ssh-port":
            if a.action in ("set","off") and not a.yes:raise BMError("Cần --yes.")
            v=ex2.ssh_port(m,a.action,a.port)
        elif c=="db-slowlog":
            if a.action in ("on","off") and not a.yes:raise BMError("Cần --yes.")
            v=ex2.db_slowlog(m,a.action,a.seconds,a.lines,a.defaults)
        elif c=="net-speed":v=ex2.net_speed(m,a.size_mb)
        elif c=="htaccess-show":v=ex2.htaccess_show(m,a.domain)
        elif c=="db-config-show":v=ex2.db_config_show(a.defaults)
        elif c=="php-ini-show":v=ex2.php_ini_show()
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
        elif c=="site-quota":
            if a.limit is not None and not a.yes:raise BMError("Cần --yes.")
            v=sv.site_quota(m,a.domain,a.limit)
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
        elif c=="site-check-all":v=mo.sites_check_all(m)
        elif c=="db-users":v=mo.db_users(a.defaults)
        elif c=="db-optimize-all":v=mo.db_optimize_all(m)
        elif c=="db-repair-all":v=mo.db_repair_all(m)
        elif c=="db-drop":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.db_drop(m,a.defaults,a.database)
        elif c=="db-exec":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.db_exec(m,a.defaults,a.sql)
        elif c=="backup-delete":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.delete_backup(m,a.id)
        elif c=="log-clear":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.truncate_log(a.which)
        elif c=="site-log-clear":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.clear_site_log(m,a.domain,a.kind)
        elif c=="site-log-follow":v=mo.site_log_follow(m,a.domain,a.kind,a.lines)
        elif c=="wp-update-all":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.wp_update_all(m,a.domain)
        elif c=="wp-downgrade-core":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.wp_downgrade_core(m,a.domain,a.version)
        elif c=="wp-downgrade-plugin":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.wp_downgrade_plugin(m,a.domain,a.slug,a.version)
        elif c=="wp-reinstall-core":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.wp_reinstall_core(m,a.domain)
        elif c=="wp-url":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.wp_set_url(m,a.domain,a.url)
        elif c in ("wp-heartbeat","wp-xmlrpc","wp-socket"):
            if not a.yes:raise BMError("Cần --yes.")
            fn={"wp-heartbeat":mo.wp_heartbeat,"wp-xmlrpc":mo.wp_xmlrpc,"wp-socket":mo.wp_db_socket}[c]
            v=fn(m,a.domain,a.action)
        elif c=="wp-spam":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.wp_delete_spam(m,a.domain)
        elif c=="wp-memory":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.wp_memory_limit(m,a.domain,a.size)
        elif c=="wp-scan-base64":v=mo.wp_base64_scan(m,a.domain)
        elif c=="domain-alias-add":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.domain_alias_add(m,a.domain,a.alias)
        elif c=="domain-alias-remove":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.domain_alias_remove(m,a.domain,a.alias)
        elif c=="domain-redirect-set":
            if not a.yes:raise BMError("Cần --yes.")
            v=sv.domain_redirect_set(m,a.domain,a.url)
        elif c=="domain-redirect-remove":
            if not a.yes:raise BMError("Cần --yes.")
            v=sv.domain_redirect_remove(m,a.domain)
        elif c=="ssl-redirect":
            if not a.yes:raise BMError("Cần --yes.")
            v=sv.ssl_redirect(m,a.domain,a.action)
        elif c=="ssl-delete":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.ssl_delete(m,a.domain)
        elif c=="ssl-expand":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.ssl_expand(m,a.domain,a.email)
        elif c=="wp-reinstall-all":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.wp_reinstall_all(m,a.domain)
        elif c=="wp-multisite":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.wp_multisite(m,a.domain,a.subdomains)
        elif c=="wp-db-prefix":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.wp_change_prefix(m,a.domain,a.prefix)
        elif c=="wp-db-connect":
            if not a.yes:raise BMError("Cần --yes.")
            if not (a.db and a.user and a.password):raise BMError("Cần --db, --user, --password.")
            v=mo.wp_db_connect(m,a.domain,a.db,a.user,a.password,a.host)
        elif c=="db-optimize-schedule":
            if a.action=="on" and not a.yes:raise BMError("Cần --yes.")
            v=mo.db_optimize_schedule(m,a.action,a.hour,a.minute)
        elif c=="wp-db-wipe":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.wp_db_wipe(m,a.domain)
        elif c=="db-engine":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.db_convert_engine(m,a.defaults,a.database,a.engine)
        elif c=="restore-live-db":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.restore_live_db(m,a.id)
        elif c=="restore-live-files":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.restore_live_files(m,a.id)
        elif c=="backup-schedule":
            if a.action=="on" and not a.yes:raise BMError("Cần --yes.")
            v=mo.backup_schedule(m,a.action,a.domain,a.kind,a.hour,a.minute)
        elif c=="backup-prune":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.backup_prune(m,a.days,a.domain)
        elif c=="rclone-upload":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.rclone_upload(m,a.id,a.remote)
        elif c=="rclone-list":v=mo.rclone_cloud_list(a.remote)
        elif c=="rclone-download":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.rclone_download(m,a.remote,a.filename)
        elif c=="rclone-delete":
            if not a.yes:raise BMError("Cần --yes.")
            v=mo.rclone_delete(m,a.remote,a.filename)
        elif c=="disk-info":v=sv.disk_info()
        elif c=="disk-files":v=sv.large_files(m,a.domain,20)
        elif c=="disk-dirs":v=sv.site_large_dirs(m,a.domain,15) if a.domain else sv.server_large_dirs(15)
        elif c=="php-get":v=sv.php_get()
        elif c=="php-set":
            if not a.yes:raise BMError("Cần --yes.")
            v=sv.php_set(m,a.key,a.value)
        elif c=="php-jit":
            if not a.yes:raise BMError("Cần --yes.")
            v=sv.php_jit(m,a.action)
        elif c=="php-reset":
            if not a.yes:raise BMError("Cần --yes.")
            v=sv.php_reset(m)
        elif c=="php-extension":
            if not a.yes:raise BMError("Cần --yes.")
            v=sv.php_extension(m,a.action,a.name)
        elif c=="top":v=sv.top_snapshot(a.lines)
        elif c=="bandwidth":v=sv.bandwidth()
        elif c=="ping":v=sv.ping_test(a.host,a.count)
        elif c=="hotlink":
            if not a.yes:raise BMError("Cần --yes.")
            v=sv.hotlink_set(m,a.domain,a.action)
        elif c=="hotlink-bypass":
            if not a.yes:raise BMError("Cần --yes.")
            v=sv.hotlink_bypass_add(m,a.domain,a.alias)
        elif c=="site-fix-perms":
            if not a.yes:raise BMError("Cần --yes.")
            v=sv.site_fix_perms(m,a.domain)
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
    except EOFError:return 0
    except KeyboardInterrupt:return 130
if __name__=="__main__":raise SystemExit(main())
