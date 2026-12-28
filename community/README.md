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
| `NEXORA_COMMUNITY_RUNTIME_CONFIG` | `<prod_dir>/runtime-config.json` | Tham số hoạt động chỉnh từ Bot Hub (cooldown, `parallel`, `agy_model`, priority DNA, bài chặn comment) |

**Không bao giờ** commit `roster.json` thật, email thật, cookie hay `sessions/*.json` vào Git.

## Lệnh CLI

```sh
export PYTHONPATH=src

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

> Lưu ý vận hành: trên `gw-01`, các timer `nexora-community-live.timer` và `nexora-community-draft.timer` hiện được giữ ở trạng thái **tắt (disabled)** vì lỗi Playwright timeout ở locator `Feed`/`Inbox` ghi nhận từ tháng 12/2026. Chỉ bật lại sau khi đã kiểm tra lại UI locator và session.
