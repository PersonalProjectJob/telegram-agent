# Bot Hub

Trang quản trị **chỉ đọc**: mọi bot và báo cáo việc trong ngày trên một màn hình.
Chỉ dùng thư viện chuẩn Python 3.11+ (Windows cần thêm `tzdata`).

## Thêm bot

Không cần sửa code, không thêm menu. Chọn một trong hai (hoặc cả hai, trùng `id` thì gộp):

1. Bot ghi file hoạt động vào `<activity_dir>/<bot-id>/` (`bot-id` khớp `[a-z0-9][a-z0-9-]{0,47}`).
   Trang tự thấy thư mục mới ở lần làm mới kế tiếp.
2. Bot không ghi file: thêm một mục vào `bots` trong config (trạng thái lấy từ systemd), rồi khởi động lại.

`bot.json`:

```json
{"schema":1,"id":"nexora-deals","name":"Nexora Deals","description":"…","schedule":"Hằng ngày 06:00",
 "stale_after_hours":26,"unit":"nexora-deals.timer","unit_scope":"user"}
```

`YYYY-MM-DD.json` (ngày theo Asia/Ho_Chi_Minh):

```json
{"schema":1,"bot":"nexora-deals","day":"2026-12-23","updated_at":"2026-12-22T23:10:00Z",
 "runs":[{"id":"1","started_at":"2026-12-22T23:00:00Z","finished_at":null,"status":"ok","summary":"…",
          "agent":{"vendor":"codex","model":"…"}}],
 "metrics":[{"key":"accepted","label":"Offer đạt","value":60,"unit":""}],
 "attention":[{"level":"action","text":"…","hint":"…"}],
 "sections":[{"title":"Theo nguồn","columns":["Nguồn","Đạt"],"rows":[["DealNews","20"]]}]}
```

`status`: `ok|warning|failed|running`. `level`: `action|warning|info`. Ghi file tạm rồi `rename`
để trang không đọc phải file dở dang. Khi bắt đầu lượt mới, giữ lại `attention` cũ cho tới khi có kết quả mới,
để việc đang chờ không biến mất khỏi trang.

Giới hạn: file 1 MB; 100 lần chạy, 24 số liệu, 50 lưu ý, 10 bảng (8 cột, 100 dòng). Chữ quá dài bị cắt.
Sai kiểu, sai `id`/`day`, JSON hỏng: bot vẫn hiện, kèm "Dữ liệu hoạt động không đọc được".

## Chạy

```sh
export PYTHONPATH=~/bot-hub/src          # thư mục bot-hub chép vào ~/bot-hub
mkdir -p ~/.config/bot-hub
cp ~/bot-hub/config.example.json ~/.config/bot-hub/config.json
python3 -m bot_hub --config ~/.config/bot-hub/config.json
```

Config (mọi khóa đều tùy chọn): `bind` (mặc định `127.0.0.1:8790`), `activity_dir`, `password_file`, `bots`
(`id`, `name`, `description`, `schedule`, `stale_after_hours`, `unit`, `unit_scope`, `link`).

Mở qua Tailscale: đặt `"bind": "100.x.y.z:8790"` và `"password_file": "~/.config/bot-hub/password"`, rồi
`python3 -m bot_hub set-password --config FILE` và khởi động lại. Địa chỉ không phải loopback hay
`100.64.0.0/10`, hoặc thiếu mật khẩu, thì không khởi động (mã thoát 2). Truy cập bằng đúng địa chỉ IP
trong `bind`; tên MagicDNS bị từ chối (kiểm tra header Host). Kết nối là HTTP, mã hóa do Tailscale lo.

Dịch vụ: chép `systemd/bot-hub.service` vào `~/.config/systemd/user/`, rồi
`systemctl --user daemon-reload && systemctl --user enable --now bot-hub`.

## Trạng thái

Xét theo thứ tự, dòng khớp đầu tiên thắng.

| # | Điều kiện | Trạng thái |
|---|-----------|------------|
| 1 | Dữ liệu hoạt động không đọc được | `error` (Lỗi) |
| 2 | Unit failed (hoặc `Result` khác success), hoặc lần chạy gần nhất `failed` | `error` (Lỗi) |
| 3 | Có lưu ý mức `action` | `action` (Cần xử lý) |
| 4 | Hoạt động gần nhất cũ hơn `stale_after_hours` | `stale` (Quá hạn) |
| 5 | Dịch vụ chạy liên tục không active, timer bị tắt hoặc hết lịch | `stopped` (Đã dừng) |
| 6 | Lần chạy ghi `running` nhưng không còn gì chạy (không có unit thì sau `stale_after_hours` hoặc 24 giờ); dịch vụ vừa tự khởi động lại từ 3 lần; lần chạy hoặc lưu ý mức `warning` | `warning` (Cảnh báo) |
| 7 | Đang chạy, đang active, hoặc vừa chạy ok | `ok` (Ổn) |
| 8 | Còn lại | `unknown` (Chưa rõ) |

- "Vừa chạy ok": trong `stale_after_hours` (không khai báo thì 48 giờ), hoặc job `oneshot` kết thúc success.
- `oneshot` inactive với `Result=success` là bình thường.
- Không có `systemctl`, unit không tồn tại hay quá 5 giây: trạng thái unit là "chưa rõ", không bao giờ tính là ổn.
- Bot có ghi file thì tuổi hoạt động tính theo file; bot không ghi file thì theo systemd.
- Xem hôm nay: nếu chưa có file hôm nay, lưu ý và lần chạy lấy từ file gần nhất (có ghi rõ ngày).
- Xem ngày cũ: chỉ đánh giá theo file của ngày đó (không systemd, không tính quá hạn).

## Kiểm tra

```sh
python -m unittest discover -s bot-hub/tests
node --check bot-hub/src/bot_hub/static/app.js
```
