# Vận hành Time4VPS như backup server
Giải pháp mặc định: dùng SSH/SFTP hoặc rsync qua SSH sẵn có, Restic repository mã hóa. Không cần OLS nếu máy chỉ lưu backup. BM quản lý artifact đã đăng ký; không tự quản lý tài khoản nhận hoặc quota server.
## 1. Nhận bản sao lưu từ máy chủ nguồn
Trên Time4VPS, admin tự tạo tài khoản backup riêng không sudo; thư mục lưu riêng từng nguồn, mode 700. Nếu chỉ cần SFTP, cân nhắc internal-sftp + chroot được cấu hình thủ công và kiểm tra sshd -t trước reload; luôn giữ một phiên SSH root dự phòng để tránh lockout. Nếu cần rsync/Restic qua SSH, tài khoản phải có quyền thực hiện lệnh cần thiết, không chung tài khoản site hoặc root.
Từ nguồn Linux, sau khi xác minh SSH host fingerprint qua panel nhà cung cấp và thiết lập SSH key riêng:
```bash
rsync -av --partial --progress -e 'ssh -o StrictHostKeyChecking=yes' /path/to/backups/ backup@YOUR_VPS:/home/backup/source-a/
sftp backup@YOUR_VPS
```
Không dùng --delete mặc định. BM không tự mở port/đổi SSH. Tài khoản đích không được truy cập dữ liệu nguồn khác. Không lưu dữ liệu duy nhất ở 1 VPS; áp dụng 3-2-1 và test restore định kỳ.
## 2. Gửi artifact của BM
```bash
bm-ols rsync BACKUP_ID /root/external-backups
bm-ols rsync-remote BACKUP_ID HOST backup /home/backup/incoming --port 22
bm-ols sftp BACKUP_ID HOST backup /home/backup/incoming --port 22
```
Thư mục đích phải tồn tại và có quyền phù hợp. Rsync local kiểm tra SHA256 sau copy, remote chưa kiểm tra độc lập checksum; dùng sha256sum trên cả hai máy. SFTP dùng tên tạm rồi rename, xác minh remote hash bằng cơ chế ngoài BM. Không truyền password qua argv; dùng SSH key và known_hosts. Tên file có timestamp + ID.
## 3. Restic
Đặt RESTIC_REPOSITORY (ví dụ /mnt/backup/restic hoặc sftp:backup@HOST:/home/backup/restic), RESTIC_PASSWORD_FILE trỏ file root-owned mode 600. Không đưa password vào mã nguồn. SSH host phải được xác minh.
```bash
export RESTIC_REPOSITORY=/root/restic-repo
export RESTIC_PASSWORD_FILE=/root/.restic-pass
bm-ols restic init --yes
bm-ols restic backup --id BACKUP_ID
bm-ols restic snapshots
bm-ols restic check
bm-ols restic-restore-stage SNAPSHOT_HEX /root/restic-review
```
Restic snapshot là artifact files/SQL đã sinh, không trực tiếp đọc live WP. Không tự prune/forget, không xóa bản backup. Giữ mật khẩu repo ngoài server; mất mật khẩu có thể mất quyền khôi phục.
## 4. Lịch backup
Chưa tích hợp scheduler; sau khi test thủ công có thể dùng cron root với lệnh cụ thể, tránh chạy 2 job cùng lúc (1 vCPU/2GB). Ví dụ minh họa, thay domain thật và kiểm tra đường dẫn:
```cron
15 2 * * * /usr/bin/flock -n /run/bm-backup-nightly.lock /usr/local/bin/bm-ols backup example.com files >> /root/bm-backup-cron.log 2>&1
45 3 * * * /usr/bin/flock -n /run/bm-backup-nightly.lock /usr/local/bin/bm-ols backup example.com db >> /root/bm-backup-cron.log 2>&1
```
Hai job có thể bỏ qua nếu xung đột; cần monitoring riêng. Hạn chế backup đồng thời khi disk I/O thấp. Không dùng prune tự động trước khi kiểm tra retention. Cấp lưu lượng và dung lượng theo actual usage của gói Time4VPS.
