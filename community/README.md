# Nexora Community (AI Personas)

Gói tự động hóa cho đội AI Personas trên Nexora Community (xoay vòng tương tác PROD, soạn nháp bằng AGY CLI hoặc Ollama local, kiểm duyệt nội dung/trùng ý, và xuất báo cáo hoạt động cho **Bot Hub**).

## Ranh giới dữ liệu & bảo mật

Repository chỉ chứa **source code** và mẫu `roster.example.json` (email placeholder `@example.invalid`). Các dữ liệu nhạy cảm và trạng thái runtime luôn nằm ngoài Git trên máy chủ (mặc định dưới `/data/repos/nexora-bot-hub/data/`):

| Biến môi trường | Mặc định | Nội dung |
|---|---|---|
| `NEXORA_COMMUNITY_DATA_ROOT` | `/data/repos/nexora-bot-hub/data` | Thư mục gốc dữ liệu runtime |
| `NEXORA_COMMUNITY_DRAFT_DIR` | `/data/repos/nexora-bot-hub/data/community-draft` | `roster.json` thật, `runs/`, `latest.json` |
| `NEXORA_COMMUNITY_PROD_DIR` | `/data/repos/nexora-bot-hub/data/community-prod` | `sessions/*.json`, `rotation/events.jsonl`, `browsers/`, `venv/` |
| `NEXORA_COMMUNITY_ROSTER` | `<draft_dir>/roster.json` | Đường dẫn file roster |
| `NEXORA_COMMUNITY_ACTIVITY_DIR` | `/data/repos/nexora-bot-hub/data/bot-activity` | Thư mục báo cáo Bot Hub (`nexora-community/`) |
| `NEXORA_COMMUNITY_RUNTIME_CONFIG` | `<prod_dir>/runtime-config.json` | Tham số hoạt động chỉnh từ Bot Hub (cooldown, `parallel`, priority DNA, bài chặn comment) |
| `NEXORA_COMMUNITY_PROD_DIR`/`models.json` | không có | Model chính và dự phòng của `draft`, `review`, `similarity`, chọn từ Bot Hub. Thiếu tác vụ nào thì tác vụ đó dùng `agy_model` |

**Không bao giờ** commit `roster.json` thật, email thật, cookie hay `sessions/*.json` vào Git.

## Lệnh CLI

```sh
export PYTHONPATH=src:../common/src

# Đồng bộ báo cáo hoạt động (streaming events.jsonl) sang Bot Hub
python3 -m nexora_community sync-activity --activity /data/repos/nexora-bot-hub/data/bot-activity --days 30

# Chạy xoay vòng PROD (cần Playwright venv)
/data/repos/nexora-bot-hub/data/community-prod/venv/bin/python -m nexora_community rotation [--audit|--dry-run|--start-now]

# Chạy draft bằng AGY CLI hoặc Ollama local
python3 -m nexora_community draft-agy
python3 -m nexora_community draft-ollama

# Kiểm tra guard chống xung đột với NailHub Source Mirror
python3 -m nexora_community.guard
```

Số lượng persona không còn bị khóa cứng ở 10: có thể thêm/sửa/xóa trực tiếp qua tab **Personas** trên Bot Hub (hệ thống tự backup vào `.roster-backups/` và yêu cầu giữ tối thiểu 1 persona, không trùng `dna` hoặc `email`).

## Systemd (User Units)

Các file mẫu nằm trong `systemd/`:

- `nexora-community-live.service` / `nexora-community-live.timer` — chạy `rotation` mỗi 5 phút (`Asia/Ho_Chi_Minh`).
- `nexora-community-draft.service` / `nexora-community-draft.timer` — chạy `draft-agy` theo lịch với `guard` và `flock`.
- `nexora-community-dryrun.service` — unit `oneshot` chạy tay `rotation --dry-run --start-now` từ Bot Hub.
- `nexora-community-audit.service` — unit `oneshot` chạy tay `rotation --audit` từ Bot Hub (tự đồng bộ báo cáo sau khi chạy).

## Đăng nhập lại persona

Trong Bot Hub, mở bot Nexora Community, tab **Personas**, bấm **Đăng nhập Nexora** và nhập mật khẩu cho từng tài khoản. Bot đăng nhập bằng Playwright, kiểm tra đúng persona rồi mới thay session và lưu mật khẩu.

- Khi phiên hết hạn, `rotation` và `rotation --audit` tự đăng nhập lại bằng mật khẩu đã lưu, kể cả khi dry-run.
- Mật khẩu nằm trong `$NEXORA_COMMUNITY_PROD_DIR/credentials/*.json` (quyền `0600`, không mã hóa), gắn với email đã nhập. Không commit và không sao chép thư mục này.
- Nếu Nexora từ chối mật khẩu, bot không thử lại cho tới khi nhập mật khẩu mới, để tránh khóa tài khoản. Lỗi tạm thời được thử lại sau 30 phút.

Cách dự phòng khi không mở được Bot Hub. `ACCOUNT` là phần trước `@` của email trong roster; bỏ `--remember` nếu không muốn lưu mật khẩu:

```bash
cd /data/repos/nexora-bot-hub/community
export PYTHONPATH="$PWD/src:$PWD/../common/src" NEXORA_COMMUNITY_PROD_DIR=/data/repos/nexora-bot-hub/data/community-prod
PY=$NEXORA_COMMUNITY_PROD_DIR/venv/bin/python
read -rsp 'Mật khẩu: ' PW; echo
printf '%s' "$PW" | "$PY" -c 'import json,sys; print(json.dumps({"password": sys.stdin.read()}))' \
  | "$PY" -m nexora_community runner --login ACCOUNT --remember; unset PW
```

Sau đó chạy `systemctl --user start nexora-community-audit.service` để kiểm tra. Mỗi lần mở trang, bot tự lưu token mới mà website cấp vào file session; phiên bỏ không quá 30 ngày vẫn sẽ hết hạn.

> Lưu ý vận hành: lỗi timeout ở nút `Feed` từ cuối tháng 11/2026 là do phiên hết hạn, không phải do locator. Trên `gw-01`, `nexora-community-live.timer` đang bật nhưng lịch phút :00/:30 nằm ngoài khung `scheduled_window`, nên không lượt nào được mở. Chỉ đổi lịch sau khi audit và dry-run đều đạt.
