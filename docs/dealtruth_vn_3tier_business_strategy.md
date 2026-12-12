# Chiến Lược Kinh Doanh 3 Tầng DealTruth VN (`2026–2027`)

> **Ngày ban hành:** `2026-12-12` (UTC) | **Tỷ giá chuẩn hóa:** `25,850 VND/USD` (`research/mmo_opportunity_matrix.yaml:7`)  
> **Cơ sở bằng chứng:** Toàn bộ nhận định thị trường, giá đối thủ, chi phí hạ tầng và khung pháp lý trong tài liệu này được truy vết trực tiếp về `research/external_market_dossier_2026.md` (`[EXT-01]`..`[EXT-71]`), bảng kiểm toán `docs/keep_kill_pivot_audit.md` và hiện trạng mã nguồn trong `/home/quangkhanh/Sale_ecomm`.  
> **Nguyên tắc thực tế (Zero-Hallucination Constraint):** Chiến lược xuất phát từ thực trạng **`0đ` doanh thu**, **`0` click thật**, mới duyệt `cellphones_cps`, `tiktok_cps` (deeplink web), `mbbank_cpa_android`, `shopeepay_cpr`, `beapp_ios/android`, `oneat_referral_firebase`; **Shopee, Tiki, Lazada, FPTShop, TGDĐ CPS và Shopee Open API đều CHƯA ĐƯỢC DUYỆT** (`[REPO:main:exports/phase_b/task5_commercial_rights_checklist.md:7-21]`). Không tầng nào được viết code mở rộng mới trước khi đạt cổng kiểm định thương mại (`Stage-Gate`) của tầng liền trước.

---

## Tóm tắt Điều hành: Kiến trúc Tăng trưởng 3 Tầng & Tách Bạch Ràng Buộc

Thị trường TMĐT Việt Nam `9M 2026` đạt **`411.7` nghìn tỷ đồng** (`[EXT-02]`), trong đó song mã Shopee + TikTok Shop chiếm **`~97.9%`** (`[EXT-03]`) và **`96%`** giao dịch diễn ra trên smartphone (`[EXT-05]`). Mô hình web/extension săn mã giảm giá đại trà đã bị đánh sập biên lợi nhuận bởi trần hoa hồng cơ bản `40,000đ/đơn` (`[EXT-22]`), thuế khấu trừ `10%` tại nguồn từ `01/10/2026` (`[EXT-23]`), AI Overviews giảm `-58%` CTR (`[EXT-28]`) và Facebook link reach `0.20%` (`[EXT-29]`).

Do đó, DealTruth VN vận hành theo **3 tầng giá trị nối tiếp có kỷ luật cổng chuyển tầng (Stage-Gate)**:

| Tầng | Định vị Lõi | Cơ chế Kiếm tiền Chính | Hạ tầng & Tài nguyên Khởi đầu | Mục tiêu Dòng tiền & Cổng chuyển tầng |
|---|---|---|---|---|
| **Tầng 1** | **Mỏ neo Giá Chính hãng & Board chốt kèo hàng giá trị cao** (`OPP_04` + `OPP_05`) | `cellphones_cps` (không trần) + `mbbank_cpa_android` (`70k`), `shopeepay_cpr`, `beapp_*` + lộ trình mở `s.shopee.vn` Xtra / `tiktok_cps` | `100%` tài sản sẵn có (`exports/phase_b/*`, `Telegram`, `retail_vn.py`, `Board đối đầu` đóng băng sau vá `/go/`), VPS `AZDIGI 231k–347k đ/tháng` | Thoát `0đ` trong 14–30 ngày; đạt `Pending EPC_adj >= 400đ/click`, `CVR >= 2.0%`, `Approval >= 70%` |
| **Tầng 2** | **Micro-SaaS Canh giá Đối thủ, MAP Phá giá & Radar Kèo thật** (KOC / Mall / Brand / SME) | Gói năm KOC/SME `199k đ/tháng` (`1.99M/năm`) + **Brand/Mall MAP Monitor `699k đ/tháng`** + **Agency `1.49M đ/tháng`** *(chưa gồm VAT)* | Bắt đầu bán thủ công (`0` code mới) qua `exports/phase_b/dealtruth_b2b_*` (`retail_vn.py` `0đ` proxy); chỉ code multi-tenant khi có **`>= 3` khách Brand/Agency (`>= 699k/tháng`) hoặc `>= 2.0M đ/tháng` MRR thu thật qua 2 tháng liên tiếp** | `>= 10` khách B2B hoạt động (`MRR >= 5M đ`, churn `<= 5%/tháng`, pay-back `< 4 tháng`) để mở Tầng 3 |
| **Tầng 3** | **Price Truth & Net-Payment REST API + MCP Server** (Stateless, Phi-PII) | Token-bucket REST API + Hosted MCP (`499k` Builder / `1.29M` Growth / `3.49M` Fintech Aggregator) theo chuẩn Discovery/`UCP`/`MCP` | **0 dòng code hiện tại.** Xây dựng lớp JSON/MCP read-only trên `sku_deal_snapshots` + `opp04_05.py` sau khi Tầng 2 chứng minh dữ liệu `>= 90` ngày sạch | Nhắm Dev/AI Agent/KOC workflow & Aggregator (`UrBox`/AccessTrade) trước khi tiến vào Fintech Sandbox NĐ `94/2025` |

---

## TẦNG 1: Mỏ Neo Giá Chính Hãng & Board Chốt Kèo Hàng Giá Trị Cao (`0đ` → Dòng Tiền Đầu Tiên)

### 1.1 Chân dung Khách hàng Trả tiền / Người chuyển đổi & Điểm đau (`Paying ICP & Pain Points`)
- **Phân khúc mục tiêu chính:** Người mua đồ công nghệ, phụ kiện chính hãng và gia dụng trung–cao cấp tại Việt Nam (`970,000đ – 31,000,000đ`, từ tai nghe/loa/chuột/máy lọc không khí tới smartphone/laptop). Theo YouNet ECI, **Shopee nắm `73%` thị phần ngành Điện tử & Gia dụng (`HA & CE`)** vì người mua giá trị cao sợ hàng giả, sợ mất bảo hành và luôn **"Search & Compare"** trước khi xuống tiền (`[EXT-01]`, `[EXT-04]`).
- **Điểm đau thực tế:**
  1. **Nhiễu giá & bẫy nâng giá ngày đôi:** Giá gạch ngang và voucher điều kiện (thẻ ngân hàng/thu cũ đổi mới) khiến người mua không biết giá hiện tại có rẻ thật so với lịch sử `30–90` ngày hay chỉ là chiêu "bơm giá rồi giảm" (`T1–T5`).
  2. **Rối ma trận thanh toán cho đơn 3–31 triệu:** Người mua không tự tính được giữa thanh toán QR ví điện tử (`ShopeePay`), quẹt thẻ tín dụng hoàn tiền và trả góp `0%` (thường dính `2.5%` phí chuyển đổi kỳ hạn), dẫn tới trả hớ hàng trăm nghìn đồng (`[REPO:main:apps/api/src/dealtruth/opp04_05.py:127-195]`).

### 1.2 Đề xuất Giá trị & Lợi thế Phòng thủ (`Value Prop & Moat`)
- **Giá trị cốt lõi:** **"Kiểm toán 3 lớp giá + Board đối đầu chốt kèo + Tính phương án thanh toán lợi nhất"**. Không spam mã giảm giá `5k–10k` vô nghĩa; chỉ phát cảnh báo khi giá giảm thật `>= 4%` so với nền `30–90` ngày hoặc có chênh lệch rõ giữa `CellphoneS`, `FPTShop`, `TGDĐ` kèm Poster PNG minh bạch (`[REPO:main:apps/api/src/dealtruth/notifier/card_renderer.py:1-554]`).
- **Lợi thế phòng thủ (Moat):** Bộ động cơ 3 lớp + 5 bẫy độc quyền (`[REPO:main:apps/api/src/dealtruth/engine/*.py]`), kết hợp chéo giá công nghệ không trần hoa hồng (`cellphones_cps`) với ưu đãi mở tài khoản/ví tài chính (`OPP_05`) giúp tăng doanh thu trên mỗi click mà đối thủ chỉ bắn mã Shopee `40k` cap không làm được.

### 1.3 Cơ chế Tạo Doanh thu & Cấu trúc Thu nhập (`Revenue Model`)
Tầng 1 kết hợp hai nguồn thu đã được duyệt sẵn trên AccessTrade (`[REPO:main:exports/phase_b/task5_commercial_rights_checklist.md:7-18]`):
1. **CPS Bán lẻ Công nghệ không trần (`cellphones_cps`):** Hưởng hoa hồng theo % giá trị đơn hàng trên CellphoneS (không bị chặn trần `40,000đ/đơn` như Shopee cơ bản `[EXT-22]`; các phụ kiện/loa/máy lọc không khí `970k–6.5M` và flagship giúp đạt giá trị hoa hồng gộp `30,000đ–135,000đ+/đơn`).
2. **CPA Tài chính & Ví điện tử (`OPP_05` Cross-Sell):** Gắn ngay dưới bảng tính `/tragop` và thẻ chi tiết sản phẩm các chiến dịch đã duyệt gồm `mbbank_cpa_android` (`70,000đ/đơn` theo bảng công khai `[EXT-20]`, chỉ tính Android mở mới + eKYC CCCD gắn chip), cùng `shopeepay_cpr`, `beapp_ios`, `beapp_android` *(mức chi trả 2026 cụ thể gắn nhãn **`UNVERIFIED_IN_PRIVATE_AT_DASHBOARD`** — kiểm tra ngay Ngày 1 trong `pub2.accesstrade.vn` `[EXT-71]`)*.
3. **Phần mở rộng sau mở khóa (Unlock Upside):** Sau khi duyệt `affiliate.shopee.vn` cá nhân (`s.shopee.vn`), bổ sung rổ phụ kiện/gia dụng **Shopee Xtra (`8%–25%` không trần, `[EXT-22]`)** mức giá `150k–400k`.

