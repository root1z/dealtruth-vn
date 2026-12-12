# Thiết kế Cải thiện Trải nghiệm Chuyển đổi cho Người mua Phổ thông (Hướng A + B)

- **Ngày lập:** 2026-12-12
- **Nhánh hiện tại:** `feat/data-platform-crawl-v1`
- **Phương án đã chọn:** **Hướng A kết hợp một phần Hướng B** (chốt đơn Đồ công nghệ & Gia dụng chính hãng + Cầu nối voucher sang Shopee/Lazada + Ẩn thuật ngữ kỹ thuật & đếm ngày `1/7 ngày` khi chưa đủ lịch sử).

---

## 1. Mục đích & Lý do (Intent & Why)

### Người dùng mục tiêu
Người mua hàng phổ thông tại Việt Nam, không rành công nghệ, bấm vào quảng cáo trên điện thoại (`390x844`) với một mục tiêu duy nhất: **xem món mình định mua có đang rẻ thật hay không, chỗ nào bán rẻ nhất và lấy mã giảm giá để bấm sang sàn chốt đơn nhanh nhất.**

### Bối cảnh & 6 điểm nghẽn đã đo trên bản live
Qua kiểm thử trực tiếp trên trình duyệt thật (mobile `390x844` và desktop `1366x860`) và truy vấn dữ liệu Postgres hiện hành (`47` sản phẩm đang theo dõi tại Tiki/FPT Shop/CellphoneS/TGDĐ và `2.103` voucher hoạt động gồm `2.004 Shopee + 99 Tiki`):

1. **Nút `"Chỉ kèo giảm thật"` trả về `0 / 0 sản phẩm`:** Toàn bộ 47 món hiện đều mới gom `1–4/7 ngày` lịch sử nên nút lọc khiến khách hàng mới vào tưởng trang web không có hàng.
2. **Nhãn đếm ngày & thanh tiến độ `14%` gây hiểu nhầm:** Thẻ sản phẩm hiện `"Mới theo dõi (1/7 ngày)"` và hộp `"Mới theo dõi 1 / 7 ngày để dựng biểu đồ 90 ngày (14%)"` nằm ngay dưới nút Mua trong `PreviewDetailDrawer`, làm người mua nghĩ dữ liệu chưa dùng được.
3. **Tìm kiếm tốn 2 lần bấm & lặp 2 ô tìm kiếm:** Gõ từ khóa không có sẵn trong 47 món vào thanh search Header chỉ lọc danh sách local -> ra màn hình trống -> bắt bấm tiếp nút thứ hai sang tab `So sánh đa sàn`; sang tab `So sánh đa sàn` lại có thêm ô input thứ hai cùng lúc trên màn hình.
4. **Ngôn ngữ kỹ thuật & lỗi bố cục link rút gọn `vn.shp.ee/...`:**
   - Khi dán `https://vn.shp.ee/ZVrFCekW`, `resolve_discover_url` trả về chuỗi *"sàn chặn bot ẩn danh"*, `matched_vouchers: []` (do `routes.py` dòng 1878 lọc bỏ `scope == "shop_public"` trong khi toàn bộ 2.004 mã Shopee trong DB đều là `shop_public`), còn trên mobile nút `Đóng` rớt dòng và ô nhập tên sản phẩm bị đẩy sát mép thanh menu đáy.
   - Ở tab `So sánh đa sàn`, 2 ô Shopee/Lazada hiện `"Cần Extension"` / `"Tạm chặn"` với nội dung yêu cầu *"Chrome Extension"* khiến khách phổ thông dùng điện thoại bối rối. Trong khi đó `CellphoneS` và `Thế Giới Di Động` đang có dữ liệu thật trong DB nhưng lại chưa được quét trong tab `So sánh đa sàn`.
5. **Kho 2.103 mã giảm giá bị xếp ngược giá trị:** `query_voucher_offers` đang xếp theo `synced_at DESC, id DESC`, đẩy các mã shop lẻ `5.000đ – 15.000đ` lên trang đầu và chôn mất hàng loạt mã Official/Mall giảm `120.000đ – 2.000.000đ` cùng toàn bộ 99 mã Tiki.
6. **Lỗi lặp tên nơi bán:** `detector.py` tạo chuỗi `CellphoneS (cellphones)` vì ghép `min_quote.shop_name` với `min_quote.platform.value` thô.

---

## 2. Mục tiêu, Ngoài phạm vi & Điều cấm kỵ (Goals, Non-Goals, Anti-Goals)

