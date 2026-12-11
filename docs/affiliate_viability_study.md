# Nghiên Cứu Khả Thi Kinh Doanh Affiliate — DealTruth VN

## 1. Kết Luận Điều Hành & Kiểm Toán Hiện Trạng

> [!IMPORTANT]
> **Kết luận điều hành:** Việc "gắn thêm link Affiliate lên web DealTruth VN hiện tại" **sẽ không tự sinh doanh thu bền vững** (xác suất thất bại $> 85\%$ nếu giữ nguyên mô hình hiện hữu) vì hệ thống đang lệch pha với $97\text{--}98\%$ thị phần GMV toàn thị trường, chưa có traffic tự nhiên (SEO/Social), và giao diện hiện tại mang cấu trúc công cụ quản trị nội bộ.
>
> Tuy nhiên, nếu tận dụng đúng lợi thế lõi (**kiểm toán giá 3 lớp + phát hiện 5 bẫy giảm giá ảo + Poster PNG + Bot Telegram 24/7**) để xoay trục sang **mô hình ngách chọn lọc** (`Công nghệ/Gia dụng không trần` + `TikTok Shop CPS` + `CPA Tài chính/Ví` bổ trợ) và kiểm chứng thực địa qua 6 giả thuyết định lượng (`H1`–`H6`) trong 8 tuần, mô hình có cơ sở đạt biên lãi dương trước khi quyết định đầu tư lớn vào SEO Web công khai hay mở rộng sang SaaS/Tool B2B.

### 1.1. Bảng Đối Chiếu Dữ Liệu Nội Bộ vs Thị Trường VN 2025–2026