### 1.4 Thực trạng Ràng buộc & Phương án Thay thế / Mở khóa Cụ thể
- **Ràng buộc hiện tại:** (a) Shopee, Tiki, Lazada, FPTShop, TGDĐ CPS chưa duyệt; (b) `0/8` SKU `OPP_04` khớp gian hàng FPT/TGDĐ trong DB (`[REPO:main:exports/phase_b/task5_commercial_rights_checklist.md:60-71]`); (c) `tiktok_cps` chỉ là deeplink web, chưa xác minh mở giỏ hàng vàng video (`NATIVE_CART_UNLOCKED = PENDING`); (d) Các nút mua trên Web/Board/SSR/Bot `/congnghe` còn bỏ qua `/go/{click_code}` (`docs/keep_kill_pivot_audit.md` Mục 3).
- **Phương án thay thế & Mở khóa cụ thể (không ngồi chờ):**
  1. **Chạy ngay `cellphones_cps` + `OPP_05` trên Telegram `@affconsole`:** Dùng sẵn bộ 12 bài & 10 Poster PNG trong `exports/phase_b/task6a_telegram_deal_pack.md` *(lưu ý: tệp `task6a` hiện đang chứa `6` link `shorten.asia` và `7` link `go.isclix.com` tạo ở chế độ local `PUBLIC_BASE_URL=""`, `0` link `/go/` — **BẮT BUỘC** hoán đổi sang `/go/{click_code}` sau khi vá 9 điểm `_decorate_affiliate_url` ở Mục 3 P0 và gắn `PUBLIC_BASE_URL` cố định trên VPS trước khi đăng công khai)*.
  2. **Mở khóa Shopee cá nhân (`s.shopee.vn`) trong 1–5 ngày:** Đăng ký tài khoản cá nhân tại `https://affiliate.shopee.vn/` gắn link kênh `@affconsole` (đã dọn sạch & ghim 3 bài kiểm toán công nghệ) và `/cong-cu` làm hồ sơ minh bạch — **không chờ** `SHOPEE_AFF_APP_ID` (Open GraphQL API đòi pháp nhân/ISV và cũng không trả lịch sử giá `[EXT-24]`).
  3. **Kiểm tra nhị phân `NATIVE_CART_UNLOCKED` (`< 15 phút`):** Test video nháp theo `task5_commercial_rights_checklist.md:24-35`. Nếu mở được giỏ hàng -> chạy song song **3 kịch bản video/tuần (`< 1h/video`)** cho nhóm Xtra/TikTok `150k–400k`; nếu không mở được -> **bỏ qua quay video**, tập trung 100% vào Telegram + Board đối đầu + Tầng 2 B2B.
  4. **Đối chứng chéo sàn:** Nạp thủ công `8–16` URL cùng mã sản phẩm từ `FPTShop` & `TGDĐ` vào `tracked_listings` (`0đ` proxy qua `retail_vn.py`) để Board đối đầu và hàm `_evaluate_cross_shop` có dữ liệu thật (chỉ gắn `/go/` cho link `cellphones_cps` / `s.shopee.vn` đã duyệt, link FPT/TGDĐ đóng vai trò đối chứng minh bạch giá theo Luật `75/2025/QH15` `[EXT-35]`).

### 1.5 Mô hình Đơn vị Kinh tế Chi tiết — Tầng 1 (`Unit Economics`)

#### A. Bảng Giả định Đầu vào (`25,850 VND/USD`)
| Tham số đầu vào | Ký hiệu | Bear | Base | Bull | Căn cứ & Nguồn kiểm chứng |
|---|---|---:|---:|---:|---|
| Giá trị đơn hàng Tech TB (`VND`) | $AOV_{tech}$ | `2,000,000` | `3,000,000` | `4,500,000` | Rổ `OPP_04` `970k–31M` `[REPO:main:apps/api/src/dealtruth/opp04_05.py:15-88]`, `[REPO:main:apps/api/src/dealtruth/affiliate_economics.py:71-95]` |
| Tỷ lệ hoa hồng Tech không trần | $r_{tech}$ | `1.5%` | `2.2%` | `3.0%` | Giả định nội bộ cho `cellphones_cps` (trần promo Tết 2025 `"lên đến 6%"` `[EXT-71]`, flagship Apple/Samsung thường thấp hơn phụ kiện) & Shopee Xtra `[EXT-22]` — tỷ lệ chi tiết theo SKU của `cellphones_cps` là **`UNVERIFIED_IN_PRIVATE_AT_DASHBOARD`** (kiểm tra Ngày 1) |
| Tỷ lệ chuyển đổi thô trên click | $CVR_{raw}$ | `1.8%` | `2.8%` | `4.0%` | `affiliate_economics.py:75-99`; Shopee CR `2–5%` |
| Tỷ lệ giữ attribution (Last-Click) | $R_{attr}$ | `65%` | `75%` | `85%` | Mất cookie WebView / KOC Live `[EXT-22]`, `affiliate_economics.py:76-100` |
| Tỷ lệ hủy/hoàn đơn | $C_{rate}$ | `18%` | `15%` | `12%` | Hoàn/hủy TMĐT VN `15–30%` (`tech` thấp hơn thời trang) |
| Tỷ lệ bấm tiếp sang `OPP_05` Tài chính | $CTR_{fin}$ | `10%` | `15%` | `22%` | Cross-sell tại `/tragop` & footer bài Telegram |
| CVR hiệu dụng `OPP_05` (sau eKYC/duyệt) | $CVR_{fin}$ | `0.7%` | `1.2%` | `1.8%` | eKYC sinh trắc học QĐ `2345` & Thông tư `17/2024` `[EXT-62]` |
| Hoa hồng CPA Tài chính TB (`VND`) | $CPA_{fin}$ | `50,000` | `65,000` | `80,000` | `MBBank 70k` công khai `[EXT-20]`, `Be` trần promo Tết 2025 `<= 51k` `[EXT-71]`; `shopeepay_cpr` & `beapp_ios/android` 2026 là **`UNVERIFIED_IN_PRIVATE_AT_DASHBOARD`** (kiểm tra Ngày 1 trong `pub2.accesstrade.vn` `[EXT-71]`) |
| Thuế khấu trừ tại nguồn | $\tau$ | `10.0%` | `10.0%` | `10.0%` | `5%` VAT + `5%` TNCN hiệu lực `01/10/2026` `[EXT-23]` |
| Chi phí biến đổi / click (`VND`) | $COGS_{var}$ | `5` | `5` | `5` | Telegram `0đ/tin` `[EXT-31]` + `retail_vn.py` `0đ` proxy; `5đ` băng thông/CDN |
| Chi phí cố định VPS + Domain (`VND/tháng`) | $FC$ | `300,000` | `300,000` | `300,000` | `AZDIGI Platinum-3` (`231k–347k đ/mo` `[EXT-49]`) + domain `~20k/mo` (`~$11.61/mo`) |
| Click / thành viên hoạt động / tháng | $f_{click}$ | `0.8` | `1.2` | `1.8` | `2–3` bản tin/ngày, CTR kênh `2–6%` `[EXT-31]` |
| Vòng đời thành viên trên kênh (tháng) | $L_{mem}$ | `4.0` | `6.0` | `9.0` | Mute/thoát kênh nếu tần suất phù hợp |
| CAC hữu cơ / thành viên mới (`VND`) | $CAC_{mem}$ | `1,500` | `1,000` | `500` | Thời gian làm nội dung Facebook/Threads/Video quy đổi (`0đ` Paid Ads) |

#### B. Công thức Đại số Tầng 1
- $CVR_{eff} = CVR_{raw} \times R_{attr} \times (1 - C_{rate})$
- $EPC_{tech\_net} = AOV_{tech} \times r_{tech} \times CVR_{eff} \times (1 - \tau)$
- $EPC_{fin\_net} = CTR_{fin} \times CVR_{fin} \times CPA_{fin} \times (1 - \tau)$
- $\text{Blended Net EPC} = EPC_{tech\_net} + EPC_{fin\_net}$
- $\text{CM / Click} = \text{Blended Net EPC} - COGS_{var}$ ; $\text{Gross Margin (\%)} = \frac{\text{CM / Click}}{\text{Blended Net EPC}} \times 100$
- $\text{ARPU / Thành viên / tháng} = f_{click} \times \text{Blended Net EPC}$
- $\text{LTV / Thành viên} = f_{click} \times \text{CM / Click} \times L_{mem}$ ; $\text{LTV:CAC} = \frac{\text{LTV}}{CAC_{mem}}$ ; $\text{Payback (tháng)} = \frac{CAC_{mem}}{f_{click} \times \text{CM / Click}}$
- $\text{Click hòa vốn chi phí cố định / tháng} = \left\lceil \frac{FC}{\text{CM / Click}} \right\rceil$ ; $\text{Click đạt } 10\text{M đ ròng / tháng} = \left\lceil \frac{10,000,000 + FC}{\text{CM / Click}} \right\rceil$

#### C. Kịch bản Bear / Base / Bull — Tầng 1
| Chỉ tiêu Kinh tế | Bear | Base | Bull |
|---|---:|---:|---:|
| $CVR_{eff}$ Tech | `0.96%` | `1.79%` | `2.99%` |
| $EPC_{tech\_net}$ (`đ/click`) | `259.0 đ` | `1,060.3 đ` | `3,635.3 đ` |
| $EPC_{fin\_net}$ (`đ/click`) | `31.5 đ` | `105.3 đ` | `285.1 đ` |
| **Blended Net EPC (`đ/click` / USD)** | **`290.5 đ`** (`$0.0112`) | **`1,165.6 đ`** (`$0.0451`) | **`3,920.4 đ`** (`$0.1517`) |
| **Biên lợi nhuận gộp (`Gross Margin %`)** | **`98.28%`** | **`99.57%`** | **`99.87%`** |
| ARPU / Thành viên / tháng (`đ`) | `232 đ` | `1,399 đ` | `7,057 đ` |
| LTV / Thành viên (`đ`) | `914 đ` | `8,356 đ` | `63,429 đ` |
| **Payback CAC (tháng)** | **`6.57` tháng** | **`0.72` tháng** | **`0.07` tháng** |
| **LTV : CAC** | **`0.61x`** *(Lỗ công)* | **`8.36x`** | **`126.86x`** |
| **Click hòa vốn $FC$ (`300k/tháng`)** | `1,051` click (`36/ngày`) | **`259` click (`9/ngày`)** | `77` click (`3/ngày`) |
| **Click đạt `10M đ` lợi nhuận ròng/tháng** | `36,073` click (`1,203/ngày`) | **`8,875` click (`296/ngày`)** | `2,631` click (`88/ngày`) |