### Goals
- **0 màn hình trống giả:** Bấm chip lọc ưu đãi ở trang chủ luôn ra danh sách kèo giá tốt hôm nay (`> 0` sản phẩm).
- **Tìm kiếm 1 chạm:** Gõ từ khóa ở thanh search trên cùng và bấm `Kiểm tra` là ra kết quả ngay (tự động quét đa sàn nếu 47 món local chưa có), chỉ giữ 1 thanh tìm kiếm duy nhất không trùng lặp.
- **Ngôn ngữ tiêu dùng sạch 100%:** Không còn thuật ngữ *"1/7 ngày"*, *"14%"*, *"bot ẩn danh"*, *"từ server"*, *"Chrome Extension"* hay lỗi *"CellphoneS (cellphones)"* trên luồng khách mua hàng.
- **So sánh đa sàn có giá trị thật hơn:** Kết hợp dữ liệu CellphoneS & Thế Giới Di Động từ DB vào bảng so sánh cùng Tiki & FPT Shop, đồng thời hiển thị **Dải cầu nối săn thêm Shopee & Lazada** (kèm affiliate link & mã giảm giá nổi bật) thay cho thẻ báo lỗi.
- **Thẻ link rút gọn gọn trên mobile `390x844`:** Khớp gọn màn hình, có ngay top mã giảm giá thật của Shopee (từ kho `shop_public` Mall/Official khi chưa có mã toàn sàn) và ô gõ nhanh 2–3 chữ để dò giá sàn khác.
- **Kho mã giảm giá chất lượng trên trang đầu:** Sắp xếp ưu tiên mã giá trị lớn, Official/Mall và cân bằng hiển thị giữa Tiki & Shopee.

### Non-Goals
- Không scrape trái phép vượt WAF/CAPTCHA của Shopee, Lazada, TikTok Shop (`_DISALLOWED_WORKER_PLATFORMS` giữ nguyên).
- Không thêm bảng DB hay viết Alembic migration mới.
- Không gỡ bỏ khu vực vận hành `/ops`, endpoint Extension (`/api/v1/extension/*`) hoặc `DiscoverModal`.
- Không triển khai đồng bộ AccessTrade Datafeeds định kỳ (thuộc Hướng C, để ngoài phạm vi đợt này).

### Anti-Goals
- Nút lọc ưu đãi trên trang chủ dẫn tới màn hình `0 sản phẩm`.
- Lộ thuật ngữ kỹ thuật nội bộ trên bất kỳ nhãn/thông báo nào dành cho khách mua hàng.
- Thất thoát tham số affiliate AccessTrade trên các nút mở Shopee / Lazada / Tiki / FPT Shop / CellphoneS / TGDĐ.

---

## 3. Ràng buộc (Constraints)

1. **Tuân thủ Spec dữ liệu & chống bot:** Mọi đường dẫn ra Shopee/Lazada khi không có `SHOPEE_AFF_APP_ID` chỉ sử dụng DB nội bộ (bảng `voucher_offers`), API chính thức (nếu có key) và link deep-link affiliate hợp lệ qua `_decorate_affiliate_url`.
2. **Tương thích ngược dữ liệu DB hiện có:** Hàng đang nằm sẵn trong `sku_deal_snapshots` vẫn đang chứa chuỗi cũ `"CellphoneS (cellphones)"` nên frontend bắt buộc phải làm sạch ở tầng hiển thị bên cạnh việc sửa backend.
3. **Không làm vỡ test hiện hành:** Giữ nguyên hành vi API cho `/ops` và bộ 155 unit/integration tests; cập nhật assertion nếu test kiểm tra câu chữ UI/note cũ đã đổi sang ngôn ngữ tiêu dùng.

---

## 4. Các phương án đã cân nhắc & Phương án được chọn

| Phương án | Cách tiếp cận | Đánh đổi | Quyết định |
|---|---|---|---|
| **Hướng A** | Khóa tệp chốt đơn Đồ công nghệ/Gia dụng (Tiki, FPT, CellphoneS, TGDĐ) + tìm kiếm 1 chạm + cầu nối Shopee/Lazada bỏ chữ kỹ thuật + xếp lại kho mã. | Vẫn còn giữ các nhãn/progress đếm `1/7 ngày` ngoài thẻ & ngăn chi tiết. | Không chọn đứng riêng |
| **Hướng B** | Làm phẳng thành trang săn deal tiêu dùng đơn giản, ẩn toàn bộ tiến độ `1/7 ngày`, `14%` khi chưa đủ lịch sử. | Mất ngữ cảnh công cụ lịch sử giá ở giai đoạn tích lũy dữ liệu ban đầu. | Kết hợp phần ẩn tiến độ 7 ngày vào Hướng A |
| **Hướng C** | Kết hợp Hướng A + parse tin nhắn Chia sẻ của app Shopee + job sync AccessTrade Datafeeds về Postgres. | Thêm pipeline ingest mới; vẫn rơi về fallback nếu khách chỉ dán link trơn không có trong feed. | Để dành giai đoạn sau |

