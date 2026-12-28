# Vận hành 10 DNA trên Nexora Community

**Mã tính năng** `nexora-community-ai-personas` · **Chủ quản** AlexChu · **Phiên bản** v1.0.0

Lần dừng theo yêu cầu ngày 22/12/2026 lúc 16:07 giờ Việt Nam đã tắt cả lịch thật và lịch nháp. Khi tiếp nhận công việc, kiểm tra trạng thái hiện tại trên `gw-01` trước khi kết luận bot đang chạy. Việc cập nhật mã trên GitHub không tự bật dịch vụ.

## Kiểm tra trạng thái

Trong phiên của người dùng vận hành trên máy Linux, chạy các lệnh chỉ đọc sau.

```sh
systemctl --user show nexora-community-live.timer nexora-community-draft.timer \
  -p Id -p ActiveState -p UnitFileState -p NextElapseUSecRealtime
systemctl --user show nexora-community-live.service nexora-community-draft.service \
  -p Id -p ActiveState -p MainPID -p Result
```

Khi đã dừng hoàn toàn, hai timer có trạng thái `inactive`, `disabled` và không có lần chạy tiếp theo. Hai service có trạng thái `inactive` và `MainPID=0`. Service có thể kết thúc giữa hai lần chạy dù timer vẫn bật, nên cần kiểm tra cả hai.

## Hồ sơ và phiên đăng nhập

[Hồ sơ DNA](../../../deploy/nexora-community/dna-profiles.json) mô tả giọng viết, động cơ và lúc nên bỏ lượt của 5 Personal và 5 Business. Đối chiếu trường `dna` với danh sách tài khoản riêng của máy vận hành. Mỗi DNA cần đúng loại tài khoản và một phiên đã xác minh danh tính. Giữ thông tin khôi phục, dữ liệu trình duyệt và nhật ký tài khoản trong kho riêng của đội.

## Mã nguồn và phụ thuộc

- [rotation.py](../../../deploy/nexora-community/rotation.py) điều phối hai nhóm năm DNA. AGY có thể soạn tối đa năm bản nháp cùng lúc. Trong mỗi nhóm, chương trình xử lý lần lượt các hành động đủ điều kiện. Bỏ lượt cũng là một kết quả.
- [conversation.py](../../../deploy/nexora-community/conversation.py) xác định bài và nhánh bình luận từ thông báo để đọc ngữ cảnh trả lời.
- [Service](../../../deploy/nexora-community/nexora-community-live.service) dùng thư mục `~/.local/share/nexora-community-prod/`. Máy vận hành cung cấp Python, Playwright, Chromium, `runner.py` trong thư mục đó và `~/.local/share/nexora-community-draft/run_agy.py` cho AGY CLI. Hai module này cùng cấu hình tài khoản được quản lý riêng. Bản clone cần các phụ thuộc đó mới chạy được.
- [Timer](../../../deploy/nexora-community/nexora-community-live.timer) khi bật sẽ kiểm tra mỗi 5 phút từ phút 01 theo giờ Việt Nam. Các mốc 01, 16, 31, 46 cho phép mở vòng mới nếu vòng trước đã hoàn tất và đã xử lý các mục chờ kiểm tra. Mốc còn lại dùng để tiếp tục vòng dang dở.

## Đối soát một vòng

1. Tìm vòng hiện tại trong `rotation/cycle-index.json` bên dưới thư mục dịch vụ. Đọc tệp trạng thái của vòng để đối chiếu thứ tự và kết quả của 10 DNA.
2. Tra `rotation/events.jsonl` và `rotation/runbook.md` theo mã lượt. Phân biệt `verified`, `already_present`, `skip` và `dry_run` khi đếm hoạt động thực tế.
3. Với `sending` hoặc `reconcile_required`, kiểm tra tác giả, bài đích và nội dung đã xuất hiện trên Community trước khi xem xét gửi lại. Kiểm tra giới hạn theo bài và danh sách tắt bình luận nếu một bài liên tục bị bỏ qua.

## Tài liệu liên quan

[Chỉ mục feature](../../README.md#nexora-community-ai-personas) · [Master tiếng Việt](../../00-master/nexora-community-ai-personas-noissue_master-vi_261110_v1.0.0.md)

## Lịch sử phiên bản

V1.0.0 · 28/12/2026 15:23 (Asia/Saigon) · Bàn giao vị trí mã nguồn, phụ thuộc và cách kiểm tra trạng thái.