> **Nhận xét quản trị:** Ở Base (`1,165.6đ/click`), chỉ cần `9 click/ngày` là đủ trả tiền VPS `300k/tháng`, nhưng để đạt `10M đ/tháng` cần `~296 click/ngày` (~`7,396` thành viên tích cực ở `1.2` click/tháng). Đây là lý do **Tầng 1 đóng vai trò bệ phóng chứng minh giá trị & tạo dòng tiền đầu tiên**, không phải đích đến mở rộng nhân sự đơn độc.

#### D. Ma trận Độ nhạy `3 × 3` Tầng 1 (Biến thiên $CVR_{raw}$ × $R_{attr}$ trên nền Base)
*Giá trị trong ô: **Blended Net EPC (`đ/click`) / Số click/ngày để đạt `10M đ` ròng/tháng***

| $CVR_{raw}$ \ $R_{attr}$ (Giữ Last-Click) | `55%` (Rò rỉ App nặng) | `75%` (Base) | `90%` (Giờ vàng / Link chuẩn) |
|---|---:|---:|---:|
| **`1.96%`** (`0.7×` Base) | `649.6 đ` / `533/ngày` | `847.5 đ` / `408/ngày` | `995.9 đ` / `347/ngày` |
| **`2.80%`** (`1.0×` Base) | `882.8 đ` / `392/ngày` | **`1,165.6 đ` / `296/ngày`** | `1,377.6 đ` / `251/ngày` |
| **`3.64%`** (`1.3×` Base) | `1,116.1 đ` / `310/ngày` | `1,483.7 đ` / `233/ngày` | `1,759.4 đ` / `196/ngày` |

### 1.6 Lộ trình Thực thi & Phân bổ Nguồn lực Thực tế (Tầng 1 — 1 Người Vận hành, `~30–35h/tuần`)
- **Tuần 1 (Ngày 1–7 — Vệ sinh P0, Hạ tầng 24/7 & Kiểm tra AT Ngày 1 | `~28–32h`, `0` outreach B2B):**
  - Thuê 1 VPS `AZDIGI Platinum-3` (`231k–347k đ/tháng`, `[EXT-49]`) + tên miền (`~200k/năm`) + Cloudflare Named Tunnel cố định (`PUBLIC_BASE_URL`).
  - Thực hiện đủ 8 bước P0 trong `docs/keep_kill_pivot_audit.md` (vá toàn bộ 9 điểm `_decorate_affiliate_url` trong `routes.py`, `telegram.py:564-575, 700`, `PreviewApp.tsx`, khóa 4 route admin, tắt `?sim=1`, sửa nút `localStorage`, hoán đổi 13 link `shorten.asia`/`go.isclix.com` trong `task6a` sang `/go/{click_code}`). **Ngừng mọi việc sửa CSS/UI Board.**
  - **Kiểm tra Ngày 1 trên AccessTrade (`pub2.accesstrade.vn` `[EXT-71]`):** ghi nhận bảng tỷ lệ thật `cellphones_cps` (tách riêng flagship Apple/Samsung vs phụ kiện) và payout `shopeepay_cpr`, `beapp_ios/android`; hiệu chỉnh lại giả định `Base` nếu lệch `>20%`.
  - Hoàn tất Task 5 Step 1 (`<15p` `NATIVE_CART_UNLOCKED`) + Step 2 (nộp `affiliate.shopee.vn` cá nhân) + nạp `8–16` URL peer `FPTShop`/`TGDĐ` (`retail_vn.py`).
- **Tuần 2–3 (Ngày 8–21 — Kéo Traffic Tầng 1 & Thăm dò Concierge B2B có Trần | `~30–35h/tuần`):**
  - **Tầng 1 (`~15–18h/tuần`):** Phát hành tuần tự `exports/phase_b/task6a_telegram_deal_pack.md` (`12` bài Telegram `/go/` + `10` Deal Card PNG + `6` bài thảo luận FB/Threads không nhồi link trực diện). Kiểm toán SQL Ngày 9 (`span_days >= 7.0`): nếu `9/10` flagship CellphoneS đứng giá `0%`, xoay trọng tâm sang phụ kiện/gia dụng `150k–400k` & `s.shopee.vn` Xtra (nếu đã duyệt). Chỉ quay tối đa `<= 3h/tuần` video ngắn nếu `NATIVE_CART_UNLOCKED = True`. *(Mục tiêu D30 thực tế: `>= 50` thành viên thật & `>= 200–300` click sạch; mốc `~7,396` thành viên ở Mục 1.5 chỉ là quy mô dài hạn cho `10M đ/tháng`.)*
  - **Tầng 2 Zero-Code Concierge (`~10–12h/tuần`, tối đa `<= 5` outreach/ngày):** Chạy `exports/phase_b/task7_b2b_outreach_kit.md` rải đều `25–30` leads trong `10–14` ngày (không dồn cùng Tuần 1 P0).
- **Tuần 4–7 (Ngày 22–45+ — Nuôi Lịch sử Sạch & Chốt Cổng `D30` / `D45` | `~15–20h/tuần`):**
  - Duy trì lịch quét 24/7 (`span_days >= 30–45`), đối soát `Pending EPC_adj` tại D30 (`>= 400đ/click`) và `Approved / Pending` tại D45–60 (`[EXT-19]`, chu kỳ ngày 18 & 25 `[EXT-71]`), đồng thời kiểm tra điều kiện mở khóa kỹ thuật Tầng 2 (Mục 2.6).

### 1.7 Tiêu chí Stage-Gate Chuyển Tầng (Tầng 1 → Tầng 2)
*Áp dụng ngay trên `exports/phase_b/task8_kpi_gate_tracker.csv` và `affiliate_economics.py:262-271`:*
- **`GO` (Khởi động Tầng 2 song song & duy trì Tầng 1):** Sau `>= 200–300` unique non-bot click (`/go/`):
  - `Pending EPC_adj >= 400đ/click` (lúc D30, với công thức khấu trừ `0.70 × 0.90`),
  - `Effective CVR >= 2.0%`,
  - `Approved / Pending >= 65–70%` (tại D45–60),
  - Đạt tối thiểu `>= 50` thành viên thật trên `@affconsole` và có ít nhất `1` khoản rút thực tế `>= 200,000đ` từ AccessTrade/Shopee.
- **`HOLD / PIVOT` (Giữ Tầng 1 ở mức bán tự động, dồn trọng tâm sang Tầng 2 B2B):** Nếu CTR tốt (`>= 2%`) nhưng `Effective CVR < 1.0%` do bị Livestream/Video đè Last-Click, hoặc `cellphones_cps` biến động giá quá ít (`< 2` SKU giảm giá/tuần).
- **`KILL` nhánh B2C (Đóng băng kênh Deal B2C, chuyển 100% nguồn lực sang Tầng 2 B2B):** Sau `>= 300` click trên domain cố định mà `Approved EPC < 200đ/click` và không duyệt được `s.shopee.vn` Xtra lẫn `NATIVE_CART_UNLOCKED = False`.

### 1.8 Tuân thủ Pháp lý 2026 (Tầng 1)
- **Luật TMĐT `122/2025/QH15` + NĐ `248/2026/NĐ-CP` (Điều 14, 23, 26, `[EXT-33]`, `[EXT-69]`):** Hoàn thành e-KYC định danh chính chủ với AccessTrade/Shopee; chỉ đẩy link hàng chính hãng (`CellphoneS`, `Shopee Mall`, `TGDĐ`), từ chối hàng không rõ nguồn gốc; thiết lập quy trình gỡ link vi phạm ngay lập tức. Về nghĩa vụ `online.gov.vn` (hiệu lực `01/07/2026`, chuyển tiếp tới `30/06/2027`): website công khai `/`, `/cong-cu`, `/deal/{sku_id}` **không có chức năng đặt hàng trực tuyến** và **không cho bên thứ ba mở gian hàng** thuộc diện miễn trừ `Thông báo`/`Đăng ký` BCT `[EXT-69]`, nhưng phải công bố minh bạch thông tin chủ sở hữu & phương pháp so sánh trên `/chinh-sach`.
- **Luật Quảng cáo sửa đổi `75/2025/QH15` (`[EXT-35]`):** Mọi bài đăng Telegram, `/cong-cu`, `/chinh-sach` phải ghi rõ công bố tiếp thị liên kết; mọi khẳng định *"giảm thật X%"* hoặc *"rẻ hơn nơi khác Y đ"* phải lưu snapshot có dấu thời gian trong `price_intervals` làm bằng chứng chứng minh hợp pháp; cấm `?sim=1` trên production.
- **Luật Thuế 2026 (`[EXT-23]`):** Chấp nhận khấu trừ `10%` (`5%` VAT + `5%` TNCN) từ `01/10/2026`; nếu tổng doanh thu affiliate năm `<= 1 tỷ đ`, nộp tờ khai `Mẫu 01/TKN-CNKD` và hồ sơ hoàn thuế theo Điều 10 NĐ `117/2025/NĐ-CP`.
- **QĐ `2345/QĐ-NHNN` & Thông tư `17/2024/TT-NHNN` (`[EXT-62]`):** Trên `OPP_05`, chỉ giới thiệu ưu đãi ví/ngân hàng số chính chủ, tuyệt đối cấm dụ mở tài khoản ảo/tặng tiền kích hoạt sai quy định.

### 1.9 Danh sách Việc Cấm Làm Riêng cho Tầng 1
1. **Cấm** đăng hoặc đẩy bất kỳ voucher/link `go.isclix.com` Shopee/Tiki nào khi chưa có chiến dịch được duyệt (`0đ` hoa hồng).
2. **Cấm** chạy Facebook Ads / TikTok Ads / Zalo ZNS (`200–800đ/tin`, `[EXT-30]`) để kéo traffic vào Tầng 1 trước khi EPC thực tế chứng minh vượt `2,000đ/click` trên đơn Xtra không trần.
3. **Cấm** rải link affiliate trực tiếp trong bài đăng Facebook (reach rơi còn `0.20%`, `[EXT-29]`) hoặc spam cold DM Telegram (nguy cơ `@SpamBot` `PeerFlood`).
4. **Cấm** tốn thêm giờ công làm UI/CSS web hoặc đóng gói Chrome Extension B2C cho Tầng 1.

---

## TẦNG 2: Micro-SaaS Canh Giá Đối Thủ, MAP Phá Giá & Radar Kèo Thật (KOC / Shop Mall / Brand / SME)

