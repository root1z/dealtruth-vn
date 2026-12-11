# Cẩm Nang Thực Địa Ngắn Hạn: `OPP_04` (Radar Công Nghệ Không Trần) + `OPP_05` (Tối Ưu Thanh Toán / CPA)

Tài liệu vận hành thực địa cho giai đoạn 30 ngày ngắn hạn, tận dụng ngay **92% hạ tầng DealTruth VN** đã có:
1. Gắn **1 domain cố định** qua Cloudflare Named Tunnel để không bao giờ chết link `/go/...` trong bài đăng Telegram/Facebook cũ.
2. Đẩy mạnh kèo **Công nghệ & Gia dụng chính hãng không trần** trên chiến dịch **`cellphones_cps`** và **`tiktok_cps`** đã duyệt, kết hợp trang công khai SSR (`/cong-cu`, `/deal/{sku_id}`, `/chinh-sach`, `/sitemap.xml`) để nộp đơn mở khóa **Shopee XTRA + Shopee Affiliate Open GraphQL API**.
3. Cross-sell tuân thủ NHNN các chiến dịch **Ví & Ngân hàng số đã duyệt sẵn** (`shopeepay_cpr`, `mbbank_cpa_android`, `beapp_ios`, `beapp_android`) ngay dưới mỗi kèo máy 5–31 triệu qua bộ máy so sánh thanh toán `OPP_05`.

---

## 1. Gắn Domain Cố Định Qua Cloudflare Named Tunnel (3 Phút)

> **Rủi ro của Quick Tunnel tạm (`*.trycloudflare.com`)**: Mỗi lần tiến trình hoặc server khởi động lại, URL `trycloudflare.com` bị đổi mới, làm toàn bộ link `/go/...` đã rải trên kênh `@affconsole` hoặc Facebook trước đó bị lỗi 404/530 và không thể dùng để đăng ký Shopee Affiliate.

### Các bước thực hiện
1. Chuẩn bị 1 tên miền giá rẻ (\~200.000đ/năm, ví dụ `dealtruth.vn`, `kiemtoangia.vn` hoặc subdomain từ domain sẵn có trên Cloudflare).
2. Vào **Cloudflare Zero Trust Dashboard** -> **Networks** -> **Tunnels** -> **Create a tunnel** -> chọn **Cloudflared**:
   - Đặt tên tunnel: `dealtruth-prod`.
   - Sao chép chuỗi **Tunnel Token** (`eyJhIjoi...`).
   - Sang tab **Public Hostname** -> trỏ `dealtruth.<domain-cua-ban>` (hoặc root domain) về Service: `HTTP` -> URL: `web:80`.
3. Mở `/home/quangkhanh/Sale_ecomm/.env` và cập nhật 2 biến:
   ```env
   PUBLIC_BASE_URL=https://dealtruth.<domain-cua-ban>
   CLOUDFLARE_TUNNEL_TOKEN=<dan-token-cloudflare-vao-day>
   ```
4. Bật stack kèm profile `tunnel` (tự động giữ kết nối 24/7 qua Docker):
   ```bash
   cd /home/quangkhanh/Sale_ecomm
   docker compose --profile tunnel up -d --build
   ```
5. Mở tab **Kiếm Tiền & Bot** trên Web -> kiểm tra ô **Domain Cố Định & Trang Công Khai SSR** chuyển sang trạng thái **XANH (`ĐÃ GẮN DOMAIN CỐ ĐỊNH`)**.

---

## 2. Mẫu Hồ Sơ Xin Duyệt Shopee Affiliate VN + Shopee XTRA + Open GraphQL API

Sau khi gắn domain cố định, đội thẩm định của Shopee sẽ truy cập trực tiếp URL bạn khai báo. Tuyệt đối **không** gửi trang admin trống hay link `trycloudflare.com` tạm; hãy gửi thẳng trang công cụ người tiêu dùng SSR **`https://<domain>/cong-cu`**.

### A. Đăng ký tài khoản Shopee Affiliate (`https://affiliate.shopee.vn`)
- **Loại hình đối tác**: Website So sánh giá / Công cụ tiêu dùng & Cộng đồng săn ưu đãi (Price Comparison / Content & Deal Community).
- **URL Website chính thức**: `https://<domain>/cong-cu`
- **URL Chính sách & Affiliate Disclosure**: `https://<domain>/chinh-sach`
- **Kênh mạng xã hội đi kèm**: `https://t.me/affconsole`
- **Mô tả mô hình hoạt động (Copy-paste)**:
  > DealTruth VN là nền tảng kiểm chứng mức giảm giá thực tế theo 3 lớp giá (giá bán hiển thị, giá thực trả sau voucher công khai và giá ưu đãi thanh toán) dành cho người tiêu dùng mua sắm đồ công nghệ, thiết bị gia dụng và mỹ phẩm chính hãng tại Việt Nam. Hệ thống cung cấp máy tính kiểm tra giá ngày đôi miễn phí tại `/cong-cu`, trang phân tích chi tiết từng sản phẩm và kênh thông báo Telegram `@affconsole`, tuân thủ đầy đủ chính sách minh bạch tiếp thị liên kết (không cookie stuffing, không pop-under, không quảng cáo từ khóa thương hiệu Shopee).

