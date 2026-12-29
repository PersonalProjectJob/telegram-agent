# Kế hoạch UX Bot Hub Admin dùng chung tài nguyên với Listener

**Bản nháp chờ duyệt** · v1.0.0 · 28/12/2026 · Chưa có issue riêng

## Mục tiêu

Người vận hành có thể bắt đầu từ một bot bị lỗi, xem đúng tài khoản AI, hạn mức và chi phí của lượt đó, rồi quay lại nhật ký với ngày và bộ lọc còn nguyên. Khi đổi model, họ biết bot nào bị ảnh hưởng và khi nào cấu hình mới thực sự được dùng.

**Nguyên tắc bắt buộc** — Mỗi tài nguyên có một nơi quản lý. Listener và Bot Hub dùng cùng định danh, cùng dữ liệu, cùng cách tính và cùng thành phần giao diện. Cùng phạm vi, quyền, mốc thời gian và phiên bản dữ liệu phải cho cùng kết quả. Mọi màn hình mới phải tuân theo nguyên tắc này.

**Đề xuất kiến trúc** — Mở rộng phần quản lý tài nguyên hiện có của Listener thành nguồn chung cho hai Admin. Bot Hub sở hữu nghiệp vụ bot, lịch, trạng thái và nhật ký. Console cũ dùng cùng nguồn khi chuyển đổi. Trong giai đoạn đầu, Bot Hub chỉ đọc thông tin đã được cấp quyền và dẫn đến đúng trang Listener cho thao tác quản trị chung.

## 1. Những điểm cần sửa trước khi hiển thị số liệu

| Hiện trạng đã đối chiếu | Rủi ro cho người vận hành | Quyết định đề xuất |
| --- | --- | --- |
| Listener có quản lý provider, tài khoản, quota, model, đơn giá và báo cáo theo dự án, giai đoạn, ticket. | Báo cáo hiện tại chưa thể tự tách chi phí từng DNA. | Bổ sung phạm vi dịch vụ, bot, tác vụ và lượt chạy vào nguồn chung. Giữ nguyên các chiều hiện có của Listener. |
| Deals đọc thứ tự vendor và model từ `agent.json`. Community có cả `roster.model` và `runtime-config.agy_model`. AGY đọc trường thứ hai. | Hai ô chọn có thể hiển thị giá trị khác nhau. | Xác định tác vụ thực sự đọc từng trường. Chỉ đưa model của tác vụ vào bảng chung sau khi xác nhận khả năng hỗ trợ của tiến trình chạy. |
| Hai đường tổng hợp hoạt động Community hiện gán cố định tên model AGY. | Đổi model xong, báo cáo vẫn có thể chỉ model cũ. | Ghi model thực dùng tại nơi gọi. Lịch sử thiếu bằng chứng hiển thị “Chưa xác định”. |
| Console đọc bản tổng hợp `agentfleet-usage.json` của Triage. Listener có dữ liệu sử dụng theo lượt. Bot Hub đọc cả sự kiện vận hành và báo cáo ngày. | Cộng nhiều bản tổng hợp dễ trùng. Một lượt chạy cũng có thể gọi AI nhiều lần. | Chọn một nguồn tính cho từng phạm vi. Đối soát các bản tổng hợp cũ riêng. Chỉ đưa bản ghi lần gọi vào tổng chi phí chung. |

## 2. Cấu trúc điều hướng và trải nghiệm