**Lựa chọn chính thức:** **Hướng A kết hợp Hướng B**.

---

## 5. Thiết kế chi tiết 6 hạng mục (The Design)

### Hạng mục 1 — Trang chủ luôn có kèo để xem & Ẩn nhãn kỹ thuật 7 ngày

**File liên quan:** `apps/web/src/preview/previewData.ts`, `apps/web/src/preview/PreviewDetailDrawer.tsx`, `apps/web/src/preview/PreviewApp.tsx`.

1. **Thay nhãn `"Mới theo dõi (X/7 ngày)"` trong `plainVerdict` (`previewData.ts`):**
   - Vẫn giữ nguyên nhánh trả kết quả cho `DANGEROUS_TRAP`, `GENUINE_DEEP_DEAL`, `GENUINE_MODEST_DEAL`, `NO_REAL_DISCOUNT` khi dữ liệu đã đủ `>= 7` ngày.
   - Khi rơi vào nhánh `INSUFFICIENT_HISTORY` (chưa đủ 7 ngày lịch sử), tính `cleanShop = cleanPeerShopLabel(item.peer_min_shop)` và `listPct = computeListDiscountPct(item)`, trả về theo thứ tự ưu tiên:
     1. **Đang rẻ nhất nhóm so chéo** (`item.peer_count > 0 && item.peer_min_price_vnd != null && eff != null && eff <= item.peer_min_price_vnd`):
        - `badge`: `"Giá tốt nhất nhóm"` (`tone: "good"`)
        - `headline`: `"Đang rẻ nhất trong nhóm cùng mẫu"`
        - `subline`: ưu tiên giá sau thanh toán ví/thẻ (nếu `eff >= 1_500_000`) hoặc `"Đang có giá thấp nhất trong nhóm cửa hàng đối chiếu hôm nay."`
     2. **Có nơi khác rẻ hơn** (`item.peer_min_price_vnd != null && eff != null && item.peer_min_price_vnd < eff`):
        - `badge`: `"Có nơi rẻ hơn"` (`tone: "neutral"`)
        - `headline`: `"Cùng mẫu đang có nơi bán tốt hơn"`
        - `subline`: `"Nơi khác (${cleanShop || "cùng mẫu"}) hiện rẻ hơn ${formatPriceVnd(eff - item.peer_min_price_vnd)}."`
     3. **Giảm niêm yết hãng sâu `>= 15%`** (`listPct !== null && listPct >= 15`):
        - `badge`: `"Giảm sâu -${listPct}% hãng"` (`tone: "good"`)
        - `headline`: `"Thấp hơn giá niêm yết hãng ${listPct}%"`
        - `subline`: mẹo thanh toán ví/thẻ (nếu có) hoặc `"Giá bán công khai hôm nay thấp hơn rõ rệt so với giá hãng."`
     4. **Mặc định còn lại:**
        - `badge`: `"Giá hôm nay"` (`tone: "neutral"`)
        - `headline`: `"Giá bán công khai hôm nay"`
        - `subline`: mẹo thanh toán ví/thẻ (nếu có), hoặc `"Thấp hơn niêm yết hãng -${listPct}%."`, hoặc `"Giá niêm yết công khai, đối chiếu trực tiếp tại trang bán."`
   - Loại bỏ toàn bộ chuỗi đếm ngày (`"${days}/7 ngày"`, `"gom thêm ... ngày"`, `"chốt đáy 90d"`) khỏi `plainVerdict`.

2. **Ẩn hộp tiến độ `14%` trong `PreviewDetailDrawer.tsx`:**
   - Trong `PreviewDetailDrawer.tsx` (Section 2 `Lịch sử giá thực tế`): khi `!hasRealChart` (`activeSeries.length < 2`), **không render** toàn bộ Section `Lịch sử giá thực tế` (tránh khối xanh tím `14%` chen giữa nút Mua và bảng `So sánh nơi bán khác`).
   - Khi `hasRealChart === true` (ví dụ đủ `>= 2` mốc hoặc đang bật `?sim=1`), hiển thị `StepPriceChart` bình thường; nếu `!simPatch && cleanDays < 7`, đổi dòng chú thích `.dtp-chart-progress-note` thành: `"Biểu đồ ghi nhận ${activeSeries.length} mốc giá công khai gần nhất"`.
   - *Quyết định kỹ thuật đề xuất (Builder Call):* Trên banner tóm tắt ngay dưới tên sản phẩm trong drawer (`verdictBannerStyle`), giữ `clock` / `info` hoặc dùng icon `Tag`/`ShieldCheck` khi `tone === "neutral"` để người dùng không tưởng đang chờ xử lý.