### 2.1 Chân dung Khách hàng Trả tiền & Điểm đau (`Paying ICP & Pain Points`)
Dữ liệu thị trường chứng minh **hai phân khúc có nỗi đau đủ lớn để trả tiền định kỳ**, tránh bẫy gói giá quá rẻ dưới `$50/tháng` bị churn `5–10%+/tháng` (`[EXT-54]`):
1. **ICP 2A — Brand Ops / Nhà phân phối chính hãng / Gian hàng Mall (`Chủ lực — 699k–1.49M đ/tháng`):**
   - *Bối cảnh:* Số shop có đơn trên TikTok Shop tăng lên `221,848` (`[EXT-02]`), phí sàn vọt lên `34.5–68.8%` (`[EXT-25]`) khiến đại lý xả hàng dưới giá sàn (`MAP`) và KOC "đạp giá" phá nát hệ thống phân phối (`[EXT-59]`). Các bộ công cụ lớn như Metric.vn (Advanced/Premium/Enterprise báo giá riêng `[EXT-10]`) hay YouNet EcomHeat quá đắt và thiên về ước lượng GMV vĩ mô hơn là **cảnh báo phá giá thực trả sau voucher 3 lớp theo từng giờ**.
   - *Điểm đau:* Nhân sự Trade Marketing / E-com Ops phải mở tay hàng chục tab chuỗi lớn (`CellphoneS`, `FPTShop`, `TGDĐ`, `Tiki`) và sàn để kiểm tra ai đang bán phá giá trước Ngày Đôi/Payday.
2. **ICP 2B — KOC Công nghệ–Gia dụng & Chủ shop SME (`Gói Năm / Quý — 199k đ/tháng` = `1.99M đ/năm`):**
   - *Bối cảnh:* KOC sống bằng Shopee Xtra & TikTok Targeted Plan (`15–25%`, `[EXT-60]`), chịu trách nhiệm pháp lý theo Luật `75/2025/QH15` (`[EXT-35]`) và áp lực chỉ số PPS. Các công cụ nghiên cứu TikTok như EchoTik (`$9.90–$29.10/tháng`, `[EXT-55]`) hay Atosa/AutoShopee (`200k–500k/tháng`, `[EXT-56]`) xác thực khả năng chi trả `200k–500k đ/tháng` của nhóm này.
   - *Điểm đau:* Cần biết chính xác chuỗi/shop nào vừa giảm giá thật `>= 4%` và chứng minh lịch sử giá để lên video đúng nhịp mà không bị tố "kèo giảm giá ảo".

### 2.2 Đề xuất Giá trị & Lợi thế Phòng thủ (`Value Prop & Moat`)
- **Giá trị cốt lõi:** **"Cảnh báo giá thực trả 3 lớp & Vi phạm MAP trong 15–60 phút với chi phí thấp hơn 5–10 lần công cụ Enterprise"**. Trong khi đối thủ chỉ ghi nhận giá niêm yết hoặc ước lượng doanh số tháng, DealTruth bóc tách: `Giá niêm yết` → `Giá bán thực` → `Giá sau voucher công khai` → `Ưu đãi thẻ/trả góp có điều kiện` (`[REPO:main:apps/api/src/dealtruth/engine/voucher.py:1-164]`) và phát hiện 5 bẫy thao túng giá (`T1–T5`).
- **Lợi thế phòng thủ (Moat):**
  1. **Chi phí thu thập `0đ` proxy trên chuỗi bán lẻ công khai VN:** `retail_vn.py` + `circuit_breaker.py` + `drift_detector.py` theo dõi liên tục CellphoneS, FPTShop, TGDĐ, Tiki với chi phí gần bằng `0đ`, tạo biên lợi nhuận gộp `~78%–85%`.
  2. **Bằng chứng tuân thủ Luật Quảng cáo `75/2025/QH15`:** Mỗi cảnh báo kèm ảnh/snapshot có dấu thời gian từ `price_intervals`, giúp Brand/KOC có hồ sơ chứng minh hợp lệ khi thực hiện đối chiếu giá (`[EXT-35]`).

### 2.3 Cơ chế Tạo Doanh thu & Cấu trúc Giá (`Revenue Model & Pricing`)
Thiết kế 3 gói nhằm **đánh bại vực thẳm churn `<$50/tháng` (`6.0%–7.1%/tháng` median; AI-native `23%` GRR `[EXT-54]`)** và **bẫy proxy Playwright (`10–30 GB/10k` trang, `[EXT-46]`)** *(mọi mức giá niêm yết dưới đây là **chưa gồm VAT**; khi xuất Hóa đơn GTGT qua `Công ty TNHH` cộng thêm `10%` VAT sau `31/12/2026` `[EXT-65]`, `[EXT-66]`)*:

| Gói dịch vụ | Mức giá niêm yết (VND / USD) | Chu kỳ thanh toán bắt buộc | Hạn mức & Nguồn dữ liệu | Giá trị cốt lõi bán ra |
|---|---|---|---|---|
| **Gói A: KOC / Shop SME Radar** | **`199,000đ/tháng`** (`$7.70/mo`) | **Chỉ thu Quý (`597k`) hoặc Năm (`1,990,000đ/năm` = `165.8k/tháng`, tặng 2 tháng)** — pattern Metric eReport/AutoShopee `[EXT-09]`, `[EXT-56]` | `30` SKU trên chuỗi bán lẻ công khai (`CellphoneS`, `FPTShop`, `TGDĐ`, `Tiki`); quét 6h/lần (`0đ` proxy) | Báo Telegram + CSV khi đối thủ/chuỗi giảm giá thật; bằng chứng làm content KOC |
| **Gói B: Brand / Mall MAP Monitor *(Chủ lực)*** | **`699,000đ/tháng`** (`$27.04/mo`) | Tháng (`699k`) hoặc Năm (`6,990,000đ/năm`) | `150` SKU đa chuỗi + đối chiếu shop sàn (HTTP API/Feed + on-browse capture); quét 2h/lần (15p ngày đôi) | Phát hiện đại lý **"bán phá giá dưới MAP"** sau khi cộng trừ voucher; xuất PDF/PNG bằng chứng tức thì |
| **Gói C: Agency / Distributor Pro** | **`1,490,000đ/tháng`** (`$57.64/mo`) | Tháng (`1.49M`) hoặc Năm (`14,900,000đ/năm`) | `500` SKU + dữ liệu bổ sung có kiểm soát (`DataImpulse` HTTP/on-browse) + Webhook/Telegram nhóm riêng | Quản lý danh mục nhiều nhãn hàng, báo cáo ma trận chênh giá hàng tuần + API/Webhook chuẩn |

### 2.4 Thực trạng Ràng buộc & Phương án Thay thế / Mở khóa Cụ thể
- **Ràng buộc hiện tại:** (a) Repo có **`0` dòng code multi-tenant** (`users`, `tenants`, `billing`, quota enforcement đều chưa có trong `db/schema.py`); (b) Server không cào được trực tiếp Shopee/TikTok Shop do mã chặn `90309999` (`[EXT-64]`) và `SHOPEE_AFF_APP_ID` chưa duyệt; (c) `0/30` khách hàng B2B đã tiếp cận (`task8_kpi_gate_tracker.csv:7`).
- **Phương án thay thế & Mở khóa cụ thể:**
  1. **Giai đoạn 0 (Concierge Zero-Code trong `exports/phase_b/task7_*`):** Gửi ảnh `dealtruth_b2b_sample_brief.png` và 2 file CSV (`120` mốc giá thật, `7` nhóm SKU) cho `25–30` Brand Ops/Đại lý/KOC theo kịch bản *Mom Test*. Khách trả tiền dùng dịch vụ **giao file CSV + cảnh báo Telegram riêng do hệ thống single-tenant hiện tại xuất ra** (`0` dòng code multi-tenant trước khi có `>= 3` khách chuyển khoản).
  2. **Giải bài toán dữ liệu Shopee/TikTok mà không đốt tiền Playwright:**
     - *Phương án 1 (Mặc định):* Tập trung vào **chuỗi bán lẻ công khai + Tiki + Dữ liệu hãng** (`0đ` proxy) cho Brand Tech/Gia dụng (nơi 70% trận chiến giá diễn ra giữa CellphoneS/FPT/TGDĐ/Mall).
     - *Phương án 2 (Khi Brand/Agency trả gói `>= 699k–1.49M đ/tháng` và bắt buộc đòi dữ liệu shop Shopee/TikTok):* Do HTTP-only proxy (`DataImpulse` `$1.00/GB`, `[EXT-46]`) gần như chắc chắn bị chặn bởi mã lỗi `90309999` và chữ ký JS động (`af-ac-enc-dat`, `x-sap-sec`, `[EXT-64]`), **phương án khả thi không dùng Playwright** là **Chrome Extension opt-in của chính khách hàng (`apps/extension/`)** sau khi đã **tắt chế độ mở ngầm 15 tab (`service_worker.ts:80-81`) và khóa về chế độ thu thập thụ động 1 tab do nhân viên Brand tự mở** (`0đ` proxy, tránh rủi ro khóa tài khoản Seller). HTTP-only `DataImpulse` (`<= 1 GB/seat/tháng` = `25,850đ`) chỉ dùng bổ trợ cho endpoint không yêu cầu JS signing; **tuyệt đối không chạy Playwright đại trà**.
     - *Phương án 3 (Ghép SKU đa sàn chi phí thấp):* Khi danh mục khách hàng mở rộng vượt rule hiện tại của `entity_resolution.py` (`1,515` dòng), bổ sung bước xác minh bằng `GPT-6 Luna` / `Gemini 2.5 Flash-Lite` (`~$0.05/1,000` cặp sản phẩm `[EXT-47]`, `[EXT-48]`) sau lọc `pg_trgm`.

### 2.5 Mô hình Đơn vị Kinh tế Chi tiết — Tầng 2 (`Unit Economics`)

