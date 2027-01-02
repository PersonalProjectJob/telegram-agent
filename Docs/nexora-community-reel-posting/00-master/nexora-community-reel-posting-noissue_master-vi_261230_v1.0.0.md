# Kế hoạch tổng thể: BOT Nexora Community đăng bài Reel theo chủ đề Admin gợi ý

**Đã duyệt** · v1.7.0 · 02/01/2027 · Chưa có issue riêng  
**Nhánh làm việc:** `feature/noissue_reel-manual-flow` (tách từ `origin/main` `d113010`)  
**Máy chủ vận hành mục tiêu:** **`agent-63`** (máy chủ chính đang chạy Bot Hub & Nexora Community)

## Mục tiêu

Bổ sung cho BOT `nexora-community` khả năng tự tạo bản nháp bài **Reel** (video dọc `9:16` + caption + phụ đề đa ngôn ngữ) đồng bộ trực tiếp theo **chủ đề loại `Video` (`kind='video'`) đã được Owner duyệt trong tab `Chủ đề và yêu cầu` (`topics.sqlite3`)**, lưu trữ gọn ở local để Admin xem trước (cùng Prompt & Thinking của Agent) và bấm **Duyệt** trên tab **Reels** của **Bot Hub**, sau đó BOT chạy **Playwright thao tác 100% như end-user thật** trên `nexoratouch.com` để vừa đăng Reel vừa kiểm tra UX và phát hiện bug giao diện/luồng người dùng.

### Nguyên tắc bắt buộc

1. **Ưu tiên chất lượng video & tối ưu chi phí (Kiến trúc Lai — Hybrid):** Tiêu chuẩn chất lượng & phụ đề đa ngôn ngữ trong file Markdown riêng `reel-qc.md` được nhúng **ngay từ đầu** vào prompt của Agent đạo diễn → **Google Veo (Gemini / Vertex API)** sinh cảnh quay dọc `9:16` nguyên bản (giữ nguyên file `.mp4` gốc, không re-encode thừa; chỉ dùng FFmpeg khi cần phủ chữ/phụ đề rời hoặc trích `poster.jpg`) → đưa thẳng vào `pending_review` để Admin xem và chốt duyệt cuối (**không** gọi thêm Gemini Multimodal QC sau khi tạo để tránh tốn token). Lớp sinh video viết qua giao diện `VideoProvider` adapter để dễ mở rộng thêm Kling AI hoặc Seedance 2.6.
2. **Không tự đăng khi chưa duyệt:** Mọi bản nháp Reel dừng ở `pending_review`. Chỉ khi Admin bấm **Duyệt** trên Bot Hub (có xác nhận mật khẩu quản trị theo cơ chế `428` và ghi `audit.jsonl`) thì BOT mới xếp hàng đăng.
3. **Đăng 100% như end-user (KHÔNG gọi API Nexora để đăng):** Toàn bộ luồng tạo Reel trên `nexoratouch.com` chạy qua trình duyệt Playwright thật (click điều hướng, chọn file qua file chooser, chờ thanh tiến trình tải lên, nhập caption, bấm Đăng, reload xác minh). BOT chỉ quan sát thụ động console/network/thời gian từng bước để xuất `ux-report.json` và chụp ảnh bằng chứng/lỗi nhằm kiểm tra UX và phát hiện bug.
4. **Không gửi trùng mù quáng:** Nếu tiến trình bị ngắt ở trạng thái `publishing`, hệ thống tự chuyển sang `reconcile_required` kèm dấu vết — tuyệt đối không tự upload lại khi chưa đối chiếu.
5. **Lưu trữ local gọn, tự mô tả, ngoài Git:** Toàn bộ dữ liệu nằm dưới `$NEXORA_COMMUNITY_PROD_DIR/reels/` (quyền `0700`).

---

## 1. Phân tích lựa chọn công nghệ tạo Video (API vs OAuth)

