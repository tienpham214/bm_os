# BM-OLS Manager Pro V2.0 Independent Edition — RC1
Ngày 30/12/2026 — **bản kiểm thử, không phải production-ready**.

## Tổng kết kiểm kê
Tham chiếu: tham chiếu nội bộ và RC1 MA_TRAN_318 (318 mục của v8.5.2.7 đã kiểm kê ở lần build trước). V2 dùng ID/nhãn/nhóm của danh sách và yêu cầu nghiệp vụ; không import/copy Core/User, installer, update, GPG hay chữ ký tác giả. Không dùng cơ chế cài đặt của tác giả. Không tuyên bố sạch về pháp lý theo chuẩn clean-room có kiểm toán độc lập; đây là mã triển khai mới dựa trên đặc tả.

| Phân loại | Số |
|---|---:|
| Kiểm thử cục bộ (L) | 9 |
| Có adapter, chưa kiểm thử tích hợp (A) | 26 |
| Một phần / thay thế (P) | 48 |
| Chưa triển khai (N) | 235 |
| Tổng | 318 |

Mỗi dòng trong CSV có ID, nhóm, nhãn, trạng thái, lệnh và giới hạn. L không đồng nghĩa chạy trên Time4VPS. 33 mục user (286–318) chưa thực hiện self-service. Số lượng adapter không phải số test. Một số tính năng BM mới (Restic, SFTP, Rsync, API snapshot, checkpoint) không có ID tương ứng hoàn toàn.

## Môi trường và bằng chứng
- Debian 13, Python 3.12.16, UID 1000 (không root); Rich 13.9.4 từ distro; FastAPI 0.141.1, Uvicorn 0.52.1, httpx 0.28.1. Dependency deploy web pin phiên bản ổn định khác, chưa test đúng pin; cần xác nhận lại khi cài.
- Node/npm trong lab; React 19.1.1, Vite 6.3.6. npm install và npm run build có lockfile. Build production nằm trong web/dist.
- **31/31 unittest PASS** (docs/TEST_LOG.txt): SQLite registry, checkpoint, rollback giữ audit, hash tamper, staging tar thật, chặn traversal, validation, atomic file, subprocess, snapshot và 5 test FastAPI; 4 test mock WP/SSH adapter. Các test quyền/validate không phải test kết nối remote.
- **Rich TUI thực tế chạy**: nhập 00 trên terminal, menu hiển thị; docs/TUI_TEST.txt.
- **Browser smoke test PASS**: Chromium headless 133 (bản tạm phục vụ QA), FastAPI bind localhost, login đúng/sai, chế độ demo, navigation, filter, refresh real snapshot, viewport 390 px, không JS errors trong smoke. Xem BROWSER_TEST.txt, PANEL_LOGIN.png, PANEL_DASHBOARD.png (demo), PANEL_MOBILE.png (snapshot lab).
- bash syntax + installer dry-run PASS. Không chạy install root, update root, repair rollback-release root.
- Dấu vết ban đầu Chromium hệ thống không có binary, thay bằng Chromium npm tạm thời; browser nằm ngoài ZIP, không phải dependency chạy server. Không phát hành nó.
- Không có OLS, MariaDB, WP-CLI, rsync/restic thật trong environment này. Không kết nối VPS, không sửa user/SSH/firewall/DB, không gửi backup remote. Không benchmark 1 vCPU/2GB. Không push GitHub. Không test GitHub Actions thực tế.

## Phạm vi code và giới hạn cần kiểm chứng
- Lõi: SQLite + lock, audit thành công, site allowlist path, UID owner, atomic backup index, SHA256, restore-stage. Audit chưa ghi tất cả lỗi/attempt; retention chưa tự động. Backup file và DB tách riêng, không bảo đảm snapshot nhất quán.
- OLS adopt: đọc config path, version, vhost config list; không takeover hoàn chỉnh, không tự enable admin, không thay cấu hình. Vhost draft cần admin map listener / LSAPI / suEXEC và xác thực.
- WP: adapter WP-CLI theo owner, read/write allowlist, prompt mật khẩu WP install; phải test plugin compatibility, WP config và DB thật dưới user đúng. DB adapter sơ khai (list/size/create schema).
- SSL: certbot issue/renew/inspect; không cài SSL vào OLS hay restart sau renewal. Cần DNS/HTTP challenge thật.
- Rsync, Restic, SFTP: gửi artifact/restore vào staging, chưa test end-to-end. Không tự setup account nhận, repo, quota/timer. SFTP rename và rsync remote không verify hash remote. Restic restore có thể để staging dở nếu thất bại.
- Web: chỉ xem snapshot có token và localhost, không mutation root, không realtime, không RBAC. Browser token không lưu localStorage. Snapshot 644 chứa metadata vận hành; hạn chế parent nếu cần.
- Checkpoint chỉ registry, không phải snapshot server; rollback release code chưa thử root. Release digest cần kênh tin cậy độc lập; chưa ký số/tự cập nhật. Không tự dùng khóa GPG tác giả.
- Hỗ trợ OpenVZ bằng thiết kế không chạm host kernel, không phụ thuộc Docker, cgroup memory best effort; cần test runtime Alma9 thực.
- Chưa kiểm toán bảo mật chuyên sâu, không khuyến nghị cấp truy cập từ Internet. Không có cam kết chạy an toàn trên production chưa test.

