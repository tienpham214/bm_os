"""Build reference matrix using RC1 CSV from user-supplied previous project.
Only labels and IDs used; no upstream implementation paths or commands copied.
"""
import csv,sys, pathlib,collections
src=pathlib.Path(sys.argv[1]);root=pathlib.Path(__file__).resolve().parent.parent
rows=list(csv.DictReader(src.open(encoding="utf-8-sig")))
assert len(rows)==318 and {int(r["ID"]) for r in rows}==set(range(1,319))
# L: local tested capability, A: adapter exists, target integration not tested,
# P: partial/replacement, N: not implemented. No claims based on menu links alone.
items={}
def setids(ids,status,command,note):
 for i in ids:
  assert i not in items,i
  items[i]=(status,command,note)
L="L - Kiểm thử cục bộ"; A="A - Adapter chưa kiểm thử tích hợp"; P="P - Một phần / thay thế"; N="N - Chưa triển khai"
setids([1,11,35,50,60,78,104,145,158,173,176,188,222,247,253,278],P,"menu / --help","Nhóm điều hướng/đặc tả; không đồng nghĩa mọi chức năng con đã có.")
setids([2],A,"wp DOMAIN core-update","WP-CLI, cần backup riêng trước.")
setids([3],A,"wp DOMAIN plugins-update","WP-CLI.")
setids([4],A,"wp DOMAIN themes-update","WP-CLI.")
setids([6],A,"wp DOMAIN version","WP-CLI.")
setids([13],A,"wp DOMAIN rewrite","WP-CLI, không thêm rule OLS.")
setids([14],A,"wp DOMAIN maintenance-on/off","Chỉ WP maintenance mode.")
setids([17],A,"wp DOMAIN thumbnail","WP-CLI.")
setids([18],P,"wp DOMAIN cron-off/on","Chỉ hằng DISABLE_WP_CRON; chưa tự tạo cron Linux.")
setids([23],A,"wp DOMAIN file-edit-off/on","WP-CLI config.")
setids([24],A,"wp-search DOMAIN OLD NEW [--apply]","Mặc định dry-run, test mock.")
setids([25],A,"wp DOMAIN transients","WP-CLI.")
setids([29],P,"wp DOMAIN autoload","Đếm option, chưa phân tích kích thước từng option.")
setids([32],A,"wp DOMAIN debug-on/off","WP-CLI.")
setids([33],A,"wp DOMAIN salt","WP-CLI.")
setids([36],P,"register + draft-vhost","Registry và file draft kiểm thử; chưa tự map listener, tạo user hay kích hoạt site.")
setids([37],P,"unregister DOMAIN --yes","Chỉ xóa registry, không xóa domain thật.")
setids([38],L,"sites","Registry SQLite, kiểm thử thực tế.")
setids([51],P,"ssl DOMAIN issue --email ... --yes","Certbot webroot; chưa thử ACME, chưa tự cài cert vào OLS.")
setids([54],P,"ssl DOMAIN renew [--yes] / renew-test","Certbot, chưa live; không có EAB thương mại hay reload tự động.")
setids([57],A,"ssl DOMAIN inspect","Xem cert local LetsEncrypt, chưa thử live.")
setids([61],P,"database CLIENT create --db NAME --yes","Tạo schema, không tự tạo/grant user.")
setids([63],A,"database CLIENT list","MariaDB client.")
setids([65],A,"database CLIENT sizes","MariaDB query.")
setids([68,70],P,"wp DOMAIN db-optimize / db-repair","Theo site, không toàn bộ DB; chưa tích hợp.")
setids([73],A,"service mariadb restart --yes","Không force; systemctl chưa live.")
setids([76],P,"database CLIENT list/sizes/create","Không mở SQL shell tùy ý.")
setids([79],P,"backup DOMAIN files + backup DOMAIN db","Hai artifact riêng; adapter backup chưa chạy với root/site thật.")
setids([80],P,"restore-stage ID DEST","Giải nén staging thực tế, không restore live.")
setids([81],A,"backup DOMAIN db","WP-CLI export; chưa thử MariaDB thật.")
setids([82],P,"restore-stage ID DEST","SQL staging, chưa import live.")
setids([83,85],P,"docs / cron thủ công","Chưa có lịch tự động trong manager; hướng dẫn admin.")
setids([90],P,"restic backup --id ID","Restic dedup bản lưu riêng, không incremental trực tiếp site.")
setids([91],P,"restic-restore-stage SNAPSHOT DEST","Chưa tích hợp; không restore live.")
setids([100,101],P,"backup DOMAIN db/files","SQL/tar.gz cố định, không đổi định dạng.")
setids([103],A,"wp DOMAIN download --yes","Tải WordPress qua WP-CLI, cần docroot đã đăng ký.")
setids([105,106,107],A,"service lsws|mariadb start|stop|restart --yes","Allowlist chỉ 2 service; chưa integration.")
setids([109],L,"status","Thăm dò phiên bản, không có binary mục tiêu trong lab.")
setids([123],P,"repair.sh --rollback-release","Rollback code BM, không tác động tác giả; chưa thử root.")
setids([128,129,130,131,132,133],N,"","Không bật WebAdmin OLS tự động; web BM là thành phần riêng.")
setids([134,135],P,"adopt / draft-vhost","Kiểm tra config và draft, không edit config live.")
setids([146],P,"status","PHP version detection only.")
setids([154],L,"status","Thăm dò PHP 8.3, binary mục tiêu chưa có.")
setids([164],A,"log ols-access","Đọc tail khi file tồn tại.")
setids([165],A,"log ols-error","Đọc tail khi file tồn tại.")
setids([177],A,"wp DOMAIN lscache-on","Plugin phải đã có; chưa integration.")
setids([178],A,"wp DOMAIN cache-status","WP-CLI plugin status.")
setids([183],A,"wp DOMAIN lscache-purge / object-cache-flush","WP-CLI, chưa integration.")
setids([194,195,255,256,257],L,"status / adopt","Đo hệ thống local, cgroup best effort.")
setids([231],P,"update.sh RELEASE.zip DIGEST","Cơ chế BM độc lập local verified artifact; chưa root/GitHub live.")
setids([238],P,"events / docs","Audit nội bộ, không gửi tác giả.")
setids([239],P,"status","Không đổi swap/ZRAM trong OpenVZ.")
setids([244,245,246],P,"rsync-remote / sftp / docs","Transfer backup artifact, không migrate live, không tự tạo tài khoản SSH.")
setids([258],P,"status / panel snapshot","Không live top/process table.")
setids([266,267],N,"","Ngoài phạm vi quản trị BM; không tái tạo liên kết tác giả.")
setids([268],P,"menu","Tiếng Việt chính, chưa đa ngôn ngữ.")
setids([269],L,"README.md / docs","Có tài liệu, QA và matrix.")
setids([285],P,"SSH","Dùng phiên SSH hiện tại, không mở shell từ panel.")
# 286-318 user scope has not been implemented, even if an admin counterpart exists.
out=[]
for r in rows:
 i=int(r["ID"]);label=r["Tên tính năng"]
 if i==1:label="Quản lý WordPress (menu)"
 status,cmd,note=items.get(i,(N,"","Chưa có triển khai độc lập."))
 if i>=286:status,cmd,note=N,"","Chưa có phân quyền self-service theo từng user; không tính chức năng admin tương ứng."
 out.append({"ID":i,"Nhóm tham chiếu":r["Nhóm"],"Tính năng tham chiếu":label,"Trạng thái V2":status,"Lệnh / vùng chức năng BM":cmd,"Giới hạn và bằng chứng":note})
p=root/"docs"/"MA_TRAN_318_V2.csv"
with p.open("w",encoding="utf-8-sig",newline="") as f:w=csv.DictWriter(f,fieldnames=out[0]);w.writeheader();w.writerows(out)
counts=collections.Counter(r["Trạng thái V2"] for r in out)
(root/"docs"/"MATRIX_SUMMARY.txt").write_text("\n".join(f"{k}: {v}" for k,v in sorted(counts.items()))+"\nTOTAL: 318\n")
print(counts)