| Nhóm | Màn hình | Việc người dùng làm ngay tại đây |
| --- | --- | --- |
| Tổng quan | Bot Community · Dịch vụ | Chuyển giữa 10 DNA theo roster và danh sách dịch vụ. Xem bot lỗi, tài khoản sắp hết hạn mức và chi phí đã ghi nhận. Bấm thẻ để lọc hoặc mở chi tiết. |
| Giám sát | Hoạt động · Chi phí · Hệ thống · Báo cáo ngày | Theo dõi lượt chạy, lần gọi AI, lỗi, thời gian phản hồi và tài nguyên máy. Mở chi phí từ nhật ký hoặc xem ngược lại. |
| Tài nguyên & Cài đặt | AI & Provider · Key & Secrets · Lịch chạy · Lịch sử | Xem tài nguyên đang dùng, nơi áp dụng, thay đổi và trạng thái áp dụng. Dẫn đến trang quản lý khóa của Listener theo quyền. |
| Tài khoản | Đổi mật khẩu · Đăng xuất | Giữ chức năng hiện tại của Bot Hub. Phân biệt quyền xem, quyền cấu hình bot và quyền quản trị tài nguyên chung. |

**Quy ước dùng chung.** Lấy bộ thiết kế Listener Admin v2.1.1 làm mốc. Phát hành bộ CSS, biểu tượng, bộ chọn model, hàng provider, thanh quota, thẻ KPI và trạng thái dữ liệu theo phiên bản dùng chung cho hai repo. Cả hai đóng gói cùng phiên bản khi phát hành. Kiểm thử đối chiếu cùng dữ liệu trong hai trang. Giữ giao diện sáng/tối, sidebar thu gọn, thao tác bàn phím, vị trí icon và dropdown nhất quán.

### AI & Provider

1. **Nhà cung cấp.** Mỗi hãng một dòng, tài khoản là dòng con. Hiện kết nối, phạm vi sử dụng, hạn mức theo nhóm model hoặc số dư, giờ đọc và giờ đặt lại. Dùng màu cảnh báo từ 80%, đỏ từ 95% như Listener, luôn kèm số và chữ. Nếu hãng không cung cấp thông tin, ghi rõ. Nút cập nhật dùng chung lần đọc cho các tài khoản trùng nhau.
2. **Phân bổ model.** Một bảng gồm dịch vụ, tác vụ, nguồn cấu hình, tài khoản, model chính, dự phòng nếu hỗ trợ, model thực dùng gần nhất và trạng thái áp dụng. Bộ chọn tìm theo hãng và model, chỉ cho phép tổ hợp đã kết nối và phù hợp với tác vụ. Cho thấy giá và quota ngay khi chọn.
3. **Kế thừa.** Mặc định chung → cấu hình dịch vụ → ngoại lệ tác vụ được hỗ trợ. Ngoại lệ chỉ tham chiếu ID tài nguyên. Chọn “Dùng mặc định” để xóa ngoại lệ. Với Community, ghi rõ thay đổi chung ảnh hưởng bao nhiêu DNA. Chỉ mở lựa chọn riêng từng DNA khi tiến trình thực sự hỗ trợ.
4. **Lưu.** Một thanh lưu cho bản nháp. Trước khi xác nhận, hiển thị giá trị cũ/mới, phạm vi ảnh hưởng và thời điểm áp dụng. Hiện riêng “Đã lưu”, “Chờ áp dụng”, “Đã áp dụng” và “Áp dụng lỗi”. Nếu người khác đã lưu trước, giữ bản nháp và yêu cầu đối chiếu phiên bản. Mở lịch sử để hoàn tác bằng một phiên bản mới.

### Chi phí và giám sát

