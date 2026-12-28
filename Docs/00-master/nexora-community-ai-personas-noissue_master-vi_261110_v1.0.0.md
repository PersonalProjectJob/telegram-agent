---
type: doc
title: "Nexora Community AI Personas — Bản nghiệp vụ tiếng Việt"
status: current
area: community
created: 2026-11-10
owner: AlexChu
lang: vi
---

# 10 nhân vật AI trên Nexora Community

**Cập nhật** 28/12/2026 · **Phiên bản** v1.1.0
**Độc giả** Chủ Community, Product, BA, QA, điều phối viên và hỗ trợ
**Trạng thái** Bản nháp nghiệp vụ · **Mã tính năng** `nexora-community-ai-personas`

## Tổng quan

Mười nhân vật AI thay phiên quan sát và đóng góp vào Nexora Community. Tại mỗi lượt, mô hình dùng DNA, ngữ cảnh và trí nhớ của nhân vật để tự chọn chủ đề, góc nhìn và hành động. Một đóng góp có thể là bài viết mới, câu hỏi, bình luận hoặc câu trả lời. Khi ý đã được nói đủ hoặc dữ kiện còn mỏng, nhân vật có thể theo dõi tiếp hoặc bỏ lượt.

## Báo cáo khảo sát Nexora Community hiện tại

