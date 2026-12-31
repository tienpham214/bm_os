# Báo cáo kiểm thử thực tế trên server 195.181.243.247 (2026-12-31)

Phiên bản kiểm thử: BM-OLS 2.0.0-rc.10 (bắt đầu từ rc.5 có sẵn trên server).
Máy: AlmaLinux 9.5 (OpenVZ), 1 vCPU, 2 GB RAM, 1007 GB disk, OLS 1.9.6, PHP 8.3.38, MariaDB 10.11.20, WP-CLI (WordPress 7.2).
Mục tiêu: cài website WordPress chạy được, test toàn bộ chức năng quản trị, ghi lỗi và sửa mã nguồn, cập nhật server qua GitHub.

## 1. Kết luận nhanh

- Luồng tạo website WordPress một bước (menu 03) **đã chạy được** sau khi sửa lỗi: tạo user Linux, docroot, DB + DB user, tải WordPress, tạo wp-config, cài WP, tạo vhost OLS, listener cổng 80, reload OLS. Kiểm tra `http://<domain>/` trả về HTTP 200, `wp-admin` truy cập được.
- Đã sửa **10 lỗi thực tế** trên mã nguồn và cập nhật server qua GitHub (`bootstrap.sh`) đến bản **2.0.0-rc.10**.
- Còn một số giới hạn không phải lỗi mã nguồn (SSL cần domain thật trỏ về IP, HTTPS chưa gắn vào OLS, rclone/restic chưa cài, sftp/rsync-remote cần đích SSH). Xem mục 4.

## 2. Lỗi đã xác định và đã sửa

| # | Lỗi thực tế | Nguyên nhân / vị trí mã nguồn | Sửa trong commit |
|---|---|---|---|
| 1 | Thông báo lỗi không có stderr, khó tìm nguyên nhân (`runuser thất bại (exit 1)`) | `bmols/core.py` hàm `run()` không kèm stderr khi raise BMError | `147e1cd` (rc.6) |
| 2 | Chạy lại `site-create` sau lỗi tạo thêm user Linux mới (`demo2`) rồi báo "Domain đã đăng ký với docroot/owner khác" | `bmols/operations.py` hàm `_account()` không tái sử dụng owner đã đăng ký trong bảng `sites` | `147e1cd` (rc.6) |
| 3 | Chạy lại khi docroot đã tải mã WP nhưng chưa có `wp-config.php` bị dừng | `bmols/operations.py` `wp_site_create()` chặn cứng trường hợp này | `147e1cd` (rc.6) |
| 4 | Tạo WP mặc định `locale=vi` thất bại: `The requested locale (vi) was not found` (WP 7.2 chưa có gói dịch vi) | `bmols/operations.py` `wp_site_create()` gọi `wp core download --locale=vi` không fallback | `147e1cd` (rc.6) – fallback `en_US` |
| 5 | Vhost do BM tạo bị OLS từ chối: `failed to set socket address uds:/...` | `bmols/operations.py` `create_vhost()` dùng `address uds:/...` sai cú pháp; phải là `uds://...` | `147e1cd` (rc.6) – dùng `uds://` + tên socket ngắn `bm-<hash>.sock` |
| 6 | Website không truy cập được qua cổng 80: OLS chỉ nghe cổng 8088 | `bmols/operations.py` `_listener_add_map()` chỉ map vào listener `Default` (8088), không tạo listener HTTP cổng 80 | `147e1cd` (rc.6) – tự tạo/ dùng listener `BM-HTTP *:80`; `extra.py` dọn listener khi xóa site |
| 7 | File WordPress có quyền 600/700, thư mục `/home/<user>` 700 → HTTP 403 Forbidden | `bmols/cli.py` đặt `umask 077` toàn tiến trình; `Manager.wp()` không nới umask; `_account()` không chmod home | `d2512b4` (rc.7) – `run(..., umask=0o022)` cho WP-CLI, chmod home 755, `site_fix_perms()` sửa cả home |
| 8 | `service lsws restart` luôn báo lỗi | `bmols/operations.py` `service()` chạy `openlitespeed -t` với check=True; OLS trả exit 1 vì cảnh báo vhost `Example` (uid/gid thấp) | `00cd989` (rc.8) – chấp nhận exit 0/1 nếu không có `[ERROR]` |
| 9 | `restore-live-db` lỗi `Import file missing or not readable` | `bmols/more.py` `restore_live_db()` truyền file backup root-only 0600 cho WP-CLI chạy dưới user site | `00cd989` (rc.8) – copy ra thư mục tạm `/tmp` thuộc user site rồi import, xóa sau khi xong |
| 10 | `wp-update-all` dừng cả quy trình khi theme không có cập nhật (`No themes updated`) | `bmols/more.py` `wp_update_all()` không bắt BMError từng bước | `00cd989` (rc.8) – ghi nhận lỗi từng bước, tiếp tục bước sau |
| 11 | `lscache-purge` báo lỗi khó hiểu khi chưa cài plugin LiteSpeed Cache | `bmols/operations.py` `wp_action()` gọi thẳng `wp litespeed-purge` | `00cd989` (rc.8) – kiểm tra plugin trước, báo rõ |
| 12 | `site-delete --purge-files` xóa file/vhost xong báo lỗi, bản ghi `sites` còn sót | `bmols/extra.py` `site_delete()` gọi `m.unregister()` sau khi `rmtree` docroot | `d4bb33d` (rc.9) – bỏ đăng ký trước khi xóa file |
| 13 | `php-extension install bcmath` lỗi `Unable to find a match: lsphp83-php-bcmath` | `bmols/server.py` `php_extension()` dùng sai tiền tố gói (`lsphp83-php-`); repo LiteSpeed dùng `lsphp83-bcmath`, `lsphp83-pecl-*` | `d4bb33d` (rc.9) – thử các tên gói đúng, hỗ trợ cả remove |
| 14 | Log website (`site-log`) luôn rỗng dù website chạy | `bmols/operations.py` `create_vhost()` chown thư mục log cho user site và chmod 750; tiến trình OLS chạy user `lswrkr` không vào được → access.log/error.log 0 byte | `cbf3a14` (rc.10) – để thư mục log 0755; `site_fix_perms()` sửa cả logdir |
| 15 | Cập nhật từ GitHub lỗi `set: pipefail\r` | File `install.sh`/`README.md` bị xuống dòng CRLF khi commit | `7aec327` – chuẩn hóa LF cho script/Python |
| 16 | Không cài được certbot cho chức năng SSL | `stack-install.sh` không cài `certbot` | `147e1cd` (rc.6) – thêm `certbot` vào dnf install |