- Theo Listener, mặc định 7 ngày, có 24 giờ, 30 ngày và toàn bộ. Khi mở từ nhật ký ngày, giữ đúng ngày theo giờ Việt Nam. Hiện rõ mốc đầu và cuối để phân biệt “Hôm nay” với “24 giờ qua”.
- Bộ lọc chung gồm phạm vi, dịch vụ, DNA, tác vụ, provider, tài khoản, model và kết quả. Mặc định giới hạn theo quyền. Bộ lọc theo bot giữ nguyên khi chuyển sang xem chi phí.
- Hàng KPI gồm chi phí API ước tính, lượt gọi, token và số lượt chưa tính được. Tiếp theo là xu hướng, phân bổ theo bot và model, bảng từng lần gọi cùng liên kết nhật ký. Hiển thị độ phủ dữ liệu và giờ cập nhật. Tách chi phí ước tính, khoản thực thu nếu có chứng từ và mức dùng gói thuê bao.
- Khi lượt gọi dùng chung cho cả nhóm DNA, gắn chi phí cho nhóm hoặc dịch vụ một lần và ghi “Dùng chung”. Không tự chia đều cho 10 bot. Khi xem một DNA, hiển thị liên kết đến khoản dùng chung ngoài tổng riêng.
- **Ví dụ kiểm thử** — Từ một lỗi của Linh, mở lượt chạy, thấy hai lần gọi do thử lại, đối chiếu provider và quota tại thời điểm có dữ liệu, mở chi phí của hai lần gọi rồi quay lại đúng dòng lỗi. Nếu chỉ có quota hiện tại, nhãn nêu rõ thời điểm đọc.

## 3. Nguồn dữ liệu và trách nhiệm

| Dữ liệu | Nơi quản lý duy nhất được đề xuất | Quy tắc sử dụng |
| --- | --- | --- |
| Provider, tài khoản, model, khả năng, khóa | Dịch vụ tài nguyên của Listener | Bot Hub chỉ giữ ID tham chiếu. Nguồn chung thực thi quyền theo người dùng và dịch vụ. Không chuyển khóa, cookie hoặc phiên quản trị giữa hai trang. |
| Kết nối, hạn mức, số dư | Bộ đọc hạn mức của Listener | Một lần đọc cho mỗi tài khoản và cửa sổ hạn mức. Trả thời điểm đọc, thời điểm đặt lại và tình trạng nguồn. Gộp yêu cầu làm mới đồng thời. |
| Mặc định và gán model theo tác vụ | Cấu hình có phiên bản ở nguồn chung | Bot nhận cấu hình theo khả năng. File cũ nếu còn cần chỉ là bản xuất cho tiến trình đọc. Mỗi tác vụ chỉ có một nơi ghi có hiệu lực. |
| Mức sử dụng | Tiến trình thực hiện cuộc gọi ghi sự kiện, nguồn chung tiếp nhận một lần | Mỗi lần gọi có ID ổn định. Gửi lại bản ghi giữ ID. Thử gọi AI lần nữa dùng ID mới, cùng mã lượt chạy. |
| Đơn giá và chi phí | Danh mục giá và bộ tính của Listener | Dùng giá hiệu lực lúc gọi, lưu phiên bản giá và chế độ tính. Tổng quan, chi tiết, báo cáo ngày và xuất dữ liệu cùng truy vấn một bộ tổng hợp. |
| Trạng thái bot, CPU, RAM, đĩa, lịch và nhật ký | Bot Hub hoặc máy chạy phụ trách tài nguyên đó | Liên kết qua ID dịch vụ, DNA và lượt chạy. Thống kê máy dùng chung tính một lần theo máy. Thao tác tài nguyên chung dẫn đến cùng bản ghi lịch sử thay đổi. |

### Cách kết nối

