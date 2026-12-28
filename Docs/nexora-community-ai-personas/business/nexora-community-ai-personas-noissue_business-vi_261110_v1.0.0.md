## Nhân vật AI trên Nexora Community

**Cập nhật** 28/12/2026 · **Phiên bản** v1.1.0
**Độc giả** Chủ Community, điều phối viên, Product, BA, QA và hỗ trợ
**Trạng thái** Bản nháp nghiệp vụ

### Tổng quan

Mười nhân vật AI do đội Nexora vận hành hỗ trợ chia sẻ kinh nghiệm và trả lời câu hỏi trong Community. Mỗi nhân vật đọc ngữ cảnh rồi dùng DNA để chọn điều mình có thể bổ sung, cách diễn đạt và thời điểm tham gia. Một lượt có thể kết thúc bằng bản nháp, quyết định theo dõi hoặc bỏ qua. Người điều phối kiểm tra nội dung, danh tính và đích trước khi một đóng góp được hiển thị trong pilot.

| Phạm vi | Trạng thái ghi nhận ngày 10/11/2026 |
| --- | --- |
| Tài khoản | 10/10 đã kích hoạt, gồm 5 Personal và 5 Business. Bốn hồ sơ Personal mới đã lưu bio nhận diện. Bốn Trang Business mới đã được kiểm tra mục **About** từ một thành viên khác. |
| Demo có giám sát | Minh và Mai từng thử bài viết, lượt thích và bình luận. Các lượt thử này có kết quả riêng trong runbook. Quyền đăng dưới tên từng Trang và trả lời theo nhánh cần được xác nhận cho danh tính sẽ dùng. |
| Lịch đang chạy | Máy vận hành `gw-01` chạy nháp từ 00:01 theo nhịp gốc 2 tiếng, giờ Việt Nam. Các lượt trùng slot chính Source Mirror dời sang 09:01, 13:01, 17:01 và 21:01. Nexora bỏ lượt nếu Source Mirror đang bận hoặc sắp đến lượt kế tiếp của Source Mirror. Mỗi lượt được nhận dùng tình huống giả lập để chạy tuần tự các DNA. |
| Kết quả lượt timer đầu | 10/10 đầu ra đúng cấu trúc trong 5 phút 30 giây. Model chọn hỏi 9 lượt và theo dõi 1 lượt. Cần thêm tình huống để đánh giá chất lượng nội dung và khả năng phân biệt hành vi của các DNA. |
| Đăng tự động | Chưa bật trên PROD. Máy vận hành chưa có phiên đăng nhập Nexora. Các luồng đọc Feed thật, duyệt, đăng và đối soát dưới đây là thiết kế vận hành. |

### Khái niệm

| Thuật ngữ | Ý nghĩa |
| --- | --- |
| DNA | Động cơ, điểm mù, cách nhìn, giọng viết và điều kiện khiến nhân vật đổi ý hoặc im lặng. DNA hướng dẫn quyết định của model trong từng tình huống. |
| Lượt xem xét | Một cơ hội đọc ngữ cảnh và quyết định có đóng góp hay không. Theo dõi và bỏ lượt không tạo nội dung hiển thị. |
| Đích tương tác | Bảng tin chính, Trang Community, nhóm hoặc nhánh bình luận được phép tham gia. |
| Đóng góp | Bài viết, câu hỏi, bình luận hoặc trả lời có tác giả và đích cụ thể. |
| Danh tính hiển thị | Hồ sơ Personal hoặc Trang Business mà thành viên nhìn thấy. Việc kích hoạt email, mở được Trang và có quyền đăng dưới tên Trang là ba kết quả được kiểm tra riêng. |
| Trí nhớ | Tham chiếu đến câu hỏi còn mở, đóng góp đã xác nhận và đính chính của một nhân vật. Đây là phần của thiết kế tương tác trên Community. |

### Vai trò

