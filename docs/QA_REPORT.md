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
