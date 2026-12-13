# DealTruth VN — Day 2 Live Operations & Bot Audit Report

**Audit Timestamp:** `2026-12-12 23:18 +07` (`2026-12-12T16:18:47Z`)  
**Mode:** Strictly Read-Only Verification (`0` code changes, `0` DB mutations, `0` live Telegram broadcasts)

---

## 1. Container & Service Health (`docker compose ps` & Endpoints)

| Service | Container | Status | Resource Footprint (`docker stats`) |
|---|---|---|---|
| `postgres` | `sale_ecomm-postgres-1` (`postgres:16-alpine`) | Up 13h (`healthy`) | `75.54 MiB / 1 GiB` (`7.38%`), `1.88%` CPU |
| `api` | `sale_ecomm-api-1` | Up ~1h (`healthy`) | `211.7 MiB / 512 MiB` (`41.34%`), `0.05%` CPU |
| `worker` | `sale_ecomm-worker-1` | Up ~1h (active APScheduler) | `215.5 MiB / 768 MiB` (`28.07%`), `0.00%` CPU |
| `web` | `sale_ecomm-web-1` | Up ~1h (`127.0.0.1:5173->80`) | `25.1 MiB / 128 MiB` (`19.61%`), `0.00%` CPU |

- **Public/Local HTTP Probes (Proxy Bypassed):**
  - `GET http://127.0.0.1:8000/health` → `200 OK` (`32` bytes)
  - `GET http://127.0.0.1:5173/` → `200 OK` (`1330` bytes)
  - `GET http://127.0.0.1:8000/api/v1/platform/health` (Bearer auth) → `200 OK`, `"status": "ok"`, `"drift_alerts": []`
- **Storage (`/home/quangkhanh/Data/`):**
  - Data partition (`/dev/nvme0n1p4`): `149G` used / `308G` (`51%`, `147G` avail). Root `/`: `37G` / `55G` (`71%`).
  - Bronze Lake (`/home/quangkhanh/Data/dealtruth_vn/lake`): `1.6M`.

---

## 2. Crawl Queue, Parser Health & Circuit Breakers

- **Live `/api/v1/platform/health` (`24h` window as of `16:16:23Z`) & DB Rollup (`16:18:47Z`):**
  - **Queue (`crawl_jobs`):** `1,326` `done`, `1` `queued` (draining the `23:16:29 +07` 49-job frontier batch; `crawl_runs` recorded `81` batches with `1,326/1,326` OK, `0` WAF, `0` errors, `1,461` snapshots archived).
  - **Domain Circuits (`domain_circuit_states`):** All 4 hosts (`cellphones.com.vn`, `fptshop.com.vn`, `thegioididong.com`, `tiki.vn`) are **`closed`** with `consecutive_waf = 0`, `trip_count = 0`.
  - **24h Parser Health (`parser_health_metrics`):**
    - `cellphones`: `250/250` OK (`0.0%` parse error, `0.0%` zero price, avg latency `7,155 ms`, max `19,124 ms`)
    - `fptshop`: `178/178` OK (`0.0%` parse error, `0.0%` zero price, avg latency `3,921 ms`, max `7,251 ms`)
    - `tgdd`: `51/51` OK (`0.0%` parse error, `0.0%` zero price, avg latency `3,003 ms`, max `7,087 ms`)
    - `tiki`: `750/750` OK (`0.0%` parse error, `0.0%` zero price, avg latency `7,497 ms`, max `18,771 ms`)
    - Cumulative `parser_health_metrics` (`58` hourly windows from `2026-12-11T16:00Z` to `2026-12-12T16:00Z`): `1,278/1,278` requests OK (`0` WAF, `0` HTTP errors, `0` parse errors, `0` zero prices).

---

## 3. Database Freshness & Cross-Shop Price Truth (`12/12` Snapshot)

- **`tracked_listings` (`53` rows, `100%` matched to `41` `canonical_products`):**
  - `cellphones`: `10` (last polled `15:58:28Z`, `0` errors)
  - `fptshop`: `10` (last polled `16:02:33Z`, `0` errors)
  - `tgdd`: `3` (last polled `16:02:33Z`, `0` errors)
  - `tiki`: `30` (last polled `15:48:47Z`, `0` errors)
- **`tracked_skus` & `price_intervals` & `sku_deal_snapshots`:**
  - `61` active `tracked_skus`, `162` `price_intervals` (`min_valid_from`: `2026-12-06T15:04:51Z`, `max_last_confirmed_at`: `2026-12-12T16:18:47Z`), `58` `sku_deal_snapshots` (`max_last_observed_at`: `2026-12-12T16:18:47Z`).
  - `clean_observed_days`: `0.00` to `4.89` days (avg `2.63` days) — all `58` snapshots currently classify as `INSUFFICIENT_HISTORY` (`0` `alert_events` emitted).
