# Bot Hub

Trang quản trị **tập trung** cho các bot trên máy chủ (Nexora Deals, Nexora Community AI Personas, Telegram Triage, NailHub, Source Mirror, v.v.). Chỉ dùng thư viện chuẩn Python 3.11+ (Windows cần thêm `tzdata`).

## Tính năng

1. **Tổng quan & báo cáo ngày** (giữ nguyên tương thích hợp đồng `bot.json` + `YYYY-MM-DD.json`):
   - Trạng thái, việc cần xử lý, lọc/tìm kiếm, dải lịch sử 14 ngày, xem lại theo ngày, xuất văn bản báo cáo ngày.
   - **Bot Community** mở mặc định khi bật quản trị Community và đọc được danh sách tài khoản. Mỗi DNA có một dòng. Tổng số bot lấy từ `roster_path` (10 trong danh sách mẫu). Chuyển sang **Dịch vụ** để xem tất cả dịch vụ, quản trị tài khoản và chỉnh lịch. Trong danh sách dịch vụ, Nexora Community vẫn là một dòng.
   - Chọn một DNA để xem tối đa 100 sự kiện mới nhất trong ngày từ `management.community.events_path` theo giờ Việt Nam. Các chỉ số tính trên cả ngày. Chỉ `verified` được tính vào số đã xác minh. Trạng thái trên thẻ bot và dải lịch sử lấy từ sự kiện cuối cùng của từng ngày, không thể hiện trạng thái bật/tắt của dịch vụ.
   - Nhật ký hiển thị bài viết, bình luận và câu trả lời của bot ở bước mới nhất của từng hành động. Nếu sự kiện không có nội dung, Hub đọc `draft.text` từ tệp `<slot>.json` cùng thư mục với `events.jsonl` khi khớp bot, lượt chạy, trạng thái, hành động và bài đích. Các lượt chưa xác nhận hiển thị nhãn **Bản nháp**. Nếu tệp bị xóa hoặc Hub không có quyền đọc, nhật ký vẫn hiện thời gian và trạng thái.
   - Thẻ DNA hiện kết quả thật gần nhất. Mỗi ô của dải lịch sử là kết quả cuối ngày đó (số ngày: `HISTORY_DAYS` trong `hub.py`). Nháp **Bị chặn** đếm riêng, không tính là lỗi. Ghi chú trùng ý sau lượt chỉ nằm trong nhật ký.
   - Bản nháp **Bị chặn** hiện lý do chặn, nội dung bị trùng (của DNA nào hoặc bình luận nào, ở bài nào) hoặc đoạn vi phạm, và cách khắc phục. Bot lưu phần này trong `detail` của tệp `<slot>.json`; các lượt trước khi có `detail` chỉ hiện lý do chung.
   - Nhật ký khớp theo tên hiển thị, DNA và tên cũ duy nhất. Các sự kiện chung của lượt chạy và tên trùng giữa nhiều DNA không được gán cho từng bot.
   - **Chỉnh sửa** và **Thu hồi** áp dụng cho phần chữ của bài chia sẻ, bình luận và câu trả lời đã xác minh. Bài viết cần 5–950 ký tự, bình luận và trả lời cần 1–240 ký tự. Bot chỉ thao tác khi có mã do Community trả về lúc đăng và tài khoản trùng với bản ghi gốc. Lịch sử cũ thiếu mã chỉ xem được. Thu hồi cần xác nhận và giữ lại dấu vết trong nhật ký.
   - Dùng cùng bản Bot Hub và runner `python -m nexora_community rotation` theo `community/systemd/nexora-community-live.service`. Runner cũ trong `deploy/` không xử lý yêu cầu này. Hub và runner cần dùng chung thư mục rotation, có quyền đọc và ghi `content-actions.sqlite3` cùng các tệp journal. Giới hạn quyền thư mục cho tài khoản dịch vụ. Demo chỉ thay đổi trong bộ nhớ và mất thay đổi khi khởi động lại.
   - Mỗi lượt chạy theo lịch xử lý tối đa một yêu cầu. Có thể **Hủy yêu cầu** khi còn chờ. Bot kiểm tra lại chủ sở hữu và nội dung trước khi gửi. Nếu kết quả không rõ, kiểm tra trực tiếp trên Community trước khi xử lý tiếp. Hệ thống không tự gửi lại một thao tác có thể đã thành công. Luồng trình duyệt dùng nhãn tiếng Anh và tìm trong tối đa bốn trang bình luận hoặc trả lời.
2. **Điều khiển dịch vụ scope `user`** (chỉ bật cho bot có `"controllable": true`, tuyệt đối cấm scope `system` và cấm tự điều khiển `bot-hub.service`):
   - `Chạy ngay` (`start --no-block`), `Bật lịch` (`enable --now`), `Tắt lịch` (`disable --now`), `Dừng` (`stop`).
   - Có hộp thoại xác nhận trước khi dừng bot, tắt lịch hoặc bật lại lịch `nexora-community-live.timer`.
3. **Nhật ký (`journalctl`)**:
   - Xem 50/100/200 dòng log gần nhất của service tương ứng (cả timer lẫn service).
