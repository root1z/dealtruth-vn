# Task 7 — Bộ Tài Liệu Tiếp Cận Khách Hàng B2B (`Pha 2.1` Concierge — Zero Code)

> **Mục tiêu Pha 2.1 (Ngày 8–21, tối đa `<= 5` outreach/ngày):** Kiểm chứng **sẵn sàng trả tiền thật (Willingness To Pay)** cho dịch vụ theo dõi giá đối thủ & kiểm soát phá giá MAP bằng giao hàng bán thủ công (CSV + ảnh PNG + cảnh báo Telegram/Webhook từ hệ thống single-tenant hiện tại), **tuyệt đối không viết code multi-tenant mới trước khi vượt cổng Stage-Gate**.
> **Ưu tiên thương mại:** Tập trung chốt khách **Brand / Mall / Agency (`>= 699.000đ/tháng`)** bên cạnh gói Quý/Năm cho KOC/Shop SME (`199.000đ/tháng` thu `597k/quý` hoặc `1.990k/năm`); tránh bẫy nhận `3` pilot tháng lẻ `99k–199k` dễ chết vì churn (`<$50/tháng`).

---

## 1. Bộ Mẫu Thật Đính Kèm Khi Hỏi Khách (`12/12/2026` — Không Dùng Dữ Liệu Giả Lập)

Khi gửi tin nhắn giới thiệu cho Brand Manager, chủ shop hoặc KOC, đính kèm bộ 3 tệp trích xuất trực tiếp từ PostgreSQL (`price_intervals`, `06–12/12/2026`):
1. **Ảnh báo cáo xem nhanh (gửi trực tiếp qua Zalo/LinkedIn/Messenger/Telegram):** [dealtruth_b2b_sample_brief.png](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/dealtruth_b2b_sample_brief.png) — tóm tắt **`162` mốc giá 14 ngày** trên **`61` SKU theo dõi** (`23` SKU bán lẻ công nghệ trên `CellphoneS`, `FPT Shop`, `Thế Giới Di Động` + `38` SKU `Tiki`), ma trận **`10` nhóm sản phẩm đa sàn** nổi bật trong ngày đôi `12/12`:
   - `Samsung Galaxy S24 Ultra 12GB 256GB`: FPT Shop `23.450.000đ` vs CellphoneS `25.290.000đ` (**chênh `1.840.000đ`** / `7,28%`)
   - `Marshall Emberton II`: CellphoneS `3.590.000đ` vs FPT Shop `4.990.000đ` (**chênh `1.400.000đ`** / `28,06%`)
   - `iPhone 16 Pro Max 256GB`: FPT Shop `29.990.000đ` vs CellphoneS `30.990.000đ` (**chênh `1.000.000đ`** / `3,23%`)
   - `Sony WH-1000XM5`: CellphoneS hạ `6.490k → 6.310k → 5.990.000đ` vs FPT Shop `6.490.000đ` (**chênh `500.000đ`** / `7,70%`)
   - `iPhone 18 Pro Max 256GB`: FPT Shop `40.990.000đ` vs CellphoneS `41.490.000đ` (**chênh `500.000đ`** / `1,21%`)
   - `Apple AirPods 5`: CellphoneS hạ `3.590k → 3.490.000đ` (12/12), TGDĐ `3.390.000đ`, FPT `3.799.000đ`, Tiki `3.340.000đ – 3.826.000đ` (**chênh `486.000đ`**; nội chuỗi bán lẻ lệch `409.000đ`)
   - `Xiaomi Smart Air Purifier 4 Compact`: đối chiếu 3 chuỗi TGDĐ `1.791.000đ` vs CellphoneS `1.890.000đ` vs FPT Shop `1.990.000đ` (**chênh `199.000đ`** / `10,00%`)
   - Cùng `AirPods Pro 3` (TGDĐ/Tiki `6.190k` vs FPT `6.590k` = `400k`), `JBL Go 4` (`970k` vs `1.070k` = `100k`), `Logitech MX Master 3S` (`2.190k` vs `2.290k` = `100k`).
