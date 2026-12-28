# Bot Hub

Trang quản trị **tập trung** cho các bot trên máy chủ (Nexora Deals, Nexora Community AI Personas, Telegram Triage, NailHub, Source Mirror, v.v.). Chỉ dùng thư viện chuẩn Python 3.11+ (Windows cần thêm `tzdata`).

## Tính năng

1. **Tổng quan & báo cáo ngày** (giữ nguyên tương thích hợp đồng `bot.json` + `YYYY-MM-DD.json`):
   - Trạng thái, việc cần xử lý, lọc/tìm kiếm, dải lịch sử 14 ngày, xem lại theo ngày, xuất văn bản báo cáo ngày.
   - `Nexora Community` hiển thị thành **1 dòng duy nhất** ở màn tổng quan (vd: `Nexora Community (10 Personas)`), bấm vào xem bảng chi tiết từng persona.
2. **Điều khiển dịch vụ scope `user`** (chỉ bật cho bot có `"controllable": true`, tuyệt đối cấm scope `system` và cấm tự điều khiển `bot-hub.service`):
   - `Chạy ngay` (`start --no-block`), `Bật lịch` (`enable --now`), `Tắt lịch` (`disable --now`), `Dừng` (`stop`).
   - Có hộp thoại xác nhận trước khi dừng bot, tắt lịch hoặc bật lại lịch `nexora-community-live.timer`.
3. **Nhật ký (`journalctl`)**:
   - Xem 50/100/200 dòng log gần nhất của service tương ứng (cả timer lẫn service).
4. **Quản trị Nexora Deals**:
   - Tab **File xuất**: danh sách batch `Nexora_*.json`, số dòng chờ import/đã import, tải trực tiếp JSON và CSV (`Content-Disposition: attachment`, chặn path traversal và symlink).
   - Tab **Cấu hình Crawl**: bật/tắt thị trường Mỹ (`US`) & Việt Nam (`VN`), chọn nguồn crawl (kể cả Tier 3), chỉnh ngưỡng `policy` (ghi `policy-override.json`, có nút khôi phục mặc định) và cấu hình `agent.json` (Codex/Claude/agy, timeout).
5. **Quản trị Nexora Community (AI Personas & Cài đặt hoạt động)**:
   - Tab **Personas**: thống kê Tổng / Business / Personal / Session sẵn sàng, **Thêm / Sửa / Xoá** persona trong `roster.json` (tự backup vào `.roster-backups/` giữ tối đa 20 bản, kiểm tra trùng `dna`/`email`, không cho xoá persona cuối cùng), nút **Đồng bộ báo cáo** để quét lại `events.jsonl`, và chỉnh cấu hình chung (`mode`, `model`, `publication_enabled`, `cases`).
   - Tab **Cài đặt hoạt động**: chỉnh `runtime-config.json` (`parallel`, cooldown bài/reply, lookback, `feed_pages`, `agy_model`, `priority_dnas`, danh sách UUID bài chặn comment), chạy kiểm tra an toàn qua unit systemd riêng (**Dry-run**, **Audit session**, **Draft AGY**) kèm xem log tại chỗ, và chỉnh lịch chạy `nexora-community-live.timer` / `nexora-community-draft.timer`.
6. **Chỉnh lịch chạy (Schedule Editor)**:
   - Sửa `OnCalendar` + `Persistent` cho các timer scope `user` trong allowlist (`nexora-deals.timer`, `nexora-community-live.timer`, `nexora-community-draft.timer`) qua drop-in `90-bothub-schedule.conf`.
   - Kiểm tra trước 3 lần chạy kế tiếp bằng `systemd-analyze calendar --iterations=3`; lưu lịch **không bao giờ tự bật** một timer đang tắt.
7. **Quản trị chung (`Quản trị`)**:
   - **Hệ thống & Khẩn cấp**: CPU load, RAM, Disk, uptime máy & Bot Hub, trạng thái khóa **NailHub Source Mirror**, nút **Tạm dừng khẩn cấp toàn bộ bot** (tắt và dừng mọi unit/timer scope `user` điều khiển được, không dừng `bot-hub.service`).
   - **Nhật ký thao tác (`audit.jsonl`)**: lưu mọi hành động quản trị & đăng nhập (không bao giờ ghi mật khẩu/secret/cookie).
   - **Đổi mật khẩu trên web**: xác minh mật khẩu hiện tại (có rate-limit), áp dụng hash `scrypt` ngay trong RAM (không cần restart) và thu hồi toàn bộ phiên cũ khác.

## Cấu hình

Sao chép `config.example.json` sang `/data/repos/nexora-bot-hub/config/config.json`:

- `bind`: loopback (`127.0.0.1:8791`) hoặc IP Tailscale (`100.64.0.0/10`). Khi bind IP Tailscale **bắt buộc** có `password_file`.
- `activity_dir`: thư mục báo cáo bot (mặc định `/data/repos/nexora-bot-hub/data/bot-activity`).
- `password_file`: file chứa hash `scrypt` (quyền `0600`). Tạo/đổi mật khẩu bằng:
  ```sh
  PYTHONPATH=/data/repos/nexora-bot-hub/bot-hub/src python3 -m bot_hub set-password --config /data/repos/nexora-bot-hub/config/config.json
  ```
- `management`:
  - `enabled`: `true` để bật các API ghi và điều khiển (mặc định `false` — chỉ đọc).
  - `audit_log_path`: đường dẫn file `audit.jsonl` (mặc định `<thư-mục-config>/audit.jsonl`).
  - `deals`: `bot_id`, `data_dir`, `rules_dir`.
  - `community`: `bot_id`, `roster_path`, `sessions_dir`, `events_path`, `runtime_config_path`, `draft_timer`, `dryrun_service`, `audit_service`, `draft_service`.
- `bots`: thêm `"controllable": true` chỉ cho bot scope `user`.

## API chính

- Đọc: `GET /api/overview`, `GET /api/bots/<id>`, `GET /api/bots/<id>/logs?lines=100`, `GET /api/deals/config`, `GET /api/deals/batches`, `GET /api/deals/batches/<filename>`, `GET /api/community/roster`, `GET /api/community/runtime`, `GET /api/community/actions/logs?kind=dryrun|audit|draft&lines=80`, `GET /api/schedules`, `GET /api/admin/health`, `GET /api/admin/audit?limit=100`.
- Ghi (yêu cầu đăng nhập + kiểm tra `Host` & `Origin` khớp): `POST /api/bots/<id>/control`, `PUT /api/deals/config`, `POST /api/deals/config/reset`, `POST /api/community/personas`, `PUT /api/community/personas/<dna>`, `DELETE /api/community/personas/<dna>`, `PUT /api/community/settings`, `PUT /api/community/runtime`, `POST /api/community/runtime/reset`, `POST /api/community/actions`, `POST /api/community/sync-activity`, `POST /api/schedules/preview`, `PUT /api/schedules/<unit>`, `POST /api/schedules/<unit>/reset`, `POST /api/schedules/<unit>/toggle`, `POST /api/admin/password`, `POST /api/admin/emergency-pause`.

## Chạy & dịch vụ systemd

```sh
export PYTHONPATH=/data/repos/nexora-bot-hub/bot-hub/src
python3 -m bot_hub --config /data/repos/nexora-bot-hub/config/config.json
```

Dịch vụ user: chép `systemd/bot-hub.service` vào `~/.config/systemd/user/`, sau đó:

```sh
systemctl --user daemon-reload && systemctl --user enable --now bot-hub.service
```

Kiểm tra cú pháp frontend:

```sh
node --check bot-hub/src/bot_hub/static/app.js
```