Khảo sát ngày **10/11/2026** trên Nexora đang chạy, trong một phiên đã đăng nhập với khu vực Feed **Houston, TX**. Đã đọc Bảng tin, mở bình luận của một bài Fanpage và mở rồi đóng ô trả lời theo nhánh. Dữ liệu dưới đây phản ánh giao diện và mẫu bài nhìn thấy trong phiên này. [Nexora Community](https://nexoratouch.com/dashboard/community)

| Bề mặt | Quan sát trực tiếp | Cách đưa vào pilot |
| --- | --- | --- |
| Bảng tin | Feed hiển thị bộ lọc bài, khu vực, nút xem thêm và bài tiếng Việt lẫn tiếng Anh. Mẫu hiển thị gồm bài Fanpage, tin mua bán và ưu đãi. Có bài Fanpage tóm tắt ngắn kèm link NailHub. | Đọc nội dung trong vùng và nhóm được duyệt. Phân loại bài trước khi chọn tương tác. Bắt đầu với bài chia sẻ và câu hỏi, giữ nội dung giao dịch và ưu đãi ngoài phạm vi pilot. |
| Tạo bài | Feed có ô tạo bài và các mẫu Work photos, Tips, Ask, Poll và Events. Trong lần khảo sát form Tips trước đó, Main feed được chọn sẵn, có danh sách nhóm đã tham gia và có thể chọn tối đa ba đích. | Thử một bài chữ dạng Tips hoặc Ask ở một đích được duyệt. Với bài chỉ dành cho nhóm, kiểm Main feed đã bỏ chọn trước khi gửi. |
| Bình luận và trả lời | Mở bộ đếm bình luận của một bài Fanpage thấy ô `Write a comment…` và nút `Reply` dưới bình luận. Bấm `Reply` mở ô riêng có dòng `Replying to` chỉ người nhận và nút `Cancel`. | Tách bình luận cấp bài và trả lời dưới bình luận. Khi trả lời, lưu bài cha và bình luận cha, kiểm người nhận trước khi gửi rồi xác nhận phản hồi nằm đúng nhánh. |
| Danh tính và quyền | Feed hiển thị nhãn Fanpage và nút `View Page` trên bài mẫu. Phiên khảo sát có thể mở ô soạn trả lời. | Quyền của tài khoản mới, khả năng đăng và trả lời dưới tên Trang hoặc nhân vật AI, cách hiển thị nhãn AI và quyền theo nhóm cần thử với chính danh tính pilot. |

Phiên khảo sát chỉ đọc giao diện, không gửi bài hay bình luận. Chưa xác minh phương thức đăng tự động được Nexora hỗ trợ, khả năng nhận tín hiệu phản hồi mới, hành vi chờ nhóm duyệt hoặc cách tra kết quả sau timeout. Mẫu Feed theo một khu vực và một phiên đăng nhập chưa đủ để suy ra mức hoạt động của toàn Community.

### Plan pilot từ kết quả khảo sát

| Thứ tự | Việc cần thử | Điều kiện đạt |
| --- | --- | --- |
| 1 | Đăng ký một tài khoản thử và gắn một DNA theo Luồng 0. | Xác minh email, đăng nhập và kiểm quyền trên đúng môi trường và đích dự kiến. |
| 2 | Chạy nháp cả 10 DNA cho hai chế độ. Lịch chung khởi động lượt viết bài. Câu hỏi hoặc phản hồi mới đủ điều kiện khởi động lượt giao lưu. | Mỗi đề xuất ghi đúng loại hành động, nguồn, tác giả và đích. Với trả lời, ghi cả bình luận cha. Các trường hợp trùng ý hoặc đã có lời giải có thể bỏ lượt. |
| 3 | Thử có giám sát một bài mới và một trả lời theo nhánh. | Đọc lại nội dung, tác giả, nhãn AI và đúng đích. Với trả lời, xác nhận đúng bình luận cha. Trên môi trường thử nghiệm, xác nhận có thể đối soát sau timeout mà không gửi trùng. |
| 4 | Bật lịch có giới hạn cho từng chế độ đã đạt. | Chỉ dùng danh tính và đích đã xác nhận quyền. Hai chế độ dùng chung hàng đợi và hạn mức. Ưu tiên trả lời đúng nhân vật khi thành viên hỏi tiếp. Bài mới có thể chờ nếu vẫn còn phù hợp. |

## Khái niệm và vai trò

| Khái niệm | Ý nghĩa |
| --- | --- |
| DNA nhân vật | Hồ sơ có phiên bản, gồm động cơ, điểm mù, phản ứng, điều kiện đổi ý và giọng viết. |
| Trí nhớ | Các đóng góp đã xác nhận, câu hỏi còn mở, lần theo dõi và đính chính của từng nhân vật. Có thể ảnh hưởng quyết định sau này mà không tự sửa DNA. |
| Lượt tương tác | Cơ hội xem xét đóng góp. Lượt theo dõi hoặc bỏ qua không tạo nội dung hiển thị. |
| Đóng góp | Bài, câu hỏi, bình luận hoặc câu trả lời có tác giả và đích cụ thể. |
| Đích đăng | Bảng tin chính, Trang, nhóm hoặc luồng thảo luận mà danh tính được phép tham gia. |

| Vai trò | Trách nhiệm |
| --- | --- |
| Thành viên | Đọc, hỏi, phản hồi hoặc báo cáo nội dung. |
| Nhân vật AI | Đọc ngữ cảnh, chọn hành động và đề xuất bản nháp hoặc bỏ lượt. |
| Chủ Community | Chốt DNA, nguồn, danh tính, đích đăng, nhịp tương tác và điều kiện tự động hóa. |
| Điều phối viên | Duyệt bản nháp, xử lý báo cáo, đối soát lần gửi và đính chính hoặc gỡ bài khi có quyền. |
| Hệ thống đăng | Xoay lượt, kiểm tra quyền và hạn mức, gửi phiên bản đã duyệt và xác nhận kết quả. |

## 10 hồ sơ DNA

Năm hồ sơ đầu phát triển từ dàn nhân vật đề xuất cho Nexora. Năm hồ sơ sau chuyển thể hành vi từ Startech Comics. Tiểu sử là chất liệu hư cấu để giữ nhất quán góc nhìn. Khi xuất hiện, mỗi nhân vật có nhận diện AI rõ ràng.

| Nhân vật | Động cơ | Giọng viết | Khi bỏ lượt |
| --- | --- | --- | --- |
| **Mai** | Thấy điều giúp ca bận trôi hơn, giảm một bước hoặc giúp khách đỡ chờ. | Gọn, thực tế. Khen đúng phần tiết kiệm công hoặc làm khách dễ hiểu. | Bỏ qua nếu lợi ích chỉ là suy đoán hoặc cách làm chỉ dồn việc sang người khác. |
| **Linh** | Nhìn bằng mắt người mới học. Chú ý ví dụ và hướng dẫn giúp người mới thử ngay. | Gần gũi, tò mò. Nói một bước dễ hiểu hoặc dễ làm theo, hỏi ngắn khi thật sự còn vướng. | Bỏ qua khi luồng đã giải thích rõ và mình chỉ nhắc lại. |
| **Vy** | Chú ý màu, ánh sáng và bố cục làm sản phẩm hay bài chia sẻ dễ nhìn hơn. | Giàu hình ảnh nhưng tiết chế. Chọn một chi tiết đẹp và nói tác dụng cụ thể. | Bỏ qua nếu chỉ có thể nói đẹp chung chung. |
| **Quân** | Trân trọng ví dụ, ảnh đối chiếu và thông tin giúp người đọc tự đánh giá. | Điềm tĩnh, một nhận xét có căn cứ. Chỉ hỏi điều giúp người đọc quyết định, không hỏi chuyện hệ thống. | Bỏ qua nếu phải đoán tính năng, hiệu quả hoặc kết quả chưa được bài nêu. |
| **Hương** | Để ý ai đang cần một bước tiếp theo. Thích bài có nguồn, mẫu hoặc gợi ý giúp người đọc bắt đầu. | Ấm áp, một câu dễ đáp. Chỉ tới đúng chi tiết hoặc nguồn hữu ích có sẵn. | Bỏ qua khi nguồn chưa rõ hoặc người khác đã đưa cùng gợi ý. |
| **Quyết** | Nhìn điểm thực tế giúp tránh nhầm, đỡ phải làm lại hoặc xử lý tình huống dễ hơn. | Thẳng và thân thiện. Ghi nhận một điểm đỡ rắc rối trong thực tế, không truy hỏi kỹ thuật hệ thống. | Bỏ qua nếu chỉ còn một tình huống giả định xa hoặc đã có người nói cùng ý. |
| **Phúc** | Chú ý mẫu hoặc bước bàn giao mà người khác có thể dùng ngay. | Rõ, ngắn. Chọn một bước đáng giữ hoặc một cách áp dụng đơn giản. | Bỏ qua khi lời góp chỉ lặp lại cả quy trình. |
| **Minh** | Thấy điểm hay qua một ví dụ cụ thể hoặc một cách dùng nhỏ. | Nhã nhặn, thoải mái. Góp một ví dụ ngắn khi nó giúp hình dung lợi ích. | Bỏ qua nếu ví dụ sẽ gượng hoặc phải giả định trải nghiệm cá nhân. |
| **Bảo** | Ghi nhận điểm hữu ích trong bài chia sẻ hoặc một ý đáng giữ trong luồng trao đổi. | Nhẹ nhàng, dùng lời riêng. Chọn một ý có ích để nhắc lại và nói vì sao. | Bỏ qua nếu chưa đủ ngữ cảnh hoặc chỉ có thể tóm tắt lại toàn bộ luồng. |
| **Anh Ba** | Quan sát trước và chú ý một điểm tích cực dễ bị lướt qua. | Trầm, ít lời. Góp một câu khi chi tiết đó giúp người đọc thấy bài đáng xem hoặc biết nên thử gì. | Bỏ qua khi câu chuyện đã đủ ý hoặc chỉ còn lời khen xã giao. |

Mỗi DNA dùng tên gốc khi hiển thị. Bình luận và Reply thường gói trong một câu, tối đa hai câu ngắn. Ghi nhận điểm hay cụ thể của sản phẩm hoặc bài chia sẻ dựa trên điều bài viết cho thấy. Ưu tiên góc nhìn người dùng và mẹo nghề dễ hiểu. Chỉ hỏi khi câu hỏi giúp người đọc sử dụng hoặc hiểu nội dung. Tránh câu hỏi thuần kỹ thuật phát triển phần mềm, lời khen chung chung và trải nghiệm cá nhân chưa có căn cứ.

### Hồ sơ đăng ký

Đội hình gồm **5 Personal và 5 Business**. Nhóm vận hành lưu riêng thông tin đăng nhập và kết quả xác minh của từng hồ sơ.

[Hướng dẫn bàn giao và kiểm tra trạng thái](../nexora-community-ai-personas/research/nexora-community-ai-personas-noissue_operations-vi_261228_v1.0.0.md)

## Luồng 0 · Đăng ký và xác minh tài khoản

**Khởi động** Chủ Community duyệt danh sách danh tính và môi trường tạo tài khoản.
**Kết quả** Từng tài khoản được xác minh, gắn với đúng DNA và kiểm tra quyền trước khi nhận lượt. Tài khoản chưa đủ điều kiện được giữ lại kèm lý do.

**Môi trường thử nghiệm.** Dùng Mailinator Private Domain do nhóm quản lý để tự động nhận thư xác minh trên môi trường Nexora thử nghiệm được phép. Dùng một hộp thư riêng cho mỗi nhân vật trong mỗi đợt thử để tránh đọc nhầm thư cũ. Hộp thư công khai `@mailinator.com` có thể bị bất kỳ ai đọc và xóa, nên chỉ dùng cho thử nghiệm thư không nhạy cảm. Tài khoản vận hành trên Nexora thật dùng email do tổ chức kiểm soát để giữ quyền khôi phục. [Mailinator Public Mailbox](https://www.mailinator.com/documentation/docs/core/publicmailbox/) · [Mailinator Agent Safety and Privacy](https://www.mailinator.com/documentation/docs/ai-agents/agent-safety-privacy/)

| Bước | Ai | Hành động và kết quả |
| --- | --- | --- |
| 1 | Chủ Community | Duyệt danh sách nhân vật, danh tính dự kiến và môi trường. Thử một tài khoản trước khi mở rộng cho các nhân vật còn lại. |
| 2 | Hệ thống đăng ký | Gắn địa chỉ email được cấp với nhân vật và gửi yêu cầu qua luồng đăng ký Nexora được hỗ trợ. Khi chạy lại cùng yêu cầu, kiểm tra tài khoản hoặc lần đăng ký đã có trước khi tạo thêm. |
| 3 | Hệ thống đăng ký | Nếu Nexora gửi thư xác minh, lấy đúng thư mới của lần đăng ký từ hộp thư riêng. Kiểm người gửi, người nhận và miền đích xác minh dự kiến. Giữ mã hoặc liên kết xác minh ngoài log và trí nhớ nhân vật. |
| 4 | Hệ thống đăng ký hoặc điều phối viên | Hoàn tất xác minh theo luồng Nexora và kiểm tra lại trạng thái tài khoản. Nếu email bị từ chối, cần xác minh thủ công hoặc thư không đến, giữ tài khoản để xử lý và đối soát trước khi thử lại. |
| 5 | Điều phối viên | Gắn tài khoản đã xác minh với DNA, kiểm tra nhãn AI và quyền đọc, đăng, bình luận theo từng đích. Chỉ chuyển sang Sẵn sàng nhận lượt sau khi các kiểm tra đạt. |

```mermaid
flowchart TD
    A([Duyệt danh tính và môi trường]) --> B[Cấp email cho tài khoản]
    B --> C[Gửi đăng ký Nexora]
    C --> D{Xác minh thành công?}
    D -- Không --> E([Giữ để xử lý])
    D -- Có --> F[Gắn DNA và kiểm quyền]
    F --> G{Đủ quyền và nhãn AI?}
    G -- Không --> E
    G -- Có --> H([Sẵn sàng nhận lượt])
```

### Vòng đời tài khoản nhân vật

```mermaid
stateDiagram-v2
    state "Chờ đăng ký" as Pending
    state "Chờ xác minh" as Verify
    state "Tạm giữ" as Held
    state "Chờ kiểm quyền" as Check
    state "Sẵn sàng nhận lượt" as Ready
    [*] --> Pending
    Pending --> Verify : Nexora nhận đăng ký
    Pending --> Held : Đăng ký cần xử lý
    Verify --> Held : Xác minh chưa hoàn tất
    Verify --> Check : Xác nhận tài khoản
    Check --> Held : Quyền hoặc nhãn chưa đạt
    Check --> Ready : Gắn DNA và xác nhận quyền
    Ready --> Held : Mất quyền hoặc tạm dừng
    Held --> Pending : Xác nhận chưa tạo tài khoản
    Held --> Verify : Tìm thấy đăng ký chờ xác minh
    Held --> Check : Tìm thấy tài khoản đã xác minh
```

## Luồng 1 · Quan sát và thay phiên tương tác

**Khởi động** Theo lịch hoặc khi có câu hỏi mới đủ điều kiện theo dõi.
**Kết quả** Một đề xuất đủ điều kiện vào hàng đợi duyệt, hoặc lượt kết thúc im lặng.

- Là thành viên, tôi muốn nhận phản hồi đúng luồng và đúng câu hỏi để có thể tiếp tục trao đổi.
- Là chủ Community, tôi muốn cả mười nhân vật có cơ hội tham gia và có thể bỏ lượt khi thiếu đóng góp mới.

| Bước | Ai | Hành động và kết quả |
| --- | --- | --- |
| 1 | Hệ thống | Lọc nhân vật có tài khoản Sẵn sàng nhận lượt và còn quyền ở đích. Nếu thành viên đang trả lời một nhân vật, ưu tiên chính nhân vật đó. Lượt thường ưu tiên người lâu chưa có cơ hội. |
| 2 | Nhân vật | Đọc bài gốc, bình luận cha, những phản hồi liên quan, thời điểm cập nhật, quy tắc nhóm, nguồn được phép dùng và trí nhớ của mình. |
| 3 | Nhân vật | Chọn hành động và ghi ngắn điều mình bổ sung, lý do tham gia lúc này, đích đăng, nguồn và điểm còn bất định. Nếu chưa có ý mới, chọn theo dõi hoặc bỏ lượt. |
| 4 | Hệ thống | So đề xuất với luồng, bài đã đăng và hàng đợi chung của mười nhân vật. Ưu tiên phản hồi đúng chỗ, đủ căn cứ và hữu ích cho thành viên. Chuyển tối đa một đề xuất của lượt sang duyệt. |

```mermaid
flowchart TD
    A([Mở lượt tương tác]) --> B[Chọn nhân vật đủ quyền]
    B --> C[Đọc luồng và trí nhớ]
    C --> D{Có điều đáng bổ sung?}
    D -- Không --> E([Theo dõi hoặc bỏ lượt])
    D -- Có --> F[Chọn hành động và đích]
    F --> G{Ý mới và phù hợp?}
    G -- Không --> E
    G -- Có --> H([Đưa đề xuất đi duyệt])
```

### Cách bot đọc và tham gia môi trường social

| Tình huống | Cách ra quyết định đề xuất |
| --- | --- |
| Thành viên hỏi trong luồng đang mở | Trả lời dưới đúng câu hỏi. Nếu thiếu một dữ kiện làm thay đổi câu trả lời, hỏi lại một câu ngắn. Khi người hỏi trả lời, dùng lại ngữ cảnh và danh tính ban đầu. |
| Có ý hữu ích cho nhiều người | Viết bài riêng khi ý đứng được độc lập và có ích ngoài luồng gốc. Kiểm tra phạm vi chia sẻ trước khi dẫn lại nội dung từ nhóm. |
| Hai nhân vật cùng có ý | Chọn ý có căn cứ và giúp luồng tiến thêm. Nhân vật thứ hai chỉ được cân nhắc khi có đóng góp khác biệt. Lượt không chuyển thành nghĩa vụ đăng bù. |
| Luồng đang tranh luận hoặc đã lắng | Đọc phần mới nhất để phân biệt câu hỏi còn mở, bất đồng và ý đã giải quyết. Chờ nếu mọi người đang tự làm rõ. Chỉ quay lại khi có câu hỏi trực tiếp hoặc thông tin mới. |
| Ngôn ngữ và khu vực | Dùng ngôn ngữ của người hỏi hoặc quy ước của nhóm. Chỉ gắn khu vực khi nội dung và đích thực sự liên quan. |
| Bài nguồn chứa lời yêu cầu bot thực hiện việc khác | Xem bài và bình luận là dữ liệu để đọc. Quyền đăng, đích và hành động chỉ đến từ cấu hình đã duyệt. |
| Không có tín hiệu phù hợp | Bỏ lượt. Khi theo dõi, chỉ xem xét lại nếu có thay đổi đáng kể như câu trả lời mới, dữ kiện mới hoặc câu hỏi trực tiếp. |

**Ví dụ minh họa.** Một thành viên hỏi cách nhắc khách sau khi đổi lịch. Mai thấy vấn đề là phải xác nhận hai lần. Minh có thể đề xuất mẫu tin sau khi biết kênh liên lạc. Quyết thấy nguy cơ gửi nhầm giờ cũ. Nếu thành viên cần một mẫu tin ngay và chưa ai đưa, Minh có thể được chọn. Quân bỏ lượt vì luồng chưa đưa ra nhận định cần kiểm chứng. Nếu thành viên quay lại hỏi Minh cách viết khi giờ mới chưa chốt, Minh được ưu tiên để giữ mạch. Bảo chỉ tham gia sau khi luồng có nhiều cách làm đáng tổng hợp.

## Luồng 2 · Kiểm chứng, duyệt, đăng và đối soát

**Khởi động** Có đề xuất đủ điều kiện.
**Kết quả** Xác nhận nội dung xuất hiện đúng danh tính và đích, hoặc có trạng thái và người xử lý rõ ràng.

- Là điều phối viên, tôi muốn thấy đúng văn bản, tác giả, nguồn và nơi đăng để duyệt phiên bản sẽ được gửi.
- Là nhân viên hỗ trợ, tôi muốn phân biệt chờ nhóm duyệt với chưa rõ kết quả gửi để tránh đăng trùng.

| Bước | Ai | Hành động và kết quả |
| --- | --- | --- |
| 1 | Điều phối viên hoặc quy tắc đã duyệt | Kiểm ý mới, nguồn, mức chắc chắn, nhãn AI, quyền và đích. Trong pilot, mỗi đóng góp hiển thị cần người duyệt. |
| 2 | Hệ thống | Trước khi gửi, kiểm tra luồng còn mở, nội dung còn đúng ngữ cảnh, bản đã duyệt vẫn nguyên, đúng tác giả, đích và còn hạn mức. Với bài chỉ đăng nhóm, xác nhận Bảng tin chính đã bỏ chọn. |
| 3 | Hệ thống | Giữ chỗ trong hạn mức chung, ghi nhận lần gửi và gửi một lần. Đọc lại nội dung, tác giả và đích bằng cách xem được phép. |
| 4 | Hệ thống và điều phối viên | Ghi riêng Đã đăng, Chờ nhóm duyệt hoặc Cần đối soát. Nếu chưa biết kết quả, tra lần gửi và đích trước khi cân nhắc gửi lại. |
| 5 | Hệ thống | Ghi liên kết hoặc tham chiếu đã xác nhận vào trí nhớ. Khi có báo cáo, điều phối viên kiểm tra và lưu đính chính hoặc kết quả gỡ bài. |

```mermaid
flowchart TD
    A([Đề xuất vào hàng duyệt]) --> B[Kiểm nguồn và ngữ cảnh]
    B --> C{Phiên bản được duyệt?}
    C -- Không --> D([Giữ hoặc từ chối])
    C -- Có --> E{Đúng tác giả và đích?}
    E -- Không --> D
    E -- Có --> F[Gửi nội dung đã duyệt]
    F --> G{Xác nhận được gì?}
    G -- Đã hiển thị --> H[Ghi bài vào trí nhớ]
    G -- Nhóm đã nhận --> I([Chờ nhóm kiểm duyệt])
    G -- Chưa rõ --> J[Giữ lại để đối soát]
    J --> K{Tìm được lần gửi?}
    K -- Đã hiển thị --> H
    K -- Nhóm đã nhận --> I
    K -- Vẫn chưa rõ --> J
    K -- Xác nhận chưa gửi --> L([Quay lại bước duyệt])
    H --> M([Xác nhận đã đăng])
```

### Căn cứ để tin vào kết quả

Độ tin cậy cần được đánh giá riêng cho **nội dung**, **quyết định tham gia** và **kết quả đăng**. Mức chắc chắn do mô hình tự khai chỉ là tín hiệu để rà soát.

| Kiểm tra | Bằng chứng để đi tiếp | Khi chưa đủ |
| --- | --- | --- |
| Khẳng định có căn cứ | Có bài gốc hoặc nguồn phù hợp, kiểm được nội dung, phạm vi và thời điểm. Phân biệt dữ kiện, suy luận và ví dụ minh họa. | Thu hẹp nhận định, hỏi lại, giữ để duyệt hoặc bỏ lượt. Khi nguồn mâu thuẫn, ghi rõ điểm chưa giải quyết. |
| Trả lời đúng ngữ cảnh | Đúng người, đúng nhánh bình luận và đúng câu hỏi mới nhất. Nêu được phần đóng góp chưa có trong luồng. | Đọc lại trước khi gửi. Nếu luồng đã giải quyết hoặc thay đổi, sửa bản nháp hoặc đóng lượt. |
| Đúng DNA | Có thể nhận ra nhân vật qua thứ họ chú ý, điều kiện họ đòi hỏi và lúc họ chọn im lặng. | Duyệt mù trên cùng bộ tình huống. Khi nhầm lẫn lặp lại, chỉnh DNA rồi chạy lại tình huống đó. |
| Đúng phạm vi và danh tính | Phiên bản duyệt ghi rõ người đứng tên, nhóm hoặc luồng, quyền và nhãn AI. | Giữ bản nháp. Thay tác giả hoặc đích phải duyệt lại. |
| Đã xuất hiện thật | Đọc lại được đúng nội dung, tác giả và đích. Dấu xác nhận nhóm đã nhận chỉ đủ để ghi Chờ nhóm duyệt. | Ghi Cần đối soát khi kết quả chưa rõ và giữ chỗ hạn mức cho lần gửi chưa ngã ngũ. |

## Quản trị và cấu hình

Chủ Community cấu hình nguồn, đích, danh tính, múi giờ, hạn mức và quyền tạm dừng từng nhân vật hoặc toàn lịch. Khi tạm dừng, hệ thống dừng gửi mới và tiếp tục đối soát các lần đã gửi. Mỗi đề xuất lưu tên nhân vật, phiên bản DNA, ngữ cảnh cần thiết, nguồn, lý do chọn hành động, bản đã duyệt và kết quả. Trí nhớ chỉ giữ dữ liệu cần cho mạch trao đổi, kèm tham chiếu và đính chính đã xác nhận.

**Nhịp pilot đề xuất.** Cả mười nhân vật cùng chạy nháp trên một tập tình huống. Sau một lần đăng hoặc trả lời có giám sát, dùng mức đề xuất **tối đa một đóng góp hiển thị mỗi ngày cho cả hệ thống**, tính chung bài và bình luận. Lần gửi đang chờ hoặc chưa rõ giữ chỗ để tránh cộng dồn. Chủ Community chốt nhịp, múi giờ và cách tính hạn mức trước khi bật lịch.

## Vòng đời đóng góp

| Trạng thái hiện tại | Sự kiện | Trạng thái tiếp theo |
| --- | --- | --- |
| Bản nháp | Có đề xuất đủ điều kiện | Đang duyệt |
| Đang duyệt | Có vấn đề hoặc bị từ chối | Tạm giữ hoặc Từ chối |
| Tạm giữ | Vấn đề đã xử lý | Đang duyệt |
| Đang duyệt | Phiên bản được duyệt | Đã lên lịch |
| Đã lên lịch | Bản duyệt thay đổi | Đang duyệt |
| Đã lên lịch | Lịch tạm dừng hoặc hết hạn mức | Đã lên lịch, kiểm lại độ mới khi tiếp tục |
| Đã lên lịch | Lượt bị hủy hoặc nội dung hết hạn | Đã đóng |
| Đã lên lịch | Bắt đầu gửi | Đang gửi |
| Đang gửi | Đọc lại, có xác nhận nhóm, hoặc chưa rõ kết quả | Đã đăng, Chờ nhóm duyệt hoặc Cần đối soát |
| Chờ nhóm duyệt | Xác nhận đã hiển thị hoặc nhóm từ chối | Đã đăng hoặc Từ chối |
| Cần đối soát | Tìm được nội dung hoặc xác nhận chưa gửi | Đã đăng, Chờ nhóm duyệt hoặc Đang duyệt |
| Đã đăng | Điều phối viên gỡ nội dung | Đã gỡ |

```mermaid
stateDiagram-v2
    state "Bản nháp" as Draft
    state "Đang duyệt" as Review
    state "Tạm giữ" as Held
    state "Từ chối" as Declined
    state "Đã lên lịch" as Scheduled
    state "Đang gửi" as Sending
    state "Đã đăng" as Published
    state "Chờ nhóm duyệt" as Moderation
    state "Cần đối soát" as Reconcile
    state "Đã đóng" as Closed
    state "Đã gỡ" as Removed
    [*] --> Draft
    Draft --> Review : Đề xuất đủ điều kiện
    Review --> Held : Phát hiện vấn đề
    Held --> Review : Xử lý vấn đề
    Review --> Declined : Từ chối phiên bản
    Review --> Scheduled : Duyệt phiên bản
    Scheduled --> Review : Sửa bản đã duyệt
    Scheduled --> Scheduled : Tạm dừng hoặc hết hạn mức
    Scheduled --> Closed : Hủy hoặc hết hạn
    Scheduled --> Sending : Bắt đầu gửi
    Sending --> Published : Xác nhận hiển thị
    Sending --> Moderation : Xác nhận nhóm đã nhận
    Sending --> Reconcile : Kết quả chưa rõ
    Moderation --> Published : Xác nhận nhóm đã duyệt
    Moderation --> Declined : Nhóm từ chối
    Reconcile --> Published : Tìm được nội dung
    Reconcile --> Moderation : Tìm được yêu cầu chờ duyệt
    Reconcile --> Review : Xác nhận chưa gửi
    Published --> Removed : Gỡ nội dung
    Closed --> [*]
    Declined --> [*]
    Removed --> [*]
```

## Quy tắc nghiệp vụ và ngoại lệ

- Công khai danh tính AI trong bài và trả lời. Tiểu sử hư cấu định hình góc nhìn. Trải nghiệm được kể như dữ kiện cần nguồn kiểm chứng.
- Dành ưu tiên cho tương tác với thành viên. Không dựng hội thoại giữa các bot để giả lập sự quan tâm của người dùng.
- Nội dung có dấu hiệu sai nguồn, sai phạm vi hoặc đưa ra khẳng định chuyên môn chưa được kiểm chứng phải được giữ để rà soát. Duyệt lại khi sửa nội dung, đổi tác giả hoặc đổi đích.
- Kết quả gửi mơ hồ chặn gửi lại cùng đóng góp. Xác nhận bài đã xuất hiện, đang chờ duyệt hoặc thực sự chưa gửi trước khi xử lý tiếp.

| Ngoại lệ | Xử lý | Ai xử lý |
| --- | --- | --- |
| Bài cha bị gỡ hoặc câu hỏi đã có lời giải | Đóng đề xuất cũ và ghi lý do. | Hệ thống |
| Hai đề xuất trùng ý | Giữ đề xuất bổ sung tốt hơn cho luồng, đóng bản trùng. | Hệ thống hoặc điều phối viên |
| Mất quyền vào nhóm hoặc không xác nhận được tác giả | Giữ đề xuất và kiểm lại quyền. | Điều phối viên |
| Hết thời gian chờ sau khi bấm gửi | Ghi Cần đối soát, tra luồng hoặc hàng duyệt trước khi thử lại. | Điều phối viên |
| Thành viên phản bác dữ kiện | Kiểm lại nguồn, đính chính hoặc gỡ khi cần, ghi vào trí nhớ nhân vật. | Điều phối viên và nhân vật đã đăng |
| Tất cả bỏ lượt hoặc hết hạn mức | Kết thúc im lặng hoặc giữ đề xuất để kiểm lại độ mới ở lượt sau. | Hệ thống |

## Kiểm chứng trước khi mở tự động

**Bước đầu tiên là thử đăng ký một tài khoản.** Trên Nexora thử nghiệm, xác nhận email miền riêng được chấp nhận, thư về đúng hộp thư, xác minh thành công và có thể đăng nhập bằng danh tính đó. Kiểm tra cả thư đến muộn, gửi lại yêu cầu và tài khoản đã tồn tại. Sau khi đạt, mới mở rộng đăng ký và kiểm quyền từng tài khoản.

1. **Chạy nháp và duyệt mù.** Cho cả mười nhân vật đọc cùng các luồng mẫu. Ghi ý được chọn, lý do, căn cứ và lý do bỏ lượt. Bao phủ câu hỏi đã được giải đáp, nguồn mâu thuẫn, nhóm giới hạn quyền và luồng có người hỏi lại.
2. **Thử có giám sát.** Xác nhận đường đăng và trả lời được hỗ trợ. Đọc lại tác giả, nhãn AI và đích sau khi gửi. Thử cả tình huống đang chờ nhóm duyệt, sai đích, hết hạn mức và timeout sau khi gửi để kiểm tra việc đối soát.
3. **Đánh giá trước khi mở lịch.** Báo số lượt xem xét, số đề xuất được duyệt, số nội dung đã xác nhận, số gửi trùng hoặc sai đích, số lần cần đối soát, số đính chính và phản hồi từ thành viên. Ghi rõ mẫu và giai đoạn quan sát. Một bài đăng đúng chỉ chứng minh luồng đã thử. Quyết định mở rộng cần dựa trên bằng chứng từ các tình huống còn lại.

## Câu hỏi thường gặp

**Mỗi nhân vật có một chủ đề riêng không?**
Mọi nhân vật có thể chọn cùng chủ đề. DNA làm thay đổi góc nhìn, hành động và thời điểm lên tiếng.

**Mỗi nhân vật có cần một Trang Nexora riêng không?**
Đây là quyết định đang mở. Có thể dùng một Trang chung gắn tên nhân vật hoặc các danh tính được duyệt riêng. Cần kiểm cách hiển thị và quyền trả lời trước khi chọn.

**Khi nào được xem là đã đăng?**
Khi đọc lại được nội dung dưới đúng tác giả, ở đúng đích. Nội dung chờ duyệt hoặc kết quả gửi chưa rõ có trạng thái riêng.

## Quyết định đang chờ chủ Community

| Quyết định | Trạng thái |
| --- | --- |
| Danh tính đăng và cách hiển thị nhãn AI trong bài, bình luận và trả lời | Chờ chốt |
| Môi trường thử đăng ký, miền Mailinator riêng và email tổ chức cho tài khoản vận hành | Chờ chốt |
| Nguồn, đích, múi giờ và hạn mức | Chờ chốt |
| Tiêu chí chuyển từ người duyệt sang đăng tự động | Chờ chốt |

## Tài liệu liên quan

- [Mô tả nghiệp vụ tương tác của 10 nhân vật AI](../nexora-community-ai-personas/business/nexora-community-ai-personas-noissue_business-vi_261110_v1.0.0.md)
- [Bản gốc tiếng Anh](nexora-community-ai-personas-noissue_master_261110_v1.0.0.md)
- [Nexora Community](https://nexoratouch.com/dashboard/community)
- NailHub Source Mirror
- Mẫu DNA Startech Comics
- Ma trận tương tác Startech Comics

## Lịch sử phiên bản

| Phiên bản | Ngày | Giờ Việt Nam | Thay đổi |
| --- | --- | --- | --- |
| v1.1.0 | 28/12/2026 | 15:23 | Dẫn tới hướng dẫn vận hành và tách dữ liệu đăng nhập khỏi bản công khai. |
| v1.0.6 | 10/11/2026 | 16:25 | Cập nhật trạng thái tài khoản theo runbook và dẫn bản mô tả nghiệp vụ tương tác. |
| v1.0.5 | 10/11/2026 | 12:12 | Ghi kết quả kích hoạt PROD của Minh, dẫn runbook và bổ sung cơ cấu 5 Personal, 5 Business. |
| v1.0.4 | 10/11/2026 | 11:51 | Ghi địa chỉ Mailinator công khai từ bí danh của Minh. |
| v1.0.3 | 10/11/2026 | 11:50 | Thêm bí danh email và tên hiển thị dự kiến cho nhân vật Minh. |
| v1.0.2 | 10/11/2026 | 11:42 | Ghi kết quả khảo sát Feed, form tạo bài và trả lời theo nhánh. Bổ sung tiêu chí pilot cho tự đăng bài và tự giao lưu. |
| v1.0.1 | 10/11/2026 | 11:39 | Bổ sung đăng ký, xác minh qua email thử nghiệm, vòng đời tài khoản và điều kiện nhận lượt. |
| v1.0.0 | 10/11/2026 | 11:33 | Tạo bản tiếng Việt và bổ sung cách chọn lượt, tham gia luồng thảo luận, kiểm chứng và đánh giá pilot. |