#### A. Bảng Giả định Đầu vào (`25,850 VND/USD`)
| Tham số đầu vào | Ký hiệu | Bear | Base | Bull | Căn cứ & Nguồn kiểm chứng |
|---|---|---:|---:|---:|---|
| Cơ cấu gói khách hàng (A `199k` / B `699k` / C `1.49M`) | $Mix$ | Lệch SME (`~249k` TB) | `60% A / 30% B / 10% C` | `30% A / 50% B / 20% C` | Thực tế WTP VN `200k–1.5M` (`Atosa`, `AutoShopee`, `Prisync` `[EXT-39]`, `[EXT-56]`); giả định thu theo giá niêm yết/quý chưa gồm VAT (xem kiểm định giảm giá gói năm ở Mục 2.5.C) |
| **ARPA Gộp (`Gross ARPA`, VND/seat/tháng)** | $ARPA_g$ | `249,000` | `478,100` | `707,200` | Tính theo tỷ trọng gói (`~$9.63` / `$18.50` / `$27.36`) |
| Dự phòng thuế & phí cổng thanh toán | $\tau$ | `10.0%` | `10.0%` | `10.0%` | `mmo_opportunity_matrix.yaml:427` (giá niêm yết chưa gồm VAT; dự phòng phí cổng/thuế GTGT khấu trừ hoặc nghĩa vụ HKD) |
| **COGS Biến đổi / seat / tháng (`VND`)** | $COGS_{var}$ | `85,000` | `95,000` | `125,000` | HTTP retail `0đ` + dự phòng `0.5–1.5 GB` DataImpulse `$1/GB` (`~13k–39k đ`) + LLM ER (`~5k–13k đ`) + CSKH/vận hành (`~50k–70k đ`) `[EXT-46]`–`[EXT-48]` |
| Chi phí cố định Stack (`VND/tháng`) | $FC$ | `400,000` | `400,000` | `1,000,000` | `AZDIGI Platinum-3` + backup (`400k`); Bull nâng lên VPS/Managed DB (`1M đ`) `[EXT-49]` *(chưa gồm `FC_entity` khi xuất HĐĐT B2B, xem Mục 2.5.C)* |
| Tỷ lệ rời bỏ hàng tháng (`Monthly Churn`) | $c$ | `10.0%` | `5.0%` | `3.0%` | ChartMogul: `<$25/mo` `6.0%`, `$25–$100/mo` `7.1%` median; giảm nhờ gói năm & Brand MAP `[EXT-54]` |
| Hệ số hiệu chỉnh Churn dồn đầu kỳ | $\kappa$ | `0.80` | `0.80` | `0.80` | Churn dồn ở cohort đầu kỳ (`15.7%` nhóm sớm nhất, `25%` ở mốc `6–12` tháng theo CustomerScore; ChartMogul ghi nhận khách hàng mới rời nhanh hơn khách lâu năm nên không dùng $1/c$ tuyến tính thô `[EXT-54]`) |
| **CAC Toàn phần (`Founder Sales + Onboarding`)** | $CAC$ | `900,000` | `1,100,000` | `1,200,000` | Công outreach trực tiếp `15–20` leads + setup mẫu CSV/Telegram cho 1 khách chốt |

#### B. Công thức Đại số Tầng 2
- $ARPA_{net} = ARPA_g \times (1 - \tau)$
- $\text{Contribution Margin (CM / seat)} = ARPA_{net} - COGS_{var}$ ; $\text{Gross Margin (\%)} = \frac{CM}{ARPA_{net}} \times 100$
- $\text{CAC Payback (tháng)} = \frac{CAC}{CM}$
- $\text{LTV (điều chỉnh dồn đầu kỳ)} = \frac{CM}{c} \times \kappa$ ; $\text{LTV:CAC} = \frac{\text{LTV}}{CAC}$
- $\text{Seats hòa vốn chi phí cố định} = \left\lceil \frac{FC}{CM} \right\rceil$ ; $\text{Seats đạt } 10\text{M / } 30\text{M đ ròng} = \left\lceil \frac{\text{Target} + FC}{CM} \right\rceil$

#### C. Kịch bản Bear / Base / Bull — Tầng 2
| Chỉ tiêu Kinh tế | Bear | Base | Bull |
|---|---:|---:|---:|
| **ARPA Ròng ($ARPA_{net}$, `đ` / USD)** | `224,100 đ` (`$8.67`) | **`430,290 đ`** (`$16.65`) | `636,480 đ` (`$24.62`) |
| **Lãi gộp đóng góp ($CM$ / seat / tháng)** | `139,100 đ` | **`335,290 đ`** | `511,480 đ` |
| **Biên lợi nhuận gộp (`Gross Margin %`)** | `62.1%` | **`77.9%`** | `80.4%` |
| **CAC Payback (tháng)** *(Mục tiêu `<6–9` th.)* | `6.47` tháng | **`3.28` tháng** | `2.35` tháng |
| **LTV (`đ` / USD)** | `1,112,800 đ` (`$43.05`) | **`5,364,640 đ`** (`$207.53`) | `13,639,467 đ` (`$527.64`) |
| **LTV : CAC** *(Chuẩn sớm `>=2.5x–3x`)* | **`1.24x`** *(Rủi ro)* | **`4.88x`** | **`11.37x`** |
| **Số khách hòa vốn $FC$** | `3` seats | **`2` seats** | `2` seats |
| **Số khách đạt `10M đ` lợi nhuận ròng/tháng** | `75` seats | **`32` seats** | `22` seats |
| **Số khách đạt `30M đ` lợi nhuận ròng/tháng** | `219` seats | **`91` seats** | `61` seats |

> **Kiểm định Độ nhạy Chính sách Giá Năm & Chi phí Pháp nhân / Hóa đơn Điện tử (B2B VAT E-Invoice):**
> 1. *Nếu 100% khách chọn gói năm (`1,990k / 6,990k / 14,900k đ/năm`, chiết khấu `16.67%`):* Base $ARPA_g$ giảm từ `478,100đ` xuống **`398,417đ/tháng`** → $ARPA_{net} = 358,575đ$, $CM = 263,575đ$, **Gross Margin = `73.5%`** (vẫn vượt ngưỡng `>= 70%`), `Payback = 4.17` tháng, `LTV = 4,217,200đ`, **`LTV:CAC = 3.83x`**, hòa vốn $FC$ `2` seats, đạt `10M`/`30M` ở `40`/`116` seats.
> 2. *Bước nhảy Chi phí Cố định khi xuất Hóa đơn Điện tử B2B (`HKD` vs `Công ty TNHH`):* Giai đoạn Concierge ban đầu (`<= 1 tỷ đ/năm`, `[EXT-66]`) không cần xuất HĐĐT nếu khách KOC không yêu cầu. Khi khách Brand (`699k`) / Agency (`1.49M`) yêu cầu hóa đơn khấu trừ VAT đầu vào, theo Điều 8 NĐ `123/2020` & NĐ `70/2025` `[EXT-65]`, **`Hộ kinh doanh` (`HKD`) chỉ xuất được `Hóa đơn bán hàng`** (không có VAT khấu trừ; giả định `FC_entity = +500k` → `FC = 900k/tháng`, hòa vốn Base **`3` seats**, gói năm `4` seats), muốn xuất **`Hóa đơn GTGT` (`10%` sau `31/12/2026` `[EXT-66]`) bắt buộc lập `Công ty TNHH`** với chi phí kế toán dịch vụ + Viettel SInvoice + Viettel-CA **`~900k–1.5M đ/tháng`** `[EXT-67]` (`FC` tăng `+1.2M` lên `1,600k/tháng` → hòa vốn Base **`5` seats**, gói năm `7` seats, đạt `10M` ở `35` seats). Bù lại, `Công ty TNHH` thành lập mới lần đầu được **miễn `0%` thuế TNDN `3` năm** (`NĐ 20/2026`, `Luật 33/2026`) và hưởng thuế suất **`15%`** cho doanh thu `<= 3 tỷ/năm` (`Luật 67/2025`, `[EXT-68]`). Đây là lý do **Cổng Kỹ thuật Multi-tenant (`>= 2.0M đ/tháng` MRR)** được đặt cao hơn ngưỡng hòa vốn pháp nhân.

#### D. Ma trận Độ nhạy `3 × 3` Tầng 2 (`Monthly Churn` × `Chiến lược Crawl / Proxy COGS` tại Base ARPA `478.1k` / Net `430.3k`, CAC `1.1M`)
*Chứng minh bằng số học tại sao **CẤM** dùng Playwright hàng loạt cho gói `<500k đ/tháng`. Giá trị trong ô: **CM / seat (`GM%`) | LTV:CAC***

| Churn \ Chế độ Thu thập dữ liệu | Retail HTTP (`COGS 65k`: `0đ` proxy + CSKH) | Hybrid HTTP + Opt-in (`COGS 95k`, Base) | **BẪY Playwright 15GB (`COGS 450k` = `~15 GB × $1/GB` + CU)** |
|---|---|---|---|
| **`10.0%/tháng`** (SME tháng lẻ) | `365,290đ (84.9%)` \| `2.66x` | `335,290đ (77.9%)` \| `2.44x` | **`-19,710đ (-4.6%)` \| `-0.14x` (Âm)** |
| **`5.0%/tháng`** (Base: Năm + Brand MAP) | `365,290đ (84.9%)` \| `5.31x` | **`335,290đ (77.9%)` \| `4.88x`** | **`-19,710đ (-4.6%)` \| `-0.29x` (Âm)** |
| **`3.0%/tháng`** (Bull: Brand/Agency) | `365,290đ (84.9%)` \| `8.86x` | `335,290đ (77.9%)` \| `8.13x` | **`-19,710đ (-4.6%)` \| `-0.48x` (Âm)** |

> **Kết luận từ ma trận độ nhạy:** Nếu để 1 seat `478k` tiêu tốn `15 GB` proxy Playwright/tháng (`$15` ~`388k đ` + compute = `450k` COGS), biên gộp lập tức rơi xuống **`-4.6%`** (`lỗ ròng` mỗi khách mới) — và khi biên đóng góp âm, churn càng thấp (`10% → 3%`) thì lỗ lũy kế càng phình to (`-0.14x → -0.48x`). Vì vậy bắt buộc khóa chế độ HTTP-first + Opt-in cho mọi gói dưới `1M đ/tháng`.

### 2.6 Lộ trình Thực thi & Phân bổ Nguồn lực Thực tế (Tầng 2)
- **Pha 2.1 (Từ Tuần 2–3 sau khi xong P0 Tầng 1, tối đa `<= 5` outreach/ngày — Concierge Zero-Code):**
  - Chạy `exports/phase_b/task7_b2b_outreach_kit.md` rải đều trong `10–14` ngày: tiếp cận `25–30` Brand Manager/Shop/KOC (đạt `>= 15` cuộc trao đổi thật có gửi `dealtruth_b2b_sample_brief.png` & CSV).
  - Giao hàng bán thủ công cho các khách thử nghiệm đầu tiên (ưu tiên **Brand/Agency `699k–1.49M/tháng`** bên cạnh gói năm KOC `1.99M/năm`; tránh chỉ nhận `3` pilot rẻ `99k–199k`) bằng chính scheduler + Telegram channel riêng / CSV xuất từ DB hiện tại. **Chi phí code mới = `0đ`.**
