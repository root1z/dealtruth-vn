# Task 6A & 6B — Bộ Bài Đăng Telegram `@affconsole`, Lịch Phân Phối Ngày 3–14 & Kịch Bản Video Ngắn

> Mọi link CellphoneS và `OPP_05` dưới đây được tạo từ `POST /api/v1/affiliate/convert` ngày `11/12/2026` với `experiment_group="exp_tg_tech_d14"` / `utm_content="exp_tg_tech_d14"` (dữ liệu thô tại [exp_tg_tech_d14_links.json](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/exp_tg_tech_d14_links.json)).
> Toàn bộ giá niêm yết và chênh lệch đối thủ trong tài liệu đã được kiểm tra lại trực tiếp ngày **`12/12/2026`** trên `GET /api/v1/watchlist` (`23` SKU thuộc 3 chuỗi bán lẻ công nghệ `CellphoneS`, `FPT Shop`, `Thế Giới Di Động`, với `22/23` SKU có đối chứng chéo) và trạng thái thực tế của kênh Telegram `@affconsole`.
>
> **Nguyên tắc vận hành bắt buộc:**
> 1. **Không dùng ảnh `broadcast_roundup_preview.png`** vì CellphoneS hiện có `0` mã trong `voucher_offers` (`GET /api/v1/vouchers` trả `total_active = 0`), nên khung giữa của ảnh tổng hợp bị trống. Hãy đính kèm đúng ảnh PNG từng sản phẩm trong [`cards/`](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/cards/) khi đăng Telegram.
> 2. **Không tự click vào link bên dưới** để giữ số liệu đo lường sạch (hiện mới có `5` click test nội bộ trên toàn DB; `exp_tg_tech_d14` đang giữ `0` click).
> 3. **Nguyên tắc trung thực giá liên chuỗi:** Tuyệt đối **không khuyên mua ở CellphoneS nếu FPT Shop hoặc Thế Giới Di Động đang rẻ hơn**. Với các SKU CellphoneS đang cao giá hơn (`Xiaomi Air Purifier 4 Compact`, `Galaxy S24 Ultra`, `iPhone 16 Pro Max 256GB`, `AirPods 5`), kênh báo thẳng giá rẻ nhất tại chuỗi đối thủ; các URL `shorten.asia` / `go.isclix.com` gốc vẫn được giữ nguyên đúng chuỗi để [rewrite_phase_b_links.py](file:///home/quangkhanh/Sale_ecomm/scripts/rewrite_phase_b_links.py) thay đồng bộ toàn bộ `13/13` link sang `/go/{click_code}` khi gắn domain cố định `PUBLIC_BASE_URL`.

---

## Phần 0 — Hiện Trạng Kênh Telegram `@affconsole` (Cập Nhật `12/12/2026`)

Kết quả kiểm tra trực tiếp qua Telegram Bot API (`getChat` & `getChatMemberCount`) ngày `12/12/2026`:
- **Tên kênh hiện tại:** `DealTruth Tech — Soi Giá Công Nghệ Thật` (`@affconsole`) — đã đổi xong từ tên cũ `AccessTrade`.
- **Số thành viên hiện tại:** **`2` thành viên** (admin + bot `@affconsole_bot`).
- **Tin nhắn đã ghim (`pinned_msg_id`):** **`msg_id=14`** (Bài giới thiệu cách dùng kênh & bot `@affconsole_bot`).
- **Số bài nội dung đã đăng LIVE:** **`6` bài** (`msg_id=16` đến `msg_id=21`).

### Bảng Trạng Thái Nội Dung Đã Lên Kênh (`12/12/2026`)

| `msg_id` | Loại bài trên `@affconsole` | Nội dung tóm tắt đã đăng live | Đối chiếu với Bộ Bài Phần 1 |
|---:|---|---|---|
| `14` | **Tin nhắn ghim (Pinned Intro)** | Giới thiệu quy tắc soi giá 3 chuỗi, lệnh `/congnghe`, `/tragop` trên `@affconsole_bot`, công bố affiliate minh bạch | Phần 0 (Mục Ghim đầu kênh) |
| `16` | **Deal Live #1** | Loa Marshall Emberton II: CellphoneS `3.590k` vs FPT Shop `4.990k` (rẻ hơn `1.400k`) | Bài #5 (`sku_id=54`) |
| `17` | **Deal Live #2** | Tai nghe Sony WH-1000XM5: CellphoneS `5.990k` vs FPT Shop `6.490k` (rẻ hơn `500k`) | Bài #1 (`sku_id=53`) |
| `18` | **Deal Live #3** | Chuột Logitech MX Master 3S: CellphoneS `2.190k` vs FPT Shop `2.290k` (rẻ hơn `100k`) | Bài #2 (`sku_id=55`) |
| `19` | **Deal Live #4** | Loa JBL Go 4: CellphoneS `970k` vs FPT Shop `1.070k` (rẻ hơn `100k`) | Bài #4 (`sku_id=57`) |
| `20` | **Cảnh báo trung thực Live #5** | Soi thẳng các mã đối thủ rẻ hơn: S24 Ultra (`23.450k` FPT vs `25.290k` CPS), iPhone 16 Pro Max (`29.990k` FPT vs `30.990k` CPS), Xiaomi Air Purifier 4 Compact (`1.791k` TGDĐ < `1.890k` CPS < `1.990k` FPT) | Bài #3, Bài #7, Bài #8 |
| `21` | **Thanh toán `OPP_05` Live #6** | Gộp hướng dẫn tối ưu thanh toán Ví ShopeePay + Tài khoản số MB Bank (VietQR) | Bài #9 & Bài #10 |

### Checklist Dọn Kênh & Ghim Tin (`Đã hoàn tất` vs `Chờ làm`)
- [x] Đổi tên kênh sang **`DealTruth Tech — Soi Giá Công Nghệ Thật`**.
- [x] Cập nhật Bio kênh và ghim tin nhắn đầu kênh (`msg_id=14`).
- [x] Đăng 6 bài nền tảng đầu tiên (`msg_id=16..21`) ngày `12/12/2026`.
- [ ] Kéo `30–50+` thành viên thật từ 6 bài thảo luận Facebook Group / Threads (Phần 2B).
- [ ] Đăng tiếp **Bài #6 (MacBook Air M3 + `OPP_05`)**, **Bài #11 (`beapp_ios`)**, **Bài #12 (`beapp_android`)** và các nhịp re-check giá Ngày 3–14 (Phần 2A).
- [ ] Khi lên VPS có `PUBLIC_BASE_URL` cố định, chạy `python3 scripts/rewrite_phase_b_links.py --base-url https://<domain>` để chuyển toàn bộ `13` link sang `/go/{click_code}` trước khi đẩy lưu lượng lớn.

> **Bản sao Tin nhắn Ghim (`msg_id=14` — ĐÃ GHIM):**
> **Cách dùng kênh & bot @affconsole_bot:**
> - Mỗi kèo đăng trên kênh đều đối chiếu trực tiếp giá niêm yết công khai giữa CellphoneS, FPT Shop và Thế Giới Di Động (không đẩy kèo ảo).
> - Gõ `/congnghe` với @affconsole_bot để xem top kèo công nghệ đang rẻ hơn đối thủ.
> - Gõ `/tragop 18tr9` (hoặc số tiền bất kỳ) để tính nhanh chênh lệch giữa trả QR ví, quẹt thẻ hoàn tiền và trả góp 0% (thường mất 2.5% phí chuyển đổi).
> - Minh bạch: Một số đường link mua hàng trên kênh là liên kết tiếp thị liên kết (affiliate), bạn không mất thêm chi phí nào khi bấm mua.

---

## Phần 1 — 12 Bài Đăng Telegram Cho `@affconsole` (Đã Cập Nhật Giá Live `12/12/2026`)

### Nhóm A: 8 Mã Công Nghệ Chính Hãng (`CellphoneS` vs `FPT Shop` / `TGDĐ` — `utm_content=exp_tg_tech_d14`)

> Mẹo đăng link dài (`go.isclix.com`) ở Bài #6, #11, #12: Trong Telegram Desktop/Mobile, bôi đen chữ CTA -> `Ctrl+K` (Create Link) rồi dán link `go.isclix.com` vào để bài gọn gàng.

#### Bài #1 — Sony WH-1000XM5 `[ĐÃ ĐĂNG LIVE — msg_id=17 (12/12/2026)]`
- **Ảnh đính kèm:** [sku_53_sony-wh-1000xm5.png](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/cards/sku_53_sony-wh-1000xm5.png)
- **Kiểm tra giá live `12/12/2026`:** CellphoneS `5.990.000đ` (`sku_id=53`, `clean_observed_days=3`, giá cũ `6.490.000đ`, gốc tham chiếu `7.990.000đ`) < FPT Shop `6.490.000đ` (`sku_id=58`). CellphoneS rẻ hơn **`500.000đ`** -> Hợp lệ đẩy link CellphoneS.
- **Nội dung copy-paste:**
```text
Sony WH-1000XM5 tại CellphoneS đang ở mức 5.990.000đ (so với 6.490.000đ hôm 07/12)

Kiểm tra chéo ngày 12/12:
• CellphoneS: 5.990.000đ (giảm thật 500.000đ so với mốc 6.490.000đ trước đó)
• FPT Shop: đang giữ 6.490.000đ (đắt hơn 500.000đ)

Mẹo thanh toán tối ưu thêm:
• Quẹt thẻ tín dụng hoàn 3%: còn khoảng 5.820.000đ (tiết kiệm thêm ~180.000đ nếu tất toán đúng hạn).
• Tránh chọn trả góp 0% 6 tháng có phí chuyển đổi 2.5%: tổng chi sẽ đội lên ~6.140.000đ.

Xem máy trên CellphoneS: https://shorten.asia/WfXaNUXn
(Liên kết có gắn affiliate; giá thay đổi theo tồn kho từng khu vực)
```

#### Bài #2 — Chuột Logitech MX Master 3S `[ĐÃ ĐĂNG LIVE — msg_id=18 (12/12/2026)]`
- **Ảnh đính kèm:** [sku_55_logitech-mx-master-3s.png](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/cards/sku_55_logitech-mx-master-3s.png)
- **Kiểm tra giá live `12/12/2026`:** CellphoneS `2.190.000đ` (`sku_id=55`) < FPT Shop `2.290.000đ` (`sku_id=59`). CellphoneS rẻ hơn **`100.000đ`** -> Hợp lệ đẩy link CellphoneS.
- **Nội dung copy-paste:**
```text
Chuột Logitech MX Master 3S chính hãng: CellphoneS 2.190.000đ (rẻ hơn FPT Shop 100.000đ)

Đối chiếu giá niêm yết 12/12:
• CellphoneS: 2.190.000đ (giá gốc tham chiếu 2.990.000đ)
• FPT Shop: 2.290.000đ

Phân khúc ~2 triệu này thanh toán thẳng bằng QR ví/ngân hàng số (áp mã QR ~40k–50k nếu còn suất) thường lợi hơn trả góp do không tốn phí chuyển đổi kỳ hạn.

Link sản phẩm CellphoneS: https://shorten.asia/zCU8wDtg
```

#### Bài #3 — Máy lọc không khí Xiaomi Air Purifier 4 Compact `[ĐÃ GỘP CẢNH BÁO TRUNG THỰC — msg_id=20 (12/12/2026) | ĐÃ SỬA GIÁ]`
- **Ảnh đính kèm:** [sku_56_xiaomi-air-purifier-4-compact.png](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/cards/sku_56_xiaomi-air-purifier-4-compact.png)
- **Kiểm tra giá live `12/12/2026`:** Thế Giới Di Động `1.791.000đ` (`sku_id=96`) < CellphoneS `1.890.000đ` (`sku_id=56`) < FPT Shop `1.990.000đ` (`sku_id=60`).
- **Quy tắc chống sai lệch:** TGDĐ rẻ hơn CellphoneS `99.000đ` và FPT Shop `199.000đ`. **Tuyệt đối không khuyến nghị chốt đơn ở CellphoneS.** URL `go.isclix.com` phía dưới giữ nguyên chuỗi để giữ đồng bộ `13/13` link cho `scripts/rewrite_phase_b_links.py` và chỉ ghi chú là link đối chiếu giá CellphoneS.
- **Nội dung copy-paste:**
```text
Cập nhật giá Máy lọc không khí Xiaomi Air Purifier 4 Compact (BHR5860EU 27W) ngày 12/12: TGDĐ đang rẻ nhất

Đối chiếu trực tiếp 3 chuỗi lớn:
• Thế Giới Di Động: 1.791.000đ (rẻ nhất hôm nay, thấp hơn CellphoneS 99.000đ)
• CellphoneS: 1.890.000đ
• FPT Shop: 1.990.000đ
(Lưu ý khi tìm trên mạng cẩn thận nhầm sang lõi lọc thay thế giá ~599k; mã nguyên máy là BHR5860EU 27W).

Phòng ngủ nhỏ 16–27m² dùng con này khá êm. Hôm nay ai chốt mua nên ưu tiên ghé Thế Giới Di Động lấy mốc 1.791.000đ cho lợi túi tiền nhất (chưa cần mua qua CellphoneS khi giá vẫn cao hơn 99k).

Link đối chiếu giá niêm yết tại CellphoneS (chỉ dùng để so giá, KHÔNG khuyến nghị chốt khi TGDĐ đang 1.791k):
https://go.isclix.com/deep_link/5072843838151560533/6259155740535091857?url=https%3A%2F%2Fcellphones.com.vn%2Fmay-loc-khong-khi-xiaomi-air-purifier-4-compact.html&utm_source=dealtruth&utm_medium=telegram&utm_campaign=exp_tg_tech_d14&utm_content=exp_tg_tech_d14
```

#### Bài #4 — Loa Bluetooth JBL Go 4 `[ĐÃ ĐĂNG LIVE — msg_id=19 (12/12/2026)]`
- **Ảnh đính kèm:** [sku_57_jbl-go-4.png](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/cards/sku_57_jbl-go-4.png)
- **Kiểm tra giá live `12/12/2026`:** CellphoneS `970.000đ` (`sku_id=57`) < FPT Shop `1.070.000đ` (`sku_id=61`). CellphoneS rẻ hơn **`100.000đ`** -> Hợp lệ đẩy link CellphoneS.
- **Nội dung copy-paste:**
```text
Loa JBL Go 4 chính hãng: 970.000đ tại CellphoneS (thấp hơn FPT Shop 100.000đ)

• CellphoneS: 970.000đ
• FPT Shop: 1.070.000đ

Ở tầm giá ~1 triệu, trả thẳng qua ví điện tử hoặc QR ngân hàng (nếu có mã giảm 40k–50k cho đơn đầu/khuyến mãi QR) đưa thực trả xuống khoảng 920.000đ; không nên chọn trả góp vì phí chuyển đổi ăn gần hết phần chênh.

Xem JBL Go 4 tại CellphoneS: https://shorten.asia/WeP6pJc1
```

#### Bài #5 — Loa Bluetooth Marshall Emberton II `[ĐÃ ĐĂNG LIVE — msg_id=16 (12/12/2026)]`
- **Ảnh đính kèm:** [sku_54_marshall-emberton-ii.png](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/cards/sku_54_marshall-emberton-ii.png)
- **Kiểm tra giá live `12/12/2026`:** CellphoneS `3.590.000đ` (`sku_id=54`, gốc `4.990.000đ`) < FPT Shop `4.990.000đ` (`sku_id=95`, gốc `5.290.000đ`). CellphoneS rẻ hơn FPT Shop tới **`1.400.000đ`** -> Kèo lệch giá mạnh nhất tuần.
- **Nội dung copy-paste:**
```text
Loa Marshall Emberton II hàng chính hãng ASH tại CellphoneS: 3.590.000đ (rẻ hơn FPT Shop 1.400.000đ)

Kiểm tra chéo ngày 12/12:
• CellphoneS: 3.590.000đ (giá gốc tham chiếu 4.990.000đ)
• FPT Shop: đang bán 4.990.000đ (cao hơn 1.400.000đ)

Với dòng Marshall hay có hàng dựng hoặc xách tay trôi nổi trên chợ mạng, mua chuỗi ủy quyền vẫn chắc khâu bảo hành hơn. Dùng thẻ tín dụng hoàn tiền ~3% tiết kiệm được thêm khoảng 107.000đ nếu trả đủ đúng hạn.

Kiểm tra tồn kho tại CellphoneS: https://shorten.asia/e3Ad2zgN
```

#### Bài #6 — MacBook Air M3 13 inch 2024 (8GB/256GB) + Bảng tính trả góp `OPP_05` `[CHỜ ĐĂNG — LỊCH DAY 3 (13/12/2026)]`
- **Ảnh đính kèm:** [sku_52_apple-macbook-air-m3-13-2024.png](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/cards/sku_52_apple-macbook-air-m3-13-2024.png)
- **Kiểm tra giá live `12/12/2026`:** CellphoneS `18.990.000đ` (`sku_id=52`, gốc `27.990.000đ`, hiện `peer_count=0` trên watchlist nội bộ nên cần nhắc người mua đối chiếu thêm giá tại FPT Shop/TGDĐ trước khi xuống tiền).
- **Nội dung copy-paste:**
```text
MacBook Air M3 13 inch (8GB/256GB) chính hãng VN/A đang ở mốc 18.990.000đ tại CellphoneS

Lưu ý minh bạch: Mã này hệ thống mới bắt được niêm yết tại CellphoneS (chưa có dữ liệu đối chứng tự động từ FPT Shop/TGDĐ trong ngày 12/12), anh em nhớ mở thêm tab chuỗi khác kiểm tra giá niêm yết trước khi quẹt thẻ.

Với hóa đơn ~19 triệu, cách thanh toán tạo ra chênh lệch tiền túi tới 775.000đ:
1. Quẹt thẻ tín dụng hoàn tiền (3%, trần ~300k): thực chi còn ~18.690.000đ (lợi nhất nếu thanh toán hết cuối kỳ).
2. Trả thẳng Ví / QR: giảm trực tiếp được khoảng 50.000đ còn ~18.940.000đ.
3. Trả góp "0% lãi suất" 6 tháng nhưng thu phí chuyển đổi 2.5%: thực chi đội lên ~19.465.000đ (mỗi tháng trả ~3,24 triệu, tốn thêm ~475.000đ tiền phí).

Ai sắp mua máy mới nhớ hỏi kỹ bảng phí chuyển đổi trả góp của ngân hàng trước khi cà thẻ.

Xem giá tại CellphoneS (gắn link vào chữ "Xem giá MacBook Air M3"):
https://go.isclix.com/deep_link/5072843838151560533/6259155740535091857?url=https%3A%2F%2Fcellphones.com.vn%2Fmacbook-air-m3-13-inch-2024.html&utm_source=dealtruth&utm_medium=telegram&utm_campaign=exp_tg_tech_d14&utm_content=exp_tg_tech_d14
```

#### Bài #7 — Samsung Galaxy S24 Ultra 256GB `[ĐÃ GỘP CẢNH BÁO TRUNG THỰC — msg_id=20 (12/12/2026) | ĐÃ SỬA GIÁ]`
- **Ảnh đính kèm:** [sku_51_samsung-galaxy-s24-ultra-256gb.png](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/cards/sku_51_samsung-galaxy-s24-ultra-256gb.png)
- **Kiểm tra giá live `12/12/2026`:** FPT Shop `23.450.000đ` (`sku_id=94`, gốc `29.450.000đ`) < CellphoneS `25.290.000đ` (`sku_id=51`, gốc `29.450.000đ`).
- **Quy tắc chống sai lệch:** FPT Shop rẻ hơn CellphoneS tới **`1.840.000đ`**! **Tuyệt đối không khuyến nghị mua tại CellphoneS.** Giữ nguyên `short_link` (`LrZZo7YZz`) bên dưới làm link đối chiếu giá CellphoneS.
- **Nội dung copy-paste:**
```text
Cảnh báo chênh giá Samsung Galaxy S24 Ultra 256GB ngày 12/12: FPT Shop rẻ hơn CellphoneS tới 1.840.000đ

Đối chiếu giá trực tiếp 2 chuỗi:
• FPT Shop: 23.450.000đ (giá gốc tham chiếu 29.450.000đ)
• CellphoneS: 25.290.000đ (đắt hơn FPT Shop 1.840.000đ)

Nguyên tắc của kênh: nơi nào rẻ hơn thì báo thẳng nơi đó. Ai cần mua S24 Ultra hôm nay cứ ghé FPT Shop lấy mốc 23.450.000đ cho lợi, chưa nên chốt bên CellphoneS khi giá chưa hạ nhịp theo. Lưu ý thêm nếu định trả góp 0% 6 tháng có phí chuyển đổi 2.5%, hóa đơn ~23,45tr sẽ đội thêm ~586.000đ tiền phí.

Link đối chiếu bảng giá CellphoneS (KHÔNG khuyến nghị chốt đơn khi FPT Shop vẫn giữ 23.450k): https://shorten.asia/Qdq4yvBx
```

#### Bài #8 — Bộ đôi Apple: iPhone 16 Pro Max 256GB & AirPods 5 `[ĐÃ GỘP CẢNH BÁO TRUNG THỰC — msg_id=20 (12/12/2026) | ĐÃ SỬA GIÁ]`
- **Ảnh đính kèm:** [sku_50_apple-iphone-16-pro-max-256gb.png](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/cards/sku_50_apple-iphone-16-pro-max-256gb.png) (hoặc [sku_6_apple-airpods-5.png](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/cards/sku_6_apple-airpods-5.png))
- **Kiểm tra giá live `12/12/2026`:**
  - `iPhone 16 Pro Max 256GB`: FPT Shop `29.990.000đ` (`sku_id=93`) < CellphoneS `30.990.000đ` (`sku_id=50`). FPT Shop rẻ hơn **`1.000.000đ`** -> Không khuyến nghị CellphoneS.
  - `AirPods 5 (MKFW4)`: Tiki Trading `3.340.000đ` (`sku_id=42`; bản khác `3.826.000đ` ở `sku_id=8`) & Thế Giới Di Động `3.390.000đ` (`sku_id=5`) < CellphoneS `3.490.000đ` (`sku_id=6`, mới giảm `100k` từ `3.590k` hôm `11/12`) < FPT Shop `3.799.000đ` (`sku_id=7`). TGDĐ rẻ hơn CellphoneS `100k` và FPT Shop `409k` -> Khuyên chọn TGDĐ (`3.390k`) hoặc check Tiki Trading (`3.340k`).
- **Nội dung copy-paste:**
```text
Soi giá Apple ngày 12/12: giữ nguyên tắc nơi nào rẻ hơn thì báo thẳng nơi đó

1) iPhone 16 Pro Max 256GB:
   • FPT Shop: 29.990.000đ (rẻ hơn CellphoneS 1.000.000đ)
   • CellphoneS: 30.990.000đ (chưa nên chốt tại đây khi FPT Shop đang 29.990k)
   • Mẹo thanh toán trên hóa đơn ~30 triệu: thẻ hoàn tiền (trần 300k) kéo về ~29.690k; trả góp 0% dính phí chuyển đổi 2.5% sẽ tốn thêm ~750k–775k.
   • Link đối chiếu giá CellphoneS (KHÔNG khuyến nghị chốt khi FPT 29.990k): https://shorten.asia/HCu149j2

2) Apple AirPods 5 (bản sạc dây MKFW4):
   • Thế Giới Di Động: 3.390.000đ (rẻ nhất trong 3 chuỗi bán lẻ lớn)
   • Tiki Trading: 3.340.000đ–3.826.000đ (tùy phiên/gian hàng)
   • CellphoneS: vừa giảm từ 3.590.000đ xuống 3.490.000đ (-100k), nhưng vẫn đắt hơn TGDĐ 100.000đ: https://go.isclix.com/deep_link/5072843838151560533/6259155740535091857?url=https%3A%2F%2Fcellphones.com.vn%2Fapple-airpods-5.html&utm_source=dealtruth&utm_medium=telegram&utm_campaign=exp_tg_tech_d14&utm_content=exp_tg_tech_d14
   • FPT Shop: 3.799.000đ (đắt hơn TGDĐ 409k)
Ai săn AirPods 5 hôm nay cứ ghé TGDĐ lấy giá 3.390k (hoặc check Tiki Trading 3.340k) cho lợi nhất; kênh không đẩy link khi đối thủ vẫn rẻ hơn.
```

> *(Ghi chú kiểm toán: `sku_id=12` iPhone 18 Pro Max tại CellphoneS vẫn giữ `41.490.000đ` so với FPT Shop `sku_id=13` `40.990.000đ` — đắt hơn `500.000đ`, nên tiếp tục giữ làm bằng chứng cho bài cảnh báo/B2B, không đẩy link chốt đơn.)*

---

### Nhóm B: 4 Bài Tối Ưu Thanh Toán `OPP_05` (Tuân thủ NHNN — Luồng `exp_opp05_finance`)

#### Bài #9 — Ví ShopeePay (`shopeepay_cpr`) `[ĐÃ ĐĂNG LIVE (gộp) — msg_id=21 (12/12/2026)]`
```text
Mẹo tiết kiệm thêm 20k–50k khi chốt đồ công nghệ tầm 1–2 triệu (JBL Go 4, chuột, máy lọc không khí)

Thay vì trả tiền mặt hay thẻ thường, nếu bạn chưa từng kích hoạt Ví ShopeePay chính chủ, bước liên kết ví mới và định danh hợp lệ thường kèm gói mã thanh toán QR/Sàn ~40.000đ.

Đăng ký / xem điều kiện áp dụng chính thức trên ứng dụng:
https://go.isclix.com/deep_link/5072843838151560533/7073874095910363548?url=https%3A%2F%2Fmotaikhoanspp.caiapp.online&utm_source=dealtruth&utm_medium=opp05_calculator&utm_campaign=exp_opp05_finance&utm_content=exp_opp05_finance

Lưu ý: Chỉ áp dụng cho người dùng mới thực hiện định danh hợp lệ trên app chính thức ShopeePay.
```

#### Bài #10 — Tài khoản số MB Bank (`mbbank_cpa_android`) `[ĐÃ ĐĂNG LIVE (gộp) — msg_id=21 (12/12/2026)]`
```text
Mở tài khoản số VietQR để nhận ưu đãi thanh toán ~50.000đ tại quầy CellphoneS / FPT Shop

Với anh em hay mua đồ tại quầy CellphoneS hoặc săn voucher chuyển khoản VietQR, tài khoản số MB Bank giúp thanh toán QR miễn phí và tiện theo dõi hạn mức thẻ/trả góp khi cần.

Mở tài khoản chính chủ qua liên kết giới thiệu:
https://go.isclix.com/deep_link/5072843838151560533/5325601808419035241?url=https%3A%2F%2Fmobile.mbbank.com.vn%2Freferral%2Findex.html&utm_source=dealtruth&utm_medium=opp05_calculator&utm_campaign=exp_opp05_finance&utm_content=exp_opp05_finance

Lưu ý tuân thủ: Bắt buộc eKYC sinh trắc học và CCCD gắn chip chính chủ theo Quyết định 2345/QĐ-NHNN và Thông tư 17/2024/TT-NHNN.
```

#### Bài #11 — Ứng dụng Be cho iOS (`beapp_ios`) `[CHỜ ĐĂNG — LỊCH DAY 4–5 (14–15/12/2026) | Tham chiếu CPA ~51k]`
> *Ghi chú vận hành:* Trần CPA tham chiếu chiến dịch Be là tới **`51.000đ`/đơn** cài mới phát sinh chuyến đi/giao dịch thực (xác nhận lại mức chi trả 2026 trên `pub2.accesstrade.vn` trước khi đẩy rộng). Nội dung cho người dùng dưới đây chỉ nêu đúng mức ưu đãi người dùng (`~30.000đ`).
```text
Đặt giao hàng nhanh đồ công nghệ / đi lại nội thành (dành cho iPhone / iOS)

Nếu bạn cần giao nhanh phụ kiện hoặc di chuyển ra cửa hàng nhận máy và chưa từng đăng ký Be trên iOS, gói tài khoản mới có ưu đãi chuyến đi hoặc thanh toán thẻ Cake by VPBank trị giá ~30.000đ.

Tải Be bản iOS qua App Store chính thức:
https://go.isclix.com/deep_link/5072843838151560533/5362024590309119355?url=https%3A%2F%2Fapp.appsflyer.com%2Fid1440565902&utm_source=dealtruth&utm_medium=opp05_calculator&utm_campaign=exp_opp05_finance&utm_content=exp_opp05_finance

Điều kiện: Chỉ ghi nhận cho người dùng iOS đăng ký mới và phát sinh chuyến đi hoặc giao dịch thực tế.
```

#### Bài #12 — Ứng dụng Be cho Android (`beapp_android`) `[CHỜ ĐĂNG — LỊCH DAY 4–5 (14–15/12/2026) | Tham chiếu CPA ~51k]`
> *Ghi chú vận hành:* Trần CPA tham chiếu chiến dịch Be là tới **`51.000đ`/đơn** cài mới phát sinh chuyến đi/giao dịch thực (xác nhận lại mức chi trả 2026 trên `pub2.accesstrade.vn`).
```text
Anh em dùng Android chưa cài Be trước đây: nhận ưu đãi mở mới ~30.000đ khi đi lấy hàng hoặc đặt ship nội thành

Phù hợp lúc chạy ra store nhận máy kiểm tra trực tiếp tại quầy hoặc cần ship gấp phụ kiện trong ngày, có thể ghép thanh toán không tiền mặt trên Cake by VPBank.

Tải Be bản Android trên Google Play:
https://go.isclix.com/deep_link/5072843838151560533/5361976485182557291?url=https%3A%2F%2Fplay.google.com%2Fstore%2Fapps%2Fdetails%3Fid%3Dxyz.be.customer&utm_source=dealtruth&utm_medium=opp05_calculator&utm_campaign=exp_opp05_finance&utm_content=exp_opp05_finance

Điều kiện: Dành cho tài khoản Android đăng ký mới và có phát sinh chuyến đi hoặc giao dịch thực tế.
```

---

## Phần 2 — Lịch Đăng Bài & Phân Phối Hữu Cơ Ngày 3 → Ngày 14 (`13/12 – 25/12/2026`)

> **Mục tiêu 14 ngày (`task8_kpi_gate_tracker.csv`):** Đưa `@affconsole` từ `2` thành viên (`12/12`) lên `>= 50` thành viên thật, thu thập tối thiểu `>= 100` clean clicks sớm (hướng tới `200–300` unique non-bot clicks trên AccessTrade `utm_content=exp_tg_tech_d14` / `exp_opp05_finance`), có `>= 1` đơn duyệt AccessTrade (`>= 5` đơn Pending trên Track 2A), `0` self-click, `0` link affiliate trần trong bài Facebook/Threads.

### 2A. Lịch Đăng Telegram `@affconsole` (Day 3 → Day 14)

| Ngày | Mốc chiến dịch | Bài Telegram & Hành động cụ thể | Ảnh / Công cụ dùng | Mục tiêu kiểm chứng |
|---|---|---|---|---|
| **Day 3 (`13/12`)** | Nối tiếp 6 bài live `msg_id=16..21` | Đăng **Bài #6 (MacBook Air M3 `18.990k` + toán trả góp `OPP_05` chênh `775k`)**. Mở `pub2.accesstrade.vn` kiểm tra mức chi trả 2026 thật của `cellphones_cps`, `beapp_ios/android` (tham chiếu `51k` CPA), `shopeepay_cpr`, `mbbank_cpa_android`. | `sku_52_apple-macbook-air-m3-13-2024.png` + Link Bài #6 | Kích hoạt nhóm mua laptop + kiểm định payout thật để hiệu chỉnh Base EPC |
| **Day 4 (`14/12`)** | Mở phễu `OPP_05` siêu ứng dụng | Đăng **Bài #11 (`beapp_ios`, tham chiếu `51k` CPA)** và **Bài #12 (`beapp_android`, tham chiếu `51k` CPA)** gộp bối cảnh đi lấy máy tại quầy / ship phụ kiện nhanh nội thành. Ghim bình luận hướng dẫn chọn đúng bản iOS/Android. | Link Bài #11 & Bài #12 (ẩn CTA bằng `Ctrl+K` hoặc nút gọn) | Đo tỷ lệ bấm chéo `OPP_05` (`CTR_fin`) ngoài nhóm ví/ngân hàng |
| **Day 5 (`15/12`)** | Nuôi phân phối hữu cơ Đợt 1 | Chưa đăng kèo mới dồn dập; đăng **Hook #1 (FB Săn Deal — Sony XM5 & Marshall)** và **Hook #2 (FB Setup — MX Master 3S & JBL Go 4)**, trả lời bình luận bằng bảng giá thực trước khi nhắc tên `@affconsole`. | Phần 2B (Hook #1, #2) | Kéo `15–25` thành viên thật đầu tiên từ group công nghệ |
| **Day 6 (`16/12` — D9 Audit)** | **Kiểm toán Giá 7 Ngày & Mid-Week Re-Check #1** | Chạy câu lệnh SQL kiểm toán `span_days >= 7.0` (`task5_commercial_rights_checklist.md`). Quét lại giá `23` SKU giữa tuần và đăng bản tin **Mid-Week Price Re-Check #1** lên `@affconsole`: báo rõ mã nào giữ mốc rẻ (Marshall, XM5, JBL Go 4, MX Master 3S) và mã nào FPT/TGDĐ vẫn rẻ hơn (S24 Ultra, iPhone 16 Pro Max, Xiaomi 4 Compact, AirPods 5) — **chỉ dẫn link `Bài #1/#2/#4/#5` khi CellphoneS vẫn rẻ nhất**. | SQL `price_intervals` + `/api/v1/watchlist` | Xác nhận `>= 2` biến động thật `<= -4%` hoặc giữ nguyên tắc không đẩy link đắt |
| **Day 7–8 (`17–18/12`)** | Tối ưu kèo chuyển đổi nhanh & Phân phối Đợt 2 | Đăng **Hook #3 (FB Apple — Phí ẩn trả góp `0%`)** và **Hook #6 (Threads — Bot `/tragop`)**. Trên Telegram, đẩy bài **Combo Tiết Kiệm Phụ Kiện < 3.6tr** (nhắc lại Marshall `3.590k` vs FPT `4.990k` và JBL Go 4 `970k` vs FPT `1.070k` + thẻ hoàn tiền / ShopeePay `msg_id=21`). Nếu `affiliate.shopee.vn` cá nhân (`s.shopee.vn`) đã duyệt, thêm `1–2` món gia dụng/phụ kiện Xtra `150k–400k`. | Ref `Bài #4`, `Bài #5`, `Bài #9` (+ `s.shopee.vn` nếu duyệt) | Đạt mốc `>= 35–40` thành viên & kiểm tra cụm click đầu tiên |
| **Day 9–10 (`19–20/12`)** | Phân phối Đợt 3 (Cảnh báo lệch giá chuỗi) | Đăng **Hook #4 (FB Gia dụng — Xiaomi 4 Compact & AirPods 5)** và **Hook #5 (Threads — Soi lệch giá 3 chuỗi)**. Phản hồi bình luận nhờ tra giá bằng dữ liệu live từ `/api/v1/watchlist`. | Phần 2B (Hook #4, #5) | Kéo thêm `15–20` thành viên quan tâm hàng chính hãng đa chuỗi |
| **Day 11–12 (`21–22/12`)** | **Mid-Week / Weekend Price Re-Check #2** | Quét lại bảng giá cuối tuần trên `CellphoneS`, `FPT Shop`, `TGDĐ` (kiểm tra riêng xem CellphoneS có hạ giá S24 Ultra, iPhone 16 Pro Max, Xiaomi 4 Compact hay AirPods 5 để vượt đối thủ chưa). Đăng bản tin cập nhật thẳng thắn kết quả kiểm tra chéo và nhắc lệnh `/congnghe`, `/tragop` trên `@affconsole_bot`. | `/api/v1/watchlist` + `@affconsole_bot` | Giữ tần suất `2–3` ngày/nhịp kiểm chứng thật, tránh spam làm tụt tương tác |
| **Day 13–14 (`23–25/12` — D14 Gate)** | **Tổng kết Tuần 2 & Chấm Cổng D14** | Đăng bài **Tổng kết soi giá thật 14 ngày (`12–25/12`)**: liệt kê top kèo chênh thật, những kèo kênh tự đứng ngoài vì đối thủ rẻ hơn, và bài học trả góp `OPP_05`. Đối soát số thành viên `@affconsole`, click sạch & đơn Pending/Approved trên AccessTrade (`utm_content=exp_tg_tech_d14`) vào `task8_kpi_gate_tracker.csv`. | AccessTrade Dashboard + `getChatMemberCount` | Chấm cổng D14 (`>= 50` mem, `>= 100` clean clicks, `EPC >= 1,500 VND` / sàn `400đ`, `>= 1` đơn duyệt) |

---

### 2B. 6 Bài Thảo Luận Facebook Group & Threads (`0` Link Affiliate Trong Bài Gốc)

> **Quy tắc phân phối hữu cơ:** Bài gắn link ngoài trực tiếp trên Facebook bị bóp xuống `~0.20%` reach và dễ bị quản trị viên group xóa bài. Chỉ đăng số liệu đối chiếu thật và câu hỏi mở. Trả lời đầy đủ cho người bình luận trước; **chỉ khi có người hỏi xin bảng theo dõi hoặc công cụ tính trả góp mới nhắc tới `@affconsole` / `@affconsole_bot` ở phần bình luận**.

1. **Facebook Group Săn Deal / Công Nghệ — Chủ đề Sony WH-1000XM5 & Marshall Emberton II:**
   > Mấy hôm nay để ý giá tai nghe với loa chính hãng ở mấy chuỗi lớn thấy lệch nhau khá rõ chứ không đồng đều như mọi người hay nghĩ. Con Sony WH-1000XM5 bên CellphoneS đang để 5.990k (hồi đầu tuần 6.490k), còn bên FPT Shop vẫn neo 6.490k, tính ra chênh đúng 500k. Đáng chú ý nhất là con Marshall Emberton II: CellphoneS bán 3.590k trong khi FPT Shop vẫn đang niêm yết 4.990k, lệch tới 1.400k cho cùng hàng chính hãng ASH. Mình đang cho script chạy quét giá mấy món đồ công nghệ theo ngày để xem món nào giảm thật, món nào đứng yên. Anh em đang canh mẫu tai nghe hay loa nào để lại tên bên dưới, tối về mình tra chéo 3 chuỗi giúp cho.

2. **Facebook Group Nghiện Setup / Bàn Làm Việc — Chủ đề Logitech MX Master 3S & JBL Go 4:**
   > Anh em setup góc làm việc hay lấy đồ phụ kiện Logitech với JBL ở chuỗi nào giá ổn nhất nhỉ? Mình mới đối chiếu bảng giá hôm nay thấy cùng hàng chính hãng phân phối mà chuột Logitech MX Master 3S bên CellphoneS để 2.190k, qua FPT Shop là 2.290k (lệch 100k). Con loa nhỏ JBL Go 4 cũng y hệt, 970k so với 1.070k. Tiền chênh 100k tuy không quá lớn nhưng đủ bù tiền ship hoặc mời cốc cà phê, nhất là mấy món tầm 1–2 triệu này trả thẳng QR còn đỡ tốn phí chuyển đổi trả góp. Ai từng mua hai con này ở chuỗi khác được giá tốt hơn nữa chia sẻ thêm để mọi người né mua hớ.

3. **Facebook Group Apple / MacBook / iPhone — Chủ đề Phí chuyển đổi "trả góp 0%" khi mua MacBook Air M3 / iPhone:**
   > Hôm trước ngồi tính thử lại hóa đơn cho đứa em định mua MacBook Air M3 (18.990k) với iPhone 16 Pro Max (tầm 29.990k bên FPT Shop hoặc 30.990k bên CellphoneS) mới thấy nhiều bạn hay bị nhầm ở bước chọn thanh toán. Nghe nhân viên tư vấn "trả góp 0% lãi suất 6 tháng" tưởng miễn phí hoàn toàn, nhưng nhìn kỹ biểu phí ngân hàng thì phí chuyển đổi 2.5% đã đội thêm ~475k với máy 19 triệu và ~750k–775k với máy 30–31 triệu. Nếu đủ tiền tất toán đúng hạn cuối kỳ bằng thẻ tín dụng hoàn tiền 3% (trần ~300k), tính hai đầu là vênh nhau hơn 1 triệu đồng cho cùng một cái máy. Ở đây có bác nào từng dính phí chuyển đổi cao hơn 2.5% ở ngân hàng khác không?

4. **Facebook Group Gia Dụng / Săn Sale Thực Tế — Chủ đề Lệch giá 3 chuỗi (Xiaomi Air Purifier 4 Compact & AirPods 5):**
   > Cứ nghĩ cùng một hệ thống bán lẻ lớn thì món nào cũng rẻ hơn hoặc ngang nhau, ai ngờ lúc tự ghép bảng soi giá 3 nơi mới thấy mỗi bên lại hạ một món khác nhau. Như con máy lọc không khí Xiaomi Air Purifier 4 Compact (mã nguyên máy 27W): Thế Giới Di Động đang bán 1.791k, rẻ hơn CellphoneS (1.890k) gần 100k và rẻ hơn FPT Shop (1.990k) gần 200k. Còn AirPods 5 bản sạc dây thì TGDĐ giữ 3.390k (Tiki Trading thấy dao động từ 3.340k), CellphoneS mới hạ từ 3.590k xuống 3.490k vẫn cao hơn TGDĐ 100k, trong khi FPT Shop đang 3.799k. Trước khi bấm đặt cọc món nào từ 1 triệu trở lên cứ mở đủ 3 tab ra soi lại một lượt cho chắc.

5. **Threads — Bài ngắn nhịp nhanh (`< 400` ký tự, soi chênh giá thật 4 món hôm nay):**
   > Quét giá 3 chuỗi lớn hôm nay thấy cùng 1 món chính hãng mà chênh khá gắt:
   > - S24 Ultra: FPT 23.45tr vs CPS 25.29tr (lệch 1.84tr)
   > - iPhone 16 Pro Max: FPT 29.99tr vs CPS 30.99tr (lệch 1tr)
   > - Marshall Emberton II: CPS 3.59tr vs FPT 4.99tr (lệch 1.4tr)
   > - Xiaomi 4 Compact: TGDĐ 1.791tr < CPS 1.89tr < FPT 1.99tr
   > Đỡ thức 0h canh mã, soi bảng 3 nơi là ra chỗ rẻ hơn ngay.

6. **Threads — Bài ngắn về bẫy trả góp 0% (`OPP_05`):**
   > Đi mua MacBook Air M3 ~19tr hay iPhone ~30tr mà chọn "trả góp 0% lãi suất" 6 tháng, nhớ liếc thêm dòng phí chuyển đổi 2.5%: tiền túi mất thêm từ 475k tới ~750k rồi. Ngược lại nếu đủ trả cuối kỳ bằng thẻ hoàn tiền (trần 300k) lại bớt được 300k. Mình có làm sẵn lệnh `/tragop` trên bot Telegram để gõ giá máy vào là ra luôn 3 phương án thanh toán, đỡ đứng ngoài quầy nhẩm tay.

---

## Phần 3 — 3 Kịch Bản Video Ngắn 30–60 Giây Cho Task 6B *(CHỈ DÙNG KHI `NATIVE_CART_UNLOCKED = True`)*

> **Điều kiện kích hoạt cứng:** Chỉ quay khi bạn đã xác nhận mở được giỏ hàng vàng Open Collaboration trong Task 5 Step 1. Nếu chưa mở được (`False`), bỏ qua toàn bộ phần này. Dùng chính màn hình máy tính/điện thoại quay lại cảnh đối chiếu giá thật (`< 1 giờ/video`), **tuyệt đối không dùng AccessTrade `tiktok_cps` cho giỏ hàng video**.

### Video #1 (45s): "Soi giá gốc 7.990k vs Giá thật Sony WH-1000XM5"
- **0–5s (Hook):** *"Đừng nhìn chữ giảm 25% trên banner nữa, mở lịch sử giá con Sony XM5 này ra xem nó mới hạ thật bao nhiêu."* (Quay màn hình UI đối chiếu 2 shop `http://127.0.0.1:5173` ở `sku_id 53`).
- **5–25s (Bằng chứng):** Chỉ vào bảng giá: 07/12 là `6.490k`, 09/12 về `6.310k`, 11–12/12 giữ `5.990k` — giảm thật `500k` trong mấy ngày qua, trong khi bên cạnh FPT Shop vẫn giữ `6.490k`.
- **25–40s (Giá trị thêm):** Quét thẻ hoàn tiền có thể hời thêm ~180k nếu trả đúng hạn; đừng bấm nhầm trả góp có phí chuyển đổi 2.5% mất oan ~150k.
- **40–45s (CTA giỏ hàng vàng):** *"Mình đã gắn link sản phẩm chính hãng mình lọc ở giỏ hàng góc trái, bấm kiểm tra giá hiện tại trước khi chốt nhé."*

### Video #2 (40s): "AirPods 5 chênh nhau tới hơn 450k giữa các chỗ bán chính hãng"
- **0–5s (Hook):** *"Cùng là AirPods 5 hàng VN/A chính hãng mà chỗ 3tr340–3tr390, chỗ bán tới 3tr799–3tr826."*
- **5–30s (Screen recording):** Lướt nhanh bảng so sánh (`Tiki Trading 3.340k` -> `TGDĐ 3.390k` -> `CellphoneS 3.490k` [vừa giảm 100k so với 3.590k] -> `FPT Shop 3.799k`). Nêu rõ TGDĐ đang giữ lợi thế rẻ nhất trong 3 chuỗi bán lẻ truyền thống.
- **30–40s (CTA):** Nhắc người xem kiểm tra giá thực ở giỏ hàng/ghim bình luận trước khi xuống tiền kẻo mua hớ 400k+.

### Video #3 (50s): "Phí ẩn 750k–775k sau mác Trả Góp 0% khi mua MacBook / iPhone"
- **0–6s (Hook):** *"Mua máy 30–31 triệu mà chọn trả góp 0% có thể làm bạn mất thêm khoảng 750–775 nghìn lúc nào không hay."*
- **6–35s (Demo `/api/v1/affiliate/opp05-calculate` hoặc Web tab Trả góp):** Kéo bảng tính 19 triệu (MacBook Air M3 `18.990k`) và 30–31 triệu (iPhone 16 Pro Max `29.990k` FPT / `30.990k` CellphoneS): phí chuyển đổi 2.5% mất `475k–775k`, trong khi thẻ hoàn tiền đúng hạn có thể kéo về `-300k`.
- **35–50s (CTA):** Khuyên xem kỹ biểu phí ngân hàng ở quầy, ai muốn mua phụ kiện công nghệ tầm `150k–1tr` giá chuẩn thì xem trong giỏ hàng góc trái (nếu gắn sản phẩm Xtra/phụ kiện cùng ngành).