4. **Quản trị Nexora Deals**:
   - Tab **File xuất**: danh sách batch `Nexora_*.json`, số dòng chờ import/đã import, tải trực tiếp JSON và CSV (`Content-Disposition: attachment`, chặn path traversal và symlink).
   - Tab **Cấu hình Crawl**: bật/tắt thị trường Mỹ (`US`) & Việt Nam (`VN`), chọn nguồn crawl (kể cả Tier 3), chỉnh ngưỡng `policy` (ghi `policy-override.json`, có nút khôi phục mặc định) và thời gian chờ trong `agent.json` (model chọn ở **AI & Provider**).
5. **Quản trị Nexora Community (AI Personas & Cài đặt hoạt động)**:
   - Tab **Personas**: thống kê Tổng / Business / Personal / Session sẵn sàng, **Thêm / Sửa / Xoá** persona trong `roster.json` (tự backup vào `.roster-backups/` giữ tối đa 20 bản, kiểm tra trùng `dna`/`email`, không cho xoá persona cuối cùng), nút **Đồng bộ báo cáo** để quét lại `events.jsonl`. DNA ở trạng thái **Chờ bật** hoặc **Đã tắt** không đăng bài.
   - Tab **Cài đặt hoạt động**: chỉnh `runtime-config.json` (`parallel`, cooldown bài/reply, lookback, `feed_pages`, `priority_dnas`, danh sách UUID bài chặn comment), chạy kiểm tra an toàn qua unit systemd riêng (**Dry-run**, **Audit session**) kèm xem log tại chỗ, và chỉnh lịch chạy `nexora-community-live.timer`.
   - **Chủ đề và yêu cầu**: OWNER đặt chủ đề cho bài mới (yêu cầu Markdown, DNA được giao, số bài, hạn đăng). Agent điều phối chỉ viết bài mới theo chủ đề **Đã duyệt**; không có chủ đề, hoặc Agent điều phối đang tắt, thì không có bài mới. Công tắc **Duyệt từng bài trước khi đăng** bật (mặc định): bài viết xong nằm ở **Bài chờ duyệt** đến khi OWNER duyệt. Tắt: bài qua kiểm tra nội dung và trùng ý thì đăng luôn. Cả hai đều giữ số bài mỗi ngày và số giờ giữa hai bài. Tin tức và mọi bài không dạy mẹo nghề đăng dạng **bài thường**, tựa là dòng đầu; chỉ bài dạy mẹo hoặc cách làm trong nghề nail mới dùng mẫu **Trade tip** của Nexora. Thẻ ở **Bài chờ duyệt** ghi rõ dạng nào. Chủ đề loại **Video** tạo bản nháp Reel ở tab **Reels** (Gemini Omni Flash, tính vào trần chi phí tháng của khóa Gemini); Reel qua hai lần duyệt. **Lần 1, kịch bản**: bấm **Viết kịch bản mới** ở tab **Reels** (chọn chủ đề, DNA, ghi yêu cầu), Agent mô tả từng cảnh bằng tiếng Việt; OWNER duyệt, hoặc ghi điều muốn đổi rồi bấm **Viết lại kịch bản**. Chỉ kịch bản đã duyệt mới được gửi tạo clip, giữ nguyên như bản đã duyệt. **Lần 2, clip**: chọn nơi đăng rồi duyệt, hoặc ghi điều muốn đổi để quay lại bước kịch bản. `nexora-community-reel-work.service` làm hai việc đó ngay khi OWNER bấm; timer của nó kiểm tra lại mỗi 5 phút và không tự nghĩ ra Reel mới. Nơi đăng mặc định là **Story** (hiện 24 giờ, tối đa 30 giây, Nexora không nhận caption cho video); chọn **Reels** để clip hiện lâu dài kèm caption. Model viết kịch bản (**Kịch bản Reel**) và model dựng video (**Tạo video Reel**) chọn ở **AI & Provider**. Cảnh quay theo đúng chủ đề, chỉ dùng cảnh tiệm nail khi chủ đề nói về nghề nail; sửa ở `reel-qc.md` trong tab Reels. Link xem video có chữ ký riêng, chỉ mở một video và hết hạn sau 1 giờ. Dữ liệu ở `topics.sqlite3` cạnh `runtime-config.json`.
   - **Nguồn cho chủ đề OWNER thêm**: vừa lưu xong thì `nexora-community-research.service` tìm trên web (link trong yêu cầu được đọc trước) và lưu tối đa 8 dữ kiện, mỗi dữ kiện kèm link. Agent chỉ viết khi có ít nhất 2 dữ kiện, và chỉ được dùng các dữ kiện đó. Không tìm được thì tab ghi lý do và có nút **Tìm lại nguồn**; `nexora-community-research.timer` thử lại mỗi giờ, tối đa 3 lần. Đổi tên hoặc yêu cầu của chủ đề thì tìm lại từ đầu; nguồn cũ hơn 3 ngày được tìm lại nếu chủ đề còn bài phải viết. Dùng model của **Tìm xu hướng và nguồn**. Antigravity chỉ tìm kiếm, không mở được trang: bot mở trang của từng dữ kiện (trang không đọc được bằng yêu cầu thường thì mở bằng Firefox của Nexora Deals, theo robots.txt và dừng khi trang từ chối), rồi hỏi model trang có nêu đúng dữ kiện đó không. PDF đọc bằng `pdftotext`. Dữ kiện mà trang không nêu thì bỏ; trang không mở được hoặc quá dài nên chỉ đọc các đoạn liên quan thì ghi là chưa kiểm chứng.
   - **Hình minh họa**: mỗi bài mới phải có 1 đến 4 hình, thiếu hình thì không duyệt và không đăng được. Bài viết xong, `nexora-community-images.service` (timer kiểm tra mỗi 5 phút) cho model của tác vụ viết bài đọc bài, quyết định số hình và nội dung từng hình, rồi `gemini-nano-banana-3` vẽ (4:3, 1K, khoảng $0,04 mỗi hình, tính vào trần chi phí tháng của khóa Gemini, cần Gemini API Key). Nút **Style hình** sửa hướng dẫn Markdown cho mọi hình (`image-style.md` cạnh `runtime-config.json`; chưa sửa thì dùng `common/src/agentfleet_common/image-style.md`). Mỗi DNA có thêm ô **Phong cách hình** ở tab **Personas**, để trống thì theo style chung. Giới hạn giữ trong code, đứng trên cả hai: 1 đến 4 hình; tin tức và sự kiện có thật chỉ dùng tranh vẽ; không người thật, chữ, số, logo, cờ, cảnh bạo lực. Trong **Bài chờ duyệt** OWNER xem hình, **Bỏ hình** (luôn còn ít nhất 1) hoặc **Tạo lại hình**. Khi đăng, bot tích ô xác nhận quyền dùng hình của Nexora thay OWNER, chỉ cho hình do bot vẽ. Vẽ lỗi 3 lần thì thẻ ghi lý do và chờ OWNER bấm **Tạo lại hình**. Bài OWNER đã duyệt trước khi có hình sẽ quay lại **Chờ duyệt**. Khi tắt **Duyệt từng bài**, bài có hình được đăng ở lượt sau mà OWNER chưa xem hình. Tệp ở `post-images/` cạnh `runtime-config.json`, tự xóa khi bài bị từ chối hoặc 30 ngày sau khi đăng.
   - **Gợi ý từ xu hướng** (cùng tab): `nexora-community-trends.timer` kiểm tra mỗi giờ và cập nhật theo số giờ đặt trong tab (mặc định 24). Trong **Cài đặt**, OWNER chọn 1 đến 5 quốc gia (mặc định Mỹ và Việt Nam). Mỗi quốc gia có feed Google Trends và một lần gọi model riêng, nên kết quả không phụ thuộc máy chủ hay IP, và mỗi gợi ý ghi rõ quốc gia. Mỗi quốc gia có tối đa 3 gợi ý. Google Trends đọc từ feed công khai. X, Instagram và TikTok được tìm bằng web search của model (Antigravity, Gemini hoặc `deepseek-flash`), không phải API của các mạng đó. Link do Google Search trả về được đổi thành trang gốc; link khác được ghi là chưa kiểm chứng. Danh sách chủ đề luôn được bổ sung từ gợi ý cho đủ 5 chủ đề bài viết (tính cả chủ đề OWNER thêm, chủ đề đó được duyệt luôn). Chủ đề bổ sung ở trạng thái **Chờ duyệt** và tự bỏ sau 7 ngày. Khi OWNER từ chối hoặc một chủ đề đăng xong, gợi ý kế tiếp vào thay; hết gợi ý thì tìm mới ngay khi từ chối, hoặc mỗi 3 giờ. Gợi ý không bao giờ tự thành bài khi OWNER chưa duyệt. **Cập nhật ngay** chạy `nexora-community-trends-now.service`.