- **Pha 2.2 (Cổng Mở Khóa Kỹ Thuật Multi-Tenant — `4–6` tuần kỹ thuật):**
  - **Điều kiện cứng trước khi sửa `db/schema.py`:** Phải đạt **`>= 3` khách Brand/Agency trả phí (`>= 699,000đ/tháng`/khách) HOẶC tổng doanh thu thu thật `>= 2,000,000đ/tháng` MRR duy trì qua `2` chu kỳ thanh toán liên tiếp** (loại bỏ bẫy `3 × 99k–199k = 297k–597k` dễ chết vì churn `<$50/mo` `[EXT-54]`), đồng thời hoàn tất đăng ký `Công ty TNHH` / phương án xuất `Hóa đơn GTGT` (`[EXT-65]`, `[EXT-67]`).
  - Bổ sung vào `db/schema.py` đúng 4 bảng tối giản: `tenants`, `tenant_subscriptions`, `tenant_watch_skus` (quota SKU per tenant), `alert_destinations` (Telegram chat ID / **Webhook nội địa tùy chọn của khách hàng** để tránh truyền qua Telegram ngoài VN) + API Key/JWT auth tối giản.
  - Tái sử dụng `platform/runner.py` (chia sẻ crawl job theo canonical SKU để `1` lần cào phục vụ nhiều tenant — giữ `COGS_var` gần hằng số).
  - Mở tính năng xuất **Audit Receipt PDF/PNG có dấu thời gian** phục vụ bộ phận Trade Marketing/KOC làm bằng chứng Luật `75/2025/QH15`.

### 2.7 Tiêu chí Stage-Gate Chuyển Tầng (Tầng 2 → Tầng 3)
- **`GO` (Khởi động đóng gói API/MCP Tầng 3):**
  1. Đạt tối thiểu **`>= 10` khách hàng B2B trả tiền đang hoạt động** (trong đó có `>= 3` khách gói Brand/Agency `>= 699k/tháng`) hoặc **`MRR >= 5,000,000đ`**,
  2. Tỷ lệ duy trì (retention) sau tháng thứ 2 đạt `>= 80%` (churn thực tế `<= 5–6%/tháng`),
  3. **Kho dữ liệu thật (`price_intervals` + `sku_deal_snapshots`) đạt `>= 90` ngày lịch sử sạch liên tục** trên `>= 300–500` SKU đa chuỗi/đa sàn có tỷ lệ lỗi parser `< 5%` (`drift_detector.py`),
  4. Ít nhất `2` khách hàng/đối tác hỏi yêu cầu kết nối dữ liệu tự động qua **JSON API / Webhook / AI Agent**.
- **`HOLD / PIVOT`:** Có `3–9` khách trả tiền nhưng `100%` đòi dữ liệu Shopee/TikTok mà phương án on-browse extension không đáp ứng được → kiểm tra lại mức giá `>= 990k–1.49M đ/tháng` bù chi phí `DataImpulse` trước khi viết thêm code.
- **`KILL` Tầng 2 SaaS:** Sau `>= 15` cuộc trao đổi thật kèm file CSV/PNG mẫu mà thu về `< 1` khách trả tiền (`task7_b2b_outreach_kit.md:71`) → đóng vĩnh viễn hướng Micro-SaaS tự phục vụ, giữ crawler làm công cụ nội bộ hoặc dịch vụ tùy biến đơn chiếc.

### 2.8 Tuân thủ Pháp lý 2026 (Tầng 2)
- **Luật Quảng cáo `75/2025/QH15` (`[EXT-35]`):** Định vị sản phẩm Tầng 2 như **công cụ cung cấp dữ liệu tham chiếu giá thị trường & tài liệu chứng minh hợp pháp** cho Brand/KOC khi thực hiện quảng cáo so sánh; mọi báo cáo phải gắn rõ timestamp `last_confirmed_at` và URL nguồn công khai.
- **Luật BVDLCN `91/2025/QH15` + NĐ `356/2025/NĐ-CP` + NĐ `330/2026/NĐ-CP` (`[EXT-34]`, `[EXT-63]`, `[EXT-70]`):** Không cào dữ liệu cá nhân người mua cuối (`0%` shopper PII: tên/SĐT/bình luận). Tuy nhiên, dữ liệu tài khoản khách hàng B2B (`email công việc`, `Telegram chat_id` truyền qua máy chủ Telegram ngoài VN) thuộc diện **`dữ liệu cá nhân cơ bản` tối thiểu (`minimal-B2B-contact-PII`)** chứ không phải "0% PII" tuyệt đối; dù doanh nghiệp siêu nhỏ `<100,000` chủ thể dữ liệu được hoãn Điều 21, 22, 33(2), **Điều 20 chuyển dữ liệu xuyên biên giới và nghĩa vụ đồng ý rõ ràng vẫn áp dụng** `[EXT-70]`. Bắt buộc công bố thông báo quyền riêng tư & xin đồng ý minh bạch (không tick sẵn) trên `/chinh-sach`, lưu DB chính tại VPS Việt Nam (`AZDIGI`), cung cấp tùy chọn **Webhook nội địa** trong `alert_destinations` để khách hàng doanh nghiệp không dùng Telegram vẫn nhận cảnh báo 100% trong nước. Về **Luật TMĐT `122/2025/QH15` (`[EXT-69]`):** thu tiền qua tư vấn + hợp đồng/chuyển khoản (không mở giỏ đặt hàng trực tuyến) tránh kích hoạt thủ tục `Thông báo` BCT tới khi triển khai thanh toán tự động trên web.
- **Luật SHTT `131/2025/QH15` (`[EXT-36]`):** Không sao chép hàng loạt mô tả/bộ ảnh thương mại có bản quyền để tái xuất bản như gian hàng cạnh tranh; chỉ trả metadata giá, biến động % và URL gốc về trang bán.

### 2.9 Danh sách Việc Cấm Làm Riêng cho Tầng 2
1. **Cấm** viết 1 dòng code multi-tenant, billing Stripe/PayOS hay React dashboard mới trước khi bán thủ công đạt **`>= 3` khách Brand/Agency (`>= 699k/tháng`) hoặc `>= 2.0M đ/tháng` MRR thu thật qua 2 tháng liên tiếp** (các pilot `99k–199k` trong `task7_b2b_outreach_kit.md:69` chỉ giao bằng CSV/Telegram thủ công, không kích hoạt mở khóa code).
2. **Cấm** bán gói tháng lẻ `99k–199k đ/tháng` kèm cam kết quét Shopee/TikTok 24/7 bằng Playwright (lỗ ngay ở biến COGS proxy và chết vì churn `10%/tháng`).
3. **Cấm** cạnh tranh trực diện về **"ước lượng doanh số / GMV toàn sàn"** với Metric.vn, Kalodata, YouNet ECI (`[EXT-08]`, `[EXT-41]`) — tập trung tuyệt đối vào **lịch sử giá 3 lớp, bẫy giảm giá ảo và kiểm soát phá giá MAP**.
4. **Cấm** mở rộng `entity_resolution.py` hoặc triển khai MinIO/ClickHouse (Phase 2 Data Platform) khi tổng số SKU hoạt động còn `< 10,000`.

---

## TẦNG 3: Price Truth & Net-Payment REST API + MCP Server (AI Shopping Agents & Fintech / Aggregators)

### 3.1 Chân dung Khách hàng Trả tiền & Điểm đau (`Paying ICP & Pain Points`)
Thất bại của Instant Checkout trong ChatGPT (`2026-03-24` OpenAI rút về discovery-first sau khi Walmart thấy tỷ lệ chuyển đổi rớt còn **`1/3`** `[EXT-50]`, `[EXT-51]`) cùng vụ Amazon kiện Perplexity (`11/2025`, `[EXT-53]`) chứng minh **AI Shopping Agent cần lớp dữ liệu "Kiểm chứng Giá thật & Toán học Thanh toán" trước khi chuyển hướng checkout**, chứ không cần bot đặt hàng hộ. Do ngân hàng thương mại VN bị khóa bởi tường rào pháp lý/thẩm định `6–18` tháng (`Thông tư 17/2024`, `83/2018`, `NĐ 356/2025`, `[EXT-62]`, `[EXT-63]`), Tầng 3 chia làm 2 đợt khách hàng tuần tự:

1. **Đợt 1 (Tầng vào nhanh — Tháng 1–6 của Tầng 3): AI Agent Developers, KOC Automation Builders (`n8n`/Make) & Aggregator / So sánh giá (`500k–1.29M đ/tháng`):**
   - *Bối cảnh:* `Keepa` bán API `€49–€11,099/tháng` kèm `keepa.com/mcp` (`[EXT-38]`), `SerpApi` bán `$25–$725/tháng` kèm Official MCP (`[EXT-42]`), `Metric.vn` quảng bá `API/MCP for AI` (`[EXT-08]`), còn `Shopee` đã ký ủng hộ chuẩn mở **UCP (`ucp.dev`)** hỗ trợ `/api/ucp/mcp` (`[EXT-52]`).
   - *Điểm đau:* LLM/AI Agent tự tìm sản phẩm tại VN bị ảo giác giá, không biết *"giảm 40%"* là thật hay giả so với nền `90` ngày, không phân biệt được giá niêm yết vs giá áp voucher điều kiện thẻ/thu cũ, và không tính được chi phí thực giữa VietQR vs thẻ hoàn tiền vs trả góp `0%`.
2. **Đợt 2 (Tầng mở rộng doanh nghiệp — Sau khi có `>= 90` ngày SLA & hạ tầng VN chuẩn): Loyalty Aggregators (`UrBox`, `AccessTrade`), Ví điện tử & Ngân hàng số Sandbox (`3.49M+ đ/tháng`):**
   - *Bối cảnh:* Các ngân hàng & ví như MoMo, ZaloPay, VNPay, MB Bank (`MB for Developers`), Techcombank (`UrBox`), VPBank/Cake đều có hệ sinh thái hoàn tiền/voucher (`[EXT-61]`), và Nghị định `94/2025/NĐ-CP` mở hành lang Sandbox Open API ngân hàng 2 năm (`[EXT-37]`).
   - *Điểm đau:* Ngân hàng muốn nhúng widget *"Mua đồ công nghệ với thẻ/trả góp bên mình tiết kiệm thật bao nhiêu so với giá đáy 90 ngày thị trường?"* nhưng không muốn tự nuôi team cào giá bán lẻ hay đụng rủi ro dữ liệu cá nhân.

