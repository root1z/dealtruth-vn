# DealTruth VN — E-Commerce Crawl & Data Platform Architecture Specification

**Ngày lập:** 2026-12-11  
**Trạng thái:** Proposed — Chờ review trước khi triển khai code  
**Phạm vi:** Thiết kế nền tảng thu thập, chuẩn hóa, liên kết thực thể và lưu trữ dữ liệu TMĐT Việt Nam (Phase 1 MVP: `2,000–10,000` SKUs trên single-VPS Docker; Roadmap Phase 2: `50,000–250,000` SKUs).  
**Implementation Plan đi kèm:** [2026-12-11-ecommerce-crawl-data-platform.md](file:///home/quangkhanh/Sale_ecomm/docs/superpowers/plans/2026-12-11-ecommerce-crawl-data-platform.md)

---

## 1. Bối cảnh, Audit Hiện trạng & Competitor Benchmark

### 1.1 Audit Hiện trạng Codebase DealTruth VN

Kiểm toán trực tiếp mã nguồn `/home/quangkhanh/Sale_ecomm` (`pyproject.toml`: Python `>=3.12`, FastAPI `>=0.115.0`, SQLAlchemy `[asyncio]>=2.0.36`, `psycopg[binary]>=3.2.3`, Alembic `>=1.14.0`, Pydantic `>=2.9.0`, `httpx>=0.27.2`, APScheduler `>=3.10.4,<4.0`, `pandas>=2.2.3`, `numpy>=2.1.0`; **`pyarrow` và `duckdb` chưa cài đặt**):

- **Baseline nguồn dữ liệu hiện có:**
  - `apps/api/src/dealtruth/engine/models.py`: `Platform` hỗ trợ 7 giá trị (`shopee`, `lazada`, `tiktok_shop`, `tiki`, `tgdd`, `cellphones`, `fptshop`); `SourceType` gồm `extension_capture`, `worker_api`, `worker_html`, `backfill_import`.
  - `apps/api/src/dealtruth/adapters/base.py`: `AdapterSkuPayload`, `AdapterFetchResult`, `FetchStatus` (`ok`, `waf_blocked`, `parse_error`, `http_error`), `is_waf_challenge()` (HTTP `403`/`429`/`503` + dấu hiệu Cloudflare/reCAPTCHA/hCaptcha/`captcha-delivery`), `clean_product_description()`, `normalize_product_specs()`.
  - `adapters/tiki.py` (`fetch_tiki_product`, `parse_tiki_product_json`) gọi JSON công khai `tiki.vn/api/v2/products/{id}` lấy đủ multi-variant `configurable_products`, vouchers, gifts, stock, specs.
  - `adapters/retail_vn.py` (`fetch_retail_product`, `parse_retail_html`) lấy JSON-LD → `__NEXT_DATA__` → CSS fallback cho `tgdd`, `cellphones`, `fptshop`, tách `conditional_offers` (`trade_in`, `member_tier`, `ewallet`, `installment`, `bank_card`).
  - `adapters/discovery.py`: `parse_product_url()`, `search_tiki_catalog()`, `search_lazada_catalog()`, `search_fptshop_catalog()`, `extract_pack_info()`, `normalize_vi_ascii()`, `_ACCESSORY_QUERY_TERMS`, `filter_relevant_compare_items()`, chỉ có 3 nhóm cứng `LIVE_CROSS_RETAILER_GROUPS` và 12 query `LIVE_TIKI_QUERIES`.
  - `adapters/shopee_graphql.py`: GraphQL chính thức `open-api.affiliate.shopee.vn/graphql` ký SHA-256 (`generate_shopee_short_link` đã nối, `fetch_shopee_xtra_offers` chưa nối vào scheduler).
  - `adapters/accesstrade.py`: `/v1/offers_informations` (pacing ~1.25s, retry 429), `parse_voucher_terms()`, `match_vouchers_for_product()`.
  - `adapters/backfill.py`: `BACKFILL_SOURCE_CONFIDENCE = 0.65`, mở rộng chuỗi bậc thang cho khoảng trống `>2d`.
  - `apps/extension/` (MV3 `manifest.json`, `src/content/extractors.ts`, `src/content/index.ts`, `src/content/overlay.ts`, `src/background/service_worker.ts`): thu thập thụ động theo thao tác người dùng và đồng bộ tối đa 15 tab từ `/api/v1/extension/pending`, chưa có trust/anomaly scoring.

- **7 nút thắt ngăn mở rộng từ ~49 listings lên `10k–100k+` SKUs:**
  1. **Vòng lặp tuần tự không pool kết nối (`worker/scheduler.py:63-216`):** `poll_worker_listings_once()` tải toàn bộ `poll_mode="worker_24x7"`, lặp tuần tự `for row in listings:`, ngủ `worker_min_request_interval_sec + uniform(0.3, 1.5)` (~3.4s) sau mỗi item, và không truyền `client` dùng chung vào `fetch_tiki_product()` (`adapters/tiki.py:241`) / `fetch_retail_product()` (`adapters/retail_vn.py:338`). Ở mức ~4.4s/listing, **10k listings mất 12.2 giờ/vòng** (phá vỡ SLA 6h thường ngày và không thể chạy Double-Day 15–30 phút).
  2. **APScheduler in-process SPOF, thiếu Frontier & Circuit Breaker (`worker/scheduler.py:353-432`):** chạy `max_instances=1` chung container với `_telegram_bot_loop`. Không có phân tầng Hot/Warm/Cold, không có lease queue, không giới hạn concurrency theo domain. Một đợt WAF trên `thegioididong.com` đẩy toàn bộ listing TGDD sang `needs_extension_capture` mà không cooldown hay tự phục hồi.
  3. **N+1 DB & tính toán CPU trên hot read paths:** `poll_worker_listings_once()` và `run_pre_0h_digest()` chạy 3–5 query/SKU trong vòng lặp; `GET /api/v1/extension/pending` (`api/routes.py:833-874`) chạy N+1 query `PriceInterval.last_confirmed_at` không giới hạn và không lease; `GET /api/v1/watchlist` (`api/routes.py:623-648`) tải lịch sử 90 ngày và chạy lại `evaluate_sku_deal()` trên CPU cho tối đa 500 SKUs mỗi HTTP request.
  4. **Thiếu atomic write, index, Bronze archive & trust guard:** `record_observation_interval()` (`db/repository.py:193-317`) đọc-rồi-ghi không khóa hàng, dễ gây `IntegrityError` hoặc chồng lấn interval dưới multi-worker; thiếu index cho `tracked_listings(canonical_product_id)`, `(poll_mode, crawl_tier, next_poll_at)`, `price_intervals(sku_id, last_confirmed_at DESC)`, `price_intervals(valid_to DESC)`, `ingest_dead_letters(platform, received_at DESC)`; `apps/api/alembic.ini` và `apps/api/alembic/env.py` đã cấu hình sẵn nhưng `apps/api/alembic/versions/` chưa có revision nào nên `init_db()` (`db/session.py:77-84`) vẫn dùng helper `_ensure_*`; chưa có Bronze Parquet archive hay telemetry parser drift; `POST /api/v1/ingest/snapshot` (`api/routes.py:234-348`) tin mọi payload ở `source_confidence=1.0`.
  5. **Entity Resolution thủ công:** `CanonicalProduct` (`db/schema.py:31-44`) chỉ dựa trên `LIVE_CROSS_RETAILER_GROUPS` (3 nhóm) hoặc `canonical_slug` nhập tay; thiếu trích xuất thuộc tính, hard-veto variant, `pg_trgm` blocking và hàng đợi HITL review.
  6. **Ràng buộc hợp đồng Engine bắt buộc giữ nguyên (`engine/baseline.py`, `engine/detector.py`):** `compute_dual_anchor_baseline()` yêu cầu `valid_from`/`valid_to` UTC-aware, `selling_price_vnd > 0`, `stock_status != "out_of_stock"`, `pack_quantity > 0`, `gift_signature` và trọng số `dur_hours * source_confidence` (`[0.1, 1.0]`). `evaluate_sku_deal()` tiêu thụ `cross_shop_quotes` theo `canonical_product_id` — bất kỳ gộp sai SKU nào (Pro vs thường, 128GB vs 256GB, phụ kiện vs máy) đều làm sai `CrossShopSummary`.
  7. **Giới hạn Docker hiện tại (`docker-compose.yml`):** `postgres: 256m / 0.50 CPU`, `worker: 384m / 0.50 CPU` (tổng stack 1.4 GB RAM) sẽ nghẽn bộ nhớ ở 10k SKUs (`pg_trgm` GIN + `FOR UPDATE SKIP LOCKED`), và `worker` chưa mount volume tới `/home/quangkhanh/Data/dealtruth_vn/lake`.

### 1.2 Competitor Benchmark & Lợi thế Cạnh tranh DealTruth VN

| Đối thủ | Quy mô (SKUs / Shops) | Tần suất cập nhật (Thường vs Flash/Ngày đôi) | Độ phủ nền tảng | Mô hình & Lỗ hổng cốt lõi |
|---|---|---|---|---|
| **BeeCost → MuaThôngMinh** (`muathongminh.vn`) | Hàng triệu SKUs (crawl + crowdsourced từ 50k+ user Extension CWS) | Kích hoạt theo lượt xem + chạy nền định kỳ; dễ sót flash sale ít người mở | Shopee, Lazada, Tiki, TikTok Shop | B2C Affiliate/Cashback dẫn phễu sang Metric.vn B2B. **Thiếu:** chuỗi bán lẻ công nghệ VN (TGDD/CellphoneS/FPT/Hoàng Hà), nhiễu chồng voucher, không tách giá điều kiện 3 tầng. |
| **WebSoSanh** (`websosanh.vn`) | ~16M listings trên `>25,000` shop/site VN | Nhiều lần/ngày cho tech hot; 1–vài ngày cho long-tail | Sàn TMĐT + TGDD, CellphoneS, FPT, Hoàng Hà, Di Động Việt, shop SMB | Listing/lead/affiliate. **Thiếu:** lịch sử giá 90 ngày theo từng biến thể SKU và kết luận nâng-rồi-giảm; giá niêm yết bị lẫn khuyến mãi thu cũ/thẻ ngân hàng; gom nhóm SKU nhiều nhiễu. |
| **iPrice** (`iprice.vn`) | Danh mục đa nước ĐNA (thu gọn sang mô hình phụ thuộc feed sau 2022) | Phụ thuộc affiliate feed (1–2 lần/ngày); trễ so với flash sale | Sàn lớn ĐNA + retailer có feed | Affiliate coupon/so sánh. **Thiếu:** độ trễ cao vào ngày đôi, không phát hiện bẫy giá lịch sử, phủ TikTok Shop yếu. |
| **Metric.vn** | Hàng tỷ điểm dữ liệu; hàng triệu SKUs, `>600k` shop hoạt động | Tổng hợp ngày/tuần + dashboard B2B thời gian thực | Shopee, TikTok Shop, Lazada, Tiki (4 sàn) | B2B SaaS (`9M–48M VNĐ/năm` + eReport). **Thiếu:** tập trung GMV/seller analytics, không phải công cụ kiểm chứng giá 3 tầng cho người mua hay so sánh chuỗi bán lẻ công nghệ. |
| **Keepa** *(Chuẩn toàn cầu)* | `>5.6B` sản phẩm Amazon (`1B+` US) | Phân tầng theo nhu cầu: `<=1h` watched, dưới 1h cho biến động mạnh, vài lần/ngày long-tail | Amazon các vùng | Pro (`€29/tháng`) + Token-Bucket B2B API (`€49–€4,500+/tháng`). **Bài học:** refresh phân tầng theo nhu cầu + hào thành B2B API. |
| **CamelCamelCamel** *(Chuẩn toàn cầu)* | ~6M sản phẩm Amazon active | Hàng đợi theo yêu cầu user (thường theo ngày) | Amazon | 100% affiliate miễn phí (không API). **Bài học:** thuần B2C affiliate dễ tổn thương khi sàn cắt hoa hồng. |

**4 Hào thành Khác biệt của DealTruth VN:**
1. **Phân rã Giá 3 tầng + Chuẩn hóa Đơn vị & Quà tặng (`docs/research_methodology.md`):** tách rõ `selling_price_vnd`, `effective_public_price_vnd` (chỉ tính voucher công khai shop + sàn) và `conditional_promo_price_vnd` (thu cũ đổi mới, VNPay, thẻ ngân hàng, Smember — chặn bẫy `T5_CONDITIONAL_MASK`), chuẩn hóa đơn giá `P_unit` và chữ ký quà tặng `gift_signature` (`T4_BAIT_SKU_DRIFT`).
2. **Phát hiện 5 Bẫy Giá Dual-Anchor (`T1–T5`):** hiệu chuẩn theo lịch ngày đôi (`d.d`) / Payday (`15`, `25`) của `vn_sale_calendar.py` và cơ chế cold-start (`7–20d` winsorized), mục tiêu `Macro-F1 >= 0.90`, `T2 Pump&Drop Recall >= 0.95`, `MAPE <= 3%` (full) / `<= 5%` (cold-start).
3. **Liên kết Canonical SKU Xuyên Chuỗi Bán lẻ & Sàn TMĐT:** kết nối chuỗi công nghệ chính hãng AOV cao (TGDD/DMX, CellphoneS, FPT Shop, Hoàng Hà, Di Động Việt — cấu trúc HTML/sitemap sạch, nhu cầu B2B theo dõi giá đối thủ mạnh) với Tiki/Shopee/Lazada/TikTok Shop.
4. **Crowdsourced Extension Minh bạch & Lộ trình Kép B2C/B2B:** tuân thủ chặt chính sách Chrome Web Store hậu vụ PayPal Honey (không ghi đè cookie ngầm, người dùng chủ động gửi snapshot lấy dữ liệu biến thể + voucher thật trên sàn bị WAF), phục vụ đồng thời cảnh báo Telegram B2C và dữ liệu giá/khuyến mãi B2B.

---

## 2. Biên giới Tuân thủ & Ma trận Nguồn dữ liệu TMĐT Việt Nam

> **Biên giới Tuân thủ Bắt buộc (Hard Compliance Boundary):** Tuyệt đối **KHÔNG** giải CAPTCHA, **KHÔNG** bypass WAF/anti-bot, **KHÔNG** dùng headless stealth/TLS spoofing, **KHÔNG** dùng residential proxy để vượt kiểm soát truy cập, **KHÔNG** giả mạo thông tin xác thực. Mọi phản hồi HTTP `403`/`429`/`503` hoặc dấu hiệu từ `is_waf_challenge()` lập tức kích hoạt `DomainCircuitBreaker` và bàn giao sang luồng `needs_extension_capture`.

| Nền tảng | Kênh thu thập hợp chuẩn (Sanctioned Path) | Trần tốc độ lịch sự (Polite Ceiling) | Trường dữ liệu khả dụng | Chế độ lỗi chính |
|---|---|---|---|---|
| **Tiki** (`tiki.vn`) | JSON công khai (`api/v2/products/{id}`, search/category JSON) + AccessTrade Datafeed + Extension fallback | `0.5–1.0 req/s`, conc `<=3`, jittered | Đầy đủ: giá bán/niêm yết, mọi biến thể SKU, voucher công khai, quà tặng, tồn kho, rating/sold, ảnh, mô tả, specs | Đợt 429 khi burst; bùng nổ biến thể (`configurable_products`); schema drift trên `badges_new`/`vouchers` |
| **CellphoneS** (`cellphones.com.vn`) | XML Sitemaps (`robots.txt`) + HTML lịch sự (`JSON-LD` Product + promo DOM) + AccessTrade `cellphones_cps` | `0.2–0.5 req/s` (`2–5s`), conc `1–2` | Giá tiền mặt/niêm yết, ưu đãi điều kiện (Smember/VNPay/thu cũ), quà tặng, tồn kho, ảnh, mô tả, specs | Cloudflare `403`/`429` khi burst; giá thu cũ/Smember giả dạng giá chính (`T5`); URL ảnh `/media//`; 1 URL/biến thể |
| **FPT Shop** (`fptshop.com.vn`) | XML Sitemaps + SSR HTML lịch sự (`JSON-LD` + `__NEXT_DATA__` + `/tim-kiem?s=`) | `0.2–0.5 req/s` (`2–5s`), conc `1–2` | Giá tiền mặt/niêm yết, giảm trực tiếp, ưu đãi điều kiện, quà tặng, tồn kho, ảnh, mô tả, specs | Trôi cấu trúc `__NEXT_DATA__` sau deploy Next.js; phân mảnh URL theo biến thể; 429 khi crawl nhanh |
| **TGDD / DMX** (`thegioididong.com`, `dienmayxanh.com`) | XML Sitemaps + HTML lịch sự (`JSON-LD` + price/promo DOM). *(`tgdd` ở Phase 1; `dienmayxanh` bổ sung Phase 1.5)* | `0.2–0.33 req/s` (`3–5s`), conc `1` | Giá bán/giá cũ, ưu đãi thẻ/ví/trả góp, quà tặng, tồn kho, ảnh, mô tả, specs | Chênh lệch giá/tồn theo khu vực (HN vs HCM); trôi DOM hộp khuyến mãi; WAF chặt nếu `>0.5 req/s` |
| **Hoàng Hà / Di Động Việt** (`hoanghamobile.com`, `didongviet.vn`) | XML Sitemaps + HTML lịch sự (`JSON-LD` + promo DOM). *(Bổ sung adapter ở Phase 1.5)* | `0.2–0.33 req/s` (`3–5s`), conc `1` | Giá bán/niêm yết, trợ giá thu cũ/thẻ, quà tặng, tồn kho, ảnh, mô tả, specs | Thiếu `JSON-LD` ở một số ngành hàng; trợ giá thu cũ nằm sát giá chính (`T5`); origin nhỏ dễ quá tải |
| **Shopee** (`shopee.vn`) | **Chỉ kênh chính thức:** (1) Shopee Affiliate GraphQL (`open-api.affiliate.shopee.vn/graphql`: `productOfferV2`, SHA-256), (2) AccessTrade offers, (3) Chrome Extension MV3 do người dùng kích hoạt. **Cấm server web crawl.** | API: `<=30–60 req/min` (backoff khi `error_rate_limit`); Extension: thụ động theo user | API: `priceMin/Max`, shop, rating, sold, thumb, hoa hồng (không biến thể/voucher shop); Extension: đúng biến thể đã chọn + voucher công khai/live | Phê duyệt app API chặt; API không có granularity biến thể; DOM obfuscation (`pqTWkA`) ở Extension; server web hit dính WAF `90309999` |
| **Lazada** (`lazada.vn`) | **Chỉ kênh chính thức:** (1) LazOP / LazAffiliates Product Feeds (Phase 1.5/2), (2) AccessTrade CSV datafeed & vouchers, (3) Extension MV3. *(Ngừng gọi `catalog/?ajax=true` khi gặp WAF)* | LazOP: `<=10 QPS` (`E901` backoff); AT CSV: batch 1–2 lần/ngày | Feed: `item_id`, `sku_id`, giá, giá gốc, seller, stock, thumb; Extension: voucher live + biến thể chọn | Slider/CAPTCHA khi gọi web trực tiếp; độ trễ feed nhiều giờ vào flash sale; LazOP ngủ đông sau 90 ngày nhàn rỗi |
| **TikTok Shop** (`shop.tiktok.com`) | **Chỉ kênh chính thức:** (1) TikTok Shop Affiliate Open API (OAuth, Phase 1.5/2), (2) AccessTrade `tiktok_cps`, (3) Extension trên desktop PDP. **Cấm server web crawl.** | Dynamic QPS (`X-RateLimit-Remaining` + 429 backoff) | API: `product_id`, title, sales/orig price, thumb, shop, sold, hoa hồng; Extension: giá PDP desktop + voucher cơ bản | `>95%` GMV trong app mobile; trần QPS động không cố định; voucher live-only không hiện trên desktop |
| **AccessTrade VN** (`api.accesstrade.vn`, `datafeed.accesstrade.me`) | Publisher API (`/v1/offers_informations`, `/v1/campaigns`, `/v1/datafeeds`) + Bulk CSV (Phase 1.5) | API: `<=30 req/min` (spacing `1.25s`); CSV: 1–2 lần/ngày | Voucher đa sàn (`coupon_code`, min-spend, cap, hạn, `aff_link`) + danh mục bulk | Campaign chưa duyệt trả `0đ` hoa hồng; copy voucher tiếng Việt không cấu trúc cần regex; trễ CSV 12–24h |

---

## 3. Kiến trúc Data Platform 5 Lớp (Target Architecture)

### 3.1 Sơ đồ Kiến trúc Tổng thể

```mermaid
flowchart TD
    subgraph L1["Layer 1: Discovery, Tiered Frontier & Queue"]
        DF["DiscoveryFeeder (Sitemaps, Tiki Search, Shopee GraphQL)"]
        TS["Tiered Frontier Scheduler (HOT / WARM / COLD)"]
        JQ["PostgresCrawlQueue (crawl_jobs, FOR UPDATE SKIP LOCKED)"]
        DF --> JQ
        TS --> JQ
    end

    subgraph L2["Layer 2: Acquisition, Protection & Trust Loop"]
        RL["AsyncDomainRateLimiter (Per-Domain Token Bucket + Semaphore)"]
        CB["DomainCircuitBreaker (CLOSED / OPEN / HALF_OPEN)"]
        AR["AsyncCrawlRunner (Shared httpx.AsyncClient Pool)"]
        EXT["Chrome Extension MV3 (User-Initiated Capture)"]
        ET["Extension Trust Guard (Confidence Weighting + Anti-Tamper)"]
        CT["CrawlSnapshotContract (Strict Validation + SHA-256 event_id)"]
        JQ --> AR
        CB --> JQ
        AR --> RL
        AR --> CB
        AR --> CT
        EXT --> ET
        ET --> CT
    end

    subgraph L3["Layer 3: Cross-Platform Entity Resolution"]
        ER["Entity Resolution Engine (Signature -> Blocking -> Hard Veto -> Score)"]
        HITL["entity_match_candidates (Auto >=0.90 / Review 0.72-0.90 / Reject)"]
        ER --> HITL
    end

    subgraph L4["Layer 4: Medallion Storage & Atomic Compaction"]
        DLQ["ingest_dead_letters (Quarantine + Replay Status)"]
        BR["Bronze Parquet Lake (/data/lake/bronze/snapshots ZSTD)"]
        CMP["Daily DuckDB/PyArrow Compactor (03:15 VN Atomic Swap)"]
        SLV["Silver PostgreSQL 16 (tracked_listings, tracked_skus, Row-Locked price_intervals)"]
        ENG["Dual-Anchor 5-Trap Engine (baseline.py + detector.py)"]
        GLD["Gold Serving Table (sku_deal_snapshots)"]
        CT -- "Invalid / 0-Price" --> DLQ
        CT -- "Valid" --> BR
        BR --> CMP
        CT -- "Valid" --> SLV
        SLV --> ER
        SLV --> ENG
        ENG --> GLD
    end

    subgraph L5["Layer 5: Serving, Observability & Ops"]
        API["FastAPI Routes (/watchlist, /extension/pending, /platform/*)"]
        OBS["Parser Health Metrics & Drift Detector (parser_health_metrics)"]
        ALT["Telegram User Alerts & Ops Alerts (60m Cooldown)"]
        GLD --> API
        HITL --> API
        CB --> API
        SLV --> API
        CT --> OBS
        OBS --> ALT
        ENG --> ALT
    end
```

### 3.2 Layer 1 — Tiered Frontier, Lease Queue & Per-Domain Protection

- **Phân tầng SKU (`CrawlTier` & `crawl_jobs.priority`):**
  - `hot` (`priority = 10`): SKU có `target_price_vnd`, nhiều click affiliate trong 7 ngày gần nhất (`recent_clicks_7d >= 3`), hoặc thuộc ngày chiến dịch (`vn_sale_calendar.is_campaign_day()`). Chu kỳ: **`15–30 phút`** vào ngày đôi / khung giờ vàng (`0h`, `12h`, `20h` VN), **`60 phút`** ngày thường.
  - `warm` (`priority = 50`): SKU `watch_active=True` đang tích lũy lịch sử (`clean_observed_days < 21`) hoặc có biến động giá gần đây (`days_since_price_change <= 14`). Chu kỳ: **`4 giờ`** (tuần chiến dịch) / **`6 giờ`** (ngày thường).
  - `cold` (`priority = 90`): Danh mục long-tail ổn định (`days_since_price_change > 14`, không target price, `clean_observed_days >= 21`). Chu kỳ: **`24 giờ`**.
  - `extension_only` / `needs_extension_capture`: không bao giờ phát vào HTTP worker; chuyển về `GET /api/v1/extension/pending` theo ưu tiên `hot -> warm -> cold` + độ cũ dữ liệu.
- **Discovery Feeder (`platform/frontier.py`):** nạp `crawl_jobs` (`job_type` thuộc `'sku_refresh'`, `'catalog_sitemap'`, `'catalog_search'`, `'affiliate_feed'`) từ XML sitemaps bán lẻ tuân thủ `robots.txt` (`urllib.robotparser`), `search_tiki_catalog()`, và `fetch_shopee_xtra_offers()`.
- **Lease Queue (`platform/queue.py` — `JobQueueBackend` Protocol):**
  - Phase 1 dùng `PostgresCrawlQueue` trên bảng `crawl_jobs`.
  - **Claim nguyên tử (PostgreSQL):**
    `SELECT id, job_type, listing_id, platform, domain_host, target_url, crawl_tier, attempt_count, max_attempts, payload_json FROM crawl_jobs WHERE status = 'queued' AND scheduled_at <= NOW() AND domain_host != ALL(:open_domains) ORDER BY priority ASC, scheduled_at ASC LIMIT :batch FOR UPDATE SKIP LOCKED`, cập nhật `status='leased'`, `leased_until = NOW() + :lease_sec`, `leased_by = :worker_id`. Trên SQLite test dùng giao dịch đọc-cập nhật tương đương không `SKIP LOCKED`.
  - **Chống trùng lặp đợt nổ ngày đôi:** partial unique index `uq_crawl_jobs_active_dedupe ON crawl_jobs (dedupe_key) WHERE status IN ('queued', 'leased')`.
  - **Lease Reaper (`reap_expired_leases`):** quét job `status='leased' AND leased_until < NOW()`, tăng `attempt_count`, đặt lại `queued` với exponential backoff `min(60 * 2**attempt, 1800)s + jitter`, hoặc chuyển sang `dead_letter` khi `attempt_count >= max_attempts` (`default=3`).
- **Per-Domain Rate Limiter (`platform/rate_limiter.py`) — `DEFAULT_DOMAIN_POLICIES`:**

| `domain_host` | `max_concurrency` | `requests_per_min` | `min_delay_sec` |
|---|---:|---:|---:|
| `tiki.vn` | `3` | `45` | `0.8` |
| `cellphones.com.vn` | `2` | `20` | `2.0` |
| `fptshop.com.vn` | `2` | `20` | `2.0` |
| `thegioididong.com` | `1` | `12` | `3.5` |
| `open-api.affiliate.shopee.vn` | `2` | `30` | `1.0` |
| `api.accesstrade.vn` | `2` | `30` | `1.0` |

- **3-State Domain Circuit Breaker (`platform/circuit_breaker.py`):**
  - Lưu bền vững trong `domain_circuit_states` (`closed` → `open` → `half_open`).
  - Ngắt mạch sang `open` khi `consecutive_waf >= 3` **HOẶC** `window_waf / window_requests >= 0.30` (tối thiểu `5` mẫu) với HTTP `403`/`429`/`503` hoặc `is_waf_challenge()`.
  - Cooldown lũy tiến theo `trip_count`: **`15m` → `30m` → `60m` → `240m`**.
  - Khi `open` (`cooldown_until > now_utc`) hoặc đang có probe `half_open` chưa hết hạn (`last_probe_at + probe_lease_sec > now_utc`), `get_domain_gate()` trả `(blocked_domains, half_open_probe_domains)`:
    - `blocked_domains` bị loại ngay từ SQL trong `claim_batch(exclude_domains=blocked_domains)` — **domain khỏe không bao giờ bị đói tài nguyên**.
    - Hết `cooldown_until`, domain chuyển sang `half_open` nằm trong `half_open_probe_domains`: `claim_batch(half_open_domains=half_open_probe_domains)` chỉ cho phép claim **tối đa đúng `1` job** cho mỗi domain `half_open` và gọi `mark_probe_started()` đóng dấu `last_probe_at = now_utc` để mọi worker khác thấy domain đó nằm trong `blocked_domains` cho tới khi probe xong hoặc hết hạn lease. Probe thành công → `closed` & reset `trip_count=0`; probe gặp WAF → quay lại `open` với cooldown nhân đôi (`15m → 30m → 60m → 240m`).
  - Mọi `domain_host` được chuẩn hóa thống nhất qua `normalize_domain_host(url)` (lowercase, bỏ dấu chấm cuối và tiền tố `www.`) để khớp `DEFAULT_DOMAIN_POLICIES` và `domain_circuit_states`. Listing chạm `consecutive_failures >= 2` lỗi WAF tự chuyển `poll_mode='needs_extension_capture'` cho tới khi domain hồi phục hoặc Extension gửi snapshot mới.

### 3.3 Layer 2 — Async Crawl Runner, Unified Data Contracts & Extension Trust Loop

- **Async Crawl Runner (`platform/runner.py`):**
  - Dùng chung một `httpx.AsyncClient` (`max_connections=20`, `max_keepalive_connections=10`, timeout connect `5.0s` / read `15.0s` / write `10.0s`, mặc định gắn `headers=RETAIL_HEADERS` từ `dealtruth.adapters.retail_vn`), truyền trực tiếp vào `fetch_tiki_product(..., client=http)` và `fetch_retail_product(..., client=http)`.
  - Giới hạn toàn cục `global_max_concurrency=8` kết hợp `AsyncDomainRateLimiter` theo từng `domain_host`. **Tuyệt đối không giữ DB session mở trong khi chờ HTTP I/O.**
- **Unified Snapshot Contract (`platform/contracts.py` — `CrawlSnapshotContract`):**
  - `schema_version: Literal["1.0"]`
  - `event_id: str` — SHA-256 của `f"{platform.value}|{platform_item_id}|{platform_sku_id}|{utc_minute_bucket}|{source_type.value}"`
  - `observed_at: datetime` — bắt buộc UTC-aware trên mọi contract; kiểm soát độ lệch đồng hồ live (`<= +300s` / `>= -30d` hoặc `<= 600s`) được bật có điều kiện qua `strict_clock_skew=True` trên `ingest_request_to_contract()` & `evaluate_extension_snapshot()` để không phá vỡ fixture/backfill lịch sử.
  - `platform: Platform`, `platform_item_id: str (1..128)`, `platform_sku_id: str (1..128)`, `title: str (1..512)`, `url: str (8..1024)` (kiểm tra allowlist domain qua `parse_product_url()`)
  - `selling_price_vnd: int (ge=1_000, le=500_000_000)`, `original_price_vnd: int (ge=0, le=1_000_000_000)`
  - `pack_quantity: float (gt=0.0, le=500.0)`, `unit_label: str (1..64)`
  - `public_vouchers: list[VoucherItem]`, `conditional_offers: list[ConditionalOffer]`, `gifts: list[str]`, `stock_status: str`
  - `source_type: SourceType`, `source_confidence: float (0.1..1.0)`, `extractor_version: str`
  - `client_fingerprint_hash: str | None` (SHA-256 salted hash, không lưu raw IP/cookie/token), `raw_metadata: dict` (không chứa PII/cookie)
  - Mọi vi phạm contract (bao gồm `selling_price_vnd == 0`, thiếu tiêu đề, URL lệch sàn) đều bị chặn trước khi chạm `price_intervals`, ghi vào `ingest_dead_letters` với `error_code` tường minh (`SCHEMA_DRIFT_ZERO_PRICE`, `CONTRACT_VALIDATION_ERROR`, `PRICE_ANOMALY_QUARANTINE`) và cộng dồn vào `parser_health_metrics`.
- **Extension Crowdsourcing Trust Loop (`platform/extension_trust.py`):**
  - Trọng số `source_confidence` chảy thẳng vào `compute_dual_anchor_baseline()`:
    - `worker_api`: `1.00`
    - `worker_html`: `0.95`
    - `extension_capture` (client xác thực / lịch sử sạch): `0.85` (nâng lên `0.95` khi có nguồn độc lập xác nhận chênh `<= ±2%` trong `24h`)
    - `extension_capture` (client mới/chưa xác thực): `0.50`
    - `extension_capture` (bất thường bị cách ly): `0.30` + `suppress_instant_alert=True`
    - `backfill_import`: `0.65`
  - Rào chống giả mạo (`evaluate_extension_snapshot`):
    1. Domain của `req.url` phải khớp `req.platform` theo `parse_product_url()` (lệch → từ chối ngay `DOMAIN_PLATFORM_MISMATCH`).
    2. `abs((obs_ts - now_utc).total_seconds()) <= 600` (bắt buộc trả `TIMESTAMP_SKEW` khi bật `strict_clock_skew=True` — ví dụ header `X-DealTruth-Client: chrome-extension` từ live Extension; khi `strict_clock_skew=False` để tương thích ingest lịch sử/test fixture thì hạ `source_confidence=0.50` + `suppress_instant_alert=True`).
    3. Đối chiếu median 30 ngày gần nhất của SKU: giảm đột ngột `> 60%` hoặc vọt `> 300%` chưa có xác nhận độc lập → hạ `source_confidence=0.30`, bật `suppress_instant_alert=True`, gắn `quarantine_reason="PRICE_ANOMALY_QUARANTINE"` và ghi audit vào `ingest_dead_letters`.
  - **Prioritized Pending Frontier (`GET /api/v1/extension/pending`):** thay vòng lặp N+1 bằng 1 câu SQL tổng hợp `MAX(price_intervals.last_confirmed_at)`, lọc `extension_claimed_until IS NULL OR extension_claimed_until < NOW()`, sắp xếp theo `crawl_tier` (`hot -> warm -> cold`) và `last_confirmed_at ASC NULLS FIRST`, giới hạn `limit` (mặc định `20`, tối đa `50`), đóng dấu lease `extension_claimed_until = NOW() + 5 phút`.

### 3.4 Layer 3 — Cross-Platform Canonical SKU Entity Resolution (`platform/entity_resolution.py`)

- **Stage 1 — Trích xuất Chữ ký Sản phẩm (`extract_product_signature`):**
  - Bỏ dấu qua `normalize_vi_ascii()`, loại bỏ nhiễu marketing VN (`chính hãng`, `vn/a`, `fullbox`, `trả góp 0%`, `giá rẻ`).
  - Phân loại phụ kiện (`is_accessory`) kế thừa `_ACCESSORY_QUERY_TERMS` (`adapters/discovery.py:770`).
  - Tách thuộc tính cứng: `brand`, `model_code`, `generation_num` (`16`, `xm5`, `s24`), `tier_modifiers: frozenset[str]` (`pro`, `max`, `plus`, `ultra`, `mini`, `lite`, `fe`, `se`, `air`, `anc`), `ram_gb`, `storage_gb` (`128`, `256`, `512`, `1024`), `volume_ml` / `weight_g` / `pack_quantity` (dùng lại `extract_pack_info`), và mã `gtin_mpn` nếu có.
  - Tạo `variant_key` chuẩn hóa (ví dụ `pro|256gb` hoặc `base|128gb`) lưu trên `canonical_products.variant_key`.
- **Stage 2 — Blocking & Chấm điểm (`score_canonical_match`):**
  - Blocking: lọc theo `(brand, category)` + PostgreSQL `pg_trgm` GIN (`similarity(normalized_name, :q) >= 0.30`, top 15); trên SQLite test dùng Python token-overlap fallback.
  - **Hard Vetoes (lập tức trả `match_score = 0.0` kèm `veto_reason`, tuyệt đối không gộp):**
    - Khác `brand` (`BRAND_MISMATCH`)
    - Khác `is_accessory` (`ACCESSORY_MISMATCH` — chặn ốp lưng/cường lực gộp vào điện thoại)
    - Khác `tier_modifiers` (`TIER_MISMATCH` — chặn `iPhone 16` ↔ `iPhone 16 Pro`, `Pro` ↔ `Pro Max`)
    - Khác `generation_num` (`GENERATION_MISMATCH` — chặn `WH-1000XM4` ↔ `WH-1000XM5`)
    - Khác `storage_gb` hoặc `ram_gb` (`STORAGE_MISMATCH` / `RAM_MISMATCH` — chặn `128GB` ↔ `256GB`)
    - Chênh `volume_ml` `> 5%` hoặc khác `pack_quantity` (`PACK_VOLUME_MISMATCH`)
    - Tỷ số giá xác thực `> 2.2x` hoặc `< 0.45x` (`PRICE_RATIO_OUTLIER`)
  - **Điểm tổng hợp (khi không bị veto):** khớp chính xác `gtin_mpn` → `0.99`; ngược lại `0.40 * model_code_sim + 0.30 * token_jaccard + 0.20 * trigram_sim + 0.10 * spec_overlap`.
- **Stage 3 — Ngưỡng Quyết định & HITL Queue (`entity_match_candidates`):**
  - `score >= 0.90` + không veto + khớp `(brand, model_code, variant_key)` → `auto_approved` (cập nhật `tracked_listings.canonical_product_id`).
  - `0.72 <= score < 0.90` + không veto → `pending_review` (chờ duyệt qua Ops API).
  - `score < 0.72` hoặc bị veto → `rejected`. Quyết định `approved`/`rejected` của con người có tính bền vững (sticky), không bị ghi đè khi chạy lại resolver.

### 3.5 Layer 4 — Medallion Storage, Additive Schema & Atomic Parquet Compaction

**Bố cục lưu trữ dưới `${DATA_DIR:-/home/quangkhanh/Data/dealtruth_vn}/`:**
- `postgres/` — PostgreSQL 16 (Silver + Gold + Phase 1 Crawl Queue).
- `lake/bronze/snapshots/platform=<p>/dt=<YYYY-MM-DD>/` — Kho lưu trữ bất biến ZSTD Parquet; khóa phân vùng `dt` tính theo ngày kinh doanh Việt Nam `to_vn_time(contract.observed_at).date().isoformat()` (`Asia/Ho_Chi_Minh`) trong khi cột `observed_at` bên trong tệp Parquet vẫn lưu UTC `TIMESTAMPTZ` (triệt tiêu tranh chấp ghi/nén lúc `03:15` VN).
- `lake/bronze/dlq/dt=<YYYY-MM-DD>/` — Bản lưu DLQ trước khi dọn bảng Postgres sau 30 ngày.
- `lake/gold/daily_price_summary/dt=<YYYY-MM-DD>/` — Bảng tổng hợp BI ngày (tùy chọn Phase 1.5/2).

**Thay đổi Schema PostgreSQL (100% Additive — tái sử dụng `apps/api/alembic.ini` & `apps/api/alembic/env.py`, thêm revision `apps/api/alembic/versions/0001_data_platform_v1.py` + đồng bộ `db/schema.py` & `init_db()`):**

1. **Cột & index bổ sung trên 4 bảng hiện có:**
   - `canonical_products`: `variant_key VARCHAR(128) NOT NULL DEFAULT ''`, `normalized_name VARCHAR(255) NOT NULL DEFAULT ''`, `attributes_json JSONB NOT NULL DEFAULT '{}'::jsonb`; index `ix_canonical_brand_cat (brand, category)` và PG GIN `pg_trgm` `ix_canonical_norm_name_trgm`.
   - `tracked_listings`: `domain_host VARCHAR(128) NOT NULL DEFAULT ''`, `crawl_tier VARCHAR(16) NOT NULL DEFAULT 'warm'`, `next_poll_at TIMESTAMPTZ`, `consecutive_failures INT NOT NULL DEFAULT 0`, `extension_claimed_until TIMESTAMPTZ`, `source_trust_score DOUBLE PRECISION NOT NULL DEFAULT 1.0`; index `ix_listing_canonical_id (canonical_product_id)`, `ix_listing_frontier_due (poll_mode, crawl_tier, next_poll_at)`, `ix_listing_domain_host (domain_host)`.
   - `price_intervals`: bổ sung `ix_price_interval_valid_to (valid_to DESC)`, `ix_price_interval_sku_last_conf (sku_id, last_confirmed_at DESC)` và PG `BRIN(valid_from)`. Trong `record_observation_interval()`, thực hiện `SELECT id FROM tracked_skus WHERE id = :sku_id FOR UPDATE` trên PostgreSQL trước khi đọc-gộp-ghi interval để triệt tiêu race condition giữa các worker.
   - `ingest_dead_letters`: `error_code VARCHAR(64) NOT NULL DEFAULT 'UNKNOWN'`, `schema_version VARCHAR(16) NOT NULL DEFAULT '1.0'`, `job_id BIGINT`, `replay_status VARCHAR(24) NOT NULL DEFAULT 'pending'`; index `ix_dlq_platform_received (platform, received_at DESC)`.
2. **6 bảng mới:**
   - `crawl_jobs`: `id BIGINT PK`, `job_type VARCHAR(32)`, `dedupe_key VARCHAR(160)`, `listing_id INT FK NULL`, `platform VARCHAR(32)`, `domain_host VARCHAR(128)`, `target_url VARCHAR(1024)`, `crawl_tier VARCHAR(16)`, `priority SMALLINT`, `status VARCHAR(24)`, `scheduled_at TIMESTAMPTZ`, `leased_until TIMESTAMPTZ`, `leased_by VARCHAR(64)`, `attempt_count SMALLINT DEFAULT 0`, `max_attempts SMALLINT DEFAULT 3`, `last_error_code VARCHAR(64)`, `payload_json JSONB`, `created_at TIMESTAMPTZ`, `updated_at TIMESTAMPTZ`; PG partial unique `uq_crawl_jobs_active_dedupe (dedupe_key) WHERE status IN ('queued','leased')`, `ix_crawl_jobs_claim (status, domain_host, priority, scheduled_at)`, `ix_crawl_jobs_lease (status, leased_until)`.
   - `crawl_runs`: `id BIGINT PK`, `worker_id VARCHAR(64)`, `started_at TIMESTAMPTZ`, `finished_at TIMESTAMPTZ`, `jobs_claimed INT`, `jobs_ok INT`, `jobs_waf INT`, `jobs_error INT`, `snapshots_archived INT`, `duration_ms INT`.
   - `domain_circuit_states`: `domain_host VARCHAR(128) PK`, `platform VARCHAR(32)`, `state VARCHAR(16) DEFAULT 'closed'`, `consecutive_waf INT DEFAULT 0`, `window_requests INT DEFAULT 0`, `window_waf INT DEFAULT 0`, `trip_count INT DEFAULT 0`, `opened_at TIMESTAMPTZ`, `cooldown_until TIMESTAMPTZ`, `last_probe_at TIMESTAMPTZ`, `updated_at TIMESTAMPTZ`.
   - `parser_health_metrics`: `id BIGINT PK`, `window_start TIMESTAMPTZ`, `platform VARCHAR(32)`, `extractor_version VARCHAR(32)`, `requests_total INT`, `ok_count INT`, `waf_count INT`, `http_error_count INT`, `parse_error_count INT`, `zero_price_count INT`, `missing_title_count INT`, `missing_orig_price_count INT`, `missing_thumb_count INT`, `missing_specs_count INT`, `latency_sum_ms BIGINT`, `latency_max_ms INT`, `updated_at TIMESTAMPTZ`, `UNIQUE(window_start, platform, extractor_version)`.
   - `entity_match_candidates`: `id BIGINT PK`, `listing_id INT FK CASCADE`, `candidate_canonical_id INT FK CASCADE`, `match_score DOUBLE PRECISION`, `veto_reason VARCHAR(128)`, `feature_breakdown_json JSONB`, `status VARCHAR(24)`, `reviewed_by VARCHAR(64)`, `reviewed_at TIMESTAMPTZ`, `created_at TIMESTAMPTZ`, `updated_at TIMESTAMPTZ`, `UNIQUE(listing_id, candidate_canonical_id)`, `ix_em_status_score (status, match_score DESC)`.
   - `sku_deal_snapshots` (**Gold Materialized Table**): `sku_id INT PK FK CASCADE`, `verdict VARCHAR(64)`, `confidence VARCHAR(16)`, `effective_public_price_vnd INT`, `selling_price_vnd INT`, `original_price_vnd INT`, `conditional_promo_price_vnd INT`, `old_normal_price_vnd INT NULL`, `min_30d_price_vnd INT NULL`, `min_90d_price_vnd INT NULL`, `delta_vs_old_vnd INT NULL`, `delta_vs_old_pct DOUBLE PRECISION NULL`, `traps_json JSONB` (lưu `list[str]` mã `TrapCode`, ví dụ `["T1_MSRP_INFLATION"]`), `summary_vi TEXT`, `clean_observed_days DOUBLE PRECISION`, `peer_count INT`, `peer_min_price_vnd INT NULL`, `peer_min_shop VARCHAR(255) NULL`, `last_observed_at TIMESTAMPTZ`, `computed_at TIMESTAMPTZ`, `ix_gold_verdict_delta (verdict, delta_vs_old_pct ASC)`. Phục vụ trực tiếp `GET /api/v1/watchlist` (quy đổi `max(1, round(clean_observed_days))` và `[TrapCode(c) for c in traps_json]` cho `WatchlistItemSummary`) với fallback tính toán khi dòng Gold chưa tồn tại.

**Bronze Snapshot Archiver & Atomic Daily Compaction (`platform/bronze_archiver.py`):**
- Gom đệm trong RAM rồi flush mỗi `500 rows` hoặc `300s` (và luôn gọi `archiver.flush()` cuối mỗi batch runner, `archiver.flush(force=True)` trong `finally:` khi shutdown `run_scheduler_forever()`) ra `platform=<p>/dt=<vn_date>/part-<utc_ts>-<uuid8>.parquet` qua tệp tạm `*.tmp` + `os.replace()`, nén `ZSTD` level 3.
- Compaction hằng ngày lúc `03:15` VN bằng DuckDB (`SET memory_limit='256MB'; SET threads=2;`) / PyArrow cho mọi phân vùng đã đóng (`dt < today_vn` — chắc chắn không còn ghi mới do `dt` dùng cùng múi giờ `Asia/Ho_Chi_Minh`):
  1. Dọn tệp mồ côi `*.tmp` sót từ sự cố crash trước.
  2. Nếu `compacted-<dt>.parquet` đã tồn tại và hợp lệ nhưng vẫn còn `part-*.parquet` cũ (crash ngay sau bước swap) → chỉ xóa nốt `part-*.parquet` (idempotent) và kết thúc.
  3. Đọc toàn bộ `*.parquet` (bỏ qua `*.tmp`) với **explicit column projection `BRONZE_SNAPSHOT_COLUMNS`** (cấm `SELECT *`), loại trùng chặt theo `event_id` (giữ bản `observed_at ASC`), sắp xếp theo `(platform_item_id, platform_sku_id, observed_at)`.
  4. Ghi `compacted-<dt>.parquet.tmp` (`ZSTD`), kiểm tra đọc lại Parquet footer và `num_rows > 0` bằng PyArrow.
  5. Thực hiện `os.replace()` thành `compacted-<dt>.parquet`, **CHỈ SAU KHI** swap thành công mới xóa các tệp `part-*.parquet` đã được gộp.

### 3.6 Layer 5 — Observability, Ops API, Docker Sizing & Phase 1 → Phase 2 Triggers

- **SLOs & Cảnh báo Vận hành (`platform/drift_detector.py`):**
  - Freshness: `hot p95 <= 30m` (ngày đôi) / `<= 90m` (ngày thường); `warm p95 <= 6h`; `cold p95 <= 24h`.
  - Chất lượng parse: `parse_error_rate < 5%`, `zero_price_rate < 1%`, worker success rate (trên domain `closed`) `>= 95%`.
  - Cảnh báo tới `telegram_ops_chat_id` (khóa lặp `60 phút` theo `(alert_kind, platform)`):
    - `CIRCUIT_OPEN`: domain chuyển sang `open`.
    - `PARSER_DRIFT_CRITICAL`: `parse_error_rate >= 0.15` **HOẶC** `zero_price_rate >= 0.10` (với `requests_total >= 10`).
    - `HOT_FRESHNESS_BREACH`: `>10%` SKU `hot` trễ `>2x` SLA.
    - `COMPACTION_ERROR` & `DISK_HIGH_WATERMARK`: dung lượng sử dụng `>80%` trên phân vùng chứa `LAKE_ROOT_DIR`.
- **Platform Ops API (`api/platform_routes.py`, bảo vệ bằng `Depends(require_ingest_token)`):**
  - `GET /api/v1/platform/health` — trạng thái hàng đợi `crawl_jobs`, bảng `domain_circuit_states`, chỉ số `parser_health_metrics` 24h gần nhất và cảnh báo drift đang mở.
  - `GET /api/v1/platform/entity-matches` — danh sách ứng viên `pending_review` sắp giảm dần theo `match_score`.
  - `POST /api/v1/platform/entity-matches/{candidate_id}/decision` — duyệt `approved` / `rejected` (sticky), cập nhật `tracked_listings.canonical_product_id` khi `approved`.
  - `POST /api/v1/platform/circuits/{domain_host}/reset` — chuyển thủ công domain từ `open` sang `half_open` để probe lại.
  - `POST /api/v1/platform/compaction/run` — kích hoạt compaction thủ công cho phân vùng chỉ định hoặc mọi phân vùng `dt < today_vn`.
- **Docker Compose Resource Sizing — Phase 1 MVP (`4 vCPU / 4 GB RAM / 40 GB SSD`):**

| Service | `mem_limit` | `cpus` | Volume / Tuning chính |
|---|---:|---:|---|
| `postgres` | `1024m` | `1.50` | `${DATA_DIR:-/home/quangkhanh/Data/dealtruth_vn}/postgres:/var/lib/postgresql/data`; `shared_buffers=256MB`, `effective_cache_size=640MB`, `work_mem=8MB`, `max_connections=60` |
| `api` | `512m` | `1.00` | `${DATA_DIR:-/home/quangkhanh/Data/dealtruth_vn}/lake:/data/lake`; env `LAKE_ROOT_DIR=/data/lake`, `TELEGRAM_OPS_CHAT_ID=${TELEGRAM_OPS_CHAT_ID:-}` |
| `worker` | `768m` | `1.00` | `${DATA_DIR:-/home/quangkhanh/Data/dealtruth_vn}/lake:/data/lake`; env `LAKE_ROOT_DIR=/data/lake`, `TELEGRAM_OPS_CHAT_ID=${TELEGRAM_OPS_CHAT_ID:-}`, `WORKER_GLOBAL_MAX_CONCURRENCY=${WORKER_GLOBAL_MAX_CONCURRENCY:-8}` |
| `web` | `128m` | `0.25` | Nginx SPA/proxy giữ nguyên |
| `tunnel` *(profile)* | `128m` | `0.25` | `cloudflared` giữ nguyên |
| **Tổng Phase 1** | **`2.56 GB`** | **`4.00`** | Dự phòng ~1.4 GB RAM cho OS page cache & DuckDB compaction burst. *(Lưu ý: `apps/api/Dockerfile:19` chạy non-root `USER dealtruth` — bắt buộc tạo sẵn thư mục host `${DATA_DIR:-/home/quangkhanh/Data/dealtruth_vn}/lake` với quyền ghi cho container user trước khi `docker compose up`.)* |

- **Ước lượng Dung lượng & Quy mô (Phase 1 vs Phase 2):**
  - **Phase 1 MVP (`2,000–10,000` Active SKUs):** cơ cấu `60–70%` chuỗi bán lẻ công nghệ VN (`1.5k–6k` SKUs), `20–25%` Tiki API v2 (`500–2.5k` SKUs), `10–15%` Official API + Extension (`500–1.5k` SKUs). Ở mức 10k SKUs (`1k` hot + `4k` warm + `5k` cold) ≈ `45k` polls/ngày (`~0.52 req/s` trung bình, `~2.5–3 req/s` đỉnh ngày đôi; 1k hot refresh xong trong `10–15 phút`). Lưu trữ 1 năm: `price_intervals` nén ~`0.9M` dòng (`~550 MB`), tổng PostgreSQL `1.2–2.0 GB/năm`, Bronze Parquet ZSTD `~5.7 GB/năm` → **20 GB SSD** dư cho 1 năm + backup.
  - **Phase 1.5 & Phase 2 Scale (`50,000–250,000` Active SKUs — Deferred sau Trigger):**
    - *Phase 1.5 (mở rộng nguồn hợp chuẩn):* thêm enum/adapter cho `dienmayxanh`, `hoanghamobile`, `didongviet`; bổ sung bulk CSV feeder `datafeed.accesstrade.me`, LazOP Product Feeds và TikTok Shop Affiliate Open API; bổ sung PostgreSQL declarative monthly `RANGE(valid_from)` partitioning khi `price_intervals > 5M` dòng hoặc `> 2 GB`.
    - *Phase 2 (hạ tầng phân tán — `16 GB RAM / 8–12 vCPU / 100–150 GB NVMe`, ~`290k` polls/ngày):* kích hoạt khi **chạm bất kỳ ngưỡng nào**: Active SKUs `> 10,000`, `> 100,000` observations/ngày, churn `crawl_jobs > 200 jobs/s` hoặc PG queue CPU/VACUUM `> 25%` (chuyển `JobQueueBackend` từ `PostgresCrawlQueue` sang `RedisStreamsQueue` / `RedpandaCrawlQueue`), `price_intervals > 5M` dòng (chuyển OLAP sang ClickHouse hoặc Apache Iceberg trên MinIO tại `/home/quangkhanh/Data/dealtruth_vn/minio/`), hoặc Extension DAU `> 1,000` (`> 20k` snapshots/ngày → quota & token theo từng user).

---

## 4. Phạm vi Triển khai Phase 1 vs Roadmap Sau Trigger

| Phạm vi | Nội dung | Nơi thực thi |
|---|---|---|
| **Phase 1 MVP (Trong kế hoạch này)** | Additive schema + Alembic `apps/api/alembic/versions/0001_data_platform_v1.py`, `PostgresCrawlQueue` + reaper, row-locked `record_observation_interval`, Gold `sku_deal_snapshots`, `CrawlSnapshotContract`, `AsyncDomainRateLimiter`, `DomainCircuitBreaker`, `AsyncCrawlRunner`, Tiered Frontier + `DiscoveryFeeder` (Sitemap/Tiki/Shopee GraphQL), `evaluate_extension_snapshot` + leased `/extension/pending`, Entity Resolution Engine + Ops Review API, `BronzeSnapshotArchiver` + DuckDB/PyArrow daily compaction, `drift_detector` + Ops alerts, Docker Compose tuning | Tasks 1–5 trong [2026-12-11-ecommerce-crawl-data-platform.md](file:///home/quangkhanh/Sale_ecomm/docs/superpowers/plans/2026-12-11-ecommerce-crawl-data-platform.md) |
| **Phase 1.5 / Phase 2 (Chỉ mở sau Trigger)** | Thêm adapter `dienmayxanh`, `hoanghamobile`, `didongviet`, AccessTrade CSV bulk feed, LazOP/TikTok Shop Open API, PG monthly `RANGE` partitioning (`>5M` rows), `RedisStreamsQueue`/`RedpandaCrawlQueue` (`>200 jobs/s`), ClickHouse/Iceberg on MinIO, multi-user Extension quota (`>1k` DAU) | Spec phụ riêng sau khi đạt KPI & Scale Trigger ở §3.6 |

---

## 5. Ràng buộc Toàn cục (Global Constraints)

Các ràng buộc dưới đây là chuẩn bắt buộc cho mọi Task trong Implementation Plan:

1. **Phiên bản ngôn ngữ & thư viện tối thiểu:** Python `>=3.12`, FastAPI `>=0.115.0`, SQLAlchemy `[asyncio]>=2.0.36`, `psycopg[binary]>=3.2.3`, Alembic `>=1.14.0`, Pydantic `>=2.9.0`, `httpx>=0.27.2`, APScheduler `>=3.10.4,<4.0`, `pyarrow>=18.0.0`, `duckdb>=1.1.0`.
2. **Ngân sách tài nguyên Docker Phase 1:** `postgres` (`1024m` / `1.50` CPU), `api` (`512m` / `1.00` CPU), `worker` (`768m` / `1.00` CPU), `web` (`128m` / `0.25` CPU), `tunnel` (`128m` / `0.25` CPU) — tổng `<= 2.56 GB RAM` và `<= 4.00 vCPU`.
3. **Đường dẫn lưu trữ bền vững:** Mọi dữ liệu nặng (PostgreSQL data + Bronze/Gold Parquet Lake) bắt buộc gắn dưới `${DATA_DIR:-/home/quangkhanh/Data/dealtruth_vn}/` (`postgres/` và `lake/` mount thành `/data/lake` trong container). Không ghi dữ liệu lake vào `/tmp` hay thư mục repo.
4. **Cấm `SELECT *`:** Mọi truy vấn SQLAlchemy / SQL mới hoặc chỉnh sửa phải khai báo tường minh danh sách cột cần đọc (`select(Col1, Col2, ...)`).
5. **Chuẩn thời gian & Idempotency:** Mọi cột thời gian lưu `TIMESTAMPTZ` UTC (`Asia/Ho_Chi_Minh` chỉ dùng cho lịch chiến dịch qua `dealtruth.vn_sale_calendar`). Mọi ghi dữ liệu phải idempotent (`uq_crawl_jobs_active_dedupe`, row-locked `record_observation_interval`, deduplicate theo SHA-256 `event_id`, ghi Parquet qua `*.tmp` + `os.replace()`).
6. **Tuân thủ Anti-Bot & Pháp lý tuyệt đối:** Zero CAPTCHA solving, zero WAF/anti-bot bypass, zero stealth/TLS spoofing, zero residential proxy evasion. `shopee`, `lazada`, `tiktok_shop` chỉ lấy qua official affiliate APIs và Extension do người dùng chủ động mở.
7. **Bảo mật & Không PII:** Không lưu cookie, Bearer token hay raw IP vào `raw_metadata`, `ingest_dead_letters` hoặc Parquet; chỉ dùng `client_fingerprint_hash` dạng SHA-256 có muối. Mọi endpoint `/api/v1/platform/*` bắt buộc bảo vệ bằng `Depends(require_ingest_token)`.
8. **Migration cộng thêm (Additive-Only) & Bảo toàn Engine:** Chỉ thêm bảng/cột/index mới qua Alembic (`apps/api/alembic/versions/0001_data_platform_v1.py`, tái sử dụng `apps/api/alembic.ini` và `apps/api/alembic/env.py`) và giữ tương thích SQLite trong `init_db()`. Không phá vỡ hợp đồng của `engine/baseline.py` / `engine/detector.py` và phải giữ xanh toàn bộ test suite hiện có (`uv run pytest`).
