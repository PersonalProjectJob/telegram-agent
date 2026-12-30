# Nexora Deals

Crawl deal, coupon tại Mỹ và Việt Nam, grand opening tại Mỹ theo **Guideline v1.0 / SKILL v1.0**, kiểm chứng từng offer rồi xuất JSON + CSV cho Nexora Admin. Chỉ dùng thư viện chuẩn Python 3.11+.

## Chạy

```sh
export PYTHONPATH=src:../common/src
python3 -m nexora_deals --data /data/repos/nexora-bot-hub/data/deals crawl --target 20        # chỉ deals/coupons Mỹ
python3 -m nexora_deals --data /data/repos/nexora-bot-hub/data/deals crawl --market VN       # chỉ Việt Nam
python3 -m nexora_deals --data /data/repos/nexora-bot-hub/data/deals daily --activity /data/repos/nexora-bot-hub/data/bot-activity   # Mỹ, Việt Nam, grand opening
python3 -m nexora_deals --data /data/repos/nexora-bot-hub/data/deals check FILE.json          # bắt buộc ngay trước khi upload
python3 -m nexora_deals --data /data/repos/nexora-bot-hub/data/deals refresh FILE.json        # file mới, bỏ dòng hết hạn hoặc đã import
python3 -m nexora_deals --data /data/repos/nexora-bot-hub/data/deals mark-imported FILE.json --batch-id ID [--except ID_BỊ_LOẠI ...]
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
| `<data>/policy-override.json` | tuỳ chọn, do Bot Hub ghi: ghi đè từng ngưỡng trong `rules/policy.md` (xoá file để về mặc định) |
| `<data>/crawl-config.json` | tuỳ chọn, do Bot Hub ghi: bật/tắt thị trường `US`/`VN` và chọn từng nguồn crawl cho lượt `daily` |

## Nguồn

> Người vận hành quyết định bật lịch ngày 27/12/2026; Owner xử lý nếu có sự cố về quyền dùng nguồn. Lưu ý: điều khoản của TickedCodes và Coupons.com hạn chế crawl hoặc dùng thương mại, của DealNews chưa rà. Xem [tài liệu nghiệp vụ](../Docs/01-product/nexora-deals-noissue_business_261223_v1.0.0.md#source-permission).

TickedCodes, Coupons.com và DealNews được đọc bằng Firefox thật theo robots.txt; nhịp nghỉ giữa hai trang nằm trong `policy.md`. Slickdeals và Groupon trả 403 hoặc trang chống bot, kể cả với Firefox, nên không crawl và không tìm cách vượt.

RetailMeNot và DontPayFull chỉ để tìm offer: offer phải hiện lại trên trang hãng mới được nhận. Hai nguồn này không nằm trong lượt hằng ngày, gọi bằng `--sources retailmenot dontpayfull`.

**Việt Nam** (file `Nexora_DealsVN_*`, giữ nguyên tiếng Việt): PasGo, Hasaki, Guardian, CellphoneS. Với ba cửa hàng, giá mới, giá cũ và phần trăm phải khớp nhau, trang sản phẩm phải hiện đúng hai giá đó và còn hàng. Đồng hồ đếm ngược trên trang Hasaki là ngày kết thúc, nên deal hết trong ngày bị loại. Trần 3 offer tính theo thương hiệu sản phẩm, không theo cửa hàng. Địa chỉ là trụ sở ở chân trang, không có toạ độ. Thêm thị trường: một dòng trong `markets.py` và một bộ đọc nguồn.

**Trình duyệt.** Tool mở Firefox có giao diện trên màn hình ảo (Xvfb), hồ sơ trống, nên không hiện lên desktop và không dùng cookie hay đăng nhập của ai. Cần `firefox`, `geckodriver` và `xvfb-run` (bản Firefox snap của Ubuntu dùng được). Mã chỉ được nhận khi trang hoặc popup hiện đúng mã đó; mã ẩn được đọc từ popup, không bấm sang cửa hàng. Trang trả 403, 429 hoặc trang chống bot thì dừng nguồn đó và ghi vào báo cáo. `--window` (đặt trước tên lệnh) mở cửa sổ trên desktop đang đăng nhập, vẫn hồ sơ trống. `--no-browser` đọc bằng HTTP thường, ví dụ khi chạy trên Windows; khi đó mã không được đối chiếu bằng mắt thấy trên trang.

Trụ sở lấy từ Wikidata, toạ độ từ US Census. Không có địa chỉ đường phố thì dùng tâm thành phố và ghi `city_centroid` trong bằng chứng. Không tìm được trụ sở Mỹ thì loại offer.

## Agent (tuỳ chọn)

Dùng để tìm Grand Opening và trụ sở còn thiếu. `<data>/agent.json` (chọn model trong Bot Hub, trang **AI & Provider**), thử lần lượt theo thứ tự:

```json
{"timeout_seconds": 900, "total_seconds": 2400, "vendors": [{"vendor": "codex", "model": "", "effort": ""}, {"vendor": "claude"}, {"vendor": "agy"}]}
```

Đăng nhập một lần bằng đúng user chạy bot: `codex login --device-auth`, `claude auth login` hoặc `agy`. CLI chỉ nhận các biến môi trường cần để khởi động; API key và secret khác bị loại nên luôn dùng tài khoản OAuth. Riêng `deepseek` dùng khóa API đã lưu trong Bot Hub và công cụ tìm web của DeepSeek, trả tiền theo lượng dùng. `total_seconds` là trần cho cả lượt. Codex và Claude bị giới hạn ở quyền tìm web; với `agy` chỉ có `--mode plan --sandbox` và chưa xác minh được giới hạn tương đương, nên ưu tiên Codex hoặc Claude. Mọi trích dẫn đều được code mở lại trang nguồn để đối chiếu, không khớp là loại; offer được đăng bằng nguyên câu trên trang. Chưa đăng nhập thì phần deals vẫn chạy bình thường.

## Chạy hằng ngày

Chép `systemd/nexora-deals.*` vào `~/.config/systemd/user/`, rồi `systemctl --user daemon-reload && systemctl --user enable --now nexora-deals.timer` (06:00 giờ Việt Nam). Kết quả hiện trong Bot Hub qua `/data/repos/nexora-bot-hub/data/bot-activity/nexora-deals/`.

## Gửi file qua Telegram

Sau mỗi lượt `daily`, các file đã qua `check` được gửi vào chat Telegram của Owner để import. Chưa thiết lập thì bỏ qua bước này. Thiết lập một lần, bằng đúng user chạy bot:

1. Tạo bot riêng với `@BotFather` (`/newbot`).
2. Ghi token vào `/data/repos/nexora-bot-hub/config/telegram.json` (hoặc đặt biến `NEXORA_DEALS_TELEGRAM_CONFIG`) dạng `{"token": "..."}`, quyền `600`. Không gửi token qua chat và không commit.
3. Chạy `python3 -m nexora_deals telegram-link`; Owner mở link in ra bằng tài khoản của mình và bấm Start. Chỉ chat dùng đúng mã một lần đó nhận file.

`python3 -m nexora_deals --data /data/repos/nexora-bot-hub/data/deals notify` gửi lại các file đang chờ import.

## Test

```sh
PYTHONPATH=src python3 -m unittest discover -s tests
```