6. **Chỉnh lịch chạy (Schedule Editor)**:
   - Sửa `OnCalendar` + `Persistent` cho các timer scope `user` trong allowlist (`nexora-deals.timer`, `nexora-community-live.timer`) qua drop-in `90-bothub-schedule.conf`.
   - Kiểm tra trước 3 lần chạy kế tiếp bằng `systemd-analyze calendar --iterations=3`; lưu lịch **không bao giờ tự bật** một timer đang tắt.
7. **Quản trị chung (`Quản trị`)**:
   - **Hệ thống & Khẩn cấp**: CPU load, RAM, Disk, uptime máy & Bot Hub, trạng thái khóa **NailHub Source Mirror**, nút **Tạm dừng khẩn cấp toàn bộ bot** (tắt và dừng mọi unit/timer scope `user` điều khiển được, không dừng `bot-hub.service`).
   - **Nhật ký thao tác (`audit.jsonl`)**: lưu mọi hành động quản trị & đăng nhập (không bao giờ ghi mật khẩu/secret/cookie).
   - **Đổi mật khẩu trên web**: xác minh mật khẩu hiện tại (có rate-limit), áp dụng hash `scrypt` ngay trong RAM (không cần restart) và thu hồi toàn bộ phiên cũ khác.
   - **Xác nhận mật khẩu khi thay đổi**: nạp mới (kết nối hãng chưa có, thêm persona, lưu mật khẩu Nexora lần đầu) không hỏi. Sửa, thay hoặc xóa thông tin đang có, gồm model, lịch, cấu hình, persona và nội dung đã đăng, thì máy chủ trả `428` và trang hỏi mật khẩu quản trị. Mỗi lần nhập đúng (kể cả lúc đăng nhập) có hiệu lực 15 phút trong phiên đó, qua `POST /api/admin/confirm`. Chạy, dừng, bật tắt bot và chạy thử không hỏi.

