# Task 7 — Bộ Tài Liệu Tiếp Cận Khách Hàng B2B (`OPP_02` Concierge — Zero Code)

> Mục tiêu Task 7 (Ngày 7–21): Kiểm chứng **sẵn sàng trả tiền thật (Willingness To Pay)** cho dịch vụ theo dõi giá & khuyến mãi đối thủ bằng phương pháp thủ công (gửi CSV + ảnh báo cáo hàng ngày/tuần qua Zalo/Email), **trước khi viết bất kỳ dòng code multi-tenant nào**.

---

## 1. Bộ mẫu thật đính kèm khi đi hỏi khách (Không dùng mock/demo)

Khi nhắn tin giới thiệu với chủ shop hoặc brand manager, gửi thẳng 2 tệp trích xuất 100% từ PostgreSQL local ngày `11/12/2026`:
1. **Ảnh xem nhanh (gửi trực tiếp qua Zalo/Messenger/Telegram):** [dealtruth_b2b_sample_brief.png](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/dealtruth_b2b_sample_brief.png) — tóm tắt gọn `120` mốc giá 14 ngày, ma trận chênh giá `7` nhóm sản phẩm đa sàn (`AirPods 5` chênh tới `879.000đ`, `Sony XM5` vừa hạ `-500.000đ`, `iPhone 18 Pro Max` biến động `1.000.000đ` ở FPT Shop).
2. **File Excel/CSV đầy đủ:**
   - [dealtruth_b2b_cross_shop_matrix.csv](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/dealtruth_b2b_cross_shop_matrix.csv) (`7` dòng ma trận đối chiếu nhanh giữa CellphoneS, FPT Shop, TGDĐ, Tiki Trading).
   - [dealtruth_b2b_price_history_14d.csv](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/dealtruth_b2b_price_history_14d.csv) (`120` dòng lịch sử mốc giá `price_intervals`, đã thêm UTF-8 BOM để Excel tiếng Việt mở không lỗi font).

---

## 2. Nguồn tìm `25–30` khách hàng mục tiêu tại Việt Nam (`>= 15` cuộc trao đổi hoàn chỉnh)

Ưu tiên tiếp cận người **trực tiếp quyết định giá bán hoặc hoa hồng**, không nhắn qua fanpage CSKH tự động:

1. **Chủ shop / cửa hàng bán lẻ công nghệ & phụ kiện vừa (10–12 người):**
   - Tìm trong cộng đồng chủ shop điện thoại/phụ kiện Facebook, cửa hàng ủy quyền cỡ nhỏ tại TP.HCM/Hà Nội, các gian hàng Shopee Mall / Lazada / TikTok Shop bán tai nghe, loa, chuột, gia dụng nhỏ có niêm yết song song website riêng hoặc bị các chuỗi lớn đè giá.
2. **E-commerce Ops / Brand Manager / Trade Marketing (8–10 người):**
   - Tìm trên LinkedIn (từ khóa: `E-commerce Manager`, `Brand Manager`, `Marketplace Operations`, `Key Account Manager` tại các nhãn phụ kiện Anker, Ugreen, Baseus, Xiaomi, JBL, thiết bị gia dụng nhỏ) — nhóm này cực kỳ quan tâm chuyện **nhà bán lẻ phá giá dưới giá sàn (MAP violation)** trước ngày đôi `12.12` / `Payday 15`.
3. **KOC / Reviewer công nghệ & gia dụng có lượng đơn ổn định (5–8 người):**
   - Nhắn qua email công việc trên YouTube/TikTok bio của các kênh review `10k–100k` sub — họ cần biết chuỗi nào vừa hạ giá thật để làm video nhanh đúng nhịp.

---

## 3. Ba Mẫu Tin Nhắn Tiếng Việt Tự Nhiên (*Mom Test* — Gửi Kèm Ảnh PNG)

> Nguyên tắc *Mom Test*: Không hỏi *"Bạn thấy sản phẩm này hay không?"* vì người Việt hay khen xã giao. Hỏi về vấn đề họ đang gặp hôm nay và chốt bằng **câu hỏi trả tiền thật**.