### 3.2 Đề xuất Giá trị & Lợi thế Phòng thủ (`Value Prop & Moat`)
- **Giá trị cốt lõi:** **Stateless, Zero-PII "Price Truth & 3-Layer Payment-Math" REST API + Hosted MCP Server**. Cung cấp 4 công cụ chuẩn hóa cho AI Agent & Ứng dụng tài chính:
  1. `verify_price_truth(url | canonical_id)` → Trả JSON 3 lớp giá, `old_normal_30d/90d`, `min_90d`, mã bẫy `T1–T5` và điểm tin cậy (`confidence`).
  2. `compare_retail_anchors(query | model_code)` → So sánh tức thì giá thực trả giữa `CellphoneS`, `FPTShop`, `TGDĐ`, `Tiki` + chi phí sở hữu.
  3. `compute_net_payment_math(price_vnd, card_cashback, installment_fee, ewallet_promo)` → Trả bảng so sánh dòng tiền thực (`compute_opp05_checkout_optimization`) để AI/ví điện tử gợi ý phương thức thanh toán tối ưu.
  4. `check_promotion_validity(sku_id, voucher_rules)` → Kiểm tra ngưỡng tối thiểu và mức giảm thực tế không điều kiện.
- **Lợi thế phòng thủ (Moat):**
  1. **Kiến trúc Data-Plane 100% Phi-PII & Stateless:** Tầng truy vấn/trả lời API không nhận CCCD, số điện thoại, số thẻ hay lịch sử giao dịch ngân hàng (`platform/contracts.py`) — giúp đối tác Fintech dễ duyệt tích hợp hơn nhiều so với vendor xử lý dữ liệu khách hàng (`[EXT-34]`, `[EXT-63]`, `[EXT-70]`).
  2. **Dữ liệu chuỗi thời gian sạch `90+` ngày:** API chính thức của Shopee (`productOfferV2`) không có lịch sử giá (`[EXT-24]`), còn LLM không có trí nhớ giá thực theo ngày ở VN.

### 3.3 Cơ chế Tạo Doanh thu & Cấu trúc Giá (`Revenue Model & Pricing`)
Áp dụng mô hình **Token-Bucket / Credit Metering** kết hợp **Hosted MCP miễn phí theo gói API** (tham chiếu trực tiếp `Keepa API €49–€2,499/mo` `[EXT-38]` và `Prisync +20% API` `[EXT-39]`; mọi mức giá B2B dưới đây **chưa gồm VAT**, xuất `Hóa đơn GTGT` qua `Công ty TNHH` `[EXT-65]`):

| Gói API / MCP | Mức giá (VND / USD) | Hạn mức & Quy tắc Credit | Tốc độ & SLA | Đối tượng sử dụng |
|---|---|---|---|---|
| **Sandbox Free** | `0đ` (Giới hạn `500` credits/tháng) | Đọc tối đa `10` SKU/phút; bắt buộc gắn attribution | Không SLA | Dev thử nghiệm Claude/ChatGPT/n8n với MCP |
| **Builder / AI Agent** | **`499,000đ/tháng`** (`$19.30/mo`) | `25,000` credits/tháng (`1` credit = `verify_price_truth` / `payment_math`; `3` credits = `compare_retail_anchors`) | `30` req/phút + Hosted MCP `/mcp` | Dev làm Shopping Agent, KOC chạy workflow `n8n` tự động |
| **Growth / Aggregator** | **`1,290,000đ/tháng`** (`$49.90/mo` — ngang Keepa Starter `€49`) | `120,000` credits/tháng + Batch endpoint (`50` SKU/call) + Webhook giá chạm đáy | `120` req/phút + `99.0%` uptime | Site so sánh giá, cộng đồng deal, công cụ repricing/agency |
| **Fintech / Enterprise VN** | **`3,490,000đ/tháng`** (`$135.01/mo`) | `500,000` credits/tháng + Dedicated IP/mTLS + Lưu trữ 100% tại VN (`AZDIGI`) | `300+` req/phút + `99.5%` SLA + Tài liệu VDD/Pentest | Ví điện tử, nền tảng loyalty (`UrBox`), đối tác Sandbox ngân hàng NĐ `94/2025` |

### 3.4 Thực trạng Ràng buộc & Phương án Thay thế / Mở khóa Cụ thể
- **Ràng buộc hiện tại:** (a) **Repo có `0` dòng code Tầng 3** (chưa có MCP server, chưa có API key/rate-limit middleware cho bên thứ 3, chưa có billing); (b) Dữ liệu DB hiện tại mới chỉ là `53` SKU ở mức `3–4` ngày tuổi; (c) Tường rào thẩm định ngân hàng VN (`Thông tư 17/2024`, `83/2018`: kiểm thử thâm nhập, source escrow, VDD `[EXT-62]`) làm startup nhỏ không thể bán thẳng vào Core Banking ngày đầu.
- **Phương án thay thế & Mở khóa cụ thể:**
  1. **Tận dụng sẵn `schemas.py` + `sku_deal_snapshots` + `opp04_05.py`:** Khi qua Stage-Gate Tầng 2, chỉ cần bọc một FastAPI router `/api/v3/truth/*` + MCP Server chuẩn SSE/Streamable HTTP đọc trực tiếp từ `sku_deal_snapshots` (từ `Gold` layer đã dựng sẵn ở `db/schema.py:411-438`) và hàm `compute_opp05_checkout_optimization()`, tốn ít ngày công và tận dụng cache Redis/in-memory.
  2. **Đi đường vòng chiến lược trước tường rào Ngân hàng (`Circular 17/83`):** Đợt 1 bán cho **AI Developer / n8n KOC / Loyalty Aggregator / Trang tin công nghệ** (không đòi source escrow hay VDD ngân hàng). Đợt 2 dùng chính tập dữ liệu `1,000+` SKU và case study từ Đợt 1 để tham gia chương trình đối tác sandbox (NĐ `94/2025`, `[EXT-37]`) hoặc tích hợp qua lớp trung gian voucher/loyalty (`UrBox`, `AccessTrade`), giữ ranh giới **stateless không chạm dữ liệu định danh khách hàng ngân hàng**.
  3. **Tương thích chuẩn mở `UCP` (`/.well-known/ucp`):** Khi `ucp.dev` phổ biến tại VN (do Shopee đã endorse `[EXT-52]`), DealTruth mở sẵn endpoint metadata chuẩn `UCP` chỉ phục vụ *Verification & Math Capability* — không xử lý giỏ hàng thanh toán hộ.

### 3.5 Mô hình Đơn vị Kinh tế Chi tiết — Tầng 3 (`Unit Economics`)

#### A. Bảng Giả định Đầu vào (`25,850 VND/USD`)
| Tham số đầu vào | Ký hiệu | Bear | Base | Bull | Căn cứ & Nguồn kiểm chứng |
|---|---|---:|---:|---:|---|
| Cơ cấu khách hàng (`499k` / `1.29M` / `3.49M`) | $Mix$ | Lệch Builder (`~599k` TB) | `50% / 40% / 10%` | `25% / 50% / 25%` | Neo theo Keepa `€49+` & SerpApi `$25–$150` `[EXT-38]`, `[EXT-42]` |
| **ARPA Gộp (`Gross ARPA`, VND/client/tháng)** | $ARPA_g$ | `599,000` | `1,114,500` | `1,642,250` | Quy đổi: `$23.17` / `$43.11` / `$63.53` |
| Dự phòng thuế & phí thanh toán/hóa đơn | $\tau$ | `10.0%` | `10.0%` | `10.0%` | Chuẩn hóa đồng nhất cả 3 tầng |
| **COGS Biến đổi / client / tháng (`VND`)** | $COGS_{var}$ | `120,000` | `180,000` | `250,000` | `85%+` hit cache `sku_deal_snapshots` (`~0đ`); phần miss dùng incremental HTTP proxy (`$1/GB` DataImpulse `[EXT-46]`) + LLM ER (`$0.05/1k` `[EXT-47]`) + logging/support kỹ thuật |
| Chi phí cố định Cluster VN + Security (`VND/tháng`) | $FC$ | `650,000` | `1,200,000` | `2,500,000` | Bear `AZDIGI Platinum-4` (`455k` + monitoring `[EXT-49]`); Base App+DB VN (`1.2M`); Bull HA + log audit/pentest định kỳ (`2.5M`) |
| Tỷ lệ rời bỏ hàng tháng (`Monthly Churn`) | $c$ | `6.0%` | `3.5%` | `2.0%` | API infra tích hợp vào code/workflow nên dính chặt hơn UI SaaS (`3–5%` ở `$50–$250/mo`, `1.5–3%` ở cấp cao hơn `[EXT-54]`) |
| Hệ số hiệu chỉnh Churn | $\kappa$ | `0.85` | `0.85` | `0.85` | Giữ thận trọng biên độ rời bỏ giai đoạn đầu |
| **CAC Toàn phần (`DevRel + Docs + B2B Tech Sales`)** | $CAC$ | `2,500,000` | `3,200,000` | `4,000,000` | Chi phí tài liệu, repo mẫu MCP, hỗ trợ tích hợp sandbox & tiếp cận B2B/Fintech |

#### B. Công thức Đại số Tầng 3
- $ARPA_{net} = ARPA_g \times (1 - \tau)$
- $\text{CM / client} = ARPA_{net} - COGS_{var}$ ; $\text{Gross Margin (\%)} = \frac{CM}{ARPA_{net}} \times 100$
- $\text{CAC Payback (tháng)} = \frac{CAC}{CM}$
- $\text{LTV} = \frac{CM}{c} \times \kappa$ ; $\text{LTV:CAC} = \frac{\text{LTV}}{CAC}$
- $\text{Clients hòa vốn } FC = \left\lceil \frac{FC}{CM} \right\rceil$ ; $\text{Clients đạt } 20\text{M / } 50\text{M đ ròng} = \left\lceil \frac{\text{Target} + FC}{CM} \right\rceil$