2. **File Excel/CSV đầy đủ (đã gắn UTF-8 BOM mở chuẩn trên Excel tiếng Việt):**
   - [dealtruth_b2b_cross_shop_matrix.csv](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/dealtruth_b2b_cross_shop_matrix.csv): `10` dòng ma trận đối chiếu đa sàn gồm giá từng chuỗi, chênh lệch VND & %, sàn rẻ nhất, dấu thời gian `last_confirmed_at` (`+07`) ngày `12/12/2026` và URL nguồn gốc.
   - [dealtruth_b2b_price_history_14d.csv](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/dealtruth_b2b_price_history_14d.csv): `162` dòng lịch sử mốc giá thật từ `price_intervals` (`06–12/12/2026`), tuyệt đối không dùng dữ liệu giả lập.

---

## 2. Cấu Trúc 3 Gói Giá Chuẩn (Đồng Bộ `docs/dealtruth_vn_3tier_business_strategy.md` §2.3)

> **Lưu ý báo giá:** Tất cả mức giá niêm yết dưới đây là **chưa gồm VAT** *(khi khách doanh nghiệp yêu cầu xuất Hóa đơn GTGT qua Công ty TNHH sẽ cộng thêm `10%` VAT sau `31/12/2026`; giai đoạn Concierge ban đầu `<= 1 tỷ đ/năm` không cần xuất HĐĐT nếu khách KOC không yêu cầu)*.

| Gói dịch vụ | Mức giá niêm yết *(chưa VAT)* | Chu kỳ thanh toán bắt buộc | Hạn mức & Nguồn thu thập | Giá trị cốt lõi bán ra |
|---|---|---|---|---|
| **Gói A: KOC / Shop SME Radar** | **`199.000đ/tháng`** (`$7.70/mo`) | **Chỉ thu theo Quý (`597.000đ/quý`) hoặc Năm (`1.990.000đ/năm` = `165.800đ/tháng`, tặng 2 tháng)** | `30` SKU trên chuỗi bán lẻ công khai (`CellphoneS`, `FPT Shop`, `TGDĐ`, `Tiki`); quét `6h/lần` (`0đ` proxy) | Báo Telegram + CSV khi chuỗi/đối thủ giảm giá thật; ảnh snapshot làm bằng chứng content KOC |
| **Gói B: Brand / Mall MAP Monitor *(Chủ lực ưu tiên chốt)*** | **`699.000đ/tháng`** (`$27.04/mo`) | **Tháng (`699.000đ`)** hoặc **Năm (`6.990.000đ/năm`)** | `150` SKU đa chuỗi + đối chiếu shop sàn (HTTP API/Feed + on-browse extension opt-in của chính khách hàng); quét `2h/lần` (`15p` ngày đôi) | Phát hiện đại lý **"bán phá giá dưới MAP"** sau khi bóc tách voucher 3 lớp; xuất PNG/PDF bằng chứng có dấu thời gian tức thì |
| **Gói C: Agency / Distributor Pro** | **`1.490.000đ/tháng`** (`$57.64/mo`) | **Tháng (`1.490.000đ`)** hoặc **Năm (`14.900.000đ/năm`)** | `500` SKU + dữ liệu bổ sung có kiểm soát (`DataImpulse` HTTP/on-browse) + nhóm Telegram riêng / Webhook nội địa | Quản lý danh mục nhiều nhãn hàng, báo cáo ma trận chênh giá hàng tuần + API/Webhook chuẩn |

- **Cấm bán gói tháng lẻ `99k–199k đ/tháng`** kèm cam kết cào Shopee/TikTok 24/7 bằng Playwright (lỗ ngay ở biến COGS proxy và rơi vào churn `10%/tháng`).

---

## 3. Nguồn Tìm `25–30` Khách Hàng Mục Tiêu (`>= 15` Cuộc Trao Đổi Hoàn Chỉnh)

Rải đều tối đa **`<= 5` outreach/ngày** trong `10–14` ngày, ưu tiên người **trực tiếp quyết định giá bán, chính sách MAP hoặc ngân sách vận hành**:

1. **E-commerce Ops / Brand Manager / Trade Marketing / Distributor (`10–12` người — *Ưu tiên chốt Gói B `699k` & Gói C `1.49M`*):**
   - Tìm trên LinkedIn (từ khóa: `E-commerce Manager`, `Brand Manager`, `Trade Marketing`, `Marketplace Operations`, `Key Account Manager` tại các nhãn phụ kiện/âm thanh/gia dụng như Anker, Marshall, Sony, Xiaomi, JBL, Logitech, thiết bị gia dụng nhỏ) — nhóm này chịu áp lực trực tiếp từ việc **đại lý/chuỗi bán dưới giá sàn MAP** vào các nhịp `12.12` / `Payday`.
2. **Chủ shop / cửa hàng bán lẻ công nghệ & phụ kiện vừa (`10–12` người — *Gói A Quý/Năm hoặc Gói B*):**
   - Tìm trong cộng đồng chủ shop điện thoại/phụ kiện Facebook, đại lý ủy quyền cỡ vừa tại TP.HCM/Hà Nội, gian hàng Mall/Website bán tai nghe, loa, chuột, máy lọc không khí cạnh tranh trực diện với CellphoneS/FPT Shop/TGDĐ.
3. **KOC / Reviewer công nghệ & gia dụng có đơn ổn định (`5–8` người — *Gói A Quý `597k` hoặc Năm `1.99M`*):**
   - Liên hệ qua email công việc trên YouTube/TikTok bio của các kênh review `10k–100k` sub — cần bắt đúng nhịp hạ giá thật để ra video nhanh và lưu bằng chứng hợp pháp theo Luật Quảng cáo `75/2025/QH15`.

---

## 4. Ba Mẫu Tin Nhắn Tiếng Việt Tự Nhiên (*Mom Test* — Gửi Kèm Ảnh PNG `12/12`)

> Nguyên tắc *Mom Test*: Không hỏi *"Bạn thấy sản phẩm này hay không?"* vì người Việt hay khen xã giao. Hỏi cách họ xử lý vấn đề hôm nay và chốt bằng **câu hỏi trả tiền thật đúng cấu trúc 3 gói**.

### Mẫu 1 — Gửi Brand / Trade Marketing / E-commerce Ops Manager *(ICP Chủ Lực — Gói B `699k` / Gói C `1.49M`)*
```text
Chào anh/chị [Tên], em đang vận hành hệ thống tự động theo dõi giá công khai & vi phạm MAP giữa các chuỗi lớn (CellphoneS, FPT Shop, TGDĐ, Tiki) với chu kỳ quét tự động 24/7 và bóc tách voucher 3 lớp.

Gửi anh/chị xem nhanh 1 ảnh báo cáo trích 100% từ dữ liệu thật ngày đôi 12/12 (162 mốc giá trên 61 SKU): cùng ngày 12/12 mà Galaxy S24 Ultra ở FPT Shop (23tr45) đang lệch CellphoneS (25tr29) tới 1.840.000đ; loa Marshall Emberton II ở CellphoneS (3tr59) lệch FPT (4tr99) tới 1.400.000đ (28,06%); iPhone 16 Pro Max lệch 1.000.000đ; máy lọc Xiaomi 4 Compact cũng lệch cả 3 chuỗi (TGDĐ 1tr791 vs CPS 1tr89 vs FPT 1tr99). Mỗi dòng đều có dấu thời gian xác nhận +07 và URL gốc làm chứng cứ.

Em muốn hỏi thật để chỉnh dịch vụ cho sát quy trình: hiện team Trade/E-com bên mình khi cần kiểm tra đại lý/chuỗi nào đang bán dưới giá sàn MAP vào ngày đôi thì đang đi soi tay hay đã có tool cảnh báo tự động rồi ạ?

Nếu bên em nhận theo dõi riêng 150 SKU trọng điểm của nhãn hàng, quét 2h/lần (15 phút vào ngày đôi) và gửi cảnh báo phá giá MAP kèm ảnh bằng chứng có dấu thời gian qua Telegram/Webhook nội địa với gói Brand MAP Monitor 699.000đ/tháng (chưa VAT; hoặc gói Agency 1.490.000đ/tháng cho 500 SKU), anh/chị có duyệt dùng thử ngay tháng này không?
```