3. **Chip lọc ưu đãi không bao giờ ra `0 sản phẩm` (`PreviewApp.tsx`):**
   - Tính `genuineDealCount = displayWatchlist.filter((it) => it.verdict === "GENUINE_DEEP_DEAL" || it.verdict === "GENUINE_MODEST_DEAL").length`.
   - Khi `!simMode && genuineDealCount === 0`:
     - Nhãn chip đổi thành **`"Kèo hời hôm nay"`** (icon `Sparkles`).
     - Logic lọc trong `filteredItems` giữ các món thỏa **ít nhất 1 trong 2 điều kiện**:
       - `(it.peer_count > 0 && it.peer_min_price_vnd !== null && it.effective_public_price_vnd !== null && it.effective_public_price_vnd <= it.peer_min_price_vnd)` (đang rẻ nhất nhóm cùng mẫu), HOẶC
       - `(computeListDiscountPct(it) ?? 0) >= 15` (giảm sâu từ 15% trở lên so với niêm yết hãng).
     - Nếu không có món nào khớp cả 2 điều kiện trên (edge case dữ liệu cực ít), nới về các món có `computeListDiscountPct(it) > 0` để danh sách không rỗng.
   - Khi `simMode || genuineDealCount > 0`: giữ nhãn `"Chỉ kèo giảm thật"` lọc các món `GENUINE_DEEP_DEAL` / `GENUINE_MODEST_DEAL` (kèm các món đang rẻ hơn đối thủ nếu muốn; *Builder Call:* giữ lọc đúng 2 verdict `GENUINE_*` như hiện tại khi đã có dữ liệu lịch sử thật để giữ độ chính xác của bộ lọc lịch sử).

---

### Hạng mục 2 — Tìm kiếm 1 chạm & Gỡ bỏ ô tìm kiếm trùng lặp

**File liên quan:** `apps/web/src/preview/PreviewApp.tsx`, `apps/web/src/preview/preview.css`.

1. **Một ô tìm kiếm duy nhất trên Sticky Header:**
   - Thanh `<form className="dtp-search-form">` trên `<header>` là điểm nhập từ khóa & dán link duy nhất của toàn web.
   - Bỏ `<form>` nhập liệu lặp lại ở đầu Tab `compare` (chỉ giữ tiêu đề gọn *"So sánh giá trực tiếp giữa các sàn"*, hàng chip chọn `Sàn quét`, hàng chip `Tìm nhanh` và báo lỗi/trạng thái quét).
   - Mọi hành động kích hoạt so sánh (`executeLiveCompareQuery(q)` từ chip `Tìm nhanh`, từ drawer `Tìm nơi bán khác`, hoặc từ ô gợi ý card link rút gọn) đồng thời cập nhật `setSearchInput(cleaned)` (nếu `cleaned` không phải URL) để thanh search Header luôn đồng bộ từ khóa đang xem.

2. **Tìm kiếm 1 bước khi bấm `Kiểm tra` (`handleSearchSubmit`):**
   - Nếu `looksLikeCommerceUrl(raw)` khác `null` -> giữ luồng gọi `inspectCommerceUrl(...)`.
   - Nếu `raw` là từ khóa sản phẩm (`raw.length >= 2`):
     - Gọi `clearResolvedUrl()`.
     - Nếu `tab !== "deals"`: gọi ngay `void executeLiveCompareQuery(raw)`.
     - Nếu `tab === "deals"`: tính trước số sản phẩm khớp trong `displayWatchlist` (theo `groupFilter`, `platformFilter`, `onlyRealDeals`, và khớp `qNorm` trên `title` / `shop_name` / `platform`).
       - Nếu **0 món khớp local**: gọi thẳng `void executeLiveCompareQuery(raw)` để chuyển ngay sang kết quả quét giá đa sàn trong **1 lần bấm duy nhất** (khách không bao giờ gặp thẻ `"Không thấy sản phẩm nào khớp bộ lọc"` bắt bấm nút lần 2 sau khi đã bấm `Kiểm tra`).
       - Nếu **có `>= 1` món khớp local**: giữ nguyên ở tab `deals` hiển thị các thẻ đã lọc, đồng thời hiện 1 dải gợi ý mảnh phía trên `.dtp-grid`: `"Đang hiện X sản phẩm trong sổ theo dõi • Muốn quét thêm nơi bán khác?"` kèm nút `Quét thêm đa sàn` gọi `executeLiveCompareQuery(raw)`.
   - Trường hợp người dùng gõ từ khóa trực tiếp nhưng **chưa bấm Enter / `Kiểm tra`** khiến `.dtp-grid` lọc về `0` item: thẻ `.dtp-empty-card` vẫn giữ nút `Quét giá "<từ khóa>" trên đa sàn` làm nút hành động chính (CTA).

