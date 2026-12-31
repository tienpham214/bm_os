# BM-OLS Manager Pro V2.0 · Independent Edition
**2.0.0-rc.18 — bản thử nghiệm quản lý độc lập, không phải bản production đầy đủ.**
- Website mới có home theo tên miền: `/home/<domain>/public_html`; mỗi website dùng Linux user riêng, home `711`, `wp-config.php` `600`, database/user MariaDB riêng.
- Mục 51 / lệnh `site-quota DOMAIN --set 500M --yes`: giới hạn dung lượng website bằng user quota của hệ điều hành (cần filesystem bật user quota).
- Mục 52 / nhóm lệnh `security-*`, `ip-*`, `guard-*`: quét webshell/mã độc, cách ly file, sửa WordPress core, honeypot, chặn IP bằng nftables, email cảnh báo SMTP và giám sát nền systemd. Cấu hình email cần tài khoản SMTP + mật khẩu ứng dụng; xem docs/SECURITY_GUARD.md.
- Mục 53 / nhóm lệnh `hsts`, `badbot`, `aicrawler`, `direct-ip-block`, `site-lock`, `trash-*`, `site-cron-*`, `site-source-*`, `site-log-query`, `db-user-password`, `guard-telegram-*`, `guard-ssh-alert`, `expiry-check`, `expiry-schedule`: HSTS, chặn bot/AI crawler/IP trực tiếp, khóa bảo trì 503, thùng rác website, cron job, quản lý mã nguồn, tìm log, đổi mật khẩu user DB, cảnh báo Telegram/SSH/hết hạn SSL–tên miền và cảnh báo dịch vụ ngừng. Đã test live một phần; xem docs/QA_REPORT.md mục rc.16.
- Mục 54 / nhóm lệnh `preload`, `preload-schedule`, `php-opcache`, `php-speed`, `php-open-basedir`, `backup-prune-schedule`, `hostname-show/set`, `ssh-password`, `ssh-timeout`, `ssh-port`, `db-slowlog`, `net-speed`, `htaccess-show`, `db-config-show`, `php-ini-show`: preload cache, lịch preload, OPCache, tốc độ PHP, open_basedir theo website, lịch xóa backup, hostname, SSH, slow query log, tốc độ internet và xem cấu hình. Đã test live rc.18; xem docs/QA_REPORT.md mục rc.18.

BM-OLS viết mới bằng Python 3.9+, SQLite, Rich, FastAPI và React/TypeScript theo mô hình UI component shadcn. Không nhúng Core/User/installer hay gọi máy chủ, API, GPG hoặc cơ chế cập nhật bên ngoài. Mã do TienPV viết lại; xem LICENSE và THIRD_PARTY_NOTICES.md. Tài liệu/ma trận RC1 chỉ dùng tham chiếu nghiệp vụ; không tuyên bố thay thế đủ 318 chức năng.

## 1. Máy đích và giới hạn
- Mục tiêu: Time4VPS AlmaLinux 9 (OpenVZ), 1 vCPU, 2GB RAM, 1TB. OLS 1.9.6, PHP 8.3, MariaDB 10.11 đã cài. Đây là mục tiêu, **chưa có kiểm thử trên máy đó**.
- Cài BM không cài lại OLS/MariaDB, không sửa DNF, network-scripts, firewall, SSH, kernel, ZRAM, swap, BBR, quota hay khởi động lại service.
- Không dùng Docker; SSH CLI khởi chạy khi cần. Web panel tùy chọn, chỉ đọc, một worker, localhost. Chưa benchmark RAM trên VPS.
- Không chạy song song installer khác. Nếu đã từng chạy installer dở dang, DB root có thể không còn quyền. Không reset DB hoặc xóa user. Cần quyền đăng nhập MariaDB hợp lệ từ admin hiện tại.
- Các tác vụ cần root manager, nhưng WP-CLI và dump/tar website chạy dưới UID của chủ website, không dùng --allow-root. Chỉ user Linux UID >=1000.
- **Đã có tạo website WordPress một bước: Linux user, docroot, database + DB user, WP-CLI download/config/install, vhost OLS + listener HTTP, reload OLS. HTTPS binding, import live, lịch tự động chưa có. Bảo mật có mục 52 (quét virus, honeypot, chặn IP, cảnh báo email, giám sát nền); chưa có antivirus YARA/ClamAV chuyên dụng, 2FA, chặn quốc gia, ModSecurity.**