### Mẫu 1 — Gửi Chủ shop bán lẻ công nghệ / phụ kiện
```text
Chào anh/chị [Tên], em thấy bên mình đang bán khá mạnh mảng [tai nghe / phụ kiện / máy lọc không khí].

Sáng nay em chạy thử tool tự soi giá công khai ở CellphoneS, FPT Shop với TGDĐ trong 5 ngày vừa qua thì thấy mấy mã bán chạy nhảy giá khá gắt — ví dụ Sony WH-1000XM5 ở CellphoneS mới hạ từ 6tr49 xuống 5tr99 (-500k) trong khi FPT Shop vẫn giữ 6tr49; hay AirPods 5 thì TGDĐ lại hạ xuống 3tr39 thấp hơn CellphoneS 200k (em gửi kèm 1 ảnh báo cáo trích từ 120 mốc giá thật để anh/chị xem nhanh).

Bên [Tên Shop] hiện có ai phải tự mở tab đi check giá mấy chuỗi lớn hay đối thủ mỗi tuần không ạ, hay bên mình đang theo dõi bằng cách nào?

Nếu mỗi sáng hoặc mỗi tuần tôi gửi đúng file/cảnh báo biến động giá & khuyến mãi của 20 đối thủ/SKU bạn chỉ định với phí 199.000đ/tháng (hoặc gói thử 99.000đ), bạn có chuyển khoản dùng thử tháng đầu ngay tuần này không?
```

### Mẫu 2 — Gửi Brand / E-commerce Ops Manager (Kiểm soát phá giá & khuyến mãi chuỗi)
```text
Chào anh/chị [Tên], em đang làm hệ thống theo dõi biến động giá công khai đa sàn mỗi 6 tiếng cho nhóm hàng công nghệ & gia dụng (hiện đang quét tự động CellphoneS, FPT Shop, TGDĐ, Tiki).

Em gửi kèm ảnh báo cáo mẫu lấy từ dữ liệu thật 06–11/12 (7 nhóm SKU, thấy rõ độ vênh tới 100k–879k giữa các chuỗi và nhịp hạ giá từng ngày). Em muốn hỏi thật để chỉnh dịch vụ cho sát thực tế: bên team Trade/Ecom mình khi cần soi xem chuỗi hay đại lý nào đang hạ giá/bật promo lệch chuẩn thì đang check tay hay có tool sẵn rồi ạ?

Nếu mỗi sáng hoặc mỗi tuần tôi gửi đúng file/cảnh báo biến động giá & khuyến mãi của 20 đối thủ/SKU bạn chỉ định với phí 199.000đ/tháng (hoặc gói thử 99.000đ), bạn có chuyển khoản dùng thử tháng đầu ngay tuần này không?
```

### Mẫu 3 — Gửi KOC / Reviewer công nghệ & gia dụng
```text
Chào [Tên], mình có theo dõi mấy clip review [tai nghe / đồ setup] của bạn.

Mình đang vận hành bot quét giá bán thật của CellphoneS, FPT Shop, TGDĐ để bắt đúng nhịp hạ giá thật (ví dụ sáng 11/12 nó báo Sony XM5 ở CellphoneS mới rớt 500k xuống 5tr99 trong khi FPT vẫn 6tr49, hoặc iPhone 18 Pro Max FPT lại rẻ hơn CellphoneS 500k — có ảnh trích số liệu thật gửi kèm đây).

Bình thường trước khi lên clip hoặc ghim link giỏ hàng, bạn tự đi check giá giữa các bên hay sao?

Nếu mỗi sáng hoặc mỗi tuần tôi gửi đúng file/cảnh báo biến động giá & khuyến mãi của 20 đối thủ/SKU bạn chỉ định với phí 199.000đ/tháng (hoặc gói thử 99.000đ), bạn có chuyển khoản dùng thử tháng đầu ngay tuần này không?
```

---

## 4. Cổng Chấm Điểm Sau Khi Đạt `>= 15` Cuộc Trao Đổi (Ghi vào `task7_b2b_crm_tracker.csv`)

- **`GO` (Mở bước tiếp theo cho B2B):** Có **`>= 3` khách hàng chuyển khoản/đặt cọc dùng thử thật** gói `99.000đ – 199.000đ/tháng` bằng file CSV/Telegram giao tay -> chỉ sau khi có tiền thật mới bàn chuyện viết code multi-tenant.
- **`PIVOT` (Đổi nguồn dữ liệu):** Nếu đa số từ chối dữ liệu chuỗi bán lẻ công khai và nói rõ **"chỉ trả tiền nếu quét được Shopee/TikTok Shop của đối thủ từng shop"** -> tính lại bài toán chi phí proxy (`$3–$6/GB`) và điều khoản trước khi quyết định.
- **`KILL` (Dừng hẳn `OPP_02`):** Đã hoàn thành **`>= 15` cuộc hỏi thật có gửi ảnh & file CSV thật** mà thu được **`< 1` khách trả tiền** -> dừng vĩnh viễn hướng SaaS theo dõi giá B2B, tránh tốn vài tháng viết code không ai mua.