## Điều kiện trước production
1. Clone VPS/test VM Alma9 OpenVZ, snapshot ngoài máy, xác nhận quyền DB.
2. Test installer/root, owner nonroot PHP/WP, tạo site thử, cert staging, DB dump/restore và bản rollback thực tế.
3. Test remote rsync/SFTP/Restic, xác minh hash từ đích, restore code+DB, kiểm tra RPO/RTO và dung lượng. Kiểm tra SSH key/ACL và quota.
4. Giới hạn tài nguyên/cron không chạy đồng thời; test peak RAM, I/O 1TB.
5. Thực hiện vhost self-service, HTTPS binding, quản lý user/grants, live restore có rollback, scheduler, quy trình release ký độc lập. Hoàn thiện ma trận theo từng tính năng trước khi quảng bá parity.
## Cập nhật 2.0.0-rc.4 (30/12/2026)
- Thêm lệnh `tienpv` mở menu; menu nhận số ngắn (`1` thay vì `01`), `0` để quay lại.
- Sửa lỗi menu WordPress mục 04-08 gọi nhầm `op.wp_plugin` (không tồn tại) sang `ex.wp_plugin`.
- Thêm 9 mục menu chính (33-41) và 11 mục WordPress (20-30): cập nhật toàn bộ, hạ cấp core/plugin, cài lại core, đổi home/siteurl, Heartbeat, xóa comment spam, DB Unix socket, giới hạn RAM, quét base64, XML-RPC, kiểm tra tất cả site, xóa DB, tài khoản DB, tối ưu/sửa chữa DB ALL, chạy SQL, xóa backup, xóa log, tail -f log.
- Kiểm thử giả lập trên Windows: 48/48 test PASS (tests/test_menu_sim.py, tests/test_cli_sim.py, tests/test_more_sim.py); các thao tác hệ thống được mock. Chưa chạy trên AlmaLinux/OLS/MariaDB/WP-CLI thật.
- Ma trận 318 mục hiện tại: 217 chưa triển khai, 44 một phần, 46 adapter chưa kiểm thử tích hợp, 11 kiểm thử cục bộ. Chưa đủ 318 tính năng.
## Cập nhật 2.0.0-rc.5 (30/12/2026)
- Thêm menu chính mục 42-50 (SSL xóa/mở rộng cert, submenu Domain/Database/Backup nâng cao/Disk/PHP/Tài nguyên/Bảo mật) và WordPress mục 31-33 (cài lại ALL, multisite, đổi tiền tố DB).
- Thêm module bmols/server.py: disk, file/thư mục lớn, PHP ini override + extension, TOP/băng thông/ping, .htaccess redirect/HTTPS/hotlink, sửa quyền docroot.
- Kiểm thử giả lập: 74/74 test PASS (thêm tests/test_server_sim.py, mở rộng test_menu_sim/test_cli_sim/test_more_sim). Các thao tác hệ thống vẫn được mock; chưa chạy trên AlmaLinux thực.
- Ma trận 318 mục: 178 chưa triển khai, 40 một phần, 85 adapter chưa kiểm thử tích hợp, 15 kiểm thử cục bộ. Vẫn chưa đủ 318 tính năng.