Ghi chú bổ sung: hệ thống lưu lịch sử `previous` của manager để rollback mã nguồn (`repair.sh --rollback-release`); các bản rc.6 → rc.10 đã được cập nhật trên server bằng `bootstrap.sh` lấy trực tiếp từ nhánh `main` GitHub.

## 3. Kết quả kiểm thử chức năng (trên server thật)

Trạng thái: OK = chạy đúng; PART = chạy nhưng phụ thuộc điều kiện ngoài; FAIL = lỗi (đã sửa nếu ghi ở mục 2).

### 3.1 Menu chính

| Mục | Chức năng | Kết quả |
|---|---|---|
| 01 | Thông tin server | OK (OS, IP, RAM, disk, uptime, OLS/PHP/MariaDB) |
| 02 | Danh sách website | OK |
| 03 | Tạo website WordPress | OK sau sửa lỗi #2–#7, #14. Tạo mới `demo.bmols.test` và `demo2.bmols.test` thành công, HTTP 200 |
| 04 | Tạo website HTML/PHP | OK (`static.bmols.test`, HTTP 200) |
| 05 | Chi tiết website | OK (dung lượng, phiên bản WP, vhost, SSL) |
| 06 | Kiểm tra HTTP website | OK (200) |
| 07 | Xóa website | OK sau sửa #12; xóa vhost, map listener, file, DB; giữ tài khoản Linux theo thiết kế |
| 08 | Quản lý WordPress (33 mục) | Xem mục 3.2 |
| 09 | WordPress thay URL | OK (`wp-url`, dry-run + search-replace) |
| 10 | Danh sách vhost OLS | OK |
| 11 | Kiểm tra cấu hình OLS | OK (WARN do vhost mẫu `Example` uid 0, không phải lỗi) |
| 12 | Tạo vhost cho site | OK (idempotent: vhost đã có trả lại đường dẫn) |
| 13 | Đăng ký site có sẵn | OK (`register`/`unregister`) |
| 14 | SSL cấp chứng chỉ | PART: certbot 3.1.0 đã cài; với domain `.test` bị Let's Encrypt từ chối (cần domain thật trỏ về IP, cổng 80 công cộng) |
| 15 | SSL danh sách chứng chỉ | OK (rỗng) |
| 16 | SSL xem/gia hạn | PART: inspect/renew-test trên cert thật chưa có; thông báo lỗi khi thiếu cert rõ ràng |
| 17 | DB danh sách & dung lượng | OK |
| 18 | DB tạo database + user | OK (tạo/xóa DB test) |
| 19 | DB đổi mật khẩu site | OK (site vẫn 200 sau khi đổi) |
| 20 | Backup danh sách | OK |
| 21 | Backup files | OK (tar.gz 42 MB, SHA256) |
| 22 | Backup database | OK (SQL dump) |
| 23 | Phục hồi staging | OK (giải nén files + database.sql, quyền riêng tư) |
| 24 | Transfer | PART: rsync local OK; rclone/restic chưa cài; sftp/rsync-remote cần host SSH thật |
| 25 | Dịch vụ trạng thái | OK (`lsws`, `mariadb` active) |
| 26 | Dịch vụ start/stop/restart | OK sau sửa #8 (`lsws restart`, `mariadb restart`, site 200 trở lại) |
| 27 | Log OLS | OK |
| 28 | Log website | OK sau sửa #14 |
| 29 | Log journal | OK (`mariadb` có log; `lsws` không có entry do systemd/OpenVZ) |
| 30 | Chẩn đoán hệ thống | OK (các mục OK; WARN vhost Example) |
| 31 | Checkpoint / rollback | OK (tạo checkpoint, rollback registry giữ nguyên 2 site) |
| 32 | Web panel snapshot | OK (`publish-panel` ghi JSON) |
| 33 | Kiểm tra tất cả website | OK (200 cho cả 2 site) |
| 34 | DB xóa database | OK |
| 35 | DB tài khoản database | OK |
| 36 | DB tối ưu ALL | OK |
| 37 | DB sửa chữa ALL | OK (không có bảng lỗi) |
| 38 | DB chạy SQL | OK (`SELECT VERSION()` = 10.11.20) |
| 39 | Backup xóa file backup | OK |
| 40 | Log xóa log | OK (`site-log-clear`, `log-clear ols-error`) |
| 41 | Log realtime tail -f | OK (chạy với timeout; cần log có dữ liệu) |
| 42 | SSL xóa chứng chỉ LE | PART: báo đúng "Không có chứng chỉ" khi chưa có |
| 43 | SSL mở rộng cert (www) | PART: gọi certbot, cần domain thật |
| 44 | Domain alias & redirect | OK: thêm/xóa alias, redirect 301 (curl nhận 301 đúng đích), bật/tắt redirect HTTPS |
| 45 | DB nối nguồn / wipe / engine | OK: `wp-db-connect`, lịch tối ưu cron on/off, `wp-db-wipe` rồi cài lại site thành công, đổi engine |
| 46 | Backup nâng cao | OK một phần: `restore-live-db` (sau sửa #9), `restore-live-files`, lịch backup cron, prune, xóa backup. Cloud/rclone: PART (chưa cài rclone) |
| 47 | Disk | OK: dung lượng ổ, file/thư mục lớn toàn server và theo site |
| 48 | PHP cấu hình & extension | OK sau sửa #13: `php-get`, `php-set` (upload_max_filesize, memory_limit…), OPCache/JIT on/off, `php-reset`, cài/xóa/cài lại `lsphp83-bcmath` |
| 49 | Tài nguyên | OK: TOP, băng thông, ping 1.1.1.1 |
| 50 | Bảo mật hotlink & quyền | OK: bật/tắt hotlink, bypass, redirect HTTPS, `site-fix-perms` |

### 3.2 Menu WordPress (mục 08, 33 chức năng)

| Mục WP | Kết quả |
|---|---|
| 01 Thông tin WP | OK (version 7.2, home, siteurl, db-size) |
| 02 Kiểm tra core | OK `Success: WordPress installation verifies against checksums.` |
| 03 Cập nhật core/plugin/theme/DB | OK (từng phần; `wp-update-all` đã sửa #10) |
| 04 Danh sách plugin | OK (akismet, hello) |
| 05 Cài plugin | OK (akismet) |
| 06 Bật plugin | OK |
| 07 Tắt plugin | OK |
| 08 Xóa plugin | OK |
| 09 Đổi mật khẩu admin | OK (`Success: Updated user 1.`) |
| 10 Đổi ngôn ngữ site | OK (`wp-lang ... vi` → Language activated) |
| 11 Tìm-thay URL | OK (dry-run bảng replacements; `--apply` hoạt động) |
| 12 Xóa transient + flush cache | OK (xóa 3 transient, flush cache) |
| 13 Purge LSCache | PART: cần plugin `litespeed-cache`; nay báo rõ lỗi (sửa #11) |
| 14 Bật/tắt bảo trì | OK |
| 15 WP_DEBUG | OK |
| 16 Sửa file admin (DISALLOW_FILE_EDIT) | OK |
| 17 WP-Cron | OK |
| 18 Làm mới salts | OK |
| 19 Tối ưu DB | OK |
| 20 Cập nhật toàn bộ WP | OK sau sửa #10 (theme bundled báo "No themes updated" được ghi nhận, không chặn) |
| 21 Hạ cấp core | OK (7.2 → 7.1.5 → cập nhật lại 7.2) |
| 22 Hạ cấp plugin | OK (cần đúng slug wordpress.org, vd `hello-dolly`; slug `hello` sai do test) |
| 23 Cài lại core | OK |
| 24 Cập nhật home/siteurl | OK |
| 25 Heartbeat API | OK (tạo/xóa mu-plugin) |
| 26 Xóa comment spam | OK (0 spam) |
| 27 DB Unix socket | OK (bật/tắt DB_HOST, WP vẫn chạy) |
| 28 Giới hạn RAM WP | OK (`WP_MEMORY_LIMIT=256M`) |
| 29 Quét base64 | OK (quét 249 file, 0 match) |
| 30 XML-RPC | OK (mu-plugin bật/tắt) |
| 31 Cài lại WP ALL | OK (core tải lại; theme no update được ghi nhận) |
| 32 Multisite | OK (`Network installed.`) |
| 33 Đổi tiền tố DB | OK (`wp_` → `wp2_` → `wp_`, 12 bảng) |

### 3.3 Ghi chú khi kiểm thử

- Với `wp-db-wipe`, sau khi xóa trắng DB, chạy lại `site-create` (hoặc menu 03) cài lại WordPress thành công, HTTP trở lại 200.
- `restore-live-files` lấy backup cũ hơn lần đổi mật khẩu DB sẽ làm `wp-config.php` cũ → DB lỗi 500; đây là hành vi đã được README cảnh báo (backup files và DB tách rời). Khắc phục bằng `wp-db-connect` hoặc `db-passwd`.
- `ssl issue` với email `admin@example.com` bị ACME từ chối vì email ví dụ không hợp lệ; với email khác thì bị từ chối do domain `.test` không có TLD công cộng. Cần domain thật.
- `site-log` sau khi sửa #14 đã trả về dòng access log thực tế (`GET / HTTP/1.1" 200`).

## 4. Giới hạn còn lại (chưa phải lỗi / cần làm tiếp)

1. **HTTPS chưa tự gắn vào OLS**: mục SSL chỉ gọi certbot webroot; chưa có bước thêm listener `*:443`, `certFile`/`keyFile` vào vhost. Cần bổ sung để website chạy HTTPS.
2. **SSL ACME cần domain thật**: domain phải có bản ghi DNS trỏ về IP server và cổng 80 mở từ Internet. Trên server test không có domain thật nên chỉ kiểm tra được phần gọi certbot và báo lỗi.
3. **rclone/restic chưa cài trên server** (không nằm trong `stack-install.sh`); các mục cloud/restic cần cài thêm và cấu hình remote/repository.
4. **sftp/rsync-remote** cần host SSH đích có key đăng nhập sẵn (`BatchMode=yes`, `StrictHostKeyChecking=yes`); chưa có đích thật để test.
5. **Plugin LiteSpeed Cache chưa cài sẵn** khi tạo site mới → mục purge LSCache sẽ báo chưa có plugin; nếu muốn dùng nên cài `litespeed-cache` (mục 05 menu WP) hoặc `wp plugin install litespeed-cache --activate`.
6. **Bản dịch tiếng Việt cho WordPress 7.2 chưa có trên wordpress.org** tại thời điểm test (chỉ có cho 7.1.5). Code đã tự fallback `en_US`; khi WP phát hành gói `vi` cho bản mới, menu 03/08 mục 10 có thể cài lại tiếng Việt.
7. **Site mẫu còn lại**: `demo.bmols.test` (user Linux `demo`) đang chạy WordPress để tham chiếu. Domain `.test` không truy cập được từ ngoài; nên xóa hoặc đổi domain thật khi dùng sản xuất.
8. **Cảnh báo mặc định của OLS**: vhost mẫu `Example` có uid/gid thấp làm `openlitespeed -t` trả exit 1 (WARN). Các lệnh restart đã được sửa để chấp nhận WARN; nếu muốn log sạch có thể xóa vhost mẫu `Example` khỏi OLS (không tự làm).

## 5. Cách cập nhật server qua GitHub (đã dùng)

```bash
curl -fsSL https://raw.githubusercontent.com/tienpham214/bm_os/main/bootstrap.sh -o /tmp/bootstrap.sh
bash /tmp/bootstrap.sh
bm-ols --version   # 2.0.0-rc.10 sau lần test này
```

Mỗi lần sửa mã cần tăng version trong `bmols/__init__.py` và `install.sh` để `install.sh` tạo release mới dưới `/opt/bm-ols/releases/`. Bản cũ được giữ ở `/opt/bm-ols/previous` để `repair.sh --rollback-release`.