| Tiêu chí | Thuần OAuth CLI (`codex`, `claude`, `agy`) | Video API chuyên dụng (Google Veo / Kling / Seedance) | Kiến trúc Lai — Hybrid (Đã chốt) |
| --- | --- | --- | --- |
| **Bản chất đầu ra** | Không có endpoint sinh video nguyên bản; chỉ ghép được slideshow/motion graphic bằng FFmpeg. | Sinh video chuyển động thật `9:16` (24fps, 720p–4K), ánh sáng và chất liệu thật. | Agent OAuth/LLM soạn kịch bản + caption → **Google Veo API** sinh cảnh quay thật `9:16` → FFmpeg hậu kỳ chữ tiếng Việt. |
| **Chữ tiếng Việt** | Tốt (render UTF-8 cục bộ). | Dễ sai dấu tiếng Việt nếu để model video tự vẽ chữ. | Tốt nhất: cấm video AI vẽ chữ (`no on-screen text`), FFmpeg phủ chữ tiếng Việt chuẩn dấu. |
| **Độ ổn định** | Web UI OAuth dễ vỡ DOM / dính anti-bot. | REST async (`predictLongRunning` + poll), kiểm soát cứng tỷ lệ `9:16` và trần chi phí. | Cao, tách biệt đạo diễn / nhà cung cấp video / hậu kỳ qua adapter. |

> Ghi chú cập nhật: OpenAI đã ngừng Sora Videos API từ 24/09/2026 nên không đưa Sora vào hệ thống. Với Google Veo, cần cấu hình đúng model ID đang hoạt động trên tài khoản AI Studio / Vertex AI khi triển khai Phase 2.

---

## 2. Luồng vận hành & vòng đời trạng thái

```mermaid
flowchart TD
    A["Admin ghi chủ đề gợi ý trong decision.md (Bot Hub)"] --> B["Lập kế hoạch chọn 1 DNA + chủ đề chưa trùng"]
    B --> C["Soạn kịch bản + caption + video_prompt (Agent OAuth/LLM)"]
    C --> D["Kiểm duyệt CONTENT_POLICY trước khi tạo video"]
    D -- "Vi phạm" --> E["Chặn (blocked), không gọi sinh video"]
    D -- "Hợp lệ" --> F["Google Veo API sinh clip 9:16 + FFmpeg chuẩn hóa & poster.jpg"]
    F --> G["Lưu local reels/items/YYYY-MM/reel_id/ + ghi reels.sqlite3"]
    G --> H["Trạng thái: pending_review (chờ Admin duyệt trên Bot Hub)"]
    H -- "Admin Từ chối" --> I["rejected (dọn video sau 7 ngày)"]
    H -- "Admin sửa caption & Duyệt" --> J["approved (khóa SHA-256 video + audit.jsonl)"]
    J --> K["Playwright thao tác 100% như end-user trên nexoratouch.com"]
    K --> L["Xuất ux-report.json + screenshot xác minh/lỗi"]
    L -- "Reload thấy Reel đúng DNA" --> M["published + ghi events.jsonl (verified)"]
    L -- "Lỗi trước khi bấm Đăng" --> N["publish_failed (hiển thị lỗi UX/bug)"]
    L -- "Đã bấm Đăng nhưng chưa rõ" --> O["reconcile_required (không gửi trùng)"]
```

```mermaid
stateDiagram-v2
    [*] --> queued : "Giao DNA + chủ đề"
    queued --> generating : "Worker claim"
    generating --> pending_review : "Video + poster hợp lệ"
    generating --> generation_failed : "Lỗi sinh video / vượt trần"
    generation_failed --> queued : "Admin bấm Tạo lại"
    pending_review --> approved : "Admin Duyệt (khóa SHA-256)"
    pending_review --> rejected : "Admin Từ chối"
    approved --> pending_review : "Admin Hủy duyệt"
    approved --> publishing : "Worker claim (BEGIN IMMEDIATE)"
    publishing --> published : "End-user upload + reload verify OK"
    publishing --> publish_failed : "Lỗi trước khi bấm Đăng"
    publishing --> reconcile_required : "Crash hoặc chưa xác minh sau khi bấm Đăng"
    publish_failed --> approved : "Admin bấm Thử đăng lại"
    reconcile_required --> published : "Admin xác nhận đã lên bài"
    reconcile_required --> publish_failed : "Admin xác nhận chưa lên bài"
```

