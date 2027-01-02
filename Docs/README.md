# Tài liệu theo feature

Từ 10/11/2026, feature mới trong AgentBuilder có một thư mục riêng dưới `Docs/<feature-slug>/`. Mỗi feature có một dòng trong bảng theo dõi bên dưới để tra Master, xem tài liệu còn thiếu và đếm tiến độ.

## Quy tắc tạo và cập nhật

1. **Tìm feature trước khi tạo file.** Tra bảng theo dõi và tìm theo slug hoặc issue trong `Docs/`. Dùng một slug kebab-case ổn định cho mỗi feature. Khi feature có issue mới, cập nhật liên kết issue trong bảng và Master.
2. **Gom theo feature trước, loại tài liệu sau.** Tạo thư mục cần dùng khi có tài liệu tương ứng. Đặt bản dịch cạnh bản gốc và dẫn hai chiều khi thêm bản dịch mới.
3. **Theo thứ tự Master → Product → Engineering → QA → Tasks.** Tạo Master trước và chờ duyệt trước khi lập tài liệu chi tiết. Khi thêm file, cập nhật mục Tài liệu liên quan của Master và tài liệu liền kề.
4. **Giữ quy ước tên của Harness.** Dùng `<feature-slug>-<ticket-hoặc-noissue>_<loại>[-<ngôn-ngữ>]_YYMMDD_vX.Y.Z.md`. Bản đầu dùng `v1.0.0`. Changelog ghi ngày, giờ và thay đổi khi cập nhật.
5. **Cập nhật bảng cùng lượt với tài liệu.** Ghi issue, trạng thái Master, link mỗi loại tài liệu hiện hành và ngày cập nhật. Ghi **Thiếu** khi chưa có tài liệu, **Chờ duyệt** khi đã có bản nháp cần duyệt. Trạng thái feature lấy từ Master, không suy ra từ số file.

```text
Docs/
├── README.md
└── <feature-slug>/
    ├── 00-master/       Master và bản dịch
    ├── 01-product/      Nghiệp vụ, thiết kế
    ├── 02-engineering/  Thiết kế kỹ thuật
    ├── 03-qa/           Kịch bản và kết quả kiểm thử
    ├── 04-tasks/        Danh sách công việc
    └── research/        Khảo sát và bằng chứng thuộc feature
```

Với feature có tài liệu ở cấu trúc cũ, ghi link tới vị trí hiện tại trong bảng. Nếu cần chuyển sang thư mục theo feature, gom cả bộ liên quan và sửa liên kết trong cùng lượt chuyển.

## Bảng theo dõi

