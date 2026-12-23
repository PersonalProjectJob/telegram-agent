# Nexora Deals

Crawl deal, coupon và grand opening tại Mỹ theo **Guideline v1.0 / SKILL v1.0**, kiểm chứng từng offer rồi xuất JSON + CSV cho Nexora Admin. Chỉ dùng thư viện chuẩn Python 3.11+.

## Chạy

```sh
export PYTHONPATH=src
python3 -m nexora_deals --data ~/nexora-deals-data crawl --target 20        # chỉ deals/coupons
python3 -m nexora_deals --data ~/nexora-deals-data daily --activity ~/bot-activity
python3 -m nexora_deals --data ~/nexora-deals-data check FILE.json          # bắt buộc ngay trước khi upload
python3 -m nexora_deals --data ~/nexora-deals-data refresh FILE.json        # file mới, bỏ dòng hết hạn hoặc đã import
python3 -m nexora_deals --data ~/nexora-deals-data mark-imported FILE.json --batch-id ID [--except ID_BỊ_LOẠI ...]
```

`crawl` nhận thêm `--sources`, `--industry`, `--state`, `--min-days`. Mỗi lượt ghi vào `batches/`: JSON (file import), CSV 25 cột cùng tên (để xem), `.evidence.json` (bằng chứng theo `external_id` và danh sách bị loại), `.report.json` (số liệu). File cũ không bao giờ bị ghi đè.

## Import

Tool **không** tự upload. Chỉ cần file mới nhất của mỗi nhóm: offer chưa import được thu lại mỗi ngày. Chạy `check` (phải ra `LOCAL_READY`; nếu có dòng hết hạn thì chạy `refresh` rồi `check` file mới), vào `https://bo.nexoratouch.com` → Imported Deals → Import Batches → Upload file, chọn đúng file **JSON**, xem kết quả batch rồi chạy `mark-imported`, dùng `--except` cho các dòng Admin từ chối. Bước cuối giúp lượt sau không lấy lại offer đã import, kể cả khi nguồn khác đăng cùng mã.

## Quyết định nằm ở đâu

| File | Nội dung |
|---|---|
| `src/nexora_deals/rules/policy.md` | ngưỡng: số offer, trần mỗi thương hiệu, hạn tối thiểu, tuổi bằng chứng |
| `src/nexora_deals/rules/industry.md` | 132 mã ngành và luật xếp ngành |
| `src/nexora_deals/rules/merchants.md` | tên gọi khác của cùng một công ty |
| `<data>/merchants.json` | trụ sở do người vận hành xác minh: `name, domain, street, city, state, zip, address_source` |

## Nguồn

> **Chưa bật lịch và chưa import** khi chưa xác nhận quyền dùng nguồn: điều khoản của TickedCodes và Coupons.com hạn chế crawl hoặc dùng thương mại, của DealNews chưa rà. Xem [tài liệu nghiệp vụ](../Docs/01-product/nexora-deals-noissue_business_261223_v1.0.0.md#source-permission).

TickedCodes, Coupons.com và DealNews được đọc bằng Firefox thật theo robots.txt; nhịp nghỉ giữa hai trang nằm trong `policy.md`. Slickdeals, Groupon và RetailMeNot trả 403 hoặc trang chống bot nên không crawl và không tìm cách vượt.

**Trình duyệt.** Tool mở Firefox có giao diện trên màn hình ảo (Xvfb), hồ sơ trống, nên không hiện lên desktop và không dùng cookie hay đăng nhập của ai. Cần `firefox`, `geckodriver` và `xvfb-run` (bản Firefox snap của Ubuntu dùng được). Mã chỉ được nhận khi trang hoặc popup hiện đúng mã đó; mã ẩn được đọc từ popup, không bấm sang cửa hàng. Trang trả 403, 429 hoặc trang chống bot thì dừng nguồn đó và ghi vào báo cáo. `--no-browser` (đặt trước tên lệnh) đọc bằng HTTP thường, ví dụ khi chạy trên Windows; khi đó mã không được đối chiếu bằng mắt thấy trên trang.

Trụ sở lấy từ Wikidata, toạ độ từ US Census. Không có địa chỉ đường phố thì dùng tâm thành phố và ghi `city_centroid` trong bằng chứng. Không tìm được trụ sở Mỹ thì loại offer.

## Agent OAuth (tuỳ chọn)

Dùng để tìm Grand Opening và trụ sở còn thiếu. `<data>/agent.json`, thử lần lượt theo thứ tự:

```json
{"timeout_seconds": 900, "total_seconds": 2400, "vendors": [{"vendor": "codex", "model": "", "effort": ""}, {"vendor": "claude"}, {"vendor": "agy"}]}
```

Đăng nhập một lần bằng đúng user chạy bot: `codex login --device-auth`, `claude auth login` hoặc `agy`. CLI chỉ nhận các biến môi trường cần để khởi động; API key và secret khác bị loại nên luôn dùng tài khoản OAuth. `total_seconds` là trần cho cả lượt. Codex và Claude bị giới hạn ở quyền tìm web; với `agy` chỉ có `--mode plan --sandbox` và chưa xác minh được giới hạn tương đương, nên ưu tiên Codex hoặc Claude. Mọi trích dẫn đều được code mở lại trang nguồn để đối chiếu, không khớp là loại; offer được đăng bằng nguyên câu trên trang. Chưa đăng nhập thì phần deals vẫn chạy bình thường.

## Chạy hằng ngày

Chép `systemd/nexora-deals.*` vào `~/.config/systemd/user/`, rồi `systemctl --user daemon-reload && systemctl --user enable --now nexora-deals.timer` (06:00 giờ Việt Nam). Kết quả hiện trong Bot Hub qua `~/bot-activity/nexora-deals/`.

## Test

```sh
PYTHONPATH=src python3 -m unittest discover -s tests
```