---

## 3. Kiến trúc lưu trữ local (`$NEXORA_COMMUNITY_PROD_DIR/reels/`)

```text
<NEXORA_COMMUNITY_PROD_DIR>/reels/
├── reels.sqlite3                          # Chỉ mục trạng thái & hàng đợi duy nhất (0600, BEGIN IMMEDIATE)
└── items/
    └── YYYY-MM/                           # Phân vùng theo tháng để dễ quản trị & dọn dẹp
        └── <YYYYMMDD-HHMM>-<dna>-<6hex>/  # 1 thư mục = 1 Reel, nhìn tên biết ngay ngày và DNA
            ├── video.mp4                  # Video dọc 9:16 chuẩn H.264/AAC (SHA-256 khóa lúc duyệt)
            ├── poster.jpg                 # Ảnh bìa nhẹ cho danh sách Bot Hub
            ├── meta.json                  # Bản chụp tự mô tả (chủ đề, script, caption, provider, chi phí, receipt)
            ├── ux-report.json             # Nhật ký từng bước UX/bug của lần chạy Playwright
            └── publish-proof.png          # Ảnh xác minh sau khi đăng (hoặc ux-error-<step>.png khi lỗi)
```

### Quy tắc quản trị lưu trữ

- **An toàn đường dẫn:** Mọi truy cập từ Bot Hub chỉ nhận `reel_id` đúng regex, tra `rel_dir` từ SQLite, kiểm tra `resolve().is_relative_to(reels_root)` và từ chối mọi symlink.
- **Tự phục hồi:** Mỗi chuyển trạng thái đều ghi nguyên tử `meta.json` song song SQLite; hỗ trợ `rebuild_index_from_meta()` nếu cần khôi phục chỉ mục.
- **Chính sách giữ file (`prune_media`):** Xóa `video.mp4` sau 7 ngày với `rejected`/`generation_failed` và sau 30 ngày với `published` (giữ `poster.jpg`, `meta.json`, `ux-report.json`, `publish-proof.png`). Không bao giờ tự xóa video của `queued`, `generating`, `pending_review`, `approved`, `publishing`, `reconcile_required`.

---

## 4. Lộ trình triển khai

| Giai đoạn | Phạm vi chính | Điều kiện hoàn thành |
| --- | --- | --- |
| **Phase 1 — Lưu trữ & Cấu hình** | `common/src/agentfleet_common/reels_store.py`, `decision.py` + `decision.md` (có `# Chủ đề Reel gợi ý (Admin)` + `extract_reel_topics`), `community/src/nexora_community/paths.py` (`reels_dir`), `runtime_config.py` + `community_admin.py` (cấu hình Reel tắt mặc định), bộ unit test. | Toàn bộ unit test cho state machine, chống path traversal/symlink, crash-safe `BEGIN IMMEDIATE`, SHA-256 integrity, retention cleanup và `decision.md` đều xanh. |
| **Phase 2 — Planner & Google Veo Hybrid Studio** | `reel_planner.py`, `reel_studio.py`, `VideoProvider` adapter với **Google Veo** + Mock adapter + hậu kỳ FFmpeg (phủ chữ tiếng Việt chuẩn dấu, trích `poster.jpg`, kiểm định MP4). | Sinh được bản nháp Reel hoàn chỉnh vào `reels/` ở trạng thái `pending_review`, kiểm soát trần chi phí và không sinh trùng chủ đề. |
| **Phase 3 — Giao diện Duyệt trên Bot Hub (Visual Gate)** | Chốt ảnh/thiết kế Visual Gate → API `/api/community/reels/*` (HTTP `Range` video streaming + `428` confirm + `audit.jsonl`) + Tab **Reels** (preview `<video>`, sửa caption, duyệt/từ chối/tạo lại, xem `ux-report.json` & ảnh lỗi/xác minh). | Test HTTP + Playwright E2E trên Bot Hub (375/768/1024/1440px, sáng/tối). |
| **Phase 4 — End-User Playwright Publisher & UX Probe** | Khảo sát UI tạo Reel thật trên `nexoratouch.com` → `reel_publish.py` + `reel_queue.py` (100% thao tác UI, không gọi API Nexora, xuất `ux-report.json` + screenshot) → nối vào `rotation.py` & `events.jsonl`. | Thử nghiệm thành công trên 1 tài khoản pilot, xác minh sau reload, không ảnh hưởng luồng text cũ. |