## Cấu hình

Sao chép `config.example.json` sang `/data/repos/nexora-bot-hub/config/config.json`:

- `bind`: loopback (`127.0.0.1:8791`) hoặc IP Tailscale (`100.64.0.0/10`). Khi bind IP Tailscale **bắt buộc** có `password_file`.
- `activity_dir`: thư mục báo cáo bot (mặc định `/data/repos/nexora-bot-hub/data/bot-activity`).
- `demo` (mặc định `false`) gắn nhãn dữ liệu minh họa trên giao diện và báo cáo ngày khi dùng dữ liệu mẫu cục bộ.
- `password_file`: file chứa hash `scrypt` (quyền `0600`). Tạo/đổi mật khẩu bằng:
  ```sh
  PYTHONPATH=/data/repos/nexora-bot-hub/bot-hub/src:/data/repos/nexora-bot-hub/common/src python3 -m bot_hub set-password --config /data/repos/nexora-bot-hub/config/config.json
  ```
- `management`:
  - `enabled`: `true` để bật các API ghi và điều khiển (mặc định `false` — chỉ đọc).
  - `audit_log_path`: đường dẫn file `audit.jsonl` (mặc định `<thư-mục-config>/audit.jsonl`).
  - `deals`: `bot_id`, `data_dir`, `rules_dir`.
  - `community`: `bot_id`, `roster_path`, `sessions_dir`, `events_path`, `runtime_config_path`, `dryrun_service`, `audit_service`.
- `bots`: thêm `"controllable": true` chỉ cho bot scope `user`.

## API chính

- Đọc: `GET /api/overview`, `GET /api/bots/<id>`, `GET /api/bots/<id>/logs?lines=100`, `GET /api/deals/config`, `GET /api/deals/batches`, `GET /api/deals/batches/<filename>`, `GET /api/community/roster`, `GET /api/community/runtime`, `GET /api/community/topics`, `GET /api/community/actions/logs?kind=dryrun|audit&lines=80`, `GET /api/schedules`, `GET /api/admin/health`, `GET /api/admin/audit?limit=100`.
- Ghi (yêu cầu đăng nhập + kiểm tra `Host` & `Origin` khớp): `POST /api/bots/<id>/control`, `PUT /api/deals/config`, `POST /api/deals/config/reset`, `POST /api/community/personas`, `PUT /api/community/personas/<dna>`, `DELETE /api/community/personas/<dna>`, `PUT /api/community/runtime`, `POST /api/community/topics`, `PUT|DELETE /api/community/topics/<id>`, `PUT /api/community/topic-settings`, `PUT /api/community/topic-posts/<id>`, `POST /api/community/runtime/reset`, `POST /api/community/actions`, `POST /api/community/sync-activity`, `POST /api/schedules/preview`, `PUT /api/schedules/<unit>`, `POST /api/schedules/<unit>/reset`, `POST /api/schedules/<unit>/toggle`, `POST /api/models/{save,trial,restore}`, `POST /api/admin/password`, `POST /api/admin/emergency-pause`.

## Chạy & dịch vụ systemd