---

### Hạng mục 3 — Mở rộng So sánh đa sàn với DB nội bộ & Dải cầu nối Shopee/Lazada

**File liên quan:** `apps/api/src/dealtruth/api/schemas.py`, `apps/api/src/dealtruth/api/routes.py`, `apps/api/src/dealtruth/db/repository.py` (hoặc helper trong `routes.py`), `apps/web/src/types.ts`, `apps/web/src/preview/PreviewApp.tsx`, `apps/web/src/preview/preview.css`.

1. **Backend — Quét thêm CellphoneS & Thế Giới Di Động từ Postgres trong `compare_live_across_platforms`:**
   - Bổ sung helper async `_search_local_watchlist_compare(session: AsyncSession, plat: Platform, query: str, limit: int) -> list[DiscoveredProduct]` (đặt trong `apps/api/src/dealtruth/api/routes.py` cạnh `_crawl_one_platform_compare`, truy vấn `WatchedSku` + `TrackedListing` + `SkuDealSnapshot` với `watch_active == True`, `platform == plat.value`, `selling_price_vnd > 0`).
   - Chuẩn hóa từ khóa bằng `normalize_vi_ascii` (hàm sẵn có ở `dealtruth.adapters.discovery`): giữ các bản ghi mà mọi token từ khóa (`len >= 2`) đều xuất hiện trong `normalize_vi_ascii(title)`, sắp xếp theo `effective_public_price_vnd ASC`, ánh xạ thành `DiscoveredProduct` (`already_tracked=True`).
   - Trong `compare_live_across_platforms`:
     - Với `Platform.CELLPHONES` và `Platform.TGDD`: gọi `_search_local_watchlist_compare`. Nếu tìm thấy `>= 1` sản phẩm khớp -> lọc qua `filter_relevant_compare_items` như thường, trả `PlatformCompareSummary(status="ok", count=len(relevant_items), note_vi="Giá công khai chính hãng từ hệ thống theo dõi định kỳ.")`. Nếu 0 sản phẩm -> trả `status="empty"`, `note_vi="Chưa có mẫu này trong danh mục theo dõi; bấm để tìm trực tiếp trên trang cửa hàng."` (tuyệt đối không ghi *"Trang tìm kiếm render JS... dán URL vào Theo dõi mới"*).
     - Với **mọi** `PlatformCompareSummary` trả về trong `summaries`: bọc `summary.search_url` qua `_decorate_affiliate_url(summary.search_url, summary.platform.value, pub_id, best_camps, "compare_search")`.
     - Sửa lại `note_vi` thân thiện người mua tại `_crawl_one_platform_compare` & `compare_live_across_platforms`:
       - `SHOPEE` / `TIKTOK_SHOP`: `"Mở trực tiếp kết quả tìm kiếm kèm kho mã giảm để xem giá thực tế trên sàn."`
       - `LAZADA` khi gặp lỗi (`exc` trong `_crawl_one_platform_compare`): `"Mở trực tiếp trên Lazada để kiểm tra giá bán và mã giảm hiện hành."` (không trả raw `{exc}` hay nhắc *"xác minh trình duyệt — Chrome Extension"*).
   - Bổ sung field optional `bridge_vouchers: list[MatchedVoucherHint] = Field(default_factory=list)` vào `LiveCompareResponse` (`schemas.py` & `types.ts`):
     - Chọn tối đa 3 voucher Shopee nổi bật còn hạn bằng `select_vouchers_without_price("shopee", "", resolved_cat, bridge_pool, limit=3)` để trả về luôn trong 1 response (không làm chậm API, chỉ đọc thêm từ query `load_active_vouchers_for_platforms` hoặc mở rộng danh sách platform truyền vào `load_active_vouchers_for_platforms(session, sorted({*[p.value for p in selected_plats], "shopee"}))`).