---

## 5. Tiêu chí nghiệm thu tổng thể

- [ ] Admin ghi chủ đề gợi ý trong `decision.md` → BOT tự chọn DNA hợp nhất, không trùng chủ đề gần đây và không vượt ngưỡng `reel_max_pending` / `reel_max_per_day`.
- [ ] Video sinh ra đạt chuẩn dọc `9:16` (`MP4 H.264/AAC`), chữ tiếng Việt (nếu có) đúng dấu, lưu gọn dưới `reels/items/YYYY-MM/<reel_id>/` kèm `poster.jpg` và `meta.json`.
- [ ] Bản nháp không bao giờ tự đăng khi chưa được Admin bấm **Duyệt** trên Bot Hub; thay đổi file video sau khi duyệt bị chặn bởi kiểm tra SHA-256.
- [ ] Quá trình đăng Reel thực hiện 100% qua trình duyệt Playwright như end-user (không gọi POST API Nexora), tự ghi `ux-report.json` và ảnh bằng chứng/lỗi để kiểm tra UX và phát hiện bug.
- [ ] Crash ở `publishing` luôn chuyển `reconcile_required`, không tự gửi lặp gây trùng bài.

---

## 6. Ghi chú triển khai & vận hành trên `agent-63`

- **Phạm vi máy chạy:** Toàn bộ `bot-hub.service`, `nexora-community-live.service` và `nexora-community-reel.service` / `.timer` chạy trên **`agent-63`** (dùng chung `$NEXORA_COMMUNITY_PROD_DIR` để Bot Hub và worker đọc/ghi chung `reels/reels.sqlite3`, `decision.md`, `reel-qc.md`).
- **Systemd `PYTHONPATH`:** Đã bổ sung `/data/repos/nexora-bot-hub/common/src` vào `bot-hub/systemd/bot-hub.service`, `community/systemd/nexora-community-live.service` và unit mới `community/systemd/nexora-community-reel.service`.
- **Trình tự bật an toàn trên `agent-63` (chỉ bật sau khi Owner commit/push/deploy):**
  1. Kiểm tra `ffmpeg` + `ffprobe` có trên `agent-63`, kiểm tra khóa Gemini API (cho Google Veo & multimodal QC) trong `~/.config/bot-agents/gemini.json` hoặc `video-provider.json`.
  2. Chạy tay `python -m nexora_community reels status` → `reels plan --force` → `reels generate --provider mock` để kiểm tra bản nháp lên Tab **Reels** trên Bot Hub.
  3. Mở Bot Hub, xem video preview & thẻ Agent QC (`reel-qc.md`), bấm **Duyệt & xếp hàng đăng**, rồi chạy tay `python -m nexora_community reels publish` trên 1 tài khoản pilot để đối chiếu selector UI thật của `nexoratouch.com` (chỉnh `reel-ui-selectors.json` nếu nhãn nút khác mặc định) và đọc `ux-report.json`.
  4. Sau khi đạt bước pilot mới bật `reel_enabled: true` và `systemctl --user enable --now nexora-community-reel.timer`.

---

## Tài liệu liên quan

- [Chỉ mục tài liệu](../../README.md)
- [Hướng dẫn Bot Hub](../../../bot-hub/README.md) · [Hướng dẫn Nexora Community](../../../community/README.md)
- **Lưu trữ local Reel:** [reels_store.py](../../../common/src/agentfleet_common/reels_store.py) · **Sổ chủ đề chung:** [topics.py](../../../common/src/agentfleet_common/topics.py) · **Hướng dẫn điều phối:** [decision.py](../../../common/src/agentfleet_common/decision.py) · **Cấu hình runtime Community:** [runtime_config.py](../../../community/src/nexora_community/runtime_config.py)

### Lịch sử