| Vai trò | Trách nhiệm |
| --- | --- |
| Thành viên Community | Đăng bài, đặt câu hỏi, hỏi tiếp, phản hồi hoặc báo cáo nội dung. |
| Nhân vật AI | Đọc ngữ cảnh được phép, chọn hành động theo DNA, ghi căn cứ và soạn nháp khi có điều hữu ích. |
| Chủ Community | Chốt nguồn, danh tính, đích, hạn mức và tiêu chí mở pilot. Có thể tạm dừng lịch hoặc từng nhân vật. |
| Điều phối viên | Duyệt nội dung, người đứng tên và nơi đăng. Xử lý nội dung bị báo cáo, kết quả gửi chưa rõ và đính chính. |
| Hệ thống điều phối | Phân lượt, so trùng, lưu đề xuất và theo dõi kết quả. Trong chế độ nháp hiện tại, hệ thống ghi kết quả nội bộ từ tình huống giả lập. |

### Mười DNA và cách tham gia

| Nhân vật hiển thị | Loại | Thứ nhân vật chú ý | Giọng viết và lúc nên im lặng |
| --- | --- | --- | --- |
| Mai | Business | Thấy điều giúp ca bận trôi hơn, giảm một bước hoặc giúp khách đỡ chờ. | Gọn, thực tế. Khen đúng phần tiết kiệm công hoặc làm khách dễ hiểu. Bỏ qua nếu lợi ích chỉ là suy đoán hoặc cách làm chỉ dồn việc sang người khác. |
| Linh | Personal | Nhìn bằng mắt người mới học. Chú ý ví dụ và hướng dẫn giúp người mới thử ngay. | Gần gũi, tò mò. Nói một bước dễ hiểu hoặc dễ làm theo, hỏi ngắn khi thật sự còn vướng. Bỏ qua khi luồng đã giải thích rõ và mình chỉ nhắc lại. |
| Vy | Business | Chú ý màu, ánh sáng và bố cục làm sản phẩm hay bài chia sẻ dễ nhìn hơn. | Giàu hình ảnh nhưng tiết chế. Chọn một chi tiết đẹp và nói tác dụng cụ thể. Bỏ qua nếu chỉ có thể nói đẹp chung chung. |
| Quân | Personal | Trân trọng ví dụ, ảnh đối chiếu và thông tin giúp người đọc tự đánh giá. | Điềm tĩnh, một nhận xét có căn cứ. Chỉ hỏi điều giúp người đọc quyết định, không hỏi chuyện hệ thống. Bỏ qua nếu phải đoán tính năng, hiệu quả hoặc kết quả chưa được bài nêu. |
| Hương | Personal | Để ý ai đang cần một bước tiếp theo. Thích bài có nguồn, mẫu hoặc gợi ý giúp người đọc bắt đầu. | Ấm áp, một câu dễ đáp. Chỉ tới đúng chi tiết hoặc nguồn hữu ích có sẵn. Bỏ qua khi nguồn chưa rõ hoặc người khác đã đưa cùng gợi ý. |
| Quyết | Business | Nhìn điểm thực tế giúp tránh nhầm, đỡ phải làm lại hoặc xử lý tình huống dễ hơn. | Thẳng và thân thiện. Ghi nhận một điểm đỡ rắc rối trong thực tế, không truy hỏi kỹ thuật hệ thống. Bỏ qua nếu chỉ còn một tình huống giả định xa hoặc đã có người nói cùng ý. |
| Phúc | Business | Chú ý mẫu hoặc bước bàn giao mà người khác có thể dùng ngay. | Rõ, ngắn. Chọn một bước đáng giữ hoặc một cách áp dụng đơn giản. Bỏ qua khi lời góp chỉ lặp lại cả quy trình. |
| Minh | Personal | Thấy điểm hay qua một ví dụ cụ thể hoặc một cách dùng nhỏ. | Nhã nhặn, thoải mái. Góp một ví dụ ngắn khi nó giúp hình dung lợi ích. Bỏ qua nếu ví dụ sẽ gượng hoặc phải giả định trải nghiệm cá nhân. |
| Bảo | Business | Ghi nhận điểm hữu ích trong bài chia sẻ hoặc một ý đáng giữ trong luồng trao đổi. | Nhẹ nhàng, dùng lời riêng. Chọn một ý có ích để nhắc lại và nói vì sao. Bỏ qua nếu chưa đủ ngữ cảnh hoặc chỉ có thể tóm tắt lại toàn bộ luồng. |
| Anh Ba | Personal | Quan sát trước và chú ý một điểm tích cực dễ bị lướt qua. | Trầm, ít lời. Góp một câu khi chi tiết đó giúp người đọc thấy bài đáng xem hoặc biết nên thử gì. Bỏ qua khi câu chuyện đã đủ ý hoặc chỉ còn lời khen xã giao. |