| Feature | Issue | Trạng thái Master | Master | Mô tả nghiệp vụ | Product | Engineering | QA | Tasks | Cập nhật |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `nexora-community-reel-posting` | Chưa có | Đã duyệt | [Kế hoạch tổng thể đăng Reel theo chủ đề Admin](nexora-community-reel-posting/00-master/nexora-community-reel-posting-noissue_master-vi_261230_v1.0.0.md) | Thiếu | Thiếu | Thiếu | Thiếu | Thiếu | 2026-12-30 |
| `nexora-bot-hub-unified` | Chưa có | Chờ duyệt | [Kế hoạch UX dùng chung tài nguyên với Listener](nexora-bot-hub-unified/00-master/nexora-bot-hub-unified-noissue_master-vi_261228_v1.0.0.md) | [Nghiệp vụ hiện tại](01-product/nexora-bot-hub-unified_business_261228_v1.0.0.md) | Thiếu | Thiếu | Thiếu | Thiếu | 2026-12-28 |
| [`nexora-community-ai-personas`](#nexora-community-ai-personas) | Chưa có | Bản nháp | [EN](00-master/nexora-community-ai-personas-noissue_master_261110_v1.0.0.md) · [VI](00-master/nexora-community-ai-personas-noissue_master-vi_261110_v1.0.0.md) | [Bản nháp VI](nexora-community-ai-personas/business/nexora-community-ai-personas-noissue_business-vi_261110_v1.0.0.md) | Thiếu | Thiếu | Thiếu | Thiếu | 2026-12-28 |
| `nailhub-postings` | Chưa có | Đã duyệt | [Master](00-master/nailhub-postings-noissue_master_261012_v1.0.0.md) | Chờ Project duyệt · [EN](01-product/nailhub-postings-noissue_business_261013_v1.0.0.md) | [Product](01-product/nailhub-postings-noissue_product_261012_v1.0.0.md) | [Engineering](02-engineering/nailhub-postings-noissue_engineering_261012_v1.0.0.md) | [QA](03-qa/nailhub-postings-noissue_qa_261012_v1.0.0.md) | [Tasks](04-tasks/nailhub-postings-noissue_tasks_261012_v1.0.0.md) | 2026-11-23 |

**Cách thống kê.** Đếm một feature mỗi dòng. Đếm độ phủ tài liệu theo từng cột và theo trạng thái. Bản dịch, bản cũ và bằng chứng khảo sát được tính cùng feature, không tạo dòng riêng. Bảng hiện bắt đầu với Nexora Community AI Personas. Thêm feature cũ khi rà soát hoặc cập nhật tài liệu của feature đó.

## nexora-community-ai-personas

**Nexora Community AI Personas** còn được gọi là **bot Nexora Community**, **10 bot DNA** hoặc **10 DNA**. Tìm feature này khi xử lý lịch luân phiên 5 rồi 5, hồ sơ nhân vật, bài đăng, bình luận và lượt thích trên Nexora Community.

| Việc cần tìm | Mở từ workspace AgentBuilder |
| --- | --- |
| Bối cảnh và lịch sử vận hành | [Master tiếng Việt](00-master/nexora-community-ai-personas-noissue_master-vi_261110_v1.0.0.md) · [Runbook](nexora-community-ai-personas/research/nexora-community-ai-personas-noissue_operations-vi_261228_v1.0.0.md) |
| Mã điều phối và đọc hội thoại | [rotation.py](../deploy/nexora-community/rotation.py) · [conversation.py](../deploy/nexora-community/conversation.py) |
| Hồ sơ nhân vật | [dna-profiles.json](../deploy/nexora-community/dna-profiles.json) |
| Dịch vụ và lịch chạy | [nexora-community-live.service](../deploy/nexora-community/nexora-community-live.service) · [nexora-community-live.timer](../deploy/nexora-community/nexora-community-live.timer) |

**Phạm vi bàn giao.** Trong [PersonalProjectJob/telegram-agent](https://github.com/PersonalProjectJob/telegram-agent), thư mục `deploy/nexora-community/` chứa mã điều phối, hồ sơ mẫu và cấu hình systemd. Đọc runbook trước khi thao tác trên gw-01. Các tài liệu Master và nghiệp vụ mô tả giai đoạn thử nghiệm. Lịch thực tế phụ thuộc vào trạng thái dịch vụ trên máy vận hành.

_v1.7.0 · 2027-01-02 12:04 (Asia/Saigon) · AlexChu · Bổ sung chế độ Flow A (`manual_flow`: Copy Prompt → Google Flow OAuth → Upload `.mp4` streaming) tích hợp thẳng vào `script_review` / `pending_review` / `generation_failed` trên `origin/main` (`d113010`)._

_v1.5.0 · 2026-12-30 13:30 (Asia/Saigon) · AlexChu · Đồng bộ chủ đề Video do Owner thêm với quy trình tự động tìm nguồn kiểm chứng (`research.py` + `facts`) và gợi ý xu hướng (`trends`) trên `origin/main` (`12b8f88`)._

_v1.4.0 · 2026-12-30 13:05 (Asia/Saigon) · AlexChu · Đồng bộ tính năng Reel Video với tab Chủ đề và yêu cầu (`topics.sqlite3` `kind='video'`) trên `origin/main`._

_v1.3.0 · 2026-12-30 10:25 (Asia/Saigon) · AlexChu · Bổ sung Master Plan cho tính năng BOT Nexora Community đăng bài Reel theo chủ đề Admin gợi ý._

_v1.2.0 · 2026-12-28 19:35 (Asia/Saigon) · Bổ sung kế hoạch UX Bot Hub dùng chung tài nguyên với Listener._

_v1.1.0 · 2026-12-28 15:23 (Asia/Saigon) · AlexChu · Bổ sung đường dẫn bàn giao cho 10 bot DNA._
