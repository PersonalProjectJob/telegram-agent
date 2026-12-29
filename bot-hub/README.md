# Bot Hub

Trang quản trị **tập trung** cho các bot trên máy chủ (Nexora Deals, Nexora Community AI Personas, Telegram Triage, NailHub, Source Mirror, v.v.). Chỉ dùng thư viện chuẩn Python 3.11+ (Windows cần thêm `tzdata`).

## Tính năng

1. **Tổng quan & báo cáo ngày** (giữ nguyên tương thích hợp đồng `bot.json` + `YYYY-MM-DD.json`):
   - Trạng thái, việc cần xử lý, lọc/tìm kiếm, dải lịch sử 14 ngày, xem lại theo ngày, xuất văn bản báo cáo ngày.
   - **Bot Community** mở mặc định khi bật quản trị Community và đọc được danh sách tài khoản. Mỗi DNA có một dòng. Tổng số bot lấy từ `roster_path` (10 trong danh sách mẫu). Chuyển sang **Dịch vụ** để xem tất cả dịch vụ, quản trị tài khoản và chỉnh lịch. Trong danh sách dịch vụ, Nexora Community vẫn là một dòng.
   - Chọn một DNA để xem tối đa 100 sự kiện mới nhất trong ngày từ `management.community.events_path` theo giờ Việt Nam. Các chỉ số tính trên cả ngày. Chỉ `verified` được tính vào số đã xác minh. Trạng thái trên thẻ bot và dải lịch sử lấy từ sự kiện cuối cùng của từng ngày, không thể hiện trạng thái bật/tắt của dịch vụ.
   - Nhật ký khớp theo tên hiển thị, DNA và tên cũ duy nhất. Các sự kiện chung của lượt chạy và tên trùng giữa nhiều DNA không được gán cho từng bot.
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
- `demo` (mặc định `false`) gắn nhãn dữ liệu minh họa trên giao diện và báo cáo ngày khi dùng dữ liệu mẫu cục bộ.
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

## Bot AI v1 · Listener Admin 2.1.1