## 2. Cài nhanh (một lệnh)
```bash
bash <(curl -fsSL https://raw.githubusercontent.com/tienpham214/bm_os/main/bootstrap.sh)
tienpv
sudo bm-ols adopt
```
Gõ `tienpv` để mở menu quản trị. Chạy với `--dry-run` để kiểm tra trước:
```bash
bash <(curl -fsSL https://raw.githubusercontent.com/tienpham214/bm_os/main/bootstrap.sh) --dry-run
```

## 2.1 Cài stack OLS/PHP/MariaDB (tùy chọn)
Máy sạch chưa có OpenLiteSpeed, PHP 8.3 hoặc MariaDB thì BM-OLS chỉ quản lý được sau khi cài stack. Lệnh một bước cài BM-OLS và stack:
```bash
bash <(curl -fsSL https://raw.githubusercontent.com/tienpham214/bm_os/main/bootstrap.sh) --with-stack --yes
```
Hoặc chỉ cài stack:
```bash
bash <(curl -fsSL https://raw.githubusercontent.com/tienpham214/bm_os/main/stack-install.sh) --yes
```
Script dùng repo LiteSpeed, MariaDB, EPEL và Remi-safe (thư viện PHP), không dùng mã WPTangToc. Nó cài OpenLiteSpeed 1.9.6, lsphp83 kèm extension WordPress, MariaDB 10.11, WP-CLI và Rich cho menu. Script cũng tạo `/root/bm-db.cnf` mode 600 cho admin DB local, rồi bật `lsws` và `mariadb`. Script bỏ qua cảnh báo cấu hình OLS mức WARN và chỉ dừng khi có lỗi ERROR. Script không đổi firewall, SSH, kernel, website hoặc vhost OLS hiện có. Sau khi xong, nếu chạy trong SSH tương tác, script mở luôn menu (`tienpv`).

## 3. Quản lý website
Kiểm tra docroot/owner thật trong OLS (không giả định /home/domain/html):
```bash
sudo bm-ols adopt
sudo bm-ols register example.com /home/site/public_html site
sudo bm-ols sites
sudo bm-ols wp example.com version
sudo bm-ols wp example.com plugins
sudo bm-ols wp example.com check
sudo bm-ols backup example.com files
sudo bm-ols backup example.com db
# Thao tác WP thay đổi cần xác nhận:
sudo bm-ols wp example.com core-update --yes
sudo bm-ols wp example.com plugins-update --yes
sudo bm-ols wp example.com themes-update --yes
sudo bm-ols wp example.com db-update --yes
sudo bm-ols wp-search example.com old.example new.example
# Khi đã kiểm tra dry-run và backup, thêm --apply nếu thực sự muốn sửa.
```
Tạo website WordPress mới hoàn chỉnh (khuyến nghị):
```bash
sudo bm-ols site-create example.com --email admin@example.com --title "Website của tôi" --admin-user admin --yes
# hoặc vào menu: sudo bm-ols menu -> 03 Tạo website WordPress
```
Lệnh tự tạo Linux user riêng, docroot `/home/USER/public_html`, database + DB user riêng, tải WordPress (locale vi), tạo `wp-config.php`, chạy `wp core install`, đặt permalink, tạo vhost OLS với LSAPI chạy đúng owner, thêm map vào listener HTTP, kiểm tra `openlitespeed -t` rồi reload `lsws`. Kết quả in URL, user/mật khẩu WP admin và DB (lưu lại ngay). Nếu thiếu hoặc sai ở bước nào, lệnh dừng và báo lỗi; chạy lại an toàn cho các bước đã xong. Sau đó trỏ DNS về IP server và mở TCP 80 nếu firewall ngoài chặn.

Vẫn dùng được các lệnh nâng cao: `register`, `wp DOMAIN download --yes` (chạy với owner site), `wp-install`, `draft-vhost`, `create-vhost DOMAIN`. `draft-vhost` chỉ sinh cấu hình tham khảo; `create-vhost` mới ghi cấu hình vào OLS. Không dùng một user chung cho các website.
`unregister DOMAIN --yes` chỉ xóa bản ghi, không xóa dữ liệu thực.