2. **Frontend — Giao diện So sánh sạch, ưu tiên 4 sàn có giá thật + Dải cầu nối:**
   - Cập nhật `COMPARE_PLATFORMS` mặc định trong `PreviewApp.tsx`:
     - Nhóm sàn hiển thị chip chọn: `["tiki", "fptshop", "cellphones", "tgdd", "lazada"]` (mặc định bật cả 5 sàn này để Tiki/FPT cào live, CellphoneS/TGDĐ lấy ngay từ kho theo dõi và Lazada cào live khi không bị WAF).
     - `executeLiveCompareQuery` luôn truyền `lazada` và `shopee` nếu muốn backend trả đủ `search_url` đã bọc affiliate trong `platform_summaries` — *Builder Call:* giữ danh sách chip UI gồm 5 sàn trả giá được (`Tiki`, `FPT Shop`, `CellphoneS`, `Thế Giới Di Động`, `Lazada`), còn request `api.compareLive` luôn nối thêm `"shopee"` ở cuối để backend trả `search_url` Shopee kèm `bridge_vouchers` cho Dải cầu nối bên dưới.
   - Trong phần hiển thị kết quả `compareData`:
     - Hàng `.dtp-compare-summaries` **chỉ render các sàn có kết quả giá (`s.status === "ok" && s.count > 0`)** — loại bỏ hoàn toàn các ô xám `"Cần Extension"`, `"Tạm chặn"`, `"Dán link"`, `"Trống"`.
     - Ngay dưới bảng tóm tắt các sàn có giá (hoặc dưới tiêu đề kết quả nếu chưa có sàn nào trả giá), hiển thị một khối nhỏ gọn **`Dải cầu nối tìm thêm trên Shopee & Lazada`**:
       - Tiêu đề ngắn: *"So thêm giá trên sàn khác cho “{compareData.query}”:"*
       - Nút `Tìm trên Shopee` & `Tìm trên Lazada` (dùng `search_url` đã bọc affiliate từ `platform_summaries`).
       - Hiển thị tối đa 2–3 pill copy mã giảm Shopee lấy từ `compareData.bridge_vouchers` để khách bấm chép mã trước khi mở sàn.

---

### Hạng mục 4 — Thẻ giải mã link rút gọn (`vn.shp.ee/...`) gọn trên Mobile & Có voucher thật

**File liên quan:** `apps/api/src/dealtruth/adapters/affiliate.py`, `apps/api/src/dealtruth/api/routes.py`, `apps/web/src/preview/PreviewApp.tsx`, `apps/web/src/preview/preview.css`.

1. **Backend — Sửa bug mất voucher ở fallback + Làm sạch `note_vi` (`routes.py` & `affiliate.py`):**
   - Trong `resolve_discover_url` (`routes.py` dòng 1878): hiện tại `pub_vouchers = [v for v in active_vouchers if v.scope != "shop_public"]` làm `pub_vouchers` rỗng với Shopee. Sửa thành:
     ```python
     pub_vouchers = [v for v in active_vouchers if v.scope != "shop_public"]
     fallback_pool = pub_vouchers if pub_vouchers else active_vouchers
     ```
     Rồi truyền `fallback_pool` vào `select_vouchers_without_price(plat.value, "", fb_cat, fallback_pool, limit=4)`.
   - Trong `select_vouchers_without_price` (`affiliate.py` dòng 763–815):
     - Tính thêm độ ưu tiên gian hàng chính hãng / mức giảm khi sắp xếp fallback (`shop_quality`: `1` nếu `scope == "platform_public"`, hoặc `1` nếu `shop_name` / `title` khớp `official|mall|chính hãng|trading`, `0` nếu shop nhỏ; đồng thời trừ điểm ưu tiên các mã `< 15.000đ` để tránh 4 mã 5.000đ lên đầu).
     - Khi `v.scope == "shop_public"` và `v.shop_name` có giá trị, đặt đầu `label` rõ ràng `f"[{v.shop_name}] {label}"` để người mua không hiểu nhầm đó là mã toàn sàn của Shopee cho mọi shop!
   - Đổi `note_vi` ở nhánh `resolved_id_only` (`routes.py` dòng 1920):
     `f"Link rút gọn của {plat_label} không đính kèm sẵn tên sản phẩm. Bạn có thể chép mã giảm gợi ý bên dưới rồi mở xem trên {plat_label}, hoặc gõ 2–3 chữ tên món để dò xem Tiki, FPT Shop, CellphoneS có rẻ hơn không."`