## Cập nhật 2.0.0-rc.11 → rc.15 (31/12/2026)
- rc.11: home website theo tên miền `/home/<domain>/public_html`, home mode 711, `wp-config.php` mode 600, quota website bằng user quota (menu 51, `site-quota`). Đã test live trên server: tạo website WP/static, chặn đọc chéo giữa hai site, quota 200M chặn ghi thật (Disk quota exceeded).
- rc.12–rc.15: thêm module `bmols/security.py`, menu 52 và các lệnh `security-*`, `ip-*`, `guard-*`: quét webshell/mã độc PHP, checksum WordPress core, baseline file, cách ly file, khôi phục wp-config, sửa core, honeypot, chặn IP bằng nftables, đọc access log chống brute force wp-login/xmlrpc, cảnh báo SMTP, daemon systemd `bm-ols-guard`, hardening `.htaccess` và tự reload OLS.
- Kiểm thử mô phỏng: **93/93 test PASS** (tests/test_security_sim.py 19 test + các bộ test mô phỏng cũ; test_core cần môi trường Linux). Đã sửa test cũ lỗi thời (menu 51 hợp lệ, site mock thiếu owner, tên gói PHP extension, đường dẫn /tmp trên Windows).
- Kiểm thử live rc.15 trên server (chi tiết trong docs/SECURITY_GUARD.md): baseline + quét 1685 file PHP sạch; sửa dương tính giả file core `wp-includes/Text/Diff/Engine/shell.php`; honeypot ghi log HTTP 404; hardening chặn PHP uploads 403 sau khi reload OLS; chặn/mở IP trong nftables; daemon tự phát hiện webshell thử, cách ly trong ~15–20 giây, dừng lsphp, site trở lại HTTP 200; email cảnh báo gửi thành công qua SMTP debug nội bộ, nội dung đúng. Chưa gửi thật tới Gmail vì thiếu App Password.
- Ma trận 318 mục: 168 chưa triển khai, 86 adapter chưa kiểm thử tích hợp, 43 một phần, 21 kiểm thử cục bộ. BM-OLS vẫn **chưa đủ 318 chức năng**; danh sách nhóm còn thiếu nằm trong docs/SECURITY_GUARD.md mục 1.
- Giới hạn còn lại: chưa có YARA/ClamAV, 2FA WordPress, WAF/ModSecurity/CSF, chặn quốc gia, Telegram, PhpMyAdmin/File Manager/WebGuiAdmin, Redis/Memcached, user self-service 286–318, Cloud/OneDrive/S3 wizard; 86 adapter cần test tích hợp; email Gmail cần mật khẩu ứng dụng do người dùng tự nhập.

## Cập nhật 2.0.0-rc.16 (31/12/2026)
- Thêm module `bmols/siteops.py` và menu chính 53 (Website: thùng rác, cron, mã nguồn, log), mở rộng menu 52 mục 17–26:
  HSTS, chặn bad bot, chặn AI crawlers, chặn truy cập IP trực tiếp, khóa website (bảo trì 503), Telegram cảnh báo,
  cảnh báo đăng nhập SSH, kiểm tra và lịch cảnh báo hết hạn SSL/tên miền; thùng rác website (xem/chuyển vào/phục hồi/dọn/cấu hình ngày),
  cron job website (thêm/list/xóa), đo và xóa mã nguồn, tìm trong access/error log, đổi mật khẩu user database.
- Thêm cảnh báo dịch vụ lsws/mariadb ngừng hoạt động trong `guard-watch`; tích hợp Telegram vào `send_alert` (gửi song song email nếu bật).
- Kiểm thử mô phỏng: **118/118 test PASS** (tests/test_siteops_sim.py 25 test mới + 93 test cũ; test_core cần Linux).
- Kiểm thử live rc.16 trên server 195.181.243.247 (chi tiết trong docs/SECURITY_GUARD.md mục 4):
  HSTS header bật/tắt đúng; bad bot SemrushBot 403 / UA thường 200; GPTBot 403; direct-IP Host trả 404 (không phục vụ site) / domain 200;
  khóa website 503 / mở 200; site-log-query lọc đúng dòng; site-source-size đo 131.1 MB; cron thêm/list/xóa đúng file `/etc/cron.d`;
  đổi mật khẩu user DB thử và đăng nhập lại thành công; tạo site tĩnh thử → chuyển vào thùng rác → phục hồi HTTP 200 → xóa mã nguồn → trùng rác + dọn sạch;
  Telegram gửi thử tới HTTP mock đúng URL/payload; bật cảnh báo SSH, `guard-watch --once` phát hiện đăng nhập SSH root thật và ghi sự kiện;
  `expiry-check --domain example.com` trả hạn qua RDAP (224 ngày); tạo cron `/etc/cron.d/bm-ols-expiry`; email thật vẫn chưa gửi được do thiếu Gmail App Password.