## 3.1 Menu quản trị (54 mục)
Gõ `tienpv` (hoặc `sudo bm-ols menu`) để mở menu 54 mục; nhập số ngắn như `1` hoặc `01` đều được, `0` để quay lại: thông tin server; danh sách, chi tiết, kiểm tra HTTP và xóa website; tạo website WordPress hoặc HTML/PHP; quản lý WordPress (plugin, mật khẩu admin, ngôn ngữ, cập nhật, cache, bảo trì, debug, cron, salts, tối ưu DB, tìm-thay URL); vhost OLS (danh sách, kiểm tra cấu hình, tạo vhost, đăng ký site có sẵn); SSL (cấp, danh sách, xem/gia hạn); database (danh sách, dung lượng, tạo, đổi mật khẩu DB của site); backup (files, DB, staging); transfer (Rsync/Restic/SFTP); dịch vụ OLS/MariaDB; log OLS, website, journal; chẩn đoán hệ thống; checkpoint/rollback; web panel snapshot.
Xóa website mặc định chỉ gỡ vhost và bỏ đăng ký; muốn xóa file hoặc database phải xác nhận riêng. Lệnh CLI mới: `site-info`, `site-check`, `site-static`, `site-delete`, `site-log`, `wp-plugin`, `wp-passwd`, `wp-lang`, `db-passwd`, `cert-list`, `vhost-list`, `ols-test`, `diagnose`, `journal`, `server-info`, `wp-update-all`, `wp-downgrade-core`, `wp-downgrade-plugin`, `wp-reinstall-core`, `wp-url`, `wp-heartbeat`, `wp-xmlrpc`, `wp-spam`, `wp-socket`, `wp-memory`, `wp-scan-base64`, `site-check-all`, `db-users`, `db-drop`, `db-exec`, `db-optimize-all`, `db-repair-all`, `backup-delete`, `log-clear`, `site-log-clear`, `site-log-follow`. Menu WordPress có 33 mục; menu chính có thêm kiểm tra tất cả website, xóa DB, tài khoản DB, tối ưu/sửa chữa DB ALL, chạy SQL, xóa backup, xóa log và xem log realtime.

Ngoài ra menu chính có thêm mục 42–50: xóa/mở rộng chứng chỉ SSL; submenu Domain (alias, redirect 301, redirect HTTPS); submenu Database (nối DB vào wp-config, hẹn lịch tối ưu DB, xóa trắng DB, đổi storage engine); submenu Backup nâng cao (phục hồi DB/files live có backup an toàn trước, hẹn lịch backup, xóa backup cũ, upload/tải/xóa cloud qua rclone); submenu Disk (dung lượng ổ, file/thư mục lớn); submenu PHP (upload_max_filesize, memory_limit, max_execution_time, max_input_time, max_input_vars, OPCache, JIT, disable_functions, cài/xóa extension, reset php.ini); submenu Tài nguyên (TOP, băng thông, ping); submenu Bảo mật (hotlink, bypass hotlink, redirect HTTPS, sửa quyền docroot). Lệnh CLI mới: domain-alias-add/remove, domain-redirect-set/remove, ssl-redirect, ssl-delete, ssl-expand, wp-reinstall-all, wp-multisite, wp-db-prefix, wp-db-connect, wp-db-wipe, db-optimize-schedule, db-engine, restore-live-db/files, backup-schedule, backup-prune, rclone-upload/list/download/delete, disk-info, disk-files, disk-dirs, php-get, php-set, php-jit, php-reset, php-extension, top, bandwidth, ping, hotlink, hotlink-bypass, site-fix-perms.

## 4. Database / SSL / service
Tạo file client riêng do root sở hữu mode 600. Không chèn mật khẩu vào command line, không dùng user root DB nếu không có quyền.
```ini
[client]
user=YOUR_AUTHORIZED_DB_ADMIN
password=YOUR_EXISTING_SECRET
socket=/var/lib/mysql/mysql.sock
```
Đường socket phải xác minh thực tế. Dùng `sudo bm-ols database /root/bm-db.cnf list`, `sizes`, `create --db site_db --yes`; create chỉ tạo schema, phải thiết lập DB user/grants riêng qua công cụ MariaDB. Không lưu credential DB trong SQLite.
```bash
sudo bm-ols ssl example.com issue --email admin@example.com --yes
sudo bm-ols ssl example.com inspect
sudo bm-ols ssl example.com renew-test
sudo bm-ols service lsws status
sudo bm-ols log ols-error --lines 100
```
Certbot webroot cần domain DNS chính xác, HTTP challenge 80 public, file challenge được OLS phục vụ. Không tự gắn chứng chỉ vào OLS, không tự reload sau renewal. Chưa live test ACME.