2. **Frontend — Tối ưu thẻ `renderUrlResolutionCard` trên Mobile `390x844` (`PreviewApp.tsx` & `preview.css`):**
   - Hàng tiêu đề `.dtp-url-card-head`: `flex-wrap: nowrap; align-items: center; justify-content: space-between;` trên cả mobile lẫn desktop để nút `Đóng` luôn nằm gọn bên phải hàng badge, không rớt xuống làm thẻ cao thêm 44px.
   - Khi `resolvedUrlInfo.resolution_status === "resolved_id_only"`:
     - Tiêu đề hiển thị sạch: `"Đã nhận link sản phẩm Shopee"` (hoặc `resolvedUrlInfo.platform_label`), badge `Đã nhận diện link`.
     - **Ẩn** các mã kỹ thuật `Shop #277366270`, `Mã SP #12920723865` và **ẩn** đường URL thô dài 2 dòng `https://shopee.vn/product/277366270/...` khỏi giao diện thẻ.
   - Sắp xếp thứ tự trong thẻ trên mobile gọn trong 1 màn hình (không bị thanh `.dtp-bottom-nav` che):
     1. Tiêu đề + 1–2 dòng giải thích ngắn gọn `note_vi`.
     2. **Form dò giá nhanh 2–3 chữ** (`.dtp-url-quick-form`: `placeholder="Gõ 2–3 chữ tên món (vd: tai nghe Sony)..."` + nút `Dò giá`).
     3. **Dải mã giảm gợi ý** (`.dtp-url-vouchers`, tối đa 3 mã Official/giá trị cao bấm copy 1 chạm) + nút CTA chính `Mở trên {platform_label}`.
   - Thêm `scrollIntoView` nhẹ hoặc `margin-bottom: 16px` + padding đáy `.dtp-main` đủ khoảng thở trên `.dtp-bottom-nav`.

---

### Hạng mục 5 — Xếp hạng lại Kho 2.103 Mã Giảm Giá

**File liên quan:** `apps/api/src/dealtruth/db/repository.py`, `apps/web/src/preview/PreviewApp.tsx`.

1. **Backend — Xếp hạng theo giá trị thực & cân bằng đa sàn (`repository.py` dòng 875–906 `query_voucher_offers`):**
   - Tính 3 khóa sắp xếp ngay trong SQLAlchemy:
     - `scope_rank`: `0` nếu `scope == "platform_public"`, `1` nếu `shop_name` hoặc `title` match `official|mall|chính hãng|trading` (case-insensitive `ilike`), `2` cho shop thường.
     - `est_saving`: `case((discount_type == "fixed_vnd", discount_value), (discount_type == "percent", func.coalesce(max_discount_vnd, discount_value * 1500.0)), else_=discount_value * 0.2)`.
     - `low_value_rank`: `0` nếu `est_saving >= 15000`, `1` nếu `< 15000`.
     - Thứ tự `ORDER BY`: `scope_rank.asc(), low_value_rank.asc(), est_saving.desc(), synced_at.desc(), id.desc()`.
   - **Cân bằng đa sàn khi `platform` là `None` hoặc `"ALL"` (chưa nhập `q` tìm kiếm):**
     - Với danh sách sàn đang có mã hoạt động (ví dụ `tiki`, `shopee`, `lazada`... — truy vấn distinct hoặc dùng `PLATFORMS` từ danh sách kết quả count): lấy top quota cân bằng mỗi sàn (hoặc khi `limit >= 10` và chưa lọc 1 sàn cụ thể, truy vấn mỗi sàn tối đa `ceil(limit / num_platforms)` dòng có rank cao nhất rồi trộn xen kẽ theo `scope_rank, low_value_rank, est_saving DESC`), nhờ đó **cả mã Tiki và mã Shopee giảm 120k–2 triệu đều xuất hiện ngay trang đầu**.
     - *Builder Call:* Nếu `q` có từ khóa tìm kiếm hoặc `platform` là 1 sàn cụ thể, chạy 1 truy vấn SQL đơn với thứ tự rank mới và giới hạn `limit`. Nếu `platform in (None, "ALL")` và `not q`: lấy danh sách các sàn đang có voucher (`DISTINCT platform`), đọc tối đa `max(24, limit // max(1, len(plats)))` dòng tốt nhất cho mỗi sàn và trộn sắp xếp chung theo `(scope_rank, low_value_rank, -est_saving, -id)` rồi cắt `[:limit]`.