### Mẫu 2 — Gửi Chủ Shop Bán Lẻ Công Nghệ / Phụ Kiện Vừa *(Gói A Quý/Năm hoặc Gói B)*
```text
Chào anh/chị [Tên], em thấy bên mình đang đẩy khá mạnh nhóm [tai nghe / loa bluetooth / phụ kiện / máy lọc không khí].

Tối 12/12 em xuất thử dữ liệu thật từ hệ thống theo dõi giá công khai ở CellphoneS, FPT Shop, TGDĐ và Tiki thì thấy mấy mã bán chạy nhảy giá và lệch nhau rất rõ: loa Marshall Emberton II CellphoneS bán 3tr59 trong khi FPT vẫn để 4tr99 (chênh 1tr400); Sony WH-1000XM5 CellphoneS hạ xuống 5tr99 thấp hơn FPT 500k; AirPods 5 ngày 12/12 CellphoneS cũng vừa hạ tiếp xuống 3tr49 còn TGDĐ giữ 3tr39; máy lọc Xiaomi 4 Compact lệch 3 chuỗi từ 1tr791 đến 1tr99 (em gửi kèm ảnh báo cáo 12/12 và file mẫu để anh/chị xem nhanh).

Hiện bên [Tên Shop] có nhân sự phải mở từng tab đi soi giá mấy chuỗi lớn mỗi ngày để chỉnh giá bán không ạ, hay bên mình đang theo dõi bằng cách nào?

Nếu bên em gửi file đối chiếu & cảnh báo biến động qua Telegram cho 30 SKU anh/chị chỉ định trên các chuỗi bán lẻ với Gói A 199.000đ/tháng (thu theo Quý 597.000đ hoặc Năm 1.990.000đ chưa VAT; hoặc Gói B 699.000đ/tháng cho 150 SKU + đối chiếu shop sàn), anh/chị có chốt chuyển khoản dùng thử ngay tuần này không?
```

### Mẫu 3 — Gửi KOC / Reviewer Công Nghệ & Gia Dụng *(Gói A Quý `597k` / Năm `1.99M`)*
```text
Chào [Tên], mình có theo dõi mấy clip review [tai nghe / loa / đồ gia dụng] của bạn.

Mình đang chạy hệ thống quét giá bán thật của CellphoneS, FPT Shop, TGDĐ và Tiki để bắt đúng nhịp hạ giá ngày đôi — ví dụ ngày 12/12 nó ghi nhận Marshall Emberton II ở CellphoneS 3tr59 rẻ hơn FPT 1tr400, Sony XM5 CellphoneS rớt 500k xuống 5tr99, AirPods 5 ngày 12/12 CellphoneS hạ tiếp xuống 3tr49 (TGDĐ 3tr39, Tiki 3tr34–3tr826), kèm dấu thời gian xác nhận +07 và URL gốc (gửi kèm ảnh báo cáo thật đây).

Bình thường trước khi lên clip hoặc gắn giỏ hàng, bạn tự mở tab check giá các chuỗi hay có sẵn dữ liệu lịch sử giá để chứng minh "giảm thật" theo Luật Quảng cáo 75/2025 chưa?

Nếu mỗi sáng hoặc mỗi khi có biến động giá >= 4%, mình bắn cảnh báo Telegram + ảnh/CSV chứng cứ có dấu thời gian cho 30 SKU bạn chọn với Gói A KOC Radar 199.000đ/tháng (thu Quý 597.000đ hoặc Năm 1.990.000đ tặng 2 tháng, chưa VAT), bạn có chốt chuyển khoản dùng thử ngay tuần này không?
```

---

## 5. Cổng Chấm Điểm & Mở Khóa Kỹ Thuật (`Stage-Gate` Đồng Bộ §2.6–§2.9)

Ghi nhận toàn bộ cuộc trao đổi vào `exports/phase_b/task7_b2b_crm_tracker.csv` (`>= 15` cuộc hỏi thật từ `25–30` leads):

