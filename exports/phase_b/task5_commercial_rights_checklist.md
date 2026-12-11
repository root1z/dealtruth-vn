# Task 5 — Checklist Quyền Thương Mại, Giỏ Hàng TikTok & Kiểm Toán Giá 7 Ngày (`0đ`, 4–6h)

> Tài liệu thao tác thực địa cho [kế hoạch kiểm chứng 30 ngày](file:///home/quangkhanh/Sale_ecomm/docs/superpowers/plans/2026-12-11-dealtruth-vn-go-live-validation.md#L323-L352). Toàn bộ API/DB của bạn đã sẵn sàng ở local; các bước dưới đây cần tài khoản thật và định danh thật (eKYC / CCCD) của chính bạn.

---

## 1. Snapshot chiến dịch AccessTrade hiện tại (Đồng bộ `11/12/2026 12:51 +07`)

Kết quả gọi `POST /api/v1/affiliate/sync-campaigns` xác nhận đúng **7 chiến dịch đang ở trạng thái `successful`**:

| Chiến dịch (`merchant`) | Sàn / Nhóm | Lưu ý thực chiến |
|---|---|---|
| `cellphones_cps` | CellphoneS | **Được duyệt sẵn.** Có thể rải link ngay ở Task 6A (`utm_content=exp_tg_tech_d14`). |
| `tiktok_cps` | TikTok Shop (qua AccessTrade) | Chỉ là deeplink web qua AccessTrade — **không tự gắn được giỏ hàng vàng trong video TikTok**. |
| `shopeepay_cpr` | Ví ShopeePay (`OPP_05`) | Chỉ áp dụng cho người dùng mới định danh hợp lệ trên app chính thức. |
| `mbbank_cpa_android` | Ngân hàng số MB Bank (`OPP_05`) | Yêu cầu eKYC sinh trắc học & CCCD gắn chip chính chủ theo QĐ 2345/QĐ-NHNN. |
| `beapp_ios` / `beapp_android` | Ứng dụng Be (`OPP_05`) | Áp dụng cho user cài mới phát sinh chuyến đi/giao dịch thực tế. |
| `oneat_referral_firebase` | ACCESSTRADE Referral | Không dùng để đẩy kèo mua sắm cho người tiêu dùng. |

> **Cảnh báo cứng về 1.742 voucher đang có trong hệ thống (`/api/v1/vouchers`):** Hiện có **1.644 voucher Shopee** và **98 voucher Tiki**, nhưng cả Shopee lẫn Tiki đều **chưa được duyệt trong `affiliate_campaigns`**. Toàn bộ link `go.isclix.com` gắn theo các voucher Shopee này hiện ra **`0đ` hoa hồng** — không đăng bài kéo người dùng vào kho voucher Shopee trước khi bạn xong Bước 2 bên dưới.

---

## 2. Step 1 (Ngày 1–3, `< 15 phút`): Test mở giỏ hàng vàng TikTok Shop Creator (`NATIVE_CART_UNLOCKED`)

Mục tiêu duy nhất của bước này là biết tài khoản TikTok của bạn có gắn được giỏ hàng sản phẩm (Open Collaboration) vào video nháp hay không trước khi bỏ 6–8 tiếng quay dựng video ở Task 6B.

1. Mở ứng dụng **TikTok** trên điện thoại -> vào **Hồ sơ (Profile)** -> menu 3 gạch góc trên phải -> **TikTok Studio** -> tìm mục **TikTok Shop for Creator** (hoặc **Kiếm tiền cùng TikTok Shop**).
2. Kiểm tra điều kiện hiển thị trên tài khoản của bạn:
   - Nếu tài khoản `< 1.000` follower: kiểm tra xem app có cho bật Creator qua **liên kết tài khoản tiếp thị (Marketing Account)** hay **bắt buộc đủ 1.000 follower** / gắn Seller Center.
   - Nếu đã mở được sàn sản phẩm **Sàn sản phẩm (Product Marketplace / Open Collaboration)**: thêm thử **1 sản phẩm công nghệ/gia dụng có sẵn hoa hồng** (ví dụ tai nghe/chuột/loa hoặc gia dụng `150k–400k`) vào **Trưng bày (Showcase)**.
3. Quay hoặc tải **1 video nháp 15 giây**, bấm **Thêm liên kết (Add link)** -> **Sản phẩm (Product)** -> chọn món vừa thêm -> kiểm tra giỏ hàng vàng hiện ở màn hình xem trước (có thể lưu dưới dạng **Chỉ mình tôi / Nháp**, không nhất thiết đăng công khai).
4. Ghi lại kết quả nhị phân vào [task8_kpi_gate_tracker.csv](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/task8_kpi_gate_tracker.csv):
   - `NATIVE_CART_UNLOCKED = True`: Đủ điều kiện làm **Task 6B** (chỉ bắt đầu khi xong Bước 1 & 2, tối đa `< 1h/video`).
   - `NATIVE_CART_UNLOCKED = False`: **Dừng ngay Task 6B**, không lãng phí công làm video, dồn 100% lực sang Telegram **Task 6A** và B2B **Task 7**.

---

## 3. Step 2 (Ngày 1–7): Đăng ký Shopee Affiliate cá nhân (`affiliate.shopee.vn`)

Không chờ duyệt doanh nghiệp hay Shopee Open GraphQL API (`SHOPEE_AFF_APP_ID`), đăng ký trực tiếp luồng cá nhân/KOL để có link **`s.shopee.vn`** sinh hoa hồng thật ngay:

1. Truy cập `https://affiliate.shopee.vn/` và đăng nhập bằng tài khoản Shopee chính chủ của bạn.
2. Điền hồ sơ:
   - **Loại tài khoản:** Cá nhân (Individual).
   - **Liên kết kênh mạng xã hội:** `https://t.me/affconsole` (nhớ đổi tên kênh & ghim 2–3 bài review thật từ [task6a_telegram_deal_pack.md](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/task6a_telegram_deal_pack.md) **trước khi nộp đơn** để người duyệt vào xem thấy nội dung công nghệ/săn deal rõ ràng, không phải kênh trống).
   - **Lĩnh vực chính:** Điện tử & Công nghệ / Gia dụng.
3. Ngay sau khi được duyệt (`1–5 ngày`):
   - Vào mục **Hoa hồng XTRA (XTRA Commission)** lọc các món `150.000đ – 500.000đ` hoặc phụ kiện công nghệ chính hãng (Shopee Mall / Yêu thích+) có mức thưởng từ Seller **`8% – 25%`** (vì hoa hồng Shopee thường không XTRA bị chặn trần `40k–50k đ/đơn`).
   - Tạo link tay `s.shopee.vn` gắn `Sub_id1 = exp_tg_tech_d14` và chỉ thay thế dần các bài Shopee khi có link `s.shopee.vn` thật.

---

## 4. Step 3 (Ngày 9 — Dự kiến 15–16/12/2026): Kiểm toán biến động giá 7 ngày (`span_days >= 7.0`)

### Mốc nền hiện tại (`11/12/2026 12:51 +07`)

Dữ liệu thu thập thật từ worker (`price_intervals`, `source_type = worker_html`, **0 dữ liệu giả**):

| `sku_id` | Sản phẩm CellphoneS | `ticks` | `min_vnd` | `max_vnd` | `span_days` (tính tới 11/12) | Dự kiến đủ `>= 7.0` ngày |
|---:|---|---:|---:|---:|---:|---|
| `6` | Apple AirPods 5 (MKFW4) | `2` | `3.590.000đ` | `3.590.000đ` | `4.49` | `14/12/2026` |
| `12` | iPhone 18 Pro Max 256GB | `2` | `41.490.000đ` | `41.490.000đ` | `4.49` | `14/12/2026` |
| `50` | iPhone 16 Pro Max 256GB | `2` | `30.990.000đ` | `30.990.000đ` | `3.34` | `15/12/2026` |
| `51` | Samsung Galaxy S24 Ultra 256GB | `2` | `25.290.000đ` | `25.290.000đ` | `3.34` | `15/12/2026` |
| `52` | MacBook Air M3 13 inch 2024 | `2` | `18.990.000đ` | `18.990.000đ` | `3.34` | `15/12/2026` |
| `53` | Sony WH-1000XM5 | `3` | **`5.990.000đ`** | **`6.490.000đ`** | `3.34` | `15/12/2026` (**đã giảm -500k**) |
| `54` | Loa Marshall Emberton II | `2` | `3.590.000đ` | `3.590.000đ` | `3.34` | `15/12/2026` |
| `55` | Chuột Logitech MX Master 3S | `3` | `2.190.000đ` | `2.190.000đ` | `3.34` | `15/12/2026` |
| `56` | Xiaomi Air Purifier 4 Compact | `2` | `1.890.000đ` | `1.890.000đ` | `3.34` | `15/12/2026` |
| `57` | Loa JBL Go 4 | `2` | `970.000đ` | `970.000đ` | `3.34` | `15/12/2026` |

> Lưu ý vận hành local Docker: container `sale_ecomm-worker-1` chỉ chạy khi máy tính bật. Hãy để máy chạy liên tục hoặc gọi `POST http://127.0.0.1:8000/api/v1/worker/poll-now` sáng và tối mỗi ngày để không hụt nhịp quét cho tới mốc **15–16/12/2026**.

### Câu lệnh kiểm toán chạy vào Ngày 9 (`15–16/12/2026`)

```bash
docker compose -f /home/quangkhanh/Sale_ecomm/docker-compose.yml exec -T postgres psql -U dealtruth -d dealtruth -c "
SELECT s.id AS sku_id, l.title, COUNT(p.id) AS ticks,
       MIN(p.selling_price_vnd) AS min_vnd, MAX(p.selling_price_vnd) AS max_vnd,
       ROUND(EXTRACT(EPOCH FROM (MAX(p.last_confirmed_at) - MIN(p.valid_from))) / 86400.0, 2) AS span_days
FROM tracked_skus s
JOIN tracked_listings l ON l.id = s.listing_id
JOIN price_intervals p ON p.sku_id = s.id
WHERE l.platform = 'cellphones'
GROUP BY s.id, l.title
ORDER BY span_days DESC, s.id;
"
```

### Quy tắc quyết định sau khi chạy SQL
- **Giữ rổ công nghệ CellphoneS:** Nếu `10/10` SKU đạt `span_days >= 7.0` và có tối thiểu `2` SKU biến động rõ (`<= -4.0%`, ví dụ XM5 đã giảm `-7.70%`, hoặc chênh lệch liên sàn rõ nét như FPT Shop/TGDĐ vs CellphoneS).
- **Xoay rổ sản phẩm (`Pivot`):** Nếu ngoài Sony XM5 ra toàn bộ `9/10` SKU còn lại đứng giá `0%` suốt 7–10 ngày, giảm tỷ trọng flagship trên `15tr` và bổ sung mạnh các SKU phụ kiện/gia dụng/mỹ phẩm `150k–400k` có Shopee Xtra hoặc Flash Sale cuối tuần.