| Trục kiểm toán | Thực tế thị trường VN 2025–2026 | Trạng thái thực tế trong DB DealTruth VN (07/12/2026) | Mức rủi ro |
| :--- | :--- | :--- | :--- |
| **Phân bổ sàn theo dõi** | Báo cáo Metric.vn: GMV 2025 đạt ~`429.700` tỷ đ (`+34,75%` YoY), 9T/2026 đạt ~`442.000` tỷ đ; **Shopee (~`55%`) + TikTok Shop (~`42%`) = ~`97%` GMV**; Lazada + Tiki cộng lại chỉ còn **~`3%`**. | `tracked_listings`: **30 Tiki, 3 FPT Shop, 2 CellphoneS, 2 TGDĐ — 0 Shopee, 0 TikTok Shop, 0 Lazada**. | **Rất cao (Lệch 97% GMV)** |
| **Chiến dịch Affiliate đã duyệt** | Cần tài khoản Shopee Affiliate trực tiếp (mở **Hoa hồng XTRA** không trần) hoặc campaign CPS cho Shopee/TikTok/Lazada. | `affiliate_campaigns`: Đã duyệt `cellphones_cps`, `tiktok_cps` (+ 5 chiến dịch app/tài chính: `mbbank_cpa_android`, `shopeepay_cpr`, `beapp_ios`, `beapp_android`, `oneat_referral_firebase`). **Chưa duyệt Shopee, Tiki, Lazada**. | **Cao** |
| **Kho Voucher** | Dữ liệu mã cần tươi mới theo khung giờ vàng và gắn link tracking sạch. | `voucher_offers` (`active = true`, còn hạn tới 07/12/2026): **477 Shopee, 95 Tiki** (`572` mã còn hạn / `582` tổng active). | **Trung bình** |
| **Lưu lượng & Chuyển đổi ban đầu** | Với EPC phổ thông `175đ–1.060đ/click`, cần tối thiểu `300–2.000 click/ngày` để đạt 10 triệu đ/tháng sau thuế. | `affiliate_clicks`: **7 link / 3 click**; kênh `@affconsole`: **2 subscribers**; web đang chạy trên Quick Tunnel tạm `trycloudflare.com`. | **Cao** |
| **Kiến trúc Web & SEO** | Google **Helpful Content Update (HCU) + AI Overviews (AIO)** 2025–2026 làm sụt mạnh traffic của các web coupon nội dung mỏng/SPA. | [App.tsx](file:///home/quangkhanh/Sale_ecomm/apps/web/src/App.tsx) là React SPA thuần (chưa SSR), chưa có URL theo từng SKU công khai, nút `Nhập Token` / `Quét giá ngay` thiết kế cho quản trị viên. | **Cao** |
| **Lợi thế công nghệ (Moat)** | BeeCost, Bloggiamgia hay Google AIO không tách 3 lớp giá & bóc 5 bẫy (`T1`–`T5`). | Động cơ Dual-Anchor + 5-Trap ([research_methodology.md](file:///home/quangkhanh/Sale_ecomm/docs/research_methodology.md)) đạt chuẩn kiểm chứng, tự sinh Poster PNG & HTML/Inline Button qua Telegram Bot. | **Điểm mạnh cốt lõi** |

---

## 2. Sáu Giả Thuyết Nghiên Cứu Cần Kiểm Chứng (`H1`–`H6`)

| Mã | Giả thuyết | Chỉ số đo (KPI) | Điều kiện bác bỏ (Falsification) |
| :--- | :--- | :--- | :--- |
| **H1** | Ngách **Công nghệ/Gia dụng không trần** (`CellphoneS`, `FPT`, `Shopee XTRA`) và **TikTok Shop CPS** tạo **EPC ròng cao gấp $\ge 3\times$** so với bắn mã Shopee đại trà. | EPC ròng (đ/click), AOV, Approval Rate (%) | EPC toàn phễu $< 200\text{đ/click}$ hoặc tỷ lệ hủy/từ chối $> 40\%$. |
| **H2** | Kênh nội dung bằng chứng trực quan ("Bóc sale ảo vs Deal thật" trên Telegram + Social ngắn) kéo click hợp lệ nhanh & rẻ hơn SEO Web Coupon trong 60 ngày đầu. | Giờ công / 100 click hợp lệ, CTR, Tăng trưởng subscriber/tuần | $\text{CTR} < 1{,}5\%$ hoặc sau 4 tuần $< 500$ click thực/tháng. |
| **H3** | Bài đăng kèm kiểm toán giá 30–90 ngày + Poster PNG (`exp_audit_card`) đạt CTR và EPC cao hơn $\ge 40\%$ so với bản tin mã thuần (`exp_voucher_plain`). | A/B test CTR & EPC theo `experiment_group` | Chênh lệch CTR $< 15\%$ giữa hai nhánh. |
| **H4** | Link tối ưu mở App kết hợp đẩy kèo sát **Giờ Vàng (`23:30–00:15`)** (`exp_golden_hour`) giữ Effective CVR $\ge 2\%$ bất chấp cạnh tranh Last-Click của KOC livestream. | Effective CVR ($\text{Đơn sàn / Click /go/}$) | Effective $\text{CVR} < 1\%$ dù CTR cao. |
| **H5** | Có thể xin duyệt API/chiến dịch chính thống (**Shopee Affiliate Open GraphQL API** / AccessTrade MCN / Extension opt-in) và chạy 30 ngày với **0 cảnh báo vi phạm**. | Trạng thái duyệt Shopee/TikTok/Lazada; số cảnh báo IVT | Bị từ chối toàn bộ sàn lớn hoặc bị gắn cờ Invalid Traffic. |
| **H6** | Doanh thu lai từ **CPA Tài chính/Ví** (`MB Bank`, `ShopeePay`) và/hoặc công cụ cảnh báo giá B2B/KOC giúp giảm phụ thuộc vào 1 sàn TMĐT. | Tỷ trọng doanh thu ngoài CPS sàn (%) & tỷ lệ WTP khảo sát | $100\%$ phụ thuộc 1 sàn và khảo sát WTP $< 10\%$. |

---

## 3. Mô Hình Đơn Vị Kinh Tế Học (Kết Quả Chạy `research/affiliate_economics.py`)

### 3.1. Giả định mô hình chuẩn hóa
- **Công thức chuyển đổi hiệu dụng:**
  $$\text{CVR}_{\text{eff}} = \text{CVR}_{\text{raw}} \times R_{\text{attr}} \times (1 - r_{\text{cancel}})$$
  trong đó $R_{\text{attr}}$ là tỷ lệ giữ đơn trước rò rỉ Last-Click / chuyển app mobile, $r_{\text{cancel}}$ là tỷ lệ hủy hoặc hoàn trả hàng.
- **Công thức EPC ròng sau thuế TNCN ($10\%$):**
  $$\text{EPC}_{\text{net}} = \min\big(\text{AOV} \times c,\; C_{\text{cap}}\big) \times \text{CVR}_{\text{eff}} \times (1 - 0{,}10)$$
- **Chi phí vận hành cố định tối thiểu (VPS + tên miền):** `250.000đ/tháng`.

### 3.2. Tác động bóp méo của mức trần Shopee (`~35.000đ/đơn`)
Với đơn hàng điện tử/gia dụng trị giá `3.000.000đ` ở mức hoa hồng danh nghĩa `2,5%`:
- **Không chặn trần** (CellphoneS / Shopee XTRA): **`75.000đ/đơn`**.
- **Chặn trần cơ bản Shopee (`35.000đ`)**: mất **`40.000đ/đơn`** (tương đương thất thoát **`53,3%`** hoa hồng, tỷ lệ thực nhận tụt xuống còn **`1,17%`**).

### 3.3. Bảng Mô Phỏng 4 Ngách Theo 3 Kịch Bản (`Bear / Base / Bull`)

| Ngách kinh doanh | Kịch bản | Hoa hồng/đơn | CVR hiệu dụng | EPC ròng (sau 10% thuế) | Click/ngày đạt 5tr/tháng | Click/ngày đạt 10tr/tháng | Click/ngày đạt 30tr/tháng | Lãi ròng @300 click/ngày |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **1. Mã đại trà Shopee / Tiki** (`shopee_mass_coupon`) | Bear | `6.250đ` | `0,99%` | **`55,7đ`** | `3.143` | `6.136` | `18.107` | `251.188đ` |
| | **Base** | `9.600đ` | `2,03%` | **`175,2đ`** | `999` | **`1.950`** | `5.755` | **`1.326.973đ`** |
| | Bull | `16.000đ` | `3,38%` | **`487,1đ`** | `360` | `702` | `2.071` | `4.133.720đ` |
| **2. Công nghệ & Gia dụng chính hãng** (`tech_retail_xtra`) | Bear | `30.000đ` | `0,96%` | **`259,0đ`** | `676` | `1.319` | `3.893` | `2.081.342đ` |
| | **Base** | `66.000đ` | `1,79%` | **`1.060,3đ`** | `166` | **`323`** | `951` | **`9.292.610đ`** |
| | Bull | `135.000đ` | `2,99%` | **`3.635,3đ`** | `49` | `94` | `278` | `32.467.520đ` |
| **3. Mỹ phẩm & FMCG TikTok / XTRA** (`tiktok_beauty_fmcg`) | Bear | `20.800đ` | `0,94%` | **`175,5đ`** | `998` | `1.947` | `5.746` | `1.329.500đ` |
| | **Base** | `37.400đ` | `1,82%` | **`614,0đ`** | `286` | **`557`** | `1.643` | **`5.275.626đ`** |
| | Bull | `67.500đ` | `2,97%` | **`1.807,3đ`** | `97` | `190` | `558` | `16.015.812đ` |
| **4. Phối hợp CPA Tài chính / Ví** (`hybrid_finance_cpa`) | Bear | `45.000đ` | `0,68%` | **`273,4đ`** | `641` | `1.250` | `3.689` | `2.210.375đ` |
| | **Base** | `60.000đ` | `1,28%` | **`691,2đ`** | `254` | **`495`** | `1.459` | **`5.970.800đ`** |
| | Bull | `75.000đ` | `2,17%` | **`1.463,1đ`** | `120` | `234` | `690` | `12.917.562đ` |

**Nhận xét định lượng cho Giả thuyết H1:** Ở kịch bản Base, `tech_retail_xtra` đạt EPC ròng **`1.060,3đ/click`** — cao gấp **`6,05×`** so với `shopee_mass_coupon` (`175,2đ/click`), chỉ cần **`323` click/ngày** để chạm mốc thu nhập ròng 10 triệu đ/tháng thay vì **`1.950` click/ngày**.

### 3.4. Ma trận độ nhạy 3×3 (`tech_retail_xtra` Base: `AOV 3tr`, `2,2%`, hủy `15%`)

| Hệ số CVR gốc (`raw_cvr`) | Tỷ lệ giữ Last-Click (`R_attr`) | CVR hiệu dụng | EPC ròng (sau 10% thuế) | Click/ngày đạt 10tr/tháng |
| ---: | ---: | ---: | ---: | ---: |
| `0,7×` (`1,96%`) | `50%` | `0,83%` | `494,8đ` | `691` |
| `0,7×` (`1,96%`) | `70%` | `1,17%` | `692,7đ` | `494` |
| `0,7×` (`1,96%`) | `85%` | `1,42%` | `841,2đ` | `407` |
| `1,0×` (`2,80%`) | `50%` | `1,19%` | `706,9đ` | `484` |
| `1,0×` (`2,80%`) | `70%` | `1,67%` | `989,6đ` | `346` |
| `1,0×` (`2,80%`) | `85%` | `2,02%` | `1.201,7đ` | `285` |
| `1,3×` (`3,64%`) | `50%` | `1,55%` | `918,9đ` | `372` |
| `1,3×` (`3,64%`) | `70%` | `2,17%` | `1.286,5đ` | `266` |
| `1,3×` (`3,64%`) | `85%` | `2,63%` | `1.562,2đ` | `219` |

*(Ghi chú: Toàn bộ số liệu trên được sinh trực tiếp từ `uv run python research/affiliate_economics.py` và hiển thị đồng bộ trên tab Phòng Nghiên Cứu của Web Dashboard).*

---

## 4. Phân Tích 5 Đối Thủ & Mô Hình Thất Bại Tại Việt Nam

Chi tiết cấu trúc nằm trong [competitor_benchmark.yaml](file:///home/quangkhanh/Sale_ecomm/research/competitor_benchmark.yaml):
1. **BeeCost / MuaThongMinh:** Thành công nhờ Extension giữ chân tệp khách có ý định mua trực tiếp trên Shopee/Lazada. Bài học cho DealTruth VN: *lịch sử giá* giải quyết đúng nỗi đau người mua, nhưng nếu Extension tự ý đè cookie (cookie stuffing) sẽ vi phạm điều khoản sàn; lợi thế riêng của DealTruth là phân tích 3 lớp giá & phát hiện tráo quà/combo (`T4_BAIT_SKU_DRIFT`).
2. **Magiamgia.com / Bloggiamgia.vn:** Mạnh về SEO từ khóa mã giảm giá lâu năm, nhưng giai đoạn 2025–2026 chịu áp lực nặng từ Google Helpful Content Update & AI Overviews với các trang tổng hợp mã ngắn hạn. DealTruth không nên sao chép cấu trúc blog mã mỏng.
3. **ShopBack / Cashbag / Shopiness (Mô hình Cashback):** Chia lại 50–70% hoa hồng cho người mua dẫn tới biên lợi nhuận mỏng, dễ kiệt vốn khi sàn cắt tỷ lệ hoa hồng và thu hút tệp user săn thưởng/tự tạo đơn ảo. DealTruth **không hoàn tiền** mà cạnh tranh bằng **bằng chứng tiết kiệm thật nhờ tránh bẫy tăng giá ảo**.
4. **Các kênh Telegram / Group Facebook săn deal:** Chuyển đổi tốt sát khung giờ vàng nhờ thông báo đẩy tức thì, nhưng đa phần rải link đại trà không kiểm tra giá nền 30–90 ngày. DealTruth có lợi thế vượt trội với **Poster PNG kiểm toán 3 lớp giá + mã chạm để copy + nút CTA**.
5. **KOC TikTok / Shopee Live:** Đối thủ lớn nhất cướp **Last-Click** vì video/livestream gắn giỏ hàng trực tiếp kèm voucher Live độc quyền. Nếu Phase 2 chứng minh hướng B2C bị rò rỉ Last-Click quá nặng (`Effective CVR < 1%`), chính nhóm KOC & Chủ shop này là tệp khách hàng tiềm năng để **Pivot** sang SaaS cảnh báo giá & theo dõi khuyến mãi đối thủ.

---

## 5. Giao Thức Thử Nghiệm Thực Địa 30 Ngày (Phase 2)

### 5.1. Chuẩn Phân Nhóm Thí Nghiệm (`experiment_group`) Đã Tích Hợp Vào Hệ Thống
Hệ thống `affiliate_clicks` và API `/api/v1/affiliate/*` sử dụng thống nhất 5 nhãn:
- `exp_audit_card` *(Treatment)*: Bản tin/deal kèm kiểm toán 3 lớp giá, lịch sử 30–90 ngày, Poster PNG và nút bấm inline.
- `exp_voucher_plain` *(Control)*: Bản tin văn bản thuần tổng hợp mã giảm giá để đối chứng trực tiếp giả thuyết H3.
- `exp_golden_hour` *(Timing Treatment)*: Đẩy kèo chọn lọc vào khung `23:30–00:15` ngày Payday (`15`, `25`) & Ngày Đôi (`d.d`) để kiểm chứng H4.
- `exp_bot_direct` *(Bot Utility)*: Click phát sinh khi người dùng chủ động dán link / gọi `/ma`, `/tim` trên Bot Telegram `@affconsole_bot`.
- `organic`: Click tự nhiên trên Web Dashboard.

### 5.2. Lịch Trình Thực Địa & Mẫu Khảo Sát
- **Điều kiện tiên quyết (Tuần 1):**
  1. Cố định 1 tên miền thật cho `/go/{click_code}` (thay `trycloudflare.com`) để không đứt tracking.
  2. Hoàn tất đăng ký Shopee Affiliate trực tiếp (`affiliate.shopee.vn`) + xin chiến dịch Shopee/Tiki/Lazada trên AccessTrade.
- **Thu thập dữ liệu 30 ngày (1 kỳ Payday + 1 kỳ Ngày Đôi):** Đăng xen kẽ theo tỷ lệ `1:1` giữa `exp_audit_card` và `exp_voucher_plain` vào các nhóm/kênh giống nhau; lưu `click_count` theo giờ vàng vs giờ thường và đối soát `utm_content` từ AccessTrade ở **D+15** và **D+30**.
- **Khảo sát 15–20 người mua hàng online thật:**
  1. *Khi thấy "Giảm 50% từ 1.000.000đ còn 499.000đ", bạn thường kiểm tra giá cũ bằng cách nào?*
  2. *Giữa một danh sách 10 mã giảm giá chữ thuần và một ảnh kiểm chứng giá 90 ngày + 1 mã áp ngay, bạn có xu hướng bấm loại nào hơn và tại sao?*
  3. *Nếu có Bot Telegram / Extension miễn phí báo ngay khi sản phẩm bạn thích chạm đáy thật 90 ngày, bạn có dùng không? Nếu là chủ shop/KOC muốn theo dõi 50 sản phẩm đối thủ, bạn có sẵn sàng trả `99k–199k/tháng` không?*

---

## 6. Checklist Tuân Thủ Pháp Lý, Sàn TMĐT & Thuế

1. **Chống vi phạm dữ liệu & Anti-Scraping:** Không crawl tự động trái phép trên Shopee/TikTok Shop; ưu tiên **Shopee Affiliate Open GraphQL API** (`open-api.affiliate.shopee.vn/graphql`), AccessTrade Voucher/Campaign API, và chỉ đọc dữ liệu từ Extension khi người dùng chủ động mở trang sản phẩm.
2. **Chống spam Bot / Invalid Traffic (IVT):** Tuyệt đối không bắn tin nhắn hàng loạt không xin phép vào group/chat cá nhân; giữ tần suất Broadcast kênh tối đa 3–4 khung giờ chất lượng/ngày và chỉ đăng kèo đạt ngưỡng kiểm toán.
3. **Extension sạch (nếu triển khai ở Phase Scale):** Không tự động mở tab ngầm hoặc chèn cookie affiliate khi người dùng không bấm CTA ("zero cookie stuffing").
4. **Minh bạch Affiliate Disclosure:** Ghi rõ ở chân trang và phần giới thiệu kênh rằng hệ thống có thể nhận hoa hồng tiếp thị liên kết khi người mua đặt hàng qua link, nhưng điểm đánh giá "Thật / Ảo" chỉ phụ thuộc thuật toán lịch sử giá.
5. **Thuế TNCN:** Dự phòng khấu trừ $10\%$ thuế TNCN cho thu nhập chi trả cá nhân tại Việt Nam vượt ngưỡng theo quy định (đã hạch toán trực tiếp vào `net_epc_vnd` ở Mục 3).

---

## 7. Tiêu Chí Chốt Quyết Định Sau 8 Tuần (`Go / Pivot / Stop`)

Hàm `evaluate_viability_gates()` trong [affiliate_economics.py](file:///home/quangkhanh/Sale_ecomm/apps/api/src/dealtruth/affiliate_economics.py) tự động chấm cổng từ số liệu live (`>= 100` click tối thiểu):

| Phán quyết | Điều kiện định lượng bắt buộc | Hành động tiếp theo |
| :--- | :--- | :--- |
| **GO (Mở rộng)** | `EPC duyệt >= 400đ/click` **VÀ** `Effective CVR >= 2,0%` **VÀ** `Approval Rate >= 70%` **VÀ** duyệt được $\ge 1$ sàn lớn (`Shopee`/`TikTok`/`Lazada`) **VÀ** tăng trưởng click $\ge 15\%/\text{tuần}$. | Tách hoàn toàn Consumer Web có **SSR/SEO** theo từng trang SKU kiểm toán công khai + tối ưu App Deep-link + phát triển Chrome Extension sạch. |
| **PIVOT (Xoay trục Hybrid / B2B)** | Cỡ mẫu $\ge 300$ click nhưng `EPC duyệt < 200đ` với `Effective CVR < 1,0%` (rò rỉ Last-Click nặng), **HOẶC** chỉ đạt một phần các chỉ số ở trên trong khi khảo sát WTP $\ge 15\%$. | Giữ nguyên lõi toán học 3 lớp giá & 5 bẫy, đóng gói thành **SaaS cảnh báo giá & giám sát khuyến mãi đối thủ cho Chủ shop / KOC**, kết hợp CPA Tài chính. |
| **STOP (Thu hẹp)** | Cỡ mẫu $\ge 300$ click, `EPC duyệt < 200đ/click` **VÀ** `Effective CVR >= 1,0%` (tức nhu cầu thấp, CTR $< 1,5\%$ và đơn vị kinh tế không đủ bù công vận hành). | Không đầu tư thêm hạ tầng thương mại/quảng cáo; giữ DealTruth VN làm công cụ săn deal cá nhân & hồ sơ nghiên cứu kỹ thuật. |