#### C. Kịch bản Bear / Base / Bull — Tầng 3
| Chỉ tiêu Kinh tế | Bear | Base | Bull |
|---|---:|---:|---:|
| **ARPA Ròng ($ARPA_{net}$, `đ` / USD)** | `539,100 đ` (`$20.85`) | **`1,003,050 đ`** (`$38.80`) | `1,478,025 đ` (`$57.18`) |
| **Lãi gộp đóng góp ($CM$ / client / tháng)** | `419,100 đ` | **`823,050 đ`** | `1,228,025 đ` |
| **Biên lợi nhuận gộp (`Gross Margin %`)** | `77.7%` | **`82.1%`** | `83.1%` |
| **CAC Payback (tháng)** *(Mục tiêu `<6–9` th.)* | `5.97` tháng | **`3.89` tháng** | `3.26` tháng |
| **LTV (`đ` / USD)** | `5,937,250 đ` (`$229.68`) | **`19,988,357 đ`** (`$773.24`) | `52,191,062 đ` (`$2,019.00`) |
| **LTV : CAC** *(Mục tiêu `>=3:1`)* | **`2.37x`** | **`6.25x`** | **`13.05x`** |
| **Số khách hàng hòa vốn $FC$** | `2` clients | **`2` clients** | `3` clients |
| **Số khách hàng đạt `20M đ` lợi nhuận ròng/tháng** | `50` clients | **`26` clients** | `19` clients |
| **Số khách hàng đạt `50M đ` lợi nhuận ròng/tháng** | `121` clients | **`63` clients** | `43` clients |

> *Ghi chú Pháp nhân & Hóa đơn Điện tử Tầng 3:* Khách hàng Đợt 2 (`UrBox`, ví điện tử, Fintech Sandbox `3.49M+`) bắt buộc yêu cầu `Hóa đơn GTGT` từ `Công ty TNHH` phương pháp khấu trừ (`[EXT-65]`, với chi phí kế toán dịch vụ + Viettel SInvoice + Viettel-CA **`+1.2M đ/tháng`** `[EXT-67]`). Khi cộng vào $FC$: Base $FC$ tăng từ `1.2M` → `2.4M/tháng` (hòa vốn tăng từ `2` → **`3` clients**, đạt `20M` ở `28` clients); Bull $FC$ tăng từ `2.5M` → `3.7M/tháng` (hòa vốn từ `3` → **`4` clients**, đạt `20M` ở `20` clients). `Công ty TNHH` thành lập mới lần đầu được miễn `0%` thuế TNDN `3` năm đầu (`NĐ 20/2026`, `Luật 33/2026`) và hưởng thuế suất `15%` dưới `3 tỷ/năm` (`Luật 67/2025`, `[EXT-68]`).

#### D. Ma trận Độ nhạy `3 × 3` Tầng 3 (`Monthly Churn` × `Gross ARPA` tại Base COGS `180k`, CAC `3.2M`, FC `1.2M`)
*Giá trị trong ô: **LTV : CAC | Số khách cần để đạt `20M đ` lợi nhuận ròng/tháng***

| Churn \ Gross ARPA | `599,000 đ` (Bear Mix) | `1,114,500 đ` (Base Mix) | `1,642,250 đ` (Bull Mix) |
|---|---:|---:|---:|
| **`6.0%/tháng`** (Churn cao) | `1.59x` \| `60` clients | `3.64x` \| `26` clients | `5.75x` \| `17` clients |
| **`3.5%/tháng`** (Base API stickiness) | `2.73x` \| `60` clients | **`6.25x` \| `26` clients** | `9.85x` \| `17` clients |
| **`2.0%/tháng`** (Enterprise/Aggregator) | `4.77x` \| `60` clients | `10.93x` \| `26` clients | `17.24x` \| `17` clients |

> **Nhận xét quản trị:** Tầng 3 có đòn bẩy biên lợi nhuận (`~82%`) và tính gắn kết (`LTV:CAC 6.25x`) cao nhất trong 3 tầng, nhưng **chỉ khả thi khi độ phủ SKU (`>= 1,000+` SKU sạch) và chiều sâu lịch sử (`>= 90` ngày)** đã được Tầng 1 & Tầng 2 tài trợ nuôi sống trước. Nếu ra mắt Tầng 3 khi DB mới có `53` SKU, sản phẩm sẽ rơi vào vòng xoáy `Bear` (`LTV:CAC 1.59x`) vì không ai trả tiền cho API chỉ biết 50 món hàng.

### 3.6 Lộ trình Thực thi & Phân bổ Nguồn lực Thực tế (Tầng 3 — Chỉ chạy sau khi đạt Stage-Gate Tầng 2)
- **Pha 3.1 (Tuần 1–4 sau cổng Tầng 2 — Discovery API & MCP MVP):**
  - Dựng module đọc `api/truth_routes.py` (`/api/v3/truth/price`, `/compare`, `/payment-math`) + 1 MCP Server Python nhẹ kết nối trực tiếp `sku_deal_snapshots` (`read-only`) và triển khai token-bucket rate limiter bằng Redis/PostgreSQL.
  - Phát hành bộ template `n8n` + Claude Desktop / Cursor MCP mẫu miễn phí trên GitHub để kéo `20–50` developer thử gói Sandbox `0đ`.
- **Pha 3.2 (Tháng 2–3 của Tầng 3 — Chuyển đổi Developer & Aggregator trả tiền):**
  - Đóng gói tài liệu OpenAPI + công bố `/.well-known/ucp` capability schema (read-only).
  - Chốt `5–10` khách hàng gói Builder (`499k`) / Growth (`1.29M`) từ chính tệp KOC automation, agency và site tin tức/so sánh giá.
- **Pha 3.3 (Tháng 4–6+ của Tầng 3 — Mở đường Fintech / Loyalty Aggregator):**
  - Chuẩn hóa kiểm thử bảo mật (OWASP API Top 10, nhật ký kiểm toán truy cập phi-PII, cư trú dữ liệu 100% tại Việt Nam) để làm việc với các đối tác Loyalty Aggregator (`UrBox`, `AccessTrade`) và chương trình Sandbox Fintech NĐ `94/2025/NĐ-CP`.

### 3.7 Tiêu chí Stage-Gate Chuyển Pha (Khởi chạy → Mở rộng Tầng 3)
- **Cổng Mở Pha 3.2 (Chuyển từ Sandbox miễn phí sang Thu phí thương mại):**
  1. `>= 10` tài khoản developer/tổ chức gọi API thật hàng tuần qua Sandbox (`>= 10,000` calls sạch/tháng, tỷ lệ lỗi `5xx < 0.5%`),
  2. Có `>= 3` khách hàng sẵn sàng trả gói `499k` hoặc `1.29M đ/tháng` ngay khi kích hoạt cổng quota.
- **Cổng Mở Pha 3.3 (Tiếp cận Fintech / Ngân hàng):**
  1. Đạt `>= 15` khách hàng API/MCP trả tiền (`MRR >= 15M đ/tháng`),
  2. Độ phủ đạt `>= 1,000` SKU lõi có lịch sử sạch `>= 90` ngày và `uptime >= 99.0%` liên tục 60 ngày.
- **`KILL` Tầng 3 (Giữ API làm công cụ nội bộ cho Tầng 2):** Sau `90` ngày mở Sandbox + GitHub/n8n demo mà có `< 5` developer dùng thật hàng tuần và `< 2` khách hàng trả tiền → ngừng duy trì gói API công cộng, giữ mã nguồn phục vụ nội bộ Tầng 2.

### 3.8 Tuân thủ Pháp lý 2026 (Tầng 3)
- **Luật BVDLCN `91/2025/QH15` + NĐ `356/2025` + NĐ `330/2026` (`[EXT-34]`, `[EXT-63]`, `[EXT-70]`):** Thiết kế **tầng dữ liệu API (`/api/v3/truth/*`) stateless `0%` PII người dùng cuối**; lưu ý `platform/contracts.py:26-40` hiện mới chặn `11` khóa cookie/auth/IP (`cookie`, `authorization`, `token`, `raw_ip`, `client_ip`, `x-forwarded-for`), nên khi dựng router Tầng 3 **bắt buộc mở rộng `_FORBIDDEN_METADATA_KEYS` và validator đầu vào** để từ chối thêm `phone`, `email`, `cccd`, `id_card`, `chat_id`, `zalo_id`, `bank_account`, `card_number`. Riêng **tầng quản trị tài khoản developer/billing** (lưu `email` liên hệ cấp API Key — `minimal-B2B-contact-PII`) phải gắn thông báo đồng ý xử lý dữ liệu trên `/chinh-sach` và lưu 100% tại VPS Việt Nam (`AZDIGI`). Nếu bổ sung thanh toán trực tuyến tự động trên web cho gói API, bắt buộc hoàn tất `Thông báo` BCT trước khi bật (`[EXT-69]`).
- **Thông tư `17/2024/TT-NHNN`, `83/2018/TT-NHNN` & NĐ `94/2025/NĐ-CP` (`[EXT-37]`, `[EXT-62]`):** Không xử lý dòng tiền hộ, không chạm hệ thống thanh toán/chuyển khoản; mọi kết nối với ngân hàng ở Pha 3.3 phải thông qua Sandbox NĐ `94/2025` hoặc đối tác Aggregator đã đạt chuẩn VDD/pentest.
- **Luật SHTT `131/2025/QH15` (`[EXT-36]`):** API chỉ trả về dữ liệu sự kiện giá (`price_vnd`), phần trăm thay đổi, trạng thái `is_official_mall`, bẫy giá `T1–T5` và URL nguồn gốc — không phát tán lại kho ảnh/mô tả bản quyền của thương nhân dưới dạng dữ liệu thô.

### 3.9 Danh sách Việc Cấm Làm Riêng cho Tầng 3
1. **Cấm** xây dựng AI Shopping Agent có chức năng **"tự động điền giỏ hàng / tự động đặt hàng (Autonomous Checkout Bot)"** trên Shopee/TikTok/Lazada (OpenAI đã phải rút lại sau tỷ lệ chuyển đổi `1/3` và Amazon kiện Perplexity `[EXT-50]`, `[EXT-51]`, `[EXT-53]`).
2. **Cấm** nhận, chuyển tiếp hoặc lưu trữ bất kỳ dữ liệu định danh cá nhân (PII) hay dữ liệu thẻ/tài khoản ngân hàng của người dùng cuối vào API Tầng 3 (`[EXT-34]`).
3. **Cấm** thuê đội sales Enterprise tiếp cận trực tiếp các ngân hàng thương mại trong 6 tháng đầu khi chưa có `1,000+` SKU, `90` ngày dữ liệu sạch và `>= 10` khách hàng doanh nghiệp nhỏ ở Tầng 2.
4. **Cấm** viết bất kỳ dòng code MCP/API Tầng 3 nào trước khi Tầng 2 vượt cổng Stage-Gate (tránh lặp lại vết xe đổ làm `14,000+` dòng code UI khi doanh thu còn `0đ`).