- v1.7.0 · 02/01/2027 12:04 (Asia/Saigon) · AlexChu · Bổ sung **Flow A (`manual_flow`, $0 API)** tích hợp trực tiếp vào bước `script_review` / `pending_review` / `generation_failed` trên nền `origin/main` (`d113010`): Owner có thể bấm **Copy Prompt → Mở Google Flow ↗ → chọn/kéo thả `.mp4`** nạp lên Bot Hub (`POST /api/community/reels/<id>/upload-video` streaming 64 KB + kiểm tra MP4 `ftyp` + `428` confirm + cấp `watch_url`) để chuyển thẳng sang `pending_review` mà không tốn phí Omni API.
- v1.6.0 · 30/12/2026 15:20 (Asia/Saigon) · AlexChu · Google đã tắt Veo trong Gemini API từ 22/10/2026, nên nơi nào ở trên ghi Google Veo nay là **Gemini Omni Flash** (`gemini-omni-1.2-flash`, provider `omni`). Chi phí video nằm chung trần tháng của khóa Gemini (`spend.sqlite3`), bỏ sổ riêng `video-spend.sqlite3` và `video-provider.json`. Luồng đăng dùng khung **Create Reel** của Nexora và đối chiếu ở trang Reels, bỏ `reel-ui-selectors.json`.
- v1.5.0 · 30/12/2026 13:30 (Asia/Saigon) · AlexChu · Đồng bộ theo `origin/main` (`12b8f88`): chủ đề Video do Owner tự thêm được duyệt ngay và tự động chạy `research.py` tìm nguồn dữ kiện kiểm chứng (`facts`), nhúng `du_kien` vào prompt tạo kịch bản Reel và hiển thị nguồn dữ kiện trên cả Tab **Chủ đề và yêu cầu** lẫn Tab **Reels**; hỗ trợ đầy đủ luồng gợi ý từ xu hướng (`trends`).
- v1.4.0 · 30/12/2026 13:05 (Asia/Saigon) · AlexChu · Đồng bộ nhánh theo `origin/main` (`fcd19c5`), nối luồng Video Reel trực tiếp vào sổ chủ đề chung `topics.sqlite3` (`kind='video'`) và tab **Chủ đề và yêu cầu** (hỗ trợ `brief` Markdown, giới hạn `dnas`, `quota`, hạn đăng `until`, ghi chú từ chối `rejected`, hiển thị tiến độ Video live và chuyển nhanh hai chiều giữa tab **Chủ đề và yêu cầu** ↔ tab **Reels**).
- v1.3.0 · 30/12/2026 12:22 (Asia/Saigon) · AlexChu · Giữ nguyên `.mp4` gốc của Google Veo (không re-encode thừa), hỗ trợ phụ đề đa ngôn ngữ theo chủ đề/yêu cầu Owner, nhúng `reel-qc.md` ngay từ đầu vào prompt tạo video và bỏ bước gọi Gemini QC sau tạo để tiết kiệm token (Admin duyệt cuối trên Bot Hub).
- v1.2.0 · 30/12/2026 12:18 (Asia/Saigon) · AlexChu · Chốt máy chủ triển khai chính là `agent-63`, bổ sung `common/src` vào `PYTHONPATH` của systemd units và thêm `nexora-community-reel.service` / `.timer`.
- v1.1.0 · 30/12/2026 11:36 (Asia/Saigon) · AlexChu · Bổ sung Agent Visual QC (`reel_qc.py`) kiểm định chất lượng video (tự tinh chỉnh prompt tối đa 1 lần trong trần chi phí) và gắn thẻ điểm `qc_report` trình Admin chốt duyệt cuối trên Bot Hub.
- v1.0.0 · 30/12/2026 10:25 (Asia/Saigon) · AlexChu · Chốt Master Plan: Kiến trúc Lai (Google Veo API + Agent OAuth/LLM + FFmpeg), lưu trữ local `reels.sqlite3` + `items/YYYY-MM/<reel_id>/`, duyệt trên Bot Hub và đăng 100% End-User Playwright kiêm UX/Bug Probe trên nhánh độc lập từ `origin/main`.