- **Đã có ở Listener** — `/api/secrets`, `/api/quota`, `/api/prices` và `/api/costs` phục vụ Admin hiện tại. Chưa xác nhận các route này cho phép Bot Hub sử dụng trực tiếp. Cần xác định phiên bản đang chạy và phạm vi truy cập trước khi tích hợp.
- **Cần bổ sung** — Giao diện giữa hai máy chủ có phiên bản, giới hạn theo quyền và chỉ trả trường cần thiết. Bao gồm danh mục tài nguyên, phân bổ model, trạng thái áp dụng, nhận số liệu sử dụng và truy vấn chi phí theo bot. Trình duyệt chỉ gọi máy chủ của chính trang đang mở. Không đọc trực tiếp cơ sở dữ liệu hoặc tệp bí mật của repo khác.
- **Dữ liệu lần gọi** — Ghi ID nguồn, ID lần gọi, lượt chạy, dịch vụ, DNA nếu xác định được, tác vụ, ID tài khoản, provider và model thực dùng, thời gian UTC, độ trễ, kết quả, token đầu vào, cache và đầu ra khi có. Không đưa prompt, nội dung tin nhắn hoặc khóa vào báo cáo. Giữ riêng lần gọi thất bại nếu có tiêu thụ token.
- **Nguồn gián đoạn** — Giữ bản đọc cuối cùng còn được phép xem, nêu giờ đọc và báo dữ liệu cũ. Khi quyền bị thu hồi, xóa dữ liệu tương ứng khỏi giao diện. Chặn ghi khi không xác nhận được phiên bản hoặc quyền. Trường hợp thiếu giá, token hay nguồn phải hiện “Chưa đủ dữ liệu” và số lượt thiếu. Chỉ hiện 0 khi có dữ liệu xác nhận.
- **Phòng lệch số liệu** — Hai trang cùng truy vấn khoảng thời gian, phạm vi và mốc chốt dữ liệu. So sánh trước khi làm tròn. Khi giá thay đổi, lịch sử giữ phiên bản cũ trừ khi có thao tác tính lại được ghi nhận. Dữ liệu minh họa tách biệt hoàn toàn khỏi báo cáo vận hành.

## 4. Lộ trình triển khai

| Thứ tự | Công việc và phụ thuộc | Điều kiện hoàn thành |
| --- | --- | --- |
| P0 · Chốt nguồn | Đối chiếu bản Listener đang chạy, quyền kết nối, danh sách tài khoản và khả năng thực tế của Deals, Community, Triage. Xác nhận liệu Console còn đọc nguồn trùng. Lập bảng ánh xạ ID và kiểm tra nơi đang ghi từng trường. | Mỗi tài nguyên có một chủ sở hữu. Xác định được bot nào đo được mức dùng, bot nào còn thiếu và tác vụ nào phải giữ cấu hình cũ. |
| P1 · Giao diện chỉ đọc | Dùng bộ thành phần chung. Làm sidebar, AI & Provider và Chi phí. Kết nối dữ liệu đã có, dẫn sang Listener để chỉnh. Bổ sung trạng thái thiếu dữ liệu, lỗi và phân quyền. | Cùng tài khoản hiện cùng ID, quota và giờ đọc. Tổng chi phí đối chiếu được trong phạm vi đã hỗ trợ. Hai trang không tạo thêm kho khóa hay bảng giá. |
| P2 · Theo dõi từng lần gọi | Thí điểm một tác vụ Deals và một tác vụ Community. Sửa nguồn model ghi cố định. Gắn ID và đo mức dùng tại điểm gọi, đối soát thử lại, chuyển provider, gọi theo nhóm và phát lại sự kiện. | Từ chi phí mở được nhật ký tương ứng. Tổng theo lượt khớp tổng dịch vụ, kể cả phần dùng chung và phần chưa tính được. |
| P3 · Cấu hình dùng chung | Di chuyển từng tác vụ đã xác minh sang gán model có phiên bản. Chuyển ô cấu hình cũ thành chỉ đọc kèm liên kết. Thêm kiểm tra quyền, xem trước, xác nhận áp dụng, lịch sử và hoàn tác. | Đổi ở một nơi, hai trang cùng đọc phiên bản mới. Bản ghi lần gọi xác nhận model thực dùng. Đổi mặc định không ghi đè ngoại lệ. |
| P4 · Mở rộng | Đối chiếu qua ít nhất một chu kỳ báo cáo ngày, mở dần theo dịch vụ. Chỉ bỏ đường cũ sau khi đối soát thành công. | Không còn ghi song song. Có thể tắt tích hợp theo dịch vụ và khôi phục phiên bản đã xác nhận. Không tự bật lịch hoặc chạy bot thật khi triển khai giao diện. |