- **Verified Live `12/12` Cross-Shop Spreads Observed in PostgreSQL:**
  - `samsung-galaxy-s24-ultra-256gb`: FPT Shop `23,450,000đ` vs CellphoneS `25,290,000đ` → **`1,840,000đ`** spread (`7.3%`)
  - `marshall-emberton-ii`: CellphoneS `3,590,000đ` vs FPT Shop `4,990,000đ` → **`1,400,000đ`** spread (`28.1%`)
  - `apple-iphone-16-pro-max-256gb`: FPT Shop `29,990,000đ` vs CellphoneS `30,990,000đ` → **`1,000,000đ`** spread (`3.2%`)
  - `sony-wh-1000xm5`: CellphoneS `5,990,000đ` vs FPT Shop `6,490,000đ` → **`500,000đ`** spread (`7.7%`; CellphoneS dropped `6.49M -> 6.31M -> 5.99M`)
  - `apple-airpods-5`: Tiki Trading `3,340,000đ` / TGDĐ `3,390,000đ` vs CellphoneS `3,490,000đ` vs FPT Shop `3,799,000đ` / Tiki `3,826,000đ` → **`486,000đ`** spread (`409,000đ` across retail chains)
  - `apple-airpods-pro-3`: TGDĐ / Tiki `6,190,000đ` vs FPT Shop `6,590,000đ` → **`400,000đ`** spread
  - `xiaomi-air-purifier-4-compact`: TGDĐ `1,791,000đ` vs CellphoneS `1,890,000đ` vs FPT Shop `1,990,000đ` → **`199,000đ`** spread (`10.0%`)
  - `jbl-go-4`: CellphoneS `970,000đ` vs FPT Shop `1,070,000đ` → **`100,000đ`** spread (`9.35%`)
  - `logitech-mx-master-3s`: CellphoneS `2,190,000đ` vs FPT Shop `2,290,000đ` → **`100,000đ`** spread (`4.37%`)
- **Affiliate / Click State:** `affiliate_campaigns` has `7` approved rows (`1` `cellphones`, `1` `tiktok_shop`, `5` `other` OPP_05). `voucher_offers` holds `2,397` Shopee + `99` Tiki active rows. `affiliate_clicks`: `78` rows, `5` recorded clicks (last click `2026-12-07T18:46:51Z`).

---

## 4. Telegram Bot Logic Verification (`handle_telegram_bot_text`)

Executed inside `sale_ecomm-api-1` against live PostgreSQL in a rolled-back session (`session.commit` patched to `flush`, `0` Telegram API calls sent):

| Command | Result | Verified Behavior |
|---|---|---|
| `/congnghe` | **PASS** | Returned 5 approved CellphoneS SKUs (`JBL Go 4` `970.000đ`, `Xiaomi Air Purifier 4 Compact` `1.890.000đ`, `Logitech MX Master 3S` `2.190.000đ`, `Marshall Emberton II` `3.590.000đ`, `Sony WH-1000XM5` `5.990.000đ`) with AccessTrade deeplinks (`exp_opp04_tech_cpa`). |
| `/tragop 29tr99` | **PASS** | Parsed `29.990.000đ`; computed VietQR/ShopeePay `29.940.000đ`, Credit Card Cashback 3% cap 300k (`29.690.000đ (TỐI ƯU NHẤT)`), and 0% Installment 6m + 2.5% fee (`30.739.750đ`, `~5.123.292đ/tháng`); attached 2 approved OPP_05 offers (`ShopeePay`, `MB Bank`). |
| `/ma shopee` | **PASS** | Blocked unapproved Shopee vouchers cleanly: *"Sàn SHOPEE hiện chưa mở chương trình đối tác chính thức trên hệ thống. Dùng /congnghe để xem kèo công nghệ chính hãng đang kiểm toán."* |
| `/start watch_53` | **PASS** | Returned 3-layer audit for `Sony WH-1000XM5` (`Lớp 1: 7.990.000đ`, `Lớp 2: 5.990.000đ`, `Lớp 3: 5.990.000đ`, `Giá cũ 90 ngày: 6.490.000đ`, `Đáy 90 ngày: 6.310.000đ`) + `@affconsole` CTA (`exp_web_to_tg_watch`). |

---

## 5. Operational Anomalies & Actionable Findings

1. **`PUBLIC_BASE_URL` is empty (`''`) & `APP_ENV=development`:** Because `PUBLIC_BASE_URL` is unset, Telegram bot links (`/congnghe`, `/tragop`, `/start watch_53`) emit raw `go.isclix.com` links instead of first-party `/go/{click_code}` redirects (`affiliate_clicks` tracking will miss bot clicks until `PUBLIC_BASE_URL` is set to the public HTTPS domain/tunnel). `TELEGRAM_OPS_CHAT_ID` is also unset (`False`).
2. **All `58` snapshots are `INSUFFICIENT_HISTORY` (`0.00–4.89` `clean_observed_days`):** Historical span has not yet reached the `>= 7` clean observed days gate (`max_days = 4.89`; newly added FPT/TGDĐ SKUs `93–96` are at `0.01` days). Keep the worker running continuously without host sleep so `delta_vs_old_pct` and `alert_events` activate naturally around Day 7.
3. **3 Orphaned Tiki Variant SKUs without `sku_deal_snapshots` (`sku_id = 39, 40, 41`):** `tracked_skus` has `61` rows while `sku_deal_snapshots` has `58`. SKUs `39, 40, 41` (`Tiêu chuẩn` variant IDs on TH True Milk listings `38, 39, 40`) have a single `price_intervals` row from `2026-12-06T17:54:05Z` and were superseded on later polls by `Mặc định` SKUs `38, 48, 47`, leaving 3 inactive-in-practice rows with `watch_active=True`.
4. **2 Historical `ingest_dead_letters` (`replay_status='pending'`):** `id=1` (`cellphones` HTTP 404 at `2026-12-06T12:25Z`) and `id=2` (`tiki` Missing product id at `2026-12-06T12:26Z`). Zero new dead letters occurred over the past 6 days (`2026-12-07` to `2026-12-12`).
