# BM-OLS GUARD — Bảo mật, diệt virus/webshell và chặn tấn công

Áp dụng từ bản **2.0.0-rc.15**, mở rộng ở **2.0.0-rc.16** (menu chính mục **52**, mục **53**; lệnh `security-*`, `ip-*`, `guard-*`, `hsts`, `badbot`, `aicrawler`, `direct-ip-block`, `site-lock`, `trash-*`, `site-cron-*`, `site-source-*`, `site-log-query`, `db-user-password`, `expiry-*`).

## 1. Đối chiếu WPTangToc OLS và ma trận 318 chức năng

Trang https://wptangtoc.com/wptangtoc-ols-huong-dan/ mô tả khoảng 34 mục menu của WPTangToc OLS:
phân quyền website; SSL miễn phí + tự chuyển HTTPS; sao lưu/khôi phục website và database; hỗ trợ WordPress;
thêm/xóa website; thêm/xóa/sao lưu/khôi phục database; xóa file backup; tải mã nguồn WordPress; reboot
LiteSpeed/all service/server; preload cache LiteSpeed; khóa/mở IP; đổi port SSH; cập nhật WPTangToc;
duplicate website; tự động sao lưu tuần; danh sách domain; shortcut mã nguồn; mở/tắt WebGuiAdmin;
chuyển toàn bộ VPS; cấu hình/khôi phục php.ini; đổi mật khẩu SSH; thiết lập/hủy/tải backup rclone Google Drive;
quản lý logs; thông tin server.

Bản đồ 318 chức năng (file `docs/MA_TRAN_318_V2.csv`) rộng hơn trang hướng dẫn và là tham chiếu chính.
Tính đến rc.16:

| Phân loại | Số mục |
|---|---:|
| Chưa triển khai (N) | 142 |
| Có adapter, chưa kiểm thử tích hợp (A) | 86 |
| Một phần / thay thế (P) | 50 |
| Kiểm thử cục bộ (L) — một số đã test live server | 40 |
| Tổng | 318 |

**Kết luận trung thực:** BM-OLS **chưa đủ 318 chức năng**. Nhóm bảo mật mới bổ sung một phần lớn các mục
bảo mật quan trọng, nhưng còn nhiều nhóm chưa có hoặc chỉ có một phần:

- Chưa có: PhpMyAdmin, File Manager web, WebGuiAdmin, CSF, ModSecurity/WAF, tường lửa 8G, chặn quốc gia,
  chống DDoS 404/tìm kiếm, 2FA WordPress, YARA/ClamAV chuyên dụng, Redis/Valkey/KeyDB/Memcached,
  đổi phiên bản PHP theo domain, quản lý SSH (đổi port/password/timeout), cập nhật MariaDB/WP-CLI,
  user self-service (286–318), preload cache, chuyển toàn bộ VPS, thiết lập Google Drive/OneDrive/S3 bằng wizard.
- Đã bổ sung rc.16: HSTS, chặn bad bot/AI crawler, chặn truy cập IP trực tiếp, khóa website 503,
  thùng rác website, cron website, đo/xóa mã nguồn, tìm log, đổi mật khẩu user DB, cảnh báo Telegram,
  cảnh báo đăng nhập SSH, cảnh báo hết hạn SSL/tên miền và cảnh báo dịch vụ ngừng (chưa có bot token/Gmail App Password thật).