**Thứ tự ra mắt đề xuất** — Ưu tiên P0 và P1 để người dùng thấy ngay tài nguyên, mức sử dụng và các khoảng trống dữ liệu. Phần cấu hình ghi chờ kiểm chứng bằng dữ liệu của P2. Không yêu cầu chuyển đồng loạt toàn bộ bot.

## 5. Tiêu chí nghiệm thu xuyên hai Admin

- [ ] Cùng tài khoản được nhiều bot dùng vẫn chỉ có một hạn mức. Làm mới ở một trang, trang còn lại nhận cùng bản đọc ở lần cập nhật tiếp theo.
- [ ] Gửi cùng bản ghi hai lần chỉ cộng một lần. Hai lần gọi thật do thử lại được ghi riêng. Không cộng thêm bản tổng hợp Triage hoặc số sự kiện Community.
- [ ] So sánh cùng bộ lọc, mốc chốt và quyền cho kết quả giống nhau giữa hai trang, thẻ tổng quan, báo cáo ngày và bảng chi tiết. Kiểm tra cả ngày giao giữa hai tháng ở múi giờ Việt Nam.
- [ ] Thử thiếu giá, thiếu token, quota không hỗ trợ, mất kết nối, thiếu quyền và hai người cùng sửa. Người dùng thấy lý do và cách xử lý. Không mất bản nháp khi có xung đột.
- [ ] Kiểm tra sáng/tối ở 375, 768, 1024 và 1440 px. Dùng bàn phím mở bộ chọn, đóng bằng Escape và quay lại đúng phần tử. Không tràn ngang trang, lệch icon hoặc cắt menu.
- [ ] Kiểm tra giữ nguyên 10 DNA theo roster mẫu, danh sách dịch vụ, nhật ký từng bot, các liên kết cũ và trạng thái lịch trước khi phát hành.

## Tài liệu liên quan

- [Chỉ mục tài liệu](../../README.md) · [Nghiệp vụ Bot Hub hiện tại](../../01-product/nexora-bot-hub-unified_business_261228_v1.0.0.md) · [Hướng dẫn Bot Hub](../../../bot-hub/README.md).
- Listener-ticket, bản tham chiếu cục bộ `origin/main` ngày 28/12/2026 tại `f7b698c` · [Thiết kế](https://github.com/SotaThao/Listener-ticket/blob/f7b698c8e4c8777242c947953c7f36a3d534f03a/design-system/listener-admin/MASTER.md) · [Điều hướng](https://github.com/SotaThao/Listener-ticket/blob/f7b698c8e4c8777242c947953c7f36a3d534f03a/listener/src/tg_triage/admin_static/index.html) · [API Admin](https://github.com/SotaThao/Listener-ticket/blob/f7b698c8e4c8777242c947953c7f36a3d534f03a/listener/src/tg_triage/admin.py) · [Định giá](https://github.com/SotaThao/Listener-ticket/blob/f7b698c8e4c8777242c947953c7f36a3d534f03a/listener/src/tg_triage/pricing_catalog.py) · [Ghi nhận mức dùng](https://github.com/SotaThao/Listener-ticket/blob/f7b698c8e4c8777242c947953c7f36a3d534f03a/listener/src/tg_triage/usage.py).
- [Console và báo cáo Triage](../../../console-ui/README.md) · [Thư viện dùng chung](../../../common/README.md) · [Deals](../../../deals/src/nexora_deals/daily.py) · [AGY của Community](../../../community/src/nexora_community/agy.py) · [Tổng hợp Community](../../../community/src/nexora_community/activity.py) · [Đồng bộ Bot Hub](../../../bot-hub/src/bot_hub/community_admin.py).

### Lịch sử

v1.0.0 · 28/12/2026 19:35 (Asia/Saigon) · Lập kế hoạch UX và thống nhất nguồn tài nguyên, giám sát, chi phí.