- Ma trận 318 mục: 142 chưa triển khai, 86 adapter chưa kiểm thử tích hợp, 50 một phần, 40 kiểm thử cục bộ. BM-OLS vẫn **chưa đủ 318 chức năng**.
- Giới hạn mới: chưa có self-service user (286–318); chưa có bot token Telegram thật; chưa có Gmail App Password; lịch sử SSH/email cần cấu hình thật; direct-IP block dựa trên .htaccess/vhost (mặc định OLS đã trả 404 cho Host IP không khớp vhost).

## Cập nhật 2.0.0-rc.17 → rc.18 (31/12/2026)
- Thêm module `bmols/extra2.py` và menu chính 54 (15 mục): preload cache website, lịch preload (cron), OPCache trạng thái/xóa cache,
  kiểm tra tốc độ PHP, bật/tắt `open_basedir` theo website, lịch tự xóa backup hết hạn, xem/đổi hostname,
  đổi mật khẩu user SSH/SFTP, xem/đặt timeout SSH, xem/đặt port SSH, slow query log database, kiểm tra tốc độ internet,
  xem `.htaccess`, xem cấu hình MariaDB, xem cấu hình PHP.
- rc.18 sửa lỗi regex trong `_sshd_set/_sshd_remove`: trước đó xóa `Port 22` hoặc `ClientAliveInterval 120` bị cắt dở dòng;
  đã sửa để khớp hết dòng, có test hồi quy và kiểm tra `sshd -t` sau khi sửa.
- Kiểm thử mô phỏng: **136/136 test PASS** (tests/test_extra2_sim.py 18 test mới + 118 test cũ; test_core cần Linux).
- Kiểm thử live rc.18 trên server 195.181.243.247:
  - `preload demo.bmols.test`: lấy `/` (sitemap trống) HTTP 200, ghi log `/var/log/bm-ols/preload-demo.bmols.test.log`; lịch preload tạo/xóa file cron đúng.
  - `php-opcache status`: memory_used 8.62 MB, cached_scripts 0; `reset` reload OLS thành công.
  - `php-speed --iterations 500000`: PHP 8.3.38, 18.61 ms.
  - `php-open-basedir demo on`: probe PHP đọc được `open_basedir /home/demo.bmols.test:/tmp:/usr/share/php:/var/lib/php/sessions`, site vẫn HTTP 200; `off` khôi phục, probe đã xóa.
  - `backup-prune-schedule on --days 90`: tạo `/etc/cron.d/bm-ols-backup-prune`, `off` xóa đúng.
  - `hostname-show/set`: đọc và đặt lại đúng hostname hiện tại `62bd.s.time4vps.cloud` thành công.
  - `ssh-password` với user tạm `bmshhtest`: hash `/etc/shadow` đổi từ `!!` sang `$6$`; đã xóa user và home.
  - `ssh-timeout set 180` → show 180 → `off` về 0; `ssh-port set 22` → `off`; `sshd -t` OK, không còn dòng rác trong `sshd_config`.
  - `db-slowlog on --seconds 1`: chạy `SELECT SLEEP(1.3)`, file `/var/lib/mysql/62bd-slow.log` ghi đúng Query_time 1.300170 và câu SQL; đã tắt sau test.
  - `net-speed --size-mb 5`: tải 5 MB từ speed.cloudflare.com, 82.89 Mbps (0.51 s).
  - `htaccess-show`, `db-config-show`, `php-ini-show`: đọc đúng nội dung `.htaccess`, biến runtime + file cấu hình MariaDB 10.11, giá trị PHP ini và đường dẫn `php.ini`.
  - `site-log demo access/error`: xem access log 3 dòng HTTP 200; error log trống do không có lỗi.
  - Cuối test: `demo.bmols.test` HTTP 200, phiên bản `2.0.0-rc.18`, không còn user tạm, cron tạm, `ClientAliveInterval`/`Port` thêm bởi test, slow log tắt.
- Ma trận 318 mục: **122 chưa triển khai, 86 adapter chưa kiểm thử tích hợp, 56 một phần, 54 kiểm thử cục bộ**. BM-OLS vẫn **chưa đủ 318 chức năng**.
- Giới hạn rc.18: `ssh-port` đã sửa cấu hình/reload nhưng chưa test đổi sang cổng khác và đăng nhập lại (cần mở firewall/SELinux); `db-slowlog` chỉ bật runtime, chỉ slow query log, không bật general log; `db-config-show`/`htaccess-show`/`php-ini-show` mới đọc, chưa sửa tự do; `preload` demo không có sitemap nên chỉ tải trang chủ (sitemap được test bằng mock).