Tích hợp tắt mặc định. Từ thư mục gốc chạy thử trên PowerShell bằng `$env:PYTHONPATH="bot-hub/src"` rồi `python -m bot_hub.ai_demo`. Mở [AI & Provider](http://127.0.0.1:8891/#admin=ai) hoặc [Chi phí](http://127.0.0.1:8891/#admin=costs). Demo dùng thư mục tạm, 10 DNA và 7 dịch vụ mẫu, phiên bản và chi phí trong bộ nhớ. Dừng bằng Ctrl+C. Chỉ bật `demo: true` trên loopback với cấu hình thử riêng. Chế độ này không kết nối Listener. `management.enabled` vẫn quyết định quyền ghi.

### Nguồn và phạm vi

| Định danh | Chủ sở hữu và đường đọc | Giới hạn |
| --- | --- | --- |
| `provider:alias:model` | Listener, `microbig_models.catalog()`, `vendor_client("status", {})`, `_public_helper_status`, `vendor_quota` | Chỉ công bố CLI đã đối chiếu tài khoản. Codex phải là alias hoạt động đã xác nhận. Tài khoản vendor đơn dùng tên hãng làm alias. Không chuyển đăng nhập. |
| `deals.research` | Deals daily → Agent.ask, mỗi lần chạy CLI một ID | Danh sách chính và tối đa một dự phòng. `agent.json` giữ timeout. Khi tắt tích hợp, thứ tự vendor và model lấy từ tệp cũ. |
| `community.draft`, `community.review`, `community.similarity` | AGY draft, rotation, prepare và kiểm tra nhóm | Một model mỗi tác vụ. Không ghi đè riêng DNA. Khi tắt tích hợp, giữ đường đọc cũ của AGY. `roster.model` thuộc draft Ollama, vẫn độc lập. |
| Triage | Báo cáo Listener hiện tại và `agentfleet-usage.json` của Console | Đối soát riêng. Không nhập bản tổng hợp hay log ngày vào sổ lần gọi. Đặt `BOT_HUB_ORIGIN` cho Console để mở đúng hai trang Bot Hub từ Chi phí. |
| Giá và lịch sử | Listener `price_admin.read_settings` và `pricing_catalog.estimate_cost` tại thời gian gọi UTC | Lưu giá trị ước tính, chế độ và mã phiên bản trong sự kiện. Chưa hỗ trợ chứng từ. Hạn mức là lần đọc hiện tại, không suy ngược về thời điểm gọi. |

### Cài đặt có chủ đích

Đây là phần mở rộng cho mã Listener tại `f7b698c`. Các API Admin cũ không phục vụ Bot Hub. Không tạo nguồn ghi thứ hai. Trước khi tích hợp, đối chiếu lại phiên bản, định danh thật, khả năng model và quyền trên máy đích. Các bước dưới đây chưa áp dụng lên máy thật.

1. Đóng gói cùng bản `bot-hub/src/bot_hub` gồm cả static ở Listener và Hub. Cung cấp `common/src` cho Hub và các bot bằng PYTHONPATH hoặc gói nội bộ. Ở Listener, sau khi tạo `AdminServer` và trước khi nhận request, gắn adapter một lần như đoạn dưới. Dùng một cơ sở SQLite mới trong thư mục riêng của Listener cho phiên bản và sự kiện. Không trỏ đến DB Triage. Liên kết Admin tới `/bot-ai/#admin=ai` và `/bot-ai/#admin=costs`. Hai trang dùng cùng `ai.js`, `ai.css`, `app.css` và cùng instance Authority. Không chuyển session, cookie hoặc CSRF qua máy chủ khác.

```python
from threading import Thread
from bot_hub.listener_adapter import install
from bot_hub.ai_authority import Grant

# web_acl và peers là ánh xạ quyền do chủ hệ thống cung cấp, thu hồi ngay khi bỏ mục.
# Ví dụ quyền đọc cho cả hai dịch vụ
read = Grant("hub", {"resources", "costs"}, {"community", "deals"})
# Ví dụ cho chứng thư bot Community
bot = Grant("community-worker", {"resolve", "usage"}, {"community"})
transport = install(
    server=admin_server, database=private_directory / "bot-ai-v1.sqlite",
    bindings=verified_bindings,
    web_grant=lambda person: web_acl.get(person["actor"]),
    peer_grant=lambda fingerprint: peers.get(fingerprint),
    address=private_address, tls=server_tls,
    public_origin="https://listener.example")
Thread(target=transport.serve_forever, daemon=True).start()
# Khi dừng Listener, gọi transport.shutdown() rồi transport.server_close().
```

2. `web_acl` dùng actor đúng của phiên Listener. `peers` dùng SHA-256 dạng hex thường của chứng thư DER khách. Chỉ cấp quyền khi có trong danh sách. Cấp riêng `refresh` để yêu cầu đọc lại và `listener` để thấy liên kết quản trị. Muốn chỉnh phân bổ cần cả `resources`, `assignments`, `rollback` và phạm vi hai dịch vụ. Hub hiện có một vai quản trị dùng chung, nên chứng thư Hub đại diện đúng phạm vi đó. Cấp mỗi bot một chứng thư riêng, chỉ `resolve` và `usage` cho dịch vụ của nó. `verified_bindings` ánh xạ cặp (provider, alias) đã kiểm tra tới CLI `agy`, `codex` hoặc `claude`. Chỉ bật sau khi xác minh CLI cục bộ thực sự đăng nhập vào tài khoản tương ứng. Hệ thống không đổi tài khoản CLI.
3. Dùng CA riêng và chứng thư riêng trên mỗi máy. `server_tls` và cấu hình khách có các trường `ca`, `cert`, `key` là đường dẫn tuyệt đối cục bộ, giới hạn quyền file. Khách thêm `endpoint` là HTTPS origin của transport, không có dấu gạch cuối hoặc đường dẫn. Giao thức giữa máy chủ là POST JSON `/bot-ai/v1/{operation}`, phản hồi `{"version":1,"data":{...}}`. Khai báo các trường khách ở khóa `ai` trong cấu hình Hub, thêm `admin` là HTTPS origin trình duyệt Listener. Ban đầu dùng `managed: []` để chỉ xem. Hub không giữ dữ liệu cũ. Khi Listener lỗi hoặc quyền thay đổi, Hub xóa màn hình AI và báo lỗi. `public_origin` là HTTPS origin mà trình duyệt dùng để mở Listener, không có dấu gạch cuối hoặc cổng mặc định, và phải trùng `admin`. Khi đã bật, Listener chỉ nhận host này, kể cả trang đăng nhập, nên cần mở qua proxy HTTPS giữ nguyên Host và Origin. Dịch vụ Listener cần một thư mục riêng ghi được cho SQLite.
4. Gán phiên bản đã xác nhận trong Listener trước khi chuyển quyền. Khi bot dừng, thêm dịch vụ tương ứng vào `ai.managed` để khóa ô cũ. Chỉ bật ghi phân bổ từ Hub khi cả hai dịch vụ được quản lý. Với từng bot, đặt `LISTENER_AI_CONFIG` tới JSON riêng có các trường khách, `outbox` là đường dẫn SQLite riêng của bot và `accounts` ánh xạ CLI tới cặp [provider, alias] đã xác minh. Không đặt biến này toàn máy. Khi phân bổ không hợp lệ, bot không tự chọn model khác. Để quay về nguồn cũ, dừng tiến trình, kiểm tra cấu hình cũ rồi bỏ biến cho dịch vụ và gỡ dịch vụ khỏi `managed` trước khi chạy lại.
5. Xác nhận tại lần chạy kế tiếp. Bản ghi chỉ chuyển sang Đã áp dụng khi có model phản hồi trùng yêu cầu ở đúng phiên bản. CLI có thể không trả model, cache hoặc token suy luận. Khi thiếu bằng chứng, hiển thị chưa xác định hoặc chưa tính. Tổng USD chỉ gồm lượt có đủ bằng chứng, trả null nếu không có lượt tính được. Gửi lại dùng cùng ID qua outbox, thử CLI lại dùng ID mới cùng run. Chỉ đo được lần gọi CLI, không đo riêng từng lượt nội bộ của công cụ. Đồng hồ của bot và Listener được lệch tối đa 60 giây. Bản ghi bị từ chối vĩnh viễn (400, 409) chuyển sang bảng `quarantine` trong outbox và ghi cảnh báo, các bản ghi sau vẫn được gửi. Cần theo dõi hàng đợi và bảng này. Không nhập lịch sử cũ.

### Hợp đồng Hub

GET `/api/ai/resources`, GET `/api/ai/costs?days=7` (1, 7, 30, 0), hoặc `?day=YYYY-MM-DD` theo giờ Việt Nam. Có thể thêm `until` (Unix giây), `service,dna,task,provider,account,model,result,run_id,scope`. POST `/api/ai/assignments` nhận `{"revision":1,"changes":[{"key":"community.draft","refs":["antigravity:lab:demo-pro"]}]}` trong demo. `refs:null` xóa ngoại lệ. Ưu tiên tác vụ, dịch vụ, rồi `default`. POST `/api/ai/rollback` nhận `revision` và tùy chọn `target` cũ hơn, luôn tạo phiên bản mới. POST `/api/ai/refresh` nhận object rỗng. Các lệnh ghi yêu cầu cùng Origin, phiên hợp lệ, bật quản trị và quyền tại nguồn.