## 5. Backup, checkpoint, restore
Xem [BACKUP_SERVER.md](docs/BACKUP_SERVER.md). Hai bản backup files và DB riêng; không phải transaction nhất quán giữa code và DB. Tắt ghi hoặc maintenance trong cửa sổ bảo trì nếu cần consistency. Dùng kiểm tra dung lượng trước. Tar không đi qua mount point, không follow symlink; filter data khi staging restore. File backup/manifest private. SHA256 giúp phát hiện hỏng, không thay thế chữ ký.
```bash
sudo bm-ols backups
sudo bm-ols restore-stage BACKUP_ID /root/restore-review-01
sudo bm-ols checkpoint
sudo bm-ols rollback CHECKPOINT_ID --yes
```
Checkpoint chỉ SQLite registry; rollback giữ lịch sử audit và index backup. Không rollback code website, database, OLS, SSL, MariaDB. Restore chỉ staging, không sửa thư mục live. Cần admin thực hiện site import/cutover sau kiểm tra.

## 6. Web panel tùy chọn (read-only)
Không mở port 8765 ra Internet. Chạy dưới tài khoản không có sudo riêng, không cho đọc /var/lib/bm-ols. Snapshot chứa hostname, domain, số liệu resource và audit loại thao tác, không chứa path, DB password hay log full. Snapshot đọc được bởi local user nếu tạo mode 644: không dùng trên shared server nếu thông tin nhạy cảm, giới hạn parent bằng group ACL phù hợp.
```bash
# root:
install -d -m 0755 /var/lib/bm-panel
bm-ols publish-panel /var/lib/bm-panel/snapshot.json
# tạo account không sudo, nếu chưa có (thực hiện có chủ đích):
# useradd --system --create-home --shell /bin/bash bm-panel
# sudo -u bm-panel -H bash
# dưới account không root:
python3 -m venv ~/bm-panel-env
~/bm-panel-env/bin/pip install fastapi==0.115.12 uvicorn==0.34.3
export BM_PANEL_SNAPSHOT=/var/lib/bm-panel/snapshot.json
read -rsp 'Token dài ngẫu nhiên >=32 ký tự: ' BM_PANEL_TOKEN; echo
export BM_PANEL_TOKEN
export PYTHONPATH=/opt/bm-ols/current
~/bm-panel-env/bin/python -m bmols.api
```
Sinh token ngẫu nhiên bằng `openssl rand -hex 32` và lưu ở nơi an toàn. Không lưu token vào repo/URL. Panel bind localhost; từ máy quản trị mở tunnel:
```bash
ssh -N -L 8765:127.0.0.1:8765 YOUR_SSH_USER@YOUR_SERVER
```
Browser mở http://127.0.0.1:8765, nhập token. Dữ liệu demo được gắn nhãn, không phải VPS. Cập nhật snapshot thủ công qua SSH; không realtime. Có thể dùng root cron riêng để publish snapshot nếu muốn, không tự tạo lịch. Dừng panel bằng Ctrl+C. Frontend production đã build sẵn. Muốn tự build: `cd web && npm ci && npm run build`.

## 7. GitHub Releases và rollback manager
Repo do anh sở hữu, upload toàn bộ thư mục source (không upload state/backup/pw). Workflow tag build test và tạo draft release. Chưa push repo nào. Workflow và update chưa thử trên GitHub thật. Sau khi duyệt draft, upload ZIP và SHA256; tải ZIP trên server qua release chính thức của anh. Verify SHA256 nhận độc lập trước chạy:
```bash
bash update.sh /root/NEW_RELEASE.zip EXPECTED_64_HEX_SHA256
bash repair.sh --check
# Chỉ khi muốn rollback mã BM:
bash repair.sh --rollback-release
```
Update phiên bản mới cần sửa version của source/installer và không ghi đè release hiện hữu. Không dùng checksum từ cùng nguồn không tin cậy như một chữ ký; chưa có ký số release/cơ chế auto-update. Mã cài đặt chỉ thay /opt/bm-ols, /usr/bin/bm-ols và /usr/local/bin/bm-ols, state riêng.

## 8. Kiểm thử và license
- docs/MA_TRAN_318_V2.csv: đủ 318 dòng; phân loại trạng thái.
- docs/QA_REPORT.md: phạm vi kiểm thử, giới hạn, việc tiếp theo.
- docs/TEST_LOG.txt, docs/TUI_TEST.txt, docs/BROWSER_TEST.txt: dấu vết thử.
- LICENSE, THIRD_PARTY_NOTICES.md, licenses/: giấy phép.
- Mã nguồn nghiệp vụ và UI tự viết, không dùng code Core/User của bên thứ ba.