- **Cổng Mở Khóa Kỹ Thuật Multi-Tenant (`GO` sang Pha 2.2 — sửa `db/schema.py`):**
  - Phải đạt **`>= 3` khách hàng Brand / Agency trả phí thật (`>= 699.000đ/tháng`/khách) HOẶC tổng doanh thu thực nhận `MRR >= 2.000.000đ/tháng` duy trì qua `2` tháng (chu kỳ thanh toán) liên tiếp**, đồng thời hoàn tất phương án pháp nhân `Công ty TNHH` / xuất `Hóa đơn GTGT` khi khách Brand/Agency yêu cầu.
  - *Kỷ luật bắt buộc:* Các đơn pilot Gói A (`199k/tháng`, thu Quý/Năm) tiếp tục giao thủ công bằng CSV/Telegram từ hệ thống single-tenant hiện tại, **không kích hoạt mở khóa code multi-tenant hay React dashboard/PayOS/Stripe**.
- **Cổng Chuyển Tiếp Tầng 3 (`GO` sau Pha 2.2 — tham chiếu §2.7):**
  - Đạt `>= 10` khách hàng B2B hoạt động (có `>= 3` khách Brand/Agency `>= 699k/tháng`) hoặc `MRR >= 5.000.000đ/tháng`, retention tháng 2 `>= 80%`, dữ liệu sạch `>= 90` ngày và `>= 2` khách yêu cầu JSON API/Webhook.
- **`PIVOT` (Điều chỉnh nguồn thu thập & giá):**
  - Nếu có `3–9` khách trả tiền nhưng `100%` đòi dữ liệu shop Shopee/TikTok mà phương án Chrome Extension on-browse opt-in của chính khách hàng không đáp ứng được -> tính lại mức giá `>= 990.000đ–1.490.000đ/tháng` để bù chi phí HTTP proxy có kiểm soát (`DataImpulse`); **tuyệt đối cấm** chạy Playwright đại trà cho gói `< 1.000.000đ/tháng`.
- **`KILL` (Dừng hướng Micro-SaaS B2B):**
  - Đã hoàn thành **`>= 15` cuộc trao đổi thật có gửi ảnh PNG & CSV `12/12` thật** mà thu về **`< 1` khách trả tiền** -> dừng vĩnh viễn hướng Micro-SaaS B2B tự phục vụ, giữ crawler phục vụ nội bộ hoặc dịch vụ đơn chiếc.

---

## 6. Quy Tắc Tuân Thủ Pháp Lý 2026 (`docs/dealtruth_vn_3tier_business_strategy.md` §2.8)

1. **Luật Quảng cáo sửa đổi `75/2025/QH15`:** Định vị sản phẩm B2B là **công cụ cung cấp dữ liệu tham chiếu giá thị trường & tài liệu chứng minh hợp pháp** cho quảng cáo so sánh và kiểm soát phá giá MAP; mọi báo cáo/ảnh phải giữ nguyên dấu thời gian `valid_from`, `last_confirmed_at` (`+07`) và URL nguồn công khai từ PostgreSQL `price_intervals`.
2. **Luật Bảo vệ Dữ liệu Cá nhân `91/2025/QH15` + NĐ `356/2025/NĐ-CP` + NĐ `330/2026/NĐ-CP`:**
   - **`0%` shopper PII:** Tuyệt đối không thu thập tên, SĐT, bình luận hay dữ liệu cá nhân của người mua cuối.
   - **Tách bạch `minimal-B2B-contact-PII`:** Thông tin liên hệ khách hàng B2B (`email công việc`, `Telegram chat_id` đi qua máy chủ Telegram ngoài VN) vẫn phải xin đồng ý rõ ràng trên `/chinh-sach` (Điều 20 chuyển dữ liệu xuyên biên giới); lưu trữ dữ liệu gốc tại VPS Việt Nam và cung cấp tùy chọn **Webhook nội địa** cho doanh nghiệp không muốn gửi cảnh báo qua Telegram.
3. **Luật TMĐT `122/2025/QH15` & Luật SHTT `131/2025/QH15`:** Giai đoạn Concierge thu tiền qua tư vấn + hợp đồng/chuyển khoản (không mở giỏ đặt hàng tự động trên web); chỉ trả metadata giá, biến động % và URL gốc về trang bán, không sao chép kho ảnh/mô tả bản quyền.