- Đã có một phần: backup/schedule/rclone (CLI thủ công), SSL (Let's Encrypt webroot, cần domain thật),
  logs, IP block (nftables, chưa có Web UI), chống brute force (đọc access log, chưa phải WAF),
  khóa website (chỉ .htaccess uploads/sensitive + quyền file).
- 86 mục A là adapter đã viết nhưng chưa test tích hợp đầy đủ trên server thật; nhiều mục phụ thuộc dịch vụ
  ngoài (domain thật, Cloudflare, OneDrive/S3, đích SSH/rsync) nên không thể test khép kín trong container này.
- Những mục không phù hợp/không nên tự động hóa trên OpenVZ 2 GB: đổi kernel/swap/ZRAM, factory reset
  LiteSpeed, cài lại MariaDB, reboot server — cần làm thủ công có kế hoạch.

## 2. Chức năng bảo mật đã triển khai (menu 52)

| Mục menu | Lệnh CLI | Việc làm |
|---|---|---|
| 01 | `security-scan [domain]` | Quét tất cả hoặc một website: chữ ký webshell/mã độc PHP, PHP trong uploads, tên file webshell, checksum WordPress core, so sánh baseline |
| 02 | `security-scan [domain] --fix --yes` | Quét + tự xử lý: cách ly file nguy hiểm vào `/var/lib/bm-ols/security/quarantine`, khôi phục `wp-config.php` từ bản baseline, tải lại WordPress core nếu checksum sai, dừng tiến trình PHP của site |
| 03 | `security-honeypot DOMAIN on\|off --yes` | Tạo 7 file mồi (adminer.php, backup_db.php, db-backup.php, filemanager.php, cpanel.php, wp-config.bak.php, xmlrpc-old.php). Khi bị truy cập: ghi log + HTTP 404; IP công cộng bị chặn 24 giờ và gửi email |
| 04 | `ip-block IP --minutes N --reason ... --yes` | Chặn IP bằng bảng nftables riêng `inet bm_guard` (drop ở input). `--minutes 0` = vĩnh viễn |
| 05 | `ip-unblock IP --yes` | Mở khóa một IP |
| 06 | `ip-list` | Danh sách IP đang chặn + lý do + thời hạn |
| 07 | `ip-unblock-all --yes` | Mở khóa toàn bộ |
| 08 | `guard-alert-set ... --yes` | Cấu hình SMTP nhận cảnh báo (mặc định `smtp.gmail.com:587`, TLS). Mật khẩu lưu mode 600, không in ra khi xem cấu hình |
| 09 | `guard-alert-test` | Gửi email thử |
| 10 | `guard-daemon on\|off\|status --yes` | Bật/tắt dịch vụ systemd `bm-ols-guard` chạy nền |
| 11 | `guard-status` | Trạng thái daemon, email, baseline, honeypot, IP bị chặn, file cách ly |
| 12 | `security-baseline DOMAIN` | Lưu mốc hash các file quan trọng + bản sao `wp-config.php`/`.htaccess` vào state root-only |
| 13 | `guard-harden DOMAIN on\|off\|status --yes` | Thêm block `.htaccess`: chặn chạy PHP trong `wp-content/uploads`, chặn `.env/.git/.svn/.hg`, chặn `wp-config.bak/old/...`; tự reload OLS |
| 14 | `guard-quarantine [domain]` | Xem file đã cách ly kèm hash SHA256, lý do, thời gian |
| 15 | `guard-auto on\|off --yes` | Bật/tắt tự động xử lý khi daemon phát hiện mã độc (mặc định bật) |
| 16 | — | Xem 30 sự kiện bảo mật gần đây |

### Cơ chế giám sát nền

- Dịch vụ systemd: `/etc/systemd/system/bm-ols-guard.service`
  (`/usr/bin/bm-ols guard-watch --loop --interval 15`, `Restart=always`).
- Mỗi 15 giây: đọc log honeypot, đọc phần mới của access log OLS để phát hiện dò file nhạy cảm,
  path traversal, webshell, PHP trong uploads; đếm brute force `wp-login.php` (≥8 lần/5 phút)
  và `xmlrpc.php` (≥5 lần/5 phút) từ IP công cộng → chặn IP + email (gộp một email/lượt nếu nhiều IP).
- Kiểm tra nhanh file gốc/uploads/wp-config thay đổi so với baseline; nếu có thì quét + xử lý ngay.
- Quét toàn bộ (chữ ký + checksum core) định kỳ 300 giây/lần; khi phát hiện mã độc sẽ gửi email rồi mới xử lý (cách ly/sửa core) nếu bật tự động.
- File cách ly, baseline, cấu hình, log trạng thái nằm trong `/var/lib/bm-ols/security/` mode 700, chỉ root đọc được.
- Honeypot ghi log vào `/home/<domain>/.bm-honeypot/hits.log` (ngoài `public_html`, mode 700, chủ sở hữu là user site).
- Trạng thái chặn IP lưu trong state; daemon/service nạp lại bảng nftables sau reboot.

### File hỗ trợ và module mã nguồn

- `bmols/security.py`: toàn bộ logic quét, cách ly, honeypot, nftables, SMTP, access log, systemd unit, hardening.
- `bmols/cli.py`: menu 52, các lệnh CLI.
- `tests/test_security_sim.py`: 19 test mô phỏng (tổng bộ test mô phỏng chính: 93 test PASS).

## 3. Giới hạn cần biết

- Đây **không phải antivirus thương mại** (không có YARA/ClamAV). Bộ quét dùng chữ ký webshell/mã độc PHP,
  checksum WordPress core và baseline file; không quét database, không giải mã mọi loại obfuscation,
  malware dạng ảnh/nhị phân hay backdoor C/ELF. Có thể bỏ sót hoặc báo nhầm file plugin lạ.
- Cách ly chỉ áp dụng cho file mức "critical"; file mức "warning" chỉ báo email để admin kiểm tra.
  PHP trong `wp-content/uploads` bị coi là nguy hiểm (trừ `index.php`), kể cả file hợp lệ người dùng tự đặt.
- Không có chặn ở tầng WAF/ModSecurity hay chặn theo quốc gia; chỉ chặn IP ở nftables và probe qua access log.
- Process PHP bị dừng khi cách ly mã độc sẽ làm gián đoạn request đang chạy; OLS tự tạo lại.
- Chưa có 2FA WordPress. Cảnh báo SSH, Telegram và hết hạn đã có từ rc.16 nhưng cần cấu hình thật (Gmail App Password, bot token Telegram) mới gửi ra ngoài; chưa test gửi tới Telegram/Gmail thật.
- Email thật tới Gmail **cần mật khẩu ứng dụng Google** (App Password). Cấu hình hiện tại đã điền
  `to/user/from = viettienpham.90@gmail.com`, `host = smtp.gmail.com`, `port = 587`, nhưng `password` đang trống.
  Khi chưa có mật khẩu, mọi lần gửi cảnh báo sẽ ghi sự kiện `guard-alert-fail` trong lịch sử; web vẫn được xử lý.
- Cần bật 2-Step Verification cho tài khoản Google rồi tạo App Password 16 ký tự:
  https://myaccount.google.com/apppasswords . Nhập bằng menu (không lộ mật khẩu ra màn hình/lịch sử lệnh):

```bash
tienpv        # chọn 52 -> 08, nhập mật khẩu ứng dụng khi được hỏi
# hoặc CLI (mật khẩu sẽ nằm trong lịch sử shell, cân nhắc trước khi dùng):
sudo bm-ols guard-alert-set --password 'APP_PASSWORD' --yes
sudo bm-ols guard-alert-test
```

## 4. Kết quả kiểm thử thực tế trên server 195.181.243.247 (rc.15–rc.16)

Môi trường: AlmaLinux 9.5, OLS 1.9.6, PHP 8.3.38, WordPress 7.2 tại `demo.bmols.test`, nftables hoạt động,
systemd hoạt động.

| Kiểm thử | Kết quả |
|---|---|
| `security-baseline` | Tạo mốc 16 file quan trọng + bản sao wp-config/.htaccess |
| `security-scan` demo sạch | Quét 1685 file PHP, core checksum ổn, clean |
| Phát hiện dương tính giả | Lần đầu báo nhầm `wp-includes/Text/Diff/Engine/shell.php` của WordPress core; đã sửa rc.13 (bỏ qua tên file/weak pattern trong wp-admin/wp-includes), quét lại clean |
| Honeypot | Bật 7 file mồi; gọi `/adminer.php` trả HTTP 404; `hits.log` ghi IP/URI/UA; `guard-watch --once` ghi nhận hit |
| `guard-harden` | Block `.htaccess` thêm vào; lần đầu OLS chưa nạp nên file PHP uploads vẫn trả 200; đã sửa rc.14 tự reload OLS; sau đó PHP uploads trả 403, trang chủ trả 200 |
| Chặn/mở IP | `ip-block 203.0.113.77 --minutes 5` → set nftables có phần tử; `ip-list` đúng; `ip-unblock` → set rỗng |
| Daemon systemd | `bm-ols-guard` active; tạo webshell thử `bm-live-alert.php` trong uploads → trong ~15–20 giây daemon phát hiện, cách ly, dừng lsphp, cập nhật baseline, website trả 200 trở lại |
| Cảnh báo email | Dựng SMTP debug nội bộ `127.0.0.1:2525`; gửi thử thành công; khi phát hiện webshell thử, email đã gửi tới hộp thư debug với tiêu đề `[BM-OLS GUARD] Website demo.bmols.test nhiễm mã độc`, nêu rõ file, lý do, hành động cách ly/sửa core/dừng PHP |
| Cấu hình Gmail thật | Đã đặt đúng địa chỉ nhận/người gửi `viettienpham.90@gmail.com`, `smtp.gmail.com:587`; **chưa gửi thật tới Gmail** vì chưa có App Password |
| Dọn dẹp | Đã xóa webshell thử, file cách ly thử, log honeypot thử; site `demo.bmols.test` sạch, HTTP 200, daemon active, honeypot + hardening bật |

## 5. Lệnh nhanh

```bash
sudo bm-ols security-scan                  # quét tất cả
sudo bm-ols security-scan DOMAIN --fix --yes   # quét + tự xử lý
sudo bm-ols security-honeypot DOMAIN on --yes
sudo bm-ols guard-harden DOMAIN on --yes
sudo bm-ols guard-daemon on --yes
sudo bm-ols guard-status
sudo bm-ols guard-quarantine
sudo bm-ols ip-block 1.2.3.4 --minutes 1440 --reason "tấn công" --yes
sudo bm-ols ip-unblock 1.2.3.4 --yes
sudo bm-ols guard-alert-test
```

## 6. Bổ sung rc.16

- **Bảo mật website (menu 52 mục 17–26 / CLI):** `hsts DOMAIN on|off`, `badbot DOMAIN on|off`,
  `aicrawler DOMAIN on|off`, `direct-ip-block DOMAIN on|off`, `site-lock DOMAIN on|off`.
  HSTS ghi `extraHeaders` trong `context /` của vhost OLS; các mục còn lại ghi block `.htaccess` và tự reload OLS.
  `site-lock` trả HTTP 503 cho mọi request (bảo trì). `direct-ip-block` chặn Host dạng IP ở tầng vhost;
  với vhost mặc định của OLS, request Host=IP vốn đã nhận 404 và không phục vụ site.
- **Thùng rác website (menu 53 mục 01–05):** `trash-list`, `trash-site DOMAIN --yes`,
  `trash-restore ID --yes`, `trash-purge [ID] --yes`, `trash-config on|off|status --days N --yes`.
  Chuyển docroot vào `/var/lib/bm-ols/trash/<id>/`, gỡ vhost OLS, giữ database; phục hồi tạo lại vhost.
  Tự dọn mục quá hạn khi `trash-list` hoặc `guard-watch` chạy. Tắt thùng rác thì `trash-site` từ chối.
- **Cron website (menu 53 mục 06–08):** `site-cron-add/list/remove`; ghi `/etc/cron.d/bm-ols-site-<domain>`
  (user cột owner của site), validate lịch 5 trường và lệnh 1 dòng; xóa file khi hết job.
- **Mã nguồn & log (menu 53 mục 09–11):** `site-source-size`, `site-source-clear DOMAIN --yes`
  (xóa sạch file trong docroot, giữ thư mục + DB), `site-log-query DOMAIN --query ... --kind access|error`.
- **Database (menu 53 mục 12):** `db-user-password USER HOST --password ... --yes` chạy ALTER USER + FLUSH PRIVILEGES.
- **Cảnh báo mở rộng:** `guard-telegram-set/get/test` (token được mask; gửi chung với email trong `send_alert`),
  `guard-ssh-alert on|off` (guard-watch đọc journalctl sshd, cảnh báo mỗi đăng nhập SSH thành công, rate-limit 1 giờ/user+IP),
  `expiry-check [--domain ...]` (openssl cho cert Let's Encrypt, RDAP cho tên miền), `expiry-schedule on|off`
  tạo `/etc/cron.d/bm-ols-expiry` chạy 08:30 hằng ngày; `service_watch` kiểm tra lsws/mariadb mỗi vòng guard-watch.
- **Kiểm thử live rc.16:** xem docs/QA_REPORT.md mục rc.16 và docs/TEST_LOG.txt.
  Chưa có bot token Telegram thật, chưa có Gmail App Password, nên cảnh báo thực tế mới dừng ở mức ghi sự kiện/lỗi gửi email.