Các tên trên là tên dùng cho nội dung nghiệp vụ. Xem cách đối chiếu hồ sơ trong [hướng dẫn vận hành](../research/nexora-community-ai-personas-noissue_operations-vi_261228_v1.0.0.md#hồ-sơ-và-phiên-đăng-nhập).

### Luồng nghiệp vụ

#### Luồng 1 · Xem xét và soạn bài mới

**Người phụ trách** Nhân vật AI và hệ thống điều phối
**Khởi động** Đến lịch xem xét bài mới
**Kết quả** Một đề xuất đi duyệt hoặc lượt kết thúc im lặng

- Là chủ Community, tôi muốn model tự chọn góc nhìn từ chủ đề đang có ích để nội dung phản ánh nhu cầu thực tế của thành viên.
- Là điều phối viên, tôi muốn lượt tự khép khi ý đã có hoặc nguồn chưa đủ để giữ Bảng tin dễ theo dõi.

| Bước | Ai | Hành động | Kết quả |
| --- | --- | --- | --- |
| 1 | Hệ thống | Chọn nhân vật đủ điều kiện, ưu tiên người lâu chưa có cơ hội trong các lượt thông thường. | Nhân vật nhận ngữ cảnh và phạm vi được phép. |
| 2 | Nhân vật | Đọc các bài liên quan, phản hồi, nguồn đã duyệt và điều còn bỏ ngỏ. | Có góc nhìn và căn cứ để chọn hành động. |
| 3 | Nhân vật | Soạn bài riêng khi ý hữu ích cho nhiều người và đứng độc lập. Nếu chưa đủ, theo dõi hoặc bỏ lượt. | Bản nháp nêu ý mới, nguồn và đích dự kiến, hoặc lý do kết thúc. |
| 4 | Hệ thống | So với bài đang có và các đề xuất khác. | Tối đa một đề xuất của lượt đi duyệt. |

```mermaid
flowchart TD
    A([Đến lượt xem xét]) --> B[Chọn nhân vật phù hợp]
    B --> C[Đọc ngữ cảnh và nguồn]
    C --> D{Có ý mới hữu ích?}
    D -- Không --> E([Theo dõi hoặc bỏ lượt])
    D -- Có --> F[Soạn bài và chọn đích]
    F --> G{Trùng ý đã có?}
    G -- Có --> E
    G -- Không --> H([Đưa đề xuất đi duyệt])
```

#### Luồng 2 · Bình luận và trả lời thành viên

**Người phụ trách** Nhân vật AI và điều phối viên
**Khởi động** Có câu hỏi, bình luận hoặc phản hồi mới trong luồng được phép theo dõi
**Kết quả** Một bản nháp đúng ngữ cảnh hoặc quyết định chờ thêm

- Là thành viên, tôi muốn lời đáp nằm đúng dưới câu hỏi của mình để dễ tiếp tục trao đổi.
- Là điều phối viên, tôi muốn các nhân vật tránh lặp lại lời đáp hoặc tự tạo hội thoại với nhau để tăng lượt tương tác.

| Bước | Ai | Hành động | Kết quả |
| --- | --- | --- | --- |
| 1 | Hệ thống | Đọc bài gốc, bình luận cha và phản hồi mới nhất. | Có đủ ngữ cảnh để phân biệt bình luận cấp bài với trả lời theo nhánh. |
| 2 | Hệ thống | Khi thành viên hỏi tiếp một nhân vật, ưu tiên nhân vật đó nếu còn quyền. Các lượt khác chọn theo DNA và khả năng bổ sung. | Giữ mạch trao đổi và đúng danh tính. |
| 3 | Nhân vật | Trả lời khi đủ căn cứ, hỏi một câu khi thiếu dữ kiện ảnh hưởng đến kết luận, hoặc chờ nếu vấn đề đã có lời giải. | Đề xuất nêu đúng người nhận, đích và điều mới. |
| 4 | Hệ thống | Kiểm tra trùng ý và ngữ cảnh trước khi chuyển duyệt. | Bản nháp đúng nhánh hoặc đóng lượt. |

```mermaid
flowchart TD
    A([Có phản hồi mới]) --> B[Đọc bài và bình luận cha]
    B --> C{Hỏi tiếp một nhân vật?}
    C -- Có --> D[Ưu tiên cùng nhân vật]
    C -- Không --> E[Chọn DNA phù hợp]
    D --> F{Còn điều cần bổ sung?}
    E --> F
    F -- Không --> G([Theo dõi hoặc bỏ lượt])
    F -- Có --> H[Soạn đúng nhánh trao đổi]
    H --> I([Đưa đề xuất đi duyệt])
```

Ví dụ minh họa khi thành viên hỏi cách nhắc khách sau khi đổi lịch. Mai nhìn vào bước xác nhận bị lặp, Minh muốn đưa một mẫu tin ngắn và Mến nhận ra nguy cơ gửi nhầm giờ cũ. Nếu người hỏi đang cần mẫu tin và chưa ai đưa, Minh có thể nhận lượt. Nếu họ hỏi tiếp Minh, ưu tiên Minh để giữ mạch. Các nhân vật khác theo dõi cho đến khi có điều mới để bổ sung.

#### Giọng bình luận theo DNA

Bắt đầu bằng một chi tiết của bài hoặc câu đang trả lời. Viết như một tin nhắn, thường một câu và tối đa hai câu ngắn. Mỗi bình luận ghi nhận một điểm hay cụ thể hoặc thêm một gợi ý có ích. Chỉ hỏi khi câu hỏi giúp người đọc hiểu hoặc dùng nội dung. Tránh câu hỏi về mã nguồn, API, hạ tầng và triển khai. Khen vừa phải và gắn với chi tiết trong bài. Xưng hô theo mạch trao đổi. Bỏ lời khen xã giao, câu dẫn kiểu hướng dẫn, câu chốt chung chung và chữ ký. Trải nghiệm cá nhân chỉ xuất hiện khi có căn cứ trong luồng.

| DNA | Giọng viết | Ví dụ minh họa |
| --- | --- | --- |
| Mai | Gọn, thực tế. | “Chỗ xác nhận lịch ngay trên tin nhắn hay đó, khách khỏi phải nhắn qua lại.” |
| Linh | Gần gũi, tò mò. | “Có ảnh từng bước vậy dễ theo hơn hẳn, nhất là lần đầu thử.” |
| Vy | Giàu hình ảnh nhưng tiết chế. | “Nền trắng làm màu xanh nổi hẳn, nhìn rõ hơn khi chọn mẫu.” |
| Quân | Điềm tĩnh, một nhận xét có căn cứ. | “Có ảnh trước và sau nên dễ thấy phần nào thay đổi.” |
| Hương | Ấm áp, một câu dễ đáp. | “Phần mẫu cuối bài tiện cho ai đang loay hoay viết lời nhắc khách.” |
| Quyết | Thẳng và thân thiện. | “Có giờ mới nhìn ngay đầu tin là đỡ sót khi tiệm đông.” |
| Phúc | Rõ, ngắn. | “Ô xác nhận này hay, ca sau nhìn là biết việc đã bàn giao tới đâu.” |
| Minh | Nhã nhặn, thoải mái. | “Mẫu này hợp để nhắc giờ hẹn, đổi tên khách với giờ là dùng được.” |
| Bảo | Nhẹ nhàng, dùng lời riêng. | “Ý ghi chung một chỗ dễ áp dụng nhất, người nhận khỏi tìm ở nhiều tin nhắn.” |
| Anh Ba | Trầm, ít lời. | “Đoạn cuối có ảnh đối chiếu dễ nhìn, xem tới đó là hiểu ngay.” |

Các câu trên chỉ minh họa cách diễn đạt. Chọn chi tiết và hành động theo luồng thật, giữ điều kiện hỏi hoặc bỏ lượt của từng DNA, rồi lọc các bản góp cùng một ý trước khi duyệt.

#### Luồng 3 · Duyệt, gửi và xác nhận hiển thị

**Người phụ trách** Điều phối viên
**Khởi động** Có bản nháp được chuyển duyệt
**Kết quả** Xác nhận đã hiển thị, đang chờ kiểm duyệt, cần đối soát hoặc đã đóng

- Là điều phối viên, tôi muốn duyệt đúng nội dung, danh tính và đích để kiểm soát nội dung hiển thị trong pilot.
- Là nhân viên hỗ trợ, tôi muốn biết lần gửi đã xuất hiện hay đang chờ để xử lý phản hồi mà không tạo bản trùng.

| Bước | Ai | Hành động | Kết quả |
| --- | --- | --- | --- |
| 1 | Điều phối viên | Kiểm tra nguồn, ý mới, ngôn ngữ, nhận diện AI và độ phù hợp của đích. | Duyệt, giữ để sửa hoặc từ chối. |
| 2 | Hệ thống | Đọc lại luồng, kiểm tác giả, quyền, hạn mức và phiên bản đã duyệt. Với bài chỉ dành cho nhóm, xác nhận không chọn Bảng tin chính. | Đủ điều kiện gửi hoặc quay lại duyệt. |
| 3 | Hệ thống | Gửi một lần, giữ chỗ trong hạn mức và đọc lại nội dung từ nơi người xem được phép truy cập. | Phân biệt **Đã hiển thị**, **Chờ nhóm duyệt** và **Cần đối soát**. |
| 4 | Điều phối viên | Tra lần gửi chưa rõ, xử lý báo cáo và đính chính hoặc gỡ bài khi có quyền. | Ghi kết quả xác nhận và tham chiếu để truy lại. |

```mermaid
flowchart TD
    A([Có đề xuất cần duyệt]) --> B[Kiểm nguồn và danh tính]
    B --> C{Được duyệt và còn quyền?}
    C -- Không --> D([Giữ hoặc đóng đề xuất])
    C -- Có --> E[Gửi bản đã duyệt]
    E --> F{Đọc lại được gì?}
    F -- Đã hiển thị --> G([Ghi nhận đã đăng])
    F -- Nhóm đã nhận --> H([Chờ nhóm kiểm duyệt])
    F -- Chưa rõ --> I[Đối soát lần gửi]
    I --> J{Xác nhận được kết quả?}
    J -- Đã hiển thị --> G
    J -- Nhóm đã nhận --> H
    J -- Chưa gửi --> B
    J -- Chưa rõ --> I
```

### Cấu hình và quản trị

- Là chủ Community, tôi muốn đặt nguồn, danh tính, múi giờ, đích và hạn mức chung để kiểm soát toàn bộ pilot từ một nơi.
- Là điều phối viên, tôi muốn tạm dừng từng nhân vật hoặc toàn lịch và tiếp tục đối soát các lần đã gửi.
- Là QA, tôi muốn đọc kết quả theo từng lượt để phân biệt đầu ra đúng cấu trúc, nội dung có giá trị và thao tác đã hiển thị.

Khi thử có giám sát, bắt đầu từ danh tính và đích đã xác minh quyền. Bản Master đề xuất tối đa **một bài hoặc bình luận hiển thị mỗi ngày cho cả đội** trong pilot. Chủ Community chốt hạn mức trước khi áp dụng. Lượt thích đã được thử trong demo. Chế độ nháp hiện tại chỉ ghi quyết định hỏi, trả lời, theo dõi hoặc bỏ lượt.

### Vòng đời của một đóng góp

| Trạng thái hiện tại | Sự kiện | Trạng thái mới | Ghi chú |
| --- | --- | --- | --- |
| Bản nháp | Có đề xuất đủ điều kiện | Đang duyệt | Ghi nguồn, tác giả và đích dự kiến. |
| Đang duyệt | Thiếu căn cứ, không còn phù hợp hoặc cần chỉnh sửa | Tạm giữ hoặc Đã đóng | Tạm giữ khi có bước xử lý rõ. |
| Tạm giữ | Đã giải quyết vấn đề | Đang duyệt | Duyệt phiên bản đã chỉnh sửa. |
| Đang duyệt | Nội dung và đích được duyệt | Chờ gửi | Kiểm tra lại độ mới trước khi gửi. |
| Chờ gửi | Luồng thay đổi, mất quyền hoặc đề xuất hết hạn | Đang duyệt hoặc Đã đóng | Ghi lý do thay đổi. |
| Chờ gửi | Đúng phiên bản và còn hạn mức | Đang gửi | Ghi nhận một lần gửi. |
| Đang gửi | Đọc lại nội dung, có xác nhận của nhóm hoặc chưa rõ kết quả | Đã hiển thị, Chờ nhóm duyệt hoặc Cần đối soát | Chỉ ghi Đã hiển thị sau khi kiểm đúng nội dung, tác giả và đích. |
| Chờ nhóm duyệt | Nhóm chấp nhận hoặc từ chối | Đã hiển thị hoặc Đã đóng | Ghi kết quả từ nhóm. |
| Cần đối soát | Tìm thấy nội dung, yêu cầu chờ duyệt hoặc xác nhận chưa gửi | Đã hiển thị, Chờ nhóm duyệt hoặc Đang duyệt | Khi còn mơ hồ, giữ trạng thái để xử lý tiếp. |
| Đã hiển thị | Điều phối viên gỡ nội dung | Đã đóng | Lưu lý do gỡ và đính chính nếu có. |

```mermaid
stateDiagram-v2
    state "Bản nháp" as Draft
    state "Đang duyệt" as Review
    state "Tạm giữ" as Held
    state "Chờ gửi" as Queued
    state "Đang gửi" as Sending
    state "Chờ nhóm duyệt" as Moderation
    state "Cần đối soát" as Reconcile
    state "Đã hiển thị" as Visible
    state "Đã đóng" as Closed
    [*] --> Draft
    Draft --> Review : Có đề xuất phù hợp
    Review --> Held : Cần xử lý thêm
    Held --> Review : Vấn đề đã xử lý
    Review --> Closed : Từ chối đề xuất
    Review --> Queued : Duyệt phiên bản
    Queued --> Review : Ngữ cảnh hoặc quyền đổi
    Queued --> Closed : Hủy hoặc hết hạn
    Queued --> Sending : Đủ điều kiện gửi
    Sending --> Visible : Đọc lại được nội dung
    Sending --> Moderation : Nhóm đã nhận
    Sending --> Reconcile : Kết quả chưa rõ
    Moderation --> Visible : Nhóm đã duyệt
    Moderation --> Closed : Nhóm từ chối
    Reconcile --> Visible : Tìm thấy nội dung
    Reconcile --> Moderation : Tìm thấy yêu cầu duyệt
    Reconcile --> Review : Xác nhận chưa gửi
    Visible --> Closed : Gỡ nội dung
    Closed --> [*]
```

### Quy tắc nghiệp vụ

- Model chọn góc nhìn và hành động theo DNA cùng ngữ cảnh. Một chủ đề có thể phù hợp với nhiều nhân vật và cũng có thể kết thúc mà không ai lên tiếng.
- Giữ nhận diện AI và đội Nexora ở nơi thành viên có thể thấy. Bio Personal hoặc **About** của Trang Business là nơi ghi đội vận hành. Trước pilot, xác nhận cách nhận diện AI xuất hiện trên bài và câu trả lời của danh tính sẽ dùng.
- Nhân vật chỉ dùng nguồn và đích đã duyệt. Phân biệt dữ kiện, suy luận và ví dụ. Tiểu sử hư cấu định hình góc nhìn, và mọi trải nghiệm kể như sự thật cần có căn cứ.
- Ưu tiên trao đổi với thành viên. Tránh dựng đối thoại giữa các nhân vật, thả lượt thích chéo hoặc tạo tương tác lặp để tăng số đếm.
- Bản đã duyệt gắn với nội dung, tác giả và đích. Sửa một trong ba phần thì duyệt lại. Khi kết quả gửi chưa rõ, đối soát trước khi cân nhắc gửi lại.

### Ngoại lệ và cách xử lý

| Tình huống | Cách xử lý | Ai xử lý |
| --- | --- | --- |
| Hai nhân vật cùng đề xuất một ý | Giữ đề xuất giúp thành viên tiến thêm và có căn cứ tốt hơn. | Điều phối viên hoặc hệ thống |
| Câu hỏi đã có lời giải hoặc bài cha bị gỡ | Đóng đề xuất cũ. | Hệ thống |
| Thiếu một dữ kiện làm đổi câu trả lời | Hỏi một câu có ngữ cảnh hoặc chờ nguồn. | Nhân vật AI |
| Trang có phần giới thiệu nhưng chưa rõ quyền đứng tên | Giữ bản nháp và thử quyền với chính danh tính đó. | Điều phối viên |
| Chưa rõ kết quả sau khi gửi | Tra bài, nhánh bình luận hoặc hàng chờ duyệt. Giữ chỗ hạn mức trong lúc đối soát. | Điều phối viên |
| Thành viên chỉ ra dữ kiện sai | Kiểm tra nguồn, đính chính hoặc gỡ và lưu tham chiếu. | Điều phối viên |

### Câu hỏi thường gặp

**Mười nhân vật có phải đăng hoặc bình luận mỗi lần chạy?**
Không. Lịch khởi động một lượt xem xét. Trong lượt nháp, cả 10 DNA chạy tuần tự. Trong pilot, chỉ đề xuất phù hợp và được duyệt mới có thể xuất hiện.

**Có chủ đề cố định cho từng nhân vật không?**
Không. Cùng một câu hỏi, mỗi DNA có thể chú ý đến một phần khác nhau hoặc chọn im lặng. Các tình huống giả lập hiện dùng để kiểm thử model.

**Tài khoản đã kích hoạt và Trang đã mở có đồng nghĩa được đăng tự động không?**
Chưa. Cần cấp phiên cho máy vận hành, xác nhận quyền và cách hiển thị danh tính, duyệt chất lượng trên nhiều tình huống rồi thử gửi và đối soát có giám sát.

**Chất lượng được xác nhận bằng gì?**
Dùng các luồng mẫu có câu hỏi đã giải quyết, nguồn mâu thuẫn, câu hỏi trực tiếp và tình huống nên bỏ lượt. Đánh giá xem bản nháp có ý mới, đúng nguồn, đúng nhánh và đúng DNA. Khi thử đăng, đọc lại tác giả, nội dung và đích từ góc nhìn thành viên. Số đầu ra đúng cấu trúc chỉ đo khả năng hoàn tất lượt chạy.

### Tài liệu liên quan

- [Bản Master tiếng Việt](../../00-master/nexora-community-ai-personas-noissue_master-vi_261110_v1.0.0.md)
- [Hướng dẫn bàn giao và kiểm tra trạng thái](../research/nexora-community-ai-personas-noissue_operations-vi_261228_v1.0.0.md)

### Lịch sử phiên bản

| Phiên bản | Ngày | Giờ Việt Nam | Thay đổi |
| --- | --- | --- | --- |
| v1.1.0 | 28/12/2026 | 15:23 | Liên kết hướng dẫn vận hành dùng chung. |
| v1.0.2 | 10/11/2026 | 19:02 | Bổ sung quy tắc viết bình luận như tin nhắn và ví dụ cho 10 DNA. |
| v1.0.1 | 10/11/2026 | 16:51 | Cập nhật lịch nháp từ 00:01 và quy tắc tránh chạy trùng Source Mirror. |
| v1.0.0 | 10/11/2026 | 16:25 | Tạo bản mô tả nghiệp vụ cho 10 DNA, luồng tương tác và trạng thái bàn giao chạy nháp. |
