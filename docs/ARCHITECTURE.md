# Kiến trúc độc lập
- bmols/core.py: dữ liệu, validate, subprocess không shell, site registry, backup, staging, checkpoint, snapshot.
- bmols/operations.py: adapter WP-CLI, Certbot, MariaDB, systemctl, rsync, restic, sftp.
- bmols/cli.py: argparse + Rich TUI, thao tác ghi rõ ý định, không chạy Core/User.
- bmols/api.py: FastAPI read-only dưới tài khoản không root, token, no-store, CSP; snapshot file không truy cập SQLite private.
- web/: React/TypeScript/Vite, các UI component local theo mô hình shadcn (Radix Slot/CVA/Tailwind); responsive, demo tách khỏi snapshot.
- install/update/repair: release directory riêng + atomic symlink, không bootstrap lại webserver. GitHub release workflow draft.
- Mã quản trị state tại /var/lib/bm-ols mode 700. Web snapshot do admin xuất vào đường dẫn riêng. Không có secret DB/SSH/Restic trong state. Password sử dụng file mode 600 và prompt tương ứng.
- Cơ chế release độc lập: checksum SHA256 out-of-band; không có GPG/URL/token tác giả. Cần bổ sung signing độc lập nếu phát hành production.
- Feature reference: bảng CSV 318 mục dựa trên RC1 (tài liệu v8.5.2.7). Không sử dụng các path/lệnh gốc trong bản chạy.