```sh
export PYTHONPATH=/data/repos/nexora-bot-hub/bot-hub/src:/data/repos/nexora-bot-hub/common/src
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

## Tài khoản Agent

Trang **AI & Provider** có mục **Tài khoản Agent** để đăng nhập Codex, Claude và Antigravity (agy) ngay trên máy chủ Bot Hub. Mục này chỉ cần `management.enabled`, không cần Listener. Hub phải chạy cùng user với bot. Cài đủ ba CLI, cùng phiên bản với Listener, bằng user đó và không cần root:

```sh
bash bot-hub/scripts/install-agents.sh
```

CLI nằm trong `~/.local/share/bot-agents/bin`. `bot-hub.service` và `nexora-deals.service` đã đặt thư mục này đầu `PATH`. Các unit của Community trỏ `NEXORA_AGY_CLI` tới cùng `agy` này. Bot cần agy 1.6 trở lên vì dùng `--no-server`.

1. Bấm **Kết nối**, hoặc **Thêm tài khoản** khi hãng đã có một tài khoản. Thêm mới không cần mật khẩu. Thay tài khoản đang có, đổi thứ tự hoặc gỡ thì cần mật khẩu quản trị, xem phần Quản trị ở trên.
2. Mở trang đăng nhập. Codex hiện mã để nhập trên trang của hãng. Claude và agy trả một mã để dán lại vào Hub. Phiên hết hạn sau 15 phút.
3. **Gỡ** xóa đăng nhập của CLI khỏi máy chủ. Gỡ tài khoản cuối cùng thì bot dùng hãng đó sẽ lỗi cho tới khi kết nối lại.

**Nhiều tài khoản và tự chuyển** (Codex, Claude, agy; tối đa 6 tài khoản mỗi hãng, mã ở `agentfleet_common/logins.py`):

- Bot dùng tài khoản đứng đầu danh sách. Hãng báo hết hạn mức hoặc từ chối đăng nhập thì bot gọi lại ngay bằng tài khoản kế tiếp trong cùng lần gọi. Mọi tài khoản đều hết thì mới sang model dự phòng. Lỗi khác, kể cả quá thời gian, không đổi tài khoản.
- Tài khoản hết hạn mức được bỏ qua cho tới giờ hãng báo, và được thử lại ít nhất mỗi giờ một lần. Không có giờ báo, hoặc bị từ chối đăng nhập, thì nghỉ 10 phút. Hạn mức được ghi riêng cho từng model. **Dùng lại ngay** bỏ thời gian nghỉ, **Ưu tiên** đưa tài khoản lên đầu.
- Tài khoản đầu tiên là đăng nhập mặc định của CLI. Mỗi tài khoản thêm có thư mục riêng `~/.config/bot-agents/accounts/<hãng>/<mã>/` (quyền `0700`), dùng làm `CODEX_HOME`, `CLAUDE_CONFIG_DIR`, hoặc `HOME` của agy. agy ở thư mục riêng lưu đăng nhập trong tệp thay cho keyring. Thứ tự nằm trong `order.json`, thời gian nghỉ trong các tệp `.rest` cạnh đó.
- Hub hiện phần hạn mức còn lại của agy bằng `agy usage --json`, không tốn lượt gọi. Codex và Claude không có lệnh tương đương.
- Hub từ chối thêm trùng một email. Codex không cho biết email nên không phát hiện được trùng.
- Khi Listener quản lý phân bổ model, bot chỉ dùng tài khoản mặc định.

- **DeepSeek** dùng khóa API. Hub gọi `GET https://api.deepseek.com/user/balance` để kiểm tra khóa và đọc số dư, sau đó mới lưu vào `~/.config/bot-agents/deepseek.json` (quyền `0600`). Community đọc khóa này khi có tác vụ chọn DeepSeek.
- **Gemini API** dùng khóa của [Google AI Studio](https://aistudio.google.com/api-keys), tách biệt với gói đăng ký của agy. Hub đọc danh sách model để kiểm tra khóa (không tốn tiền) rồi lưu vào `~/.config/bot-agents/gemini.json`. Google không cho đọc số dư bằng khóa. Chỉ dùng được model có giá trong `spend.py`.
- **Trần tổng** áp dụng cho mỗi hãng trả tiền (DeepSeek, Gemini), gồm mọi khóa của hãng đó: tổng tiền cộng dồn trong một tháng dương lịch theo giờ Việt Nam, chung cho mọi bot và cả lần chạy thử. Phải nhập khi kết nối, mặc định 10 USD. Chỉ Owner, người có mật khẩu quản trị, đổi được bằng nút **Trần tổng**. DeepSeek chọn được USD hoặc CNY theo loại tiền của tài khoản, tính theo bảng giá chính thức của loại tiền đó; Gemini dùng USD. Đổi loại tiền thì phải nhập lại số tiền. `agentfleet_common/paid.py` là nơi duy nhất gửi khóa tới model. Trước mỗi lần gọi, nó giữ trước mức cao nhất có thể trong `~/.config/bot-agents/spend.sqlite3`; phần còn lại không đủ thì không gửi. Gọi xong thì thay bằng chi phí thật. Lần gọi bị ngắt giữa chừng giữ nguyên mức cao nhất. Không đọc được sổ thì không gửi. Riêng tác vụ tìm web, hãng tự đọc trang và không có tham số giới hạn, nên phần này giữ trước 300.000 token; một lần tìm lớn hơn mức đó có thể vượt trần đúng phần chênh lệch.
- **Nhiều khóa API** (tối đa 6 khóa mỗi hãng, **Thêm khóa** không cần mật khẩu): khóa thêm vào có **trần riêng** bắt buộc, trần tổng giữ nguyên. Khóa đầu tiên không có trần riêng cho tới khi Owner đặt bằng nút **Trần** ở dòng của khóa, và khi đó dùng được tới hết trần tổng. Bot dùng khóa đứng đầu. Khóa chạm trần riêng, hết tiền (402), bị giới hạn (429) hoặc bị từ chối (401, 403) thì `paid.py` gọi lại ngay bằng khóa kế tiếp, cùng model. Hết khóa mới sang model dự phòng. Quá thời gian hoặc máy chủ của hãng lỗi thì không đổi khóa, vì lần gọi có thể đã bị tính tiền. Khóa hết tiền, bị giới hạn hoặc bị từ chối nghỉ 10 phút; đang nghỉ hết thì vẫn thử lại theo thứ tự. Chạm trần riêng không nghỉ, nâng trần là dùng được ngay.
- Khóa thêm nằm ở `~/.config/bot-agents/accounts/<hãng>/<mã>.json` (quyền `0600`), Hub chỉ hiện 4 ký tự cuối. Gỡ khóa thì tiền khóa đó đã tiêu trong tháng vẫn tính vào trần tổng. Khóa cùng tài khoản DeepSeek dùng chung số dư, khóa cùng dự án Google dùng chung hạn mức, nên chỉ khóa của tài khoản khác mới có thêm. Video tải về bằng đúng khóa đã tạo nó.
- Kết nối lại một tài khoản chỉ thay đăng nhập cũ khi hoàn tất. Hủy hoặc lỗi thì giữ đăng nhập cũ. `codex login` xóa đăng nhập cũ ngay khi bắt đầu, nên Hub chạy lệnh này trong thư mục tạm bên trong `CODEX_HOME` rồi mới thay `auth.json`.
- agy cần bản có lệnh `login` (đã thử 1.6.4). Với bản cũ như 1.5.9, Hub chỉ hiện trạng thái và ẩn các nút.
- Link, mã và mật khẩu không được ghi vào nhật ký. Email hiển thị ở dạng che. Chỉ link tới đúng trang đăng nhập của hãng mới được hiện.
- Khi Hub chạy bằng systemd, mỗi lệnh CLI là một user unit tạm (`systemd-run --user`), để có cùng môi trường với bot và không bị `MemoryDenyWriteExecute` của `bot-hub.service` chặn. Các biến khóa API bị loại.
- Nếu Listener quản lý phân bổ model (`ai.managed`), đổi tài khoản tại đây không cập nhật `bindings` của Listener. Dừng bot và đối chiếu lại như bước 2 bên dưới.

API: `GET /api/agents` (`?fresh=1` để đọc lại), `POST /api/agents/connect` và `/logout` nhận `vendor` và `account` (mã trong danh sách; `new` để thêm; bỏ trống là tài khoản mặc định), `/prefer` và `/wake` nhận `vendor`, `account`. Riêng DeepSeek và Gemini thêm `key`, `cap` khi kết nối. `POST /api/agents/answer` nhận `job`, `text`. `POST /api/agents/cancel` nhận `job`. Bản demo dùng CLI giả, mã để dán là `demo`, khóa DeepSeek là chuỗi `sk-` bất kỳ kết thúc bằng `demo`.

## Model cho BOT

Cũng ở trang **AI & Provider**: mỗi tác vụ chọn một model chính và tối đa một dự phòng (hãng, model, mức suy luận). Thay đổi áp dụng từ lần chạy tiếp theo.

| Tác vụ | Hãng | Nơi lưu |
|---|---|---|
| `deals.research` | Codex, Claude, agy, DeepSeek, Gemini API | `vendors` trong `agent.json` của Deals |
| `community.plan`, `community.draft`, `community.review`, `community.similarity` | Codex, Claude, agy, DeepSeek, Gemini API | `models.json` cạnh `runtime-config.json` |

- Deals dùng công cụ tìm web có sẵn của DeepSeek. Chỉ `deepseek-flash` tìm được; model khác bị hãng từ chối (HTTP 400) nên bị khóa trong bảng chọn.
- Gemini API tìm web bằng Google Search và URL context của Google. Google miễn phí 5.000 lượt tìm mỗi tháng, sau đó 14 USD cho 1.000 lượt; phần vượt được tính vào trần nhưng chưa hiện trong từng lần gọi.
- Model agy có mức suy luận trong tên (`…-high`) thì không gửi thêm mức suy luận, vì agy từ chối.
- Tác vụ Community chưa có trong `models.json` vẫn dùng `agy_model` của `runtime-config.json`.
- **Chạy thử** gọi lệnh `try-model` của bot trong môi trường systemd của bot, gửi một câu hỏi ngắn tới từng model đang chọn, kể cả khi chưa lưu. Lần thử tính vào hạn mức hoặc số dư.
- **Quay về lần lưu trước** dùng lựa chọn cũ trong `model-previous.json`, cạnh nhật ký kiểm soát.
- Danh sách model đọc từ CLI hoặc API của hãng. Bảng chọn gồm mọi hãng đã kết nối, giống Listener. Gõ ID vào ô tìm để dùng model ngoài danh sách.
- Khi `ai.managed` bật cho dịch vụ, Listener phân bổ model và mục này không ghi đè.

API: `GET /api/models` (`?fresh=1` để đọc lại danh sách), `POST /api/models/save` với `changes` (tác vụ → danh sách model, lưu một hoặc nhiều tác vụ, có một mục sai thì không lưu mục nào), `/trial`, `/restore`.

## Đăng nhập Nexora cho persona

Tab **Personas** của Nexora Community có nút **Đăng nhập Nexora**. Hub chuyển mật khẩu qua stdin cho `nexora_community runner --login`, chạy trong user unit tạm với môi trường của `audit_service`. Hub không ghi mật khẩu vào file hay nhật ký; bot lưu mật khẩu sau khi đăng nhập thành công. API: `GET /api/community/login`, `POST /api/community/login/{connect,forget}`. Chi tiết trong `community/README.md`.

## Agent điều phối của Community

Tab **Cài đặt hoạt động** có mục **Agent điều phối**: một file Markdown (`decision.md` trong `data/community-prod`, bản mặc định ở `common/src/agentfleet_common/decision.md`) và công tắc bật/tắt. Khi bật, mỗi nhóm DNA có một lần gọi AI (tác vụ `community.plan`) đọc hướng dẫn, hồ sơ, kết quả 24 giờ, Feed và người đang chờ trả lời, rồi chọn hành động, bài và góc nhìn cho từng DNA. Chỉ DNA được giao mới gọi model soạn nội dung. Quyết định và lý do nằm trong nhật ký của DNA.

Code vẫn giữ: chỉ chọn trong danh sách đã đưa, mỗi bài một DNA, tối đa một bài mới mỗi vòng, thời gian chờ, bài chặn, duyệt vi phạm, kiểm tra trùng ý và xác minh sau khi đăng. Agent lỗi hoặc thiếu thời gian thì chia bài như cũ. So sánh khi chạy thử: đặt `NEXORA_DECIDER=agent` hoặc `code`. API: `GET`, `PUT /api/community/decision` với `text`, `enabled`.

## Chi phí khi không có Listener

Mỗi lần gọi AI, bot ghi một dòng vào `ai-usage/YYYY-MM.jsonl` trong thư mục dữ liệu của nó (`data/deals`, `data/community-prod`): model, số token, kết quả, thời gian. Không ghi prompt, câu trả lời hay tên tài khoản. Lỗi khi ghi không làm hỏng lượt chạy. Unit của bot cần có `common/src` trong PYTHONPATH, thiếu thì bot vẫn chạy nhưng không có số liệu. Các lần bấm Kiểm tra ở mục chọn model cũng được ghi, mã lượt bắt đầu bằng `trial-`.

Tab **Chi phí** đọc các tệp này khi Hub không cấu hình Listener. **Tiền DeepSeek** là tiền trả theo token, tính theo bảng giá có giờ cao điểm (08:00–11:00 và 13:00–17:00 giờ Việt Nam, thứ Hai đến thứ Sáu, giá gấp đôi). Ngày lễ Trung Quốc thật ra tính giá thấp nhưng Hub không biết lịch này, nên số các ngày đó cao hơn thực tế. **Gói đăng ký quy đổi** là giá API tương đương của agy, Codex và Claude, không phải khoản phải trả. Bảng giá ở `common/src/agentfleet_common/spend.py` (DeepSeek, Gemini) và `local_costs.py` (Codex); khi hãng đổi giá cần cập nhật tại đó.

## Bot AI v1 · Listener Admin 2.1.1

Tích hợp tắt mặc định. Từ thư mục gốc chạy thử trên PowerShell bằng `$env:PYTHONPATH="bot-hub/src;common/src"` rồi `python -m bot_hub.ai_demo`. Mở [AI & Provider](http://127.0.0.1:8891/#admin=ai) hoặc [Chi phí](http://127.0.0.1:8891/#admin=costs). Demo dùng thư mục tạm, 10 DNA và 7 dịch vụ mẫu, phiên bản và chi phí trong bộ nhớ. Dừng bằng Ctrl+C. Chỉ bật `demo: true` trên loopback với cấu hình thử riêng. Chế độ này không kết nối Listener. `management.enabled` vẫn quyết định quyền ghi.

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

2. `web_acl` dùng actor đúng của phiên Listener. `peers` dùng SHA-256 dạng hex thường của chứng thư DER khách. Chỉ cấp quyền khi có trong danh sách. Cấp riêng `refresh` cùng `resources` và phạm vi cả hai dịch vụ để yêu cầu đọc lại và `listener` để thấy liên kết quản trị. Muốn chỉnh phân bổ cần cả `resources`, `assignments`, `rollback` và phạm vi hai dịch vụ. Hub hiện có một vai quản trị dùng chung, nên chứng thư Hub đại diện đúng phạm vi đó. Cấp mỗi bot một chứng thư riêng, chỉ `resolve` và `usage` cho dịch vụ của nó. `verified_bindings` ánh xạ cặp (provider, alias) đã kiểm tra tới CLI `agy`, `codex` hoặc `claude`. Chỉ đăng ký CLI dùng **gói thuê bao qua đăng nhập**. Trong đúng môi trường của từng bot, người vận hành phải đối chiếu tài khoản đang đăng nhập với alias của Listener và xác nhận CLI không dùng khóa API hoặc chế độ thanh toán khác. Không đăng ký khi chưa xác minh được. Khi đổi tài khoản, dừng bot và thu hồi quyền trước khi đối chiếu lại. Adapter không đổi tài khoản và không nhận bằng chứng danh tính từ CLI. Giá dùng `auth="login"` là ước tính tương đương API, không phải số tiền trừ vào tài khoản.
3. Dùng CA riêng và chứng thư riêng trên mỗi máy. `server_tls` và cấu hình khách có các trường `ca`, `cert`, `key` là đường dẫn tuyệt đối cục bộ, giới hạn quyền file. Khách thêm `endpoint` là HTTPS origin của transport, không có dấu gạch cuối hoặc đường dẫn. Giao thức giữa máy chủ là POST JSON `/bot-ai/v1/{operation}`, phản hồi `{"version":1,"data":{...}}`. Khai báo các trường khách ở khóa `ai` trong cấu hình Hub, thêm `admin` là HTTPS origin trình duyệt Listener. Ban đầu dùng `managed: []` để chỉ xem. Hub kiểm tra quyền tại nguồn cho từng yêu cầu. Khi bị từ chối hoặc mất kết nối, Hub trả lỗi và không dùng lại kết quả cũ.
4. Gán phiên bản đã xác nhận trong Listener trước khi chuyển quyền. Khi bot dừng, thêm dịch vụ tương ứng vào `ai.managed` để khóa ô cũ. Chỉ bật ghi phân bổ từ Hub khi cả hai dịch vụ được quản lý. Với từng bot, đặt `LISTENER_AI_CONFIG` tới JSON riêng có các trường khách, `outbox` là đường dẫn SQLite riêng của bot và `accounts` ánh xạ CLI tới cặp [provider, alias] đã xác minh. Không đặt biến này toàn máy. Khi phân bổ không hợp lệ, bot không tự chọn model khác. Để quay về nguồn cũ, dừng tiến trình, kiểm tra cấu hình cũ rồi bỏ biến cho dịch vụ và gỡ dịch vụ khỏi `managed` trước khi chạy lại.
5. Xác nhận tại lần chạy kế tiếp. Bản ghi chỉ chuyển sang Đã áp dụng khi có model phản hồi trùng yêu cầu ở đúng phiên bản. CLI có thể không trả model, cache hoặc token suy luận. Khi thiếu bằng chứng, hiển thị chưa xác định hoặc chưa tính. Tổng USD chỉ gồm lượt có đủ bằng chứng, trả null nếu không có lượt tính được. Gửi lại dùng cùng ID qua outbox, thử CLI lại dùng ID mới cùng run. Chỉ đo được lần gọi CLI, không đo riêng từng lượt nội bộ của công cụ. Đồng hồ của bot và Listener được lệch tối đa 60 giây. Bản ghi bị từ chối vĩnh viễn (400, 409) chuyển sang bảng `quarantine` trong outbox và ghi cảnh báo, các bản ghi sau vẫn được gửi. Cần theo dõi hàng đợi và bảng này. Không nhập lịch sử cũ.

### HTTPS và giới hạn của Listener

Dùng một reverse proxy HTTPS riêng cho toàn bộ Listener Admin. Chỉ cho proxy truy cập cổng HTTP nội bộ trên loopback, chặn truy cập trực tiếp. Cài chứng thư hợp lệ cho tên miền thật. Đặt `public_origin` và `ai.admin` giống nhau, theo dạng `https://listener.example.invalid` hoặc `https://listener.example.invalid:8443`. Dùng tên miền chữ thường, bỏ cổng 443 mặc định và dấu gạch cuối. Proxy từ chối Host lạ hoặc trùng, chuyển nguyên Host gồm cổng nếu có, Origin và X-CSRF-Token. Không thêm Origin khi thiếu. Đặt cờ Secure cho cookie phiên tại proxy, giữ HttpOnly và SameSite=Strict, tắt cache cho trang và API yêu cầu đăng nhập.

Khi cài, adapter thay danh sách Host của AdminServer bằng đúng Host công khai. Mọi POST trên Listener kể cả đăng nhập phải có duy nhất một Origin HTTPS khớp. Sau kiểm tra, adapter chuyển Origin sang dạng HTTP nội bộ trong phạm vi yêu cầu để chạy kiểm tra gốc của `f7b698c`. Phiên và CSRF vẫn do Listener kiểm tra. Không suy ra nguồn từ `Forwarded` hay `X-Forwarded-*`. Kiểm tra các công cụ đang gọi Admin trực tiếp trước khi chuyển. Cổng mTLS cho bot tách riêng, không chuyển tiếp qua proxy trình duyệt.

Unit `systemd/tg-triage-admin.service` ở bản tham chiếu chỉ cho phép IPv4 loopback `127.0.0.0/8` và Tailscale `100.64.0.0/10` với `AF_INET AF_UNIX`. Chọn địa chỉ bind riêng trong phạm vi này cho `private_address`, giới hạn máy khách bằng ACL mạng và mTLS. Đảm bảo chứng thư máy chủ khớp tên hoặc IP tại `endpoint`. Đặt tệp TLS có quyền đọc phù hợp cho `tglistener` ngoài thư mục home. Giữ `ProtectSystem=strict` và `UMask=0077`. Tạo drop-in riêng cho SQLite và các tệp journal cùng thư mục, ví dụ sau.

```ini
[Service]
StateDirectory=tg-triage-bot-ai
StateDirectoryMode=0700
```

Đặt `private_directory = Path("/var/lib/tg-triage-bot-ai")` với `Path` từ `pathlib`. Kiểm tra sau khi nạp lại unit rằng tiến trình có quyền tạo tệp tại đây và không cần mở quyền ghi vào thư mục dữ liệu Triage.

### Hợp đồng Hub và kiểm thử

GET `/api/ai/resources`, GET `/api/ai/costs?days=7` (1, 7, 30, 0), hoặc `?day=YYYY-MM-DD` theo giờ Việt Nam. Có thể thêm `until` (Unix giây), `service,dna,task,provider,account,model,result,run_id,scope`. POST `/api/ai/assignments` nhận `{"revision":1,"changes":[{"key":"community.draft","refs":["antigravity:lab:demo-pro"]}]}` trong demo. `refs:null` xóa ngoại lệ. Ưu tiên tác vụ, dịch vụ, rồi `default`. POST `/api/ai/rollback` nhận `revision` và tùy chọn `target` cũ hơn, luôn tạo phiên bản mới. POST `/api/ai/refresh` nhận object rỗng. Các lệnh ghi yêu cầu cùng Origin, phiên hợp lệ, bật quản trị và quyền tại nguồn.

Chạy `python -m unittest discover -s bot-hub/tests -v` với `PYTHONPATH=bot-hub/src:common/src:community/src`. Đặt `LISTENER_TEST_REPO` tới checkout có commit tham chiếu để kiểm tra phép tính giá và các hàm kiểm tra Host, phiên, Origin, CSRF lấy trực tiếp từ git show tại `f7b698c` trên loopback. Đặt `TEST_OPENSSL` nếu openssl không có trong PATH để kiểm thử mTLS bằng chứng thư tạm. Không gọi AI, không quét quota.