2. **Frontend — Thêm chip lọc nhanh dễ hiểu ở Tab `Kho mã giảm` (`PreviewApp.tsx`):**
   - Bên dưới hàng chip chọn sàn trong Tab `vouchers`, bổ sung dải filter gọn:
     - `Tất cả ưu đãi` (mặc định)
     - `Giảm từ 50K+` (lọc client các mã có `discount_amount_vnd >= 50000 || (max_discount_vnd ?? 0) >= 50000`)
     - `Chính hãng / Mall` (lọc `scope === "platform_public" || /official|mall|chính hãng|trading/i.test(shop_name + " " + title)`).
   - *Builder Call:* Áp dụng filter chip này ở phía frontend trên `visibleVouchers` (tăng `limit` gọi `/api/v1/vouchers` lên `150` mặc định để đủ dư địa lọc 2 chip trên mượt mà tức thì).

---

### Hạng mục 6 — Sửa triệt để lỗi lặp chữ `CellphoneS (cellphones)`

**File liên quan:** `apps/api/src/dealtruth/engine/detector.py`, `apps/web/src/preview/previewData.ts`.

1. **Backend (`detector.py` dòng 52–59 `_evaluate_cross_shop`):**
   - Định nghĩa map nhãn hiển thị cho từng `Platform` (`Platform.CELLPHONES: "CellphoneS"`, `Platform.FPTSHOP: "FPT Shop"`, `Platform.TGDD: "Thế Giới Di Động"`, `Platform.TIKI: "Tiki"`, `Platform.SHOPEE: "Shopee"`, `Platform.LAZADA: "Lazada"`, `Platform.TIKTOK_SHOP: "TikTok Shop"`).
   - Chuẩn hóa so sánh không phân biệt hoa thường và bỏ khoảng trắng giữa `min_quote.shop_name` với `plat_label` và `min_quote.platform.value`:
     - Nếu `shop_name` rỗng hoặc trùng với `plat_label` hoặc `platform.value` -> `min_peer_shop = plat_label` (ví dụ `"CellphoneS"`).
     - Nếu khác (ví dụ `"AM MART"` trên `"Tiki"`) -> `min_peer_shop = f"{min_quote.shop_name} ({plat_label})"`.

2. **Frontend (`previewData.ts`):**
   - Bổ sung hàm `cleanPeerShopLabel(raw: string | null | undefined): string`: bỏ hậu tố mã enum kiểu ` (cellphones)`, ` (fptshop)`, ` (tgdd)`, ` (tiki)`, ` (shopee)`, ` (lazada)` (và nếu phần trước đó giống hệt tên sàn thì giữ 1 tên sạch, còn khác như `AM MART (tiki)` thì đổi `tiki -> Tiki`).
   - Áp dụng `cleanPeerShopLabel` trong `plainVerdict` tại `previewData.ts` dòng 207 để toàn bộ dữ liệu cũ trong DB hiển thị sạch ngay khi vừa deploy.

---

## 6. Phần để ngỏ cho người triển khai (What's Left to the Builder)

- Khoảng cách CSS responsive chi tiết (font-size, padding, gap) trên màn hình `< 420px` để thẻ link rút gọn + thanh tìm kiếm Header + `.dtp-bottom-nav` cân đối và không che nút bấm.
- Bộ từ khóa chính xác nhận diện Gian hàng Chính hãng / Mall trong SQL `ilike` (ngoài `official`, `mall`, `chính hãng`, `trading`, `flagship`).
- Mức trần giả định quy đổi `discount_value * 1500` khi SQL sắp xếp các voucher phần trăm không ghi `max_discount_vnd`.
- Cập nhật câu chữ assertion trong các unit/integration test hiện có nếu có test nào kiểm tra chuỗi cũ `"bot ẩn danh"` hay `"Extension"` ở `/api/v1/compare/live` hoặc `/api/v1/discover/resolve-url`.

---

## 7. Kế hoạch kiểm chứng sau khi triển khai (Verification Summary)

- Chạy `uv run pytest -v` (toàn bộ suite hiện tại + các test mới cho ranking voucher, DB local fallback CellphoneS/TGDĐ, `resolve_discover_url` trả voucher `shop_public` & không còn chuỗi `"bot ẩn danh"`, và `detector._evaluate_cross_shop`).
- Chạy `uv run ruff check apps/api/src tests`.
- Build & chạy `docker compose up -d --build api worker web` (kiểm tra `tsc --noEmit && vite build`).
- Chạy lại kịch bản Puppeteer/headless trên bản live (`390x844` mobile & `1366x860` desktop) xác nhận 0 trang rỗng khi bấm lọc ưu đãi, 1 chạm tìm `"máy sấy tóc Philips"`, link `https://vn.shp.ee/ZVrFCekW` hiển thị gọn trên mobile kèm voucher thật, kho mã giảm ưu tiên Tiki & Official 120k–2M, và không còn chữ `CellphoneS (cellphones)` hay `1/7 ngày` / `bot ẩn danh` / `Extension`.