### B. Kích hoạt Hoa hồng XTRA & Xin cấp `SHOPEE_AFF_APP_ID` / `SHOPEE_AFF_SECRET`
1. Ngay khi tài khoản `affiliate.shopee.vn` được duyệt, ưu tiên chọn sản phẩm có nhãn **Hoa hồng XTRA (Seller Commission)** — mức hoa hồng do Gian hàng Mall/Chính hãng trả thêm **không bị chặn trần 30.000đ–50.000đ/đơn**.
2. Trong cổng Publisher Shopee Affiliate -> mục **Open API / GraphQL API** -> đăng ký cấp `App ID` và `Secret` (mục đích: *"Tự động tạo shortlink `s.shopee.vn` gắn `subIds` đo lường hiệu quả nội dung và đồng bộ danh sách sản phẩm Seller XTRA chính hãng"*).
3. Điền vào `/home/quangkhanh/Sale_ecomm/.env`:
   ```env
   SHOPEE_AFF_APP_ID=<app_id_shopee>
   SHOPEE_AFF_SECRET=<secret_shopee>
   ```
4. Khởi động lại `api` và `worker`:
   ```bash
   docker compose up -d api worker
   ```
   Hệ thống sẽ tự động chuyển sang chế độ `shopee_direct_xtra_graphql` (tạo link `s.shopee.vn` chính chủ qua `https://open-api.affiliate.shopee.vn/graphql`) mà không cần sửa thêm dòng code nào.

---

## 3. Nhịp Vận Hành Thực Địa 30 Ngày (`OPP_04 + OPP_05`) & Cổng Kiểm Định

### Nhịp chạy hàng ngày (15–20 phút/ngày)
1. **Bơm & Quét Radar Công Nghệ CellphoneS (`OPP_04`)**:
   - Trong tab **Kiếm Tiền & Bot**, bấm **"Nạp 8 SKU Công Nghệ CellphoneS (1–31tr)"** (chỉ cần bấm 1 lần đầu; worker sẽ tự quét giá 24/7).
   - Trước các đợt Sale Ngày Đôi / Payday (15 và cuối tháng) hoặc Flash Sale cuối tuần, bấm **"Quét giá ngay"** để cập nhật biến động giá thực.
2. **Phát Bản Tin Tổ Hợp `exp_opp04_tech_cpa` (`OPP_04 + OPP_05`)**:
   - Trong mục **Soạn Bản Tin Kèo Thơm + Mã Hot**, chọn sàn `CellphoneS` (hoặc `Tất cả sàn`) và nhóm thí nghiệm **`OPP_04+05: Tech Không Trần + Ví/Thẻ`**.
   - Hệ thống tự động ưu tiên các SKU thuộc sàn **đã duyệt hoa hồng** (`cellphones_cps`, `tiktok_cps`, `shopee_direct_xtra`), vẽ Poster PNG và đính kèm nút ưu đãi Ví ShopeePay / MB Bank (`/go/...` nhóm `exp_opp05_finance`).
3. **Khai thác lệnh Bot mới trên `@affconsole_bot`**:
   - Ghim hướng dẫn lên đầu kênh `@affconsole` để thành viên tương tác:
     - Gõ `/congnghe` -> nhận ngay top 5 kèo đồ công nghệ chính hãng đã kiểm toán 3 lớp.
     - Gõ `/tragop 18tr9` (hoặc bất kỳ mức giá máy nào) -> Bot tính ngay chi phí thực giữa **Ví QR vs Thẻ tín dụng hoàn tiền vs Trả góp 0%** kèm nút mở ưu đãi Ví ShopeePay / MB Bank.
     - Dán link CellphoneS / TikTok Shop / Shopee -> Bot tự bọc link và dò mã.

### Cổng Quyết Định Định Lượng (`Go / Pivot / Stop`)
Theo dõi trực tiếp tại bảng **Đo Lường Thí Nghiệm A/B & EPC Thực Tế** trong tab **Kiếm Tiền & Bot**:
- **Mốc 100 click hợp lệ đầu tiên**: Đối chiếu CTR và số đơn phát sinh giữa `exp_opp04_tech_cpa`, `exp_opp05_finance` và `exp_voucher_plain`.
- **Mốc 300 click hợp lệ (Cuối ngày 30)**:
  - **GO (Mở rộng sang `OPP_01` Video/MCN hoặc SEO rộng)**: `Approved EPC >= 400đ/click`, `Effective CVR >= 2,0%`, `Approval Rate >= 70%`.
  - **PIVOT (Chuyển hướng sang `OPP_02` B2B Radar / KOC SaaS)**: CTR tốt nhưng `Effective CVR < 1,0%` do bị livestream đè Last-Click trên App.
  - **STOP**: Sau `>= 300 click` trên domain cố định mà `Approved EPC < 200đ/click`.
