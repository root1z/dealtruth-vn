# Non-Tech Shopper UX & Conversion Upgrade (Hướng A + B) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Eliminate all 6 conversion blockers for non-technical mobile shoppers (`390x844` & `1366x860`): empty deal filters, 7-day cold-start jargon, 2-step duplicate search inputs, technical Shopee/Lazada error boxes, overflowing mobile shortlink cards without vouchers, inverted 2,103-voucher sorting, and duplicated `CellphoneS (cellphones)` labels.

**Architecture:** Upgrade backend cross-shop display formatting, SQL voucher value/Official ranking with multi-platform balancing, `resolve-url` `shop_public` voucher fallback, and `compare/live` Postgres local-watchlist matching (`CellphoneS`, `TGDD`) + `bridge_vouchers`; simplify the React SPA into one sticky-header 1-step search bar, non-empty `"Kèo hời hôm nay"` deal filter, jargon-free cold-start cards/drawer, mobile-compact shortlink card, and Shopee/Lazada affiliate bridge strip.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2.0 (PostgreSQL 16 & SQLite test harness), Pydantic v2, React 18, TypeScript 5.7, Vite 6, Puppeteer (headless browser verification).

**Spec:** [2026-12-12-nontech-shopper-ux-conversion-design.md](file:///home/quangkhanh/Sale_ecomm/docs/superpowers/specs/2026-12-12-nontech-shopper-ux-conversion-design.md)

## Global Constraints

- Zero scraping or WAF/CAPTCHA bypass on `shopee.vn`, `lazada.vn`, or `tiktok.com` (`_DISALLOWED_WORKER_PLATFORMS` remains intact).
- Zero new database tables or Alembic migrations.
- Zero consumer-facing technical jargon (`"bot ẩn danh"`, `"từ server"`, `"Chrome Extension"`, `"Mới theo dõi"`, `"1/7 ngày"`, `"14%"`, `"(cellphones)"`) in consumer endpoints (`compare/live`, `discover/resolve-url`) or public storefront UI (`PreviewApp.tsx`, `PreviewDetailDrawer.tsx`, `previewData.ts`).
- Every outbound platform/search link returned by `compare/live` and `discover/resolve-url` must pass through `_decorate_affiliate_url` when Publisher ID is configured.
- Preserve `/ops` routes, `/api/v1/extension/*` endpoints, running background Quick Tunnel daemon, and uncommitted git working tree on `feat/data-platform-crawl-v1` (skip `git commit` unless explicitly requested).

## Review Focus

1. Hyphenated/punctuated model codes in local DB compare (e.g., querying `"Sony WH 1000XM5"` against `"Tai nghe Bluetooth chụp tai Sony WH-1000XM5"`): non-alphanumeric separators must split into matching tokens so `_search_local_watchlist_compare` finds tracked CellphoneS/TGDĐ SKUs -> *Pinned to Task 2 (`test_compare_live_includes_local_cellphones_tgdd_decorates_search_urls_and_hides_jargon`)*.
2. Uncapped percent vouchers (`max_discount_vnd IS NULL`, e.g., `2%` vs capped `500.000đ`): SQL `COALESCE` expression must cast compatibly in both SQLite and PostgreSQL 16 and keep low-value `2%` (`~3.000đ` est.) below `>= 15.000đ` offers -> *Pinned to Task 1 (`test_voucher_vault_ranks_official_high_value_and_balances_platforms_without_shortfall`)*.
3. Skewed platform voucher counts when `platform="ALL"` (e.g., `2` Tiki vouchers + `10` Shopee vouchers with `limit=6`): multi-platform balancing must surface the `2` Tiki vouchers AND backfill the remaining `4` slots from Shopee rather than returning fewer than `6` rows -> *Pinned to Task 1 (`test_voucher_vault_ranks_official_high_value_and_balances_platforms_without_shortfall`)*.
4. Shortlink `resolved_id_only` on a platform with zero active DB vouchers (e.g., Lazada/TikTok): fallback returns `matched_vouchers=[]` cleanly and the UI omits `.dtp-url-vouchers` cleanly without layout errors -> *Pinned to Task 2 (`test_resolve_url_returns_shop_public_official_vouchers_and_consumer_clean_note`) & Task 4 (live Puppeteer verification)*.
5. Header keyword submitted while a restrictive category/deal filter is active on Tab 1 (`deals`) leaving `0` local hits: `handleSearchSubmit` immediately triggers 1-step `executeLiveCompareQuery(raw)` instead of stranding the user on an empty screen -> *Pinned to Task 4 (`handleSearchSubmit` + Puppeteer mobile/desktop walkthrough)*.

---

## File Map

- `apps/api/src/dealtruth/engine/detector.py` — platform display map + `_format_peer_shop_label` deduplicating `CellphoneS (cellphones)`.
- `apps/api/src/dealtruth/adapters/affiliate.py` — `select_vouchers_without_price` prioritizing Official/Mall quality & `>= 15_000` value tier with `[shop_name]` prefix on `shop_public`.
- `apps/api/src/dealtruth/db/repository.py` — `query_voucher_offers` SQL value/Official ranking and balanced multi-platform fetch + backfill when `platform in (None, "ALL")` and `not q`.
- `apps/api/src/dealtruth/api/schemas.py` — add optional `bridge_vouchers: list[MatchedVoucherHint]` to `LiveCompareResponse`.
- `apps/api/src/dealtruth/api/routes.py` — `resolve_discover_url` `shop_public` fallback + clean `note_vi`; `_search_local_watchlist_compare` for `cellphones`/`tgdd`; consumer-clean `note_vi`, affiliate `search_url` decoration, and `bridge_vouchers` on `compare_live_across_platforms`.
- `apps/web/src/types.ts` — add `bridge_vouchers?: MatchedVoucherHint[]` to `LiveCompareResponse`.
- `apps/web/src/preview/previewData.ts` — export `cleanPeerShopLabel` + jargon-free `INSUFFICIENT_HISTORY` verdicts in `plainVerdict`.
- `apps/web/src/preview/PreviewDetailDrawer.tsx` — hide Section 2 progress box when `!hasRealChart`, clean `< 7d` chart note, replace `Clock` icon on neutral banners.
- `apps/web/src/preview/PreviewApp.tsx` & `apps/web/src/preview/preview.css` — adaptive `"Kèo hời hôm nay"` deal filter, 1-step Header search & single search bar removal of Tab 2 duplicate form, 5-platform compare defaults + Shopee/Lazada bridge strip, mobile-compact `vn.shp.ee` card, and `Giảm từ 50K+` / `Chính hãng / Mall` voucher filter chips.
- `tests/` — update legacy assertions in `test_platform_ops_api.py` & `test_platform_pg_qc_e2e.py`; add unit tests in `test_engine.py` & `test_affiliate_and_bot.py`; add integration tests in `tests/integration/test_shopper_conversion_ux.py`.

---

### Task 1: Cross-Shop Label Hygiene & Voucher Value/Platform Ranking

**Files:**
- Modify: `apps/api/src/dealtruth/engine/detector.py:30-60`
- Modify: `apps/api/src/dealtruth/adapters/affiliate.py:763-815`
- Modify: `apps/api/src/dealtruth/db/repository.py:875-906`
- Modify: `tests/unit/test_engine.py`
- Modify: `tests/unit/test_affiliate_and_bot.py`
- Modify: `tests/integration/test_platform_ops_api.py:481,513`
- Modify: `tests/integration/test_platform_pg_qc_e2e.py:1460`
- Create: `tests/integration/test_shopper_conversion_ux.py`

**Interfaces:**
- Consumes: `Platform`, `CrossShopQuote`, `CrossShopSummary` (`dealtruth.engine.models`); `VoucherOffer` (`dealtruth.db.schema`).
- Produces:
  - `_format_peer_shop_label(shop_name: str, platform: Platform) -> str` in `dealtruth.engine.detector`
  - Improved `select_vouchers_without_price(platform: str, shop_name: str, category: str, vouchers: list, limit: int = 5) -> list[dict]` in `dealtruth.adapters.affiliate`
  - Ranked & balanced `query_voucher_offers(session: AsyncSession, *, platform: str | None = None, q: str | None = None, scope: str | None = None, limit: int = 60) -> list[VoucherOffer]` in `dealtruth.db.repository`

- [ ] **Step 1: Write failing unit tests for clean cross-shop labels & Official/high-value `select_vouchers_without_price`**

Add to `tests/unit/test_engine.py`:
```python
def test_cross_shop_dedupes_identical_platform_shop_label_and_formats_distinct_shop():
    from dealtruth.engine.detector import _evaluate_cross_shop

    now = datetime(2026, 12, 12, 0, 10, tzinfo=UTC)
    same_name_summary = _evaluate_cross_shop(
        6_490_000,
        [
            CrossShopQuote(
                platform=Platform.CELLPHONES,
                shop_name="CellphoneS",
                is_official_mall=True,
                effective_public_price_vnd=5_990_000,
                selling_price_vnd=5_990_000,
                observed_at=now,
            )
        ],
    )
    assert same_name_summary.min_peer_shop == "CellphoneS"

    distinct_shop_summary = _evaluate_cross_shop(
        1_200_000,
        [
            CrossShopQuote(
                platform=Platform.TIKI,
                shop_name="Tiki Trading",
                is_official_mall=True,
                effective_public_price_vnd=990_000,
                selling_price_vnd=990_000,
                observed_at=now,
            )
        ],
    )
    assert distinct_shop_summary.min_peer_shop == "Tiki Trading (Tiki)"
```

Add to `tests/unit/test_affiliate_and_bot.py`:
```python
def test_select_vouchers_without_price_prioritizes_official_high_value_and_prefixes_shop() -> None:
    from types import SimpleNamespace

    vouchers = [
        SimpleNamespace(
            platform="shopee",
            scope="shop_public",
            shop_name="Shop Lẻ Giá Rẻ",
            shop_name_norm="shop le gia re",
            coupon_code="MINI5K",
            title="[Shop Lẻ Giá Rẻ]-Giảm 5,000 VNĐ cho đơn tối thiểu 99,000 VNĐ",
            discount_type="fixed_vnd",
            discount_value=5_000.0,
            max_discount_vnd=5_000,
            min_spend_vnd=99_000,
            category_hint="all",
            aff_link="https://go.isclix.com/deep_link/1",
            link="",
            end_time="2026-12-31",
        ),
        SimpleNamespace(
            platform="shopee",
            scope="shop_public",
            shop_name="Kangaroo Official Store",
            shop_name_norm="kangaroo official store",
            coupon_code="KANGA500",
            title="[Kangaroo Official Store]-Giảm 10%-tối đa 500,000 VNĐ cho đơn tối thiểu 2,000,000 VNĐ",
            discount_type="percent",
            discount_value=10.0,
            max_discount_vnd=500_000,
            min_spend_vnd=2_000_000,
            category_hint="all",
            aff_link="https://go.isclix.com/deep_link/2",
            link="",
            end_time="2026-12-31",
        ),
    ]
    hints = aff_mod.select_vouchers_without_price("shopee", "", "all", vouchers, limit=2)
    assert [h["code"] for h in hints] == ["KANGA500", "MINI5K"]
    assert hints[0]["label"].startswith("[Kangaroo Official Store]")
```

- [ ] **Step 2: Create `tests/integration/test_shopper_conversion_ux.py` with failing voucher ranking & balancing test**

```python
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from dealtruth.api.app import create_app


def test_voucher_vault_ranks_official_high_value_and_balances_platforms_without_shortfall(
    tmp_path,
) -> None:
    db_file = tmp_path / "ux_vouchers.db"
    app = create_app(database_url=f"sqlite+aiosqlite:///{db_file}")

    with TestClient(app) as client:
        from dealtruth.db.schema import VoucherOffer

        async def _seed() -> None:
            future = (datetime.now(UTC) + timedelta(days=10)).date().isoformat()
            now_utc = datetime.now(UTC)
            async with client.app.state.session_factory() as s:
                rows = [
                    VoucherOffer(
                        external_id="shp-micro-newest",
                        source="accesstrade",
                        platform="shopee",
                        scope="shop_public",
                        shop_name="Shop Tạp Hóa A",
                        shop_name_norm="shop tap hoa a",
                        coupon_code="MICRO5K",
                        title="[Shop Tạp Hóa A] Giảm 5.000đ",
                        discount_type="fixed_vnd",
                        discount_value=5_000.0,
                        max_discount_vnd=5_000,
                        min_spend_vnd=99_000,
                        category_hint="all",
                        link="https://shopee.vn",
                        aff_link="",
                        end_time=future,
                        active=True,
                        synced_at=now_utc,
                    ),
                    VoucherOffer(
                        external_id="shp-uncapped-2pct",
                        source="accesstrade",
                        platform="shopee",
                        scope="shop_public",
                        shop_name="Shop Thời Trang B",
                        shop_name_norm="shop thoi trang b",
                        coupon_code="PCT2NO",
                        title="Giảm 2% tối thiểu 150k",
                        discount_type="percent",
                        discount_value=2.0,
                        max_discount_vnd=None,
                        min_spend_vnd=150_000,
                        category_hint="all",
                        link="https://shopee.vn",
                        aff_link="",
                        end_time=future,
                        active=True,
                        synced_at=now_utc - timedelta(minutes=1),
                    ),
                    VoucherOffer(
                        external_id="shp-official-500k",
                        source="accesstrade",
                        platform="shopee",
                        scope="shop_public",
                        shop_name="Kangaroo Official Store",
                        shop_name_norm="kangaroo official store",
                        coupon_code="KANG500K",
                        title="[Kangaroo Official Store] Giảm 10% tối đa 500k",
                        discount_type="percent",
                        discount_value=10.0,
                        max_discount_vnd=500_000,
                        min_spend_vnd=2_000_000,
                        category_hint="tech_appliance",
                        link="https://shopee.vn",
                        aff_link="",
                        end_time=future,
                        active=True,
                        synced_at=now_utc - timedelta(hours=2),
                    ),
                    VoucherOffer(
                        external_id="shp-mall-150k",
                        source="accesstrade",
                        platform="shopee",
                        scope="shop_public",
                        shop_name="Sony Mall Vietnam",
                        shop_name_norm="sony mall vietnam",
                        coupon_code="SONY150K",
                        title="[Sony Mall Vietnam] Giảm 150.000đ",
                        discount_type="fixed_vnd",
                        discount_value=150_000.0,
                        max_discount_vnd=150_000,
                        min_spend_vnd=1_000_000,
                        category_hint="tech_appliance",
                        link="https://shopee.vn",
                        aff_link="",
                        end_time=future,
                        active=True,
                        synced_at=now_utc - timedelta(hours=3),
                    ),
                    VoucherOffer(
                        external_id="tiki-100k",
                        source="accesstrade",
                        platform="tiki",
                        scope="shop_public",
                        shop_name="Tiki Trading",
                        shop_name_norm="tiki trading",
                        coupon_code="TIKI100K",
                        title="[Tiki Trading] Giảm 100.000đ đồ công nghệ",
                        discount_type="fixed_vnd",
                        discount_value=100_000.0,
                        max_discount_vnd=100_000,
                        min_spend_vnd=800_000,
                        category_hint="tech_appliance",
                        link="https://tiki.vn",
                        aff_link="",
                        end_time=future,
                        active=True,
                        synced_at=now_utc - timedelta(days=1),
                    ),
                    VoucherOffer(
                        external_id="tiki-30k",
                        source="accesstrade",
                        platform="tiki",
                        scope="platform_public",
                        shop_name="Tiki",
                        shop_name_norm="tiki",
                        coupon_code="TIKI30K",
                        title="Tiki giảm 30.000đ mọi đơn",
                        discount_type="fixed_vnd",
                        discount_value=30_000.0,
                        max_discount_vnd=30_000,
                        min_spend_vnd=200_000,
                        category_hint="all",
                        link="https://tiki.vn",
                        aff_link="",
                        end_time=future,
                        active=True,
                        synced_at=now_utc - timedelta(days=1),
                    ),
                ]
                s.add_all(rows)
                await s.commit()

        import asyncio

        asyncio.run(_seed())

        # Request ALL with limit=5 when Tiki has 2 rows and Shopee has 4 -> must return all 5 slots & put Official/Tiki ahead of MICRO5K & PCT2NO
        resp = client.get("/api/v1/vouchers?platform=ALL&limit=5")
        assert resp.status_code == 200
        codes = [it["coupon_code"] for it in resp.json()["items"]]
        assert len(codes) == 5
        assert "TIKI30K" in codes and "TIKI100K" in codes
        assert "KANG500K" in codes and "SONY150K" in codes
        assert codes.index("KANG500K") < codes.index("MICRO5K") if "MICRO5K" in codes else True
        assert "PCT2NO" not in codes  # ranked lowest because 2% uncapped < 15k tier
```

- [ ] **Step 3: Run new Task 1 tests to verify RED**

Run: `cd /home/quangkhanh/Sale_ecomm && uv run pytest tests/unit/test_engine.py::test_cross_shop_dedupes_identical_platform_shop_label_and_formats_distinct_shop tests/unit/test_affiliate_and_bot.py::test_select_vouchers_without_price_prioritizes_official_high_value_and_prefixes_shop tests/integration/test_shopper_conversion_ux.py::test_voucher_vault_ranks_official_high_value_and_balances_platforms_without_shortfall -v`
Expected: FAIL on all 3 tests (`'CellphoneS (cellphones)' != 'CellphoneS'`, `['MINI5K', 'KANGA500']`, and `'MICRO5K'` ranked first without Tiki).

- [ ] **Step 4: Implement clean peer shop helper in `apps/api/src/dealtruth/engine/detector.py`**

Add `_PLATFORM_DISPLAY_NAMES` (`Platform.CELLPHONES: "CellphoneS"`, `Platform.FPTSHOP: "FPT Shop"`, `Platform.TGDD: "Thế Giới Di Động"`, `Platform.TIKI: "Tiki"`, `Platform.SHOPEE: "Shopee"`, `Platform.LAZADA: "Lazada"`, `Platform.TIKTOK_SHOP: "TikTok Shop"`) and helper `_format_peer_shop_label(shop_name: str, platform: Platform) -> str`:
- Normalize comparison by lowercasing and stripping non-alphanumeric chars (`re.sub(r"[^a-z0-9]+", "", ...)`).
- Return `plat_label` alone when `shop_name` is empty or matches `plat_label` or `platform.value`; otherwise return `f"{shop_name.strip()} ({plat_label})"`.
- Use `_format_peer_shop_label(min_quote.shop_name, min_quote.platform)` in `_evaluate_cross_shop`.

- [ ] **Step 5: Implement Official/value ranking in `select_vouchers_without_price` (`apps/api/src/dealtruth/adapters/affiliate.py`)**

In `select_vouchers_without_price`:
- Compute `shop_quality`: `2` if `v.scope == "platform_public"`, `1` if any of `("official", "mall", "chính hãng", "trading", "flagship")` appears in `(v.shop_name + " " + v.title).lower()`, else `0`.
- Compute `low_value_flag`: `1` if `est_val >= 15_000` else `0`.
- When `v.scope == "shop_public"` and `v.shop_name.strip()`: prefix `label` with `f"[{v.shop_name.strip()}] "` (avoiding double-prefixing if `label` already starts with `[`).
- Sort `scored` descending by `(scope_rank, shop_quality, low_value_flag, est_val)`.

- [ ] **Step 6: Implement SQL ranking & balanced multi-platform fetch in `query_voucher_offers` (`apps/api/src/dealtruth/db/repository.py`)**

In `query_voucher_offers`:
- Build reusable SQL ranking columns via helper `_voucher_rank_order_clauses()`:
  - `scope_rank`: `0` when `VoucherOffer.scope == "platform_public"`, `1` when `VoucherOffer.shop_name` or `VoucherOffer.title` matches `%official%`, `%mall%`, `%chính hãng%`, `%trading%`, `%flagship%` via `ilike`, `2` otherwise.
  - `est_saving`: `case((VoucherOffer.discount_type == "fixed_vnd", VoucherOffer.discount_value), (VoucherOffer.discount_type == "percent", func.coalesce(cast(VoucherOffer.max_discount_vnd, Float), VoucherOffer.discount_value * 1500.0)), else_=VoucherOffer.discount_value * 0.2)`.
  - `low_value_rank`: `case((est_saving >= 15000.0, 0), else_=1)`.
  - Order clauses: `(scope_rank.asc(), low_value_rank.asc(), est_saving.desc(), VoucherOffer.synced_at.desc(), VoucherOffer.id.desc())`.
- Note on SQLite vs PG16: import `cast`, `Float`, `func` cleanly from `sqlalchemy` and test against SQLite here and PG16 in Task 4.
- Multi-platform balancing when `(not platform or platform == "ALL") and not (q and q.strip())`:
  - Query distinct active platforms matching filters (`where(active=True, not_expired, scope if set)`).
  - If `len(active_plats) > 1`: fetch up to `per_plat = max(1, (capped_limit + len(active_plats) - 1) // len(active_plats))` ranked rows per platform first (`initial_batch`), then if `len(initial_batch) < capped_limit` (skewed platform distribution like 2 Tiki + many Shopee), fetch remaining `capped_limit - len(initial_batch)` rows excluding already-selected IDs using the global ranked query, and sort the combined list in Python by the matching `(scope_rank_py, low_value_py, -est_saving_py, -id)` key, returning `[:capped_limit]`.

- [ ] **Step 7: Update stale `"CellphoneS (cellphones)"` / `"FPT Shop (fptshop)"` expectations in existing integration tests**

- Update `tests/integration/test_platform_ops_api.py:481` (`"CellphoneS (cellphones)"` -> `"CellphoneS"`) and `:513` (`"FPT Shop (fptshop)"` -> `"FPT Shop"`).
- Update `tests/integration/test_platform_pg_qc_e2e.py:1460` (`"CellphoneS (cellphones)"` -> `"CellphoneS"`).

- [ ] **Step 8: Run Task 1 tests to verify GREEN**

Run: `cd /home/quangkhanh/Sale_ecomm && uv run pytest tests/unit/test_engine.py tests/unit/test_affiliate_and_bot.py tests/integration/test_platform_ops_api.py tests/integration/test_shopper_conversion_ux.py -v`
Expected: ALL PASS.

---

### Task 2: Consumer-Clean URL Resolution & Local-DB Multi-Platform Compare

**Files:**
- Modify: `apps/api/src/dealtruth/api/schemas.py:230-238`
- Modify: `apps/api/src/dealtruth/api/routes.py:1877-1927,2305-2497`
- Modify: `tests/integration/test_shopper_conversion_ux.py`

**Interfaces:**
- Consumes: `select_vouchers_without_price` (`dealtruth.adapters.affiliate`); `normalize_vi_ascii`, `filter_relevant_compare_items`, `DiscoveredProduct` (`dealtruth.adapters.discovery`); `_decorate_affiliate_url`, `load_active_vouchers_for_platforms` (`dealtruth.api`).
- Produces:
  - `LiveCompareResponse.bridge_vouchers: list[MatchedVoucherHint]` (`schemas.py`)
  - `_search_local_watchlist_compare(session: AsyncSession, plat: Platform, query: str, limit: int) -> list[DiscoveredProduct]` (`routes.py`)
  - Updated `POST /api/v1/discover/resolve-url` & `GET /api/v1/compare/live` payloads without technical bot/extension jargon and with affiliate-decorated `search_url`s.

- [ ] **Step 1: Add failing integration tests to `tests/integration/test_shopper_conversion_ux.py`**

```python
def test_resolve_url_returns_shop_public_official_vouchers_and_consumer_clean_note(
    tmp_path, monkeypatch
) -> None:
    from datetime import UTC, datetime, timedelta
    from dealtruth.api import routes

    db_file = tmp_path / "ux_resolve.db"
    app = create_app(database_url=f"sqlite+aiosqlite:///{db_file}")

    async def fake_resolve(url: str) -> str:
        if "vn.shp.ee" in url:
            return "https://shopee.vn/product/277366270/12920723865?utm_content=xyz"
        return "https://www.lazada.vn/products/i99887766.html"

    monkeypatch.setattr(routes, "resolve_commerce_url", fake_resolve)

    with TestClient(app) as client:
        from dealtruth.db.schema import VoucherOffer

        async def _seed_vouchers() -> None:
            future = (datetime.now(UTC) + timedelta(days=10)).date().isoformat()
            async with client.app.state.session_factory() as s:
                s.add_all(
                    [
                        VoucherOffer(
                            external_id="shp-pub-off",
                            source="accesstrade",
                            platform="shopee",
                            scope="shop_public",
                            shop_name="Sony Official Store",
                            shop_name_norm="sony official store",
                            coupon_code="SONY200K",
                            title="[Sony Official Store] Giảm 200.000đ",
                            discount_type="fixed_vnd",
                            discount_value=200_000.0,
                            max_discount_vnd=200_000,
                            min_spend_vnd=1_500_000,
                            category_hint="tech_appliance",
                            link="https://shopee.vn",
                            aff_link="",
                            end_time=future,
                            active=True,
                        ),
                    ]
                )
                await s.commit()

        import asyncio

        asyncio.run(_seed_vouchers())

        # Shopee ID-only shortlink gets shop_public Official voucher + zero bot jargon
        shp_res = client.post("/api/v1/discover/resolve-url", json={"url": "https://vn.shp.ee/ZVrFCekW"})
        assert shp_res.status_code == 200
        body = shp_res.json()
        assert body["resolution_status"] == "resolved_id_only"
        assert any(v["code"] == "SONY200K" for v in body["matched_vouchers"])
        assert "bot ẩn danh" not in body["note_vi"].lower()
        assert "extension" not in body["note_vi"].lower()

        # Lazada shortlink with 0 active DB vouchers returns [] cleanly without errors
        laz_res = client.post("/api/v1/discover/resolve-url", json={"url": "https://s.lazada.vn/s.xyz"})
        assert laz_res.status_code == 200
        assert laz_res.json()["matched_vouchers"] == []


def test_compare_live_includes_local_cellphones_tgdd_decorates_search_urls_and_hides_jargon(
    tmp_path, monkeypatch
) -> None:
    from datetime import UTC, datetime, timedelta
    from dealtruth.api import routes

    db_file = tmp_path / "ux_compare.db"
    app = create_app(database_url=f"sqlite+aiosqlite:///{db_file}")

    async def empty_live(*args, **kwargs):
        return []

    async def failing_lazada(*args, **kwargs):
        raise RuntimeError("HTTP 403 WAF verification triggered")

    monkeypatch.setattr(routes, "search_tiki_catalog", empty_live)
    monkeypatch.setattr(routes, "search_fptshop_catalog", empty_live)
    monkeypatch.setattr(routes, "search_lazada_catalog", failing_lazada)

    with TestClient(app) as client:
        from dealtruth.db.schema import (
            AppSetting,
            CanonicalProduct,
            PriceInterval,
            SkuDealSnapshot,
            TrackedListing,
            TrackedSku,
            VoucherOffer,
        )

        async def _seed_local_and_aff() -> None:
            now_utc = datetime.now(UTC)
            future = (now_utc + timedelta(days=10)).date().isoformat()
            async with client.app.state.session_factory() as s:
                s.add(AppSetting(key="accesstrade_publisher_id", value="5072843838151560533"))
                canon = CanonicalProduct(
                    slug="sony-wh-1000xm5",
                    name="Sony WH-1000XM5",
                    brand="Sony",
                    model_code="WH-1000XM5",
                    category="tech_appliance",
                )
                s.add(canon)
                await s.flush()

                listing = TrackedListing(
                    canonical_product_id=canon.id,
                    platform="cellphones",
                    platform_item_id="cps-xm5",
                    url="https://cellphones.com.vn/tai-nghe-chup-tai-sony-wh-1000xm5.html",
                    title="Tai nghe Bluetooth chụp tai Sony WH-1000XM5",
                    shop_name="CellphoneS",
                    is_official_mall=True,
                )
                s.add(listing)
                await s.flush()

                sku = TrackedSku(
                    listing_id=listing.id,
                    sku_name="Đen",
                    watch_active=True,
                    tier="hot",
                )
                s.add(sku)
                await s.flush()

                s.add(
                    PriceInterval(
                        sku_id=sku.id,
                        selling_price_vnd=5_990_000,
                        original_price_vnd=7_990_000,
                        effective_public_price_vnd=5_990_000,
                        is_in_stock=True,
                        observed_from=now_utc - timedelta(hours=1),
                        observed_to=now_utc,
                        samples_count=1,
                    )
                )
                s.add(
                    SkuDealSnapshot(
                        sku_id=sku.id,
                        verdict="INSUFFICIENT_HISTORY",
                        confidence="LOW",
                        selling_price_vnd=5_990_000,
                        original_price_vnd=7_990_000,
                        effective_public_price_vnd=5_990_000,
                        last_observed_at=now_utc,
                    )
                )
                s.add(
                    VoucherOffer(
                        external_id="shp-bridge-sony",
                        source="accesstrade",
                        platform="shopee",
                        scope="shop_public",
                        shop_name="Sony Official Store",
                        shop_name_norm="sony official store",
                        coupon_code="SHP150K",
                        title="[Sony Official Store] Giảm 150.000đ",
                        discount_type="fixed_vnd",
                        discount_value=150_000.0,
                        max_discount_vnd=150_000,
                        min_spend_vnd=1_000_000,
                        category_hint="tech_appliance",
                        link="https://shopee.vn",
                        aff_link="",
                        end_time=future,
                        active=True,
                    )
                )
                await s.commit()

        import asyncio

        asyncio.run(_seed_local_and_aff())

        # Hyphenless query "Sony WH 1000XM5" must match hyphenated "Sony WH-1000XM5" on CellphoneS!
        resp = client.get(
            "/api/v1/compare/live",
            params={"q": "Sony WH 1000XM5", "platforms": "tiki,cellphones,lazada,shopee"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["total_items"] == 1
        assert body["cheapest_item"]["platform"] == "cellphones"
        assert body["cheapest_item"]["effective_price_vnd"] == 5_990_000
        assert body["cheapest_item"]["already_tracked"] is True

        sums = {s["platform"]: s for s in body["platform_summaries"]}
        assert sums["cellphones"]["status"] == "ok"
        assert sums["cellphones"]["count"] == 1
        assert "go.isclix.com" in sums["shopee"]["search_url"]
        assert "go.isclix.com" in sums["lazada"]["search_url"]
        for s in body["platform_summaries"]:
            low_note = s["note_vi"].lower()
            assert "bot ẩn danh" not in low_note
            assert "chrome extension" not in low_note
            assert "403 waf" not in low_note

        assert any(v["code"] == "SHP150K" for v in body["bridge_vouchers"])
```

- [ ] **Step 2: Run new Task 2 tests to verify RED**

Run: `cd /home/quangkhanh/Sale_ecomm && uv run pytest tests/integration/test_shopper_conversion_ux.py -k "resolve_url_returns or compare_live_includes_local" -v`
Expected: FAIL (`matched_vouchers == []`, `"bot ẩn danh"` present, `cellphones` `direct_url_only`, `bridge_vouchers` missing).

- [ ] **Step 3: Add `bridge_vouchers` to `LiveCompareResponse` (`apps/api/src/dealtruth/api/schemas.py`)**

Add `bridge_vouchers: list[MatchedVoucherHint] = Field(default_factory=list)` right after `items: list[DiscoveredProductItem]` on `LiveCompareResponse`.

- [ ] **Step 4: Update `resolve_discover_url`, add `_search_local_watchlist_compare`, update `_crawl_one_platform_compare` & `compare_live_across_platforms` (`apps/api/src/dealtruth/api/routes.py`)**

1. In `resolve_discover_url` (`routes.py:1878-1925`):
   - Set `fallback_pool = pub_vouchers if pub_vouchers else active_vouchers` and pass `fallback_pool` to `select_vouchers_without_price`.
   - Change `resolved_id_only` `note_vi` to:
     `f"Link rút gọn của {plat_label} không đính kèm sẵn tên sản phẩm. Bạn có thể chép mã giảm gợi ý bên dưới rồi mở xem trên {plat_label}, hoặc gõ 2–3 chữ tên món để dò xem Tiki, FPT Shop, CellphoneS có rẻ hơn không."`
2. Add helper `_search_local_watchlist_compare(session: AsyncSession, plat: Platform, query: str, limit: int) -> list[DiscoveredProduct]`:
   - Tokenize query using `re.findall(r"[a-z0-9]+", normalize_vi_ascii(query))`, keeping tokens with `len(tok) >= 2` (fallback to full normalized string if empty).
   - Select active rows (`TrackedListing` + `TrackedSku` + `SkuDealSnapshot` + outerjoin `CanonicalProduct`) where `TrackedListing.platform == plat.value`, `TrackedSku.watch_active.is_(True)`, `SkuDealSnapshot.selling_price_vnd > 0`, ordered by `SkuDealSnapshot.effective_public_price_vnd.asc()`.
   - Match rows where every token matches inside `set(re.findall(r"[a-z0-9]+", normalize_vi_ascii(row.title)))` or substring `normalize_vi_ascii(row.title)`.
   - Convert top matches into `DiscoveredProduct` instances (computing `discount_rate_pct` from `original_price_vnd` & `effective_public_price_vnd`, preserving `is_official_mall`, `thumbnail_url`, `url`, `shop_name`, `category`).
3. Update `_crawl_one_platform_compare` & `compare_live_across_platforms`:
   - In `_crawl_one_platform_compare`: preserve existing `status` values (`status="extension_required"` on `SHOPEE`/`TIKTOK_SHOP`, `status="error"` on `LAZADA` exception) for backward API compatibility, while replacing technical `note_vi` copy on `SHOPEE`/`TIKTOK_SHOP` with `"Mở trực tiếp kết quả tìm kiếm kèm kho mã giảm để xem giá thực tế trên sàn."`, and on `LAZADA` exception (`status="error"`) with `f"Mở trực tiếp trên {label} để kiểm tra giá bán và mã giảm hiện hành."`.
   - In `compare_live_across_platforms`:
     - Handle `Platform.CELLPHONES` and `Platform.TGDD` via `_search_local_watchlist_compare(session, plat, cleaned, fetch_limit)` (creating `PlatformCompareSummary(status="ok", ...)` with note `"Giá công khai chính hãng từ hệ thống theo dõi định kỳ."` when items exist, or `status="empty"` with note `"Chưa có mẫu này trong danh mục theo dõi; mở trực tiếp để xem giá tại trang cửa hàng."` when none found).
     - Load active vouchers across `sorted({*[p.value for p in selected_plats], "shopee"})` so `bridge_vouchers = [MatchedVoucherHint(**h) for h in select_vouchers_without_price("shopee", "", resolved_cat, active_vouchers, limit=3)]` is always populated.
     - Decorate every `summary.search_url` via `decorated = _decorate_affiliate_url(summary.search_url, summary.platform.value, pub_id, best_camps, "compare_search"); if decorated: summary.search_url = decorated`.
     - Populate `bridge_vouchers=bridge_vouchers` on `LiveCompareResponse`.

- [ ] **Step 5: Run Task 2 tests & existing compare tests to verify GREEN**

Run: `cd /home/quangkhanh/Sale_ecomm && uv run pytest tests/integration/test_shopper_conversion_ux.py tests/integration/test_api_e2e.py::test_multi_platform_live_compare_and_cross_track tests/integration/test_url_resolution.py -v`
Expected: ALL PASS.

---

### Task 3: Frontend Verdict Hygiene, Legacy Snapshot Label Cleaner & Cold-Start Drawer Cleanup

**Files:**
- Modify: `apps/web/src/types.ts:229-238`
- Modify: `apps/web/src/preview/previewData.ts:154-228`
- Modify: `apps/web/src/preview/PreviewDetailDrawer.tsx:1-24,190-204,287-348`

**Interfaces:**
- Consumes: `LiveCompareResponse.bridge_vouchers` schema from Task 2.
- Produces:
  - `LiveCompareResponse.bridge_vouchers?: MatchedVoucherHint[]` (`types.ts`)
  - Exported `cleanPeerShopLabel(raw: string | null | undefined): string` and updated `plainVerdict(...)` (`previewData.ts`)
  - Jargon-free `PreviewDetailDrawer` omitting Section 2 `14%` progress card when `!hasRealChart`.

- [ ] **Step 1: Add `bridge_vouchers` optional property to `LiveCompareResponse` in `apps/web/src/types.ts`**

Add `bridge_vouchers?: MatchedVoucherHint[];` to `LiveCompareResponse` right below `items: DiscoveredProduct[];`.

- [ ] **Step 2: Add `cleanPeerShopLabel` and consumer-clean `INSUFFICIENT_HISTORY` logic in `apps/web/src/preview/previewData.ts`**

- Implement and export `cleanPeerShopLabel(raw: string | null | undefined): string`:
  - Map enum suffixes `(cellphones|fptshop|tgdd|tiki|shopee|lazada|tiktok_shop)` to clean display labels (`CellphoneS`, `FPT Shop`, `Thế Giới Di Động`, `Tiki`, `Shopee`, `Lazada`, `TikTok Shop`).
  - If string ends with ` (code)` and the preceding shop name matches the mapped platform label case-insensitively (e.g. `"CellphoneS (cellphones)"`), return only `"CellphoneS"`; if distinct (e.g. `"AM MART (tiki)"`), return `"AM MART (Tiki)"`.
- Update `INSUFFICIENT_HISTORY` branch inside `plainVerdict`:
  - Remove `"Mới theo dõi (...)"`, `"gom thêm ... ngày"`, `"chốt đáy 90d"`.
  - Apply the 4 consumer priority tiers from Design Doc §5 Hạng mục 1 (`"Giá tốt nhất nhóm"` / `"Có nơi rẻ hơn"` using `cleanPeerShopLabel` / `"Giảm sâu -X% hãng"` when `listPct >= 15` / `"Giá hôm nay"`).

- [ ] **Step 3: Hide cold-start `1/7 ngày • 14%` box & `Clock` icon in `apps/web/src/preview/PreviewDetailDrawer.tsx`**

- Replace `Clock` import with `Tag` from `lucide-react`; use `<Tag size={18} ... />` for non-`good`/non-`bad` banner verdicts.
- Wrap Section 2 (`<div className="dtp-drawer-section">...Lịch sử giá thực tế...</div>`) in `{hasRealChart && (...)}` so users never see an empty progress box when `activeSeries.length < 2`.
- When `hasRealChart && !simPatch && cleanDays < 7`, set `.dtp-chart-progress-note` text to `"Biểu đồ ghi nhận ${activeSeries.length} mốc giá công khai gần nhất"`.

- [ ] **Step 4: Run static grep & TypeScript typecheck check for Task 3 files**

Run: `cd /home/quangkhanh/Sale_ecomm && ! rg -n "Mới theo dõi|1/7 ngày|gom thêm|chốt đáy" apps/web/src/preview/previewData.ts apps/web/src/preview/PreviewDetailDrawer.tsx && docker compose build web`
Expected: 0 matches and `web` Docker build (`tsc --noEmit && vite build`) exits 0.

---

### Task 4: 1-Step Header Search, Non-Empty Deal Filter, Shopee/Lazada Bridge, Mobile Shortlink Card, Voucher Chips & Live Verification

**Files:**
- Modify: `apps/web/src/preview/PreviewApp.tsx`
- Modify: `apps/web/src/preview/preview.css`

**Interfaces:**
- Consumes: `POST /api/v1/discover/resolve-url`, `GET /api/v1/compare/live` (including `bridge_vouchers` and `cellphones`/`tgdd` local results), `GET /api/v1/vouchers`, and `cleanPeerShopLabel` (`previewData.ts`).
- Produces: Complete consumer-ready storefront built and live on `http://127.0.0.1:5173` and Quick Tunnel.

- [ ] **Step 1: Update `PreviewApp.tsx` compare platforms, deal filter chip, and 1-step Header search**

- Update `COMPARE_PLATFORMS` to `Tiki`, `FPT Shop`, `CellphoneS`, `Thế Giới Di Động`, `Lazada` (all 5 active in default `comparePlatforms` state). In `executeLiveCompareQuery`, append `"shopee"` uniquely to the `api.compareLive` platforms list so backend always returns affiliate Shopee search URL + `bridge_vouchers`, and call `setSearchInput(cleaned)` whenever `cleaned` is not a URL.
- Add `genuineDealCount` memo (`displayWatchlist` count with `GENUINE_DEEP_DEAL` / `GENUINE_MODEST_DEAL`) and `todayBargainMode = !simMode && genuineDealCount === 0`.
  - Chip label: `{todayBargainMode ? "Kèo hời hôm nay" : "Chỉ kèo giảm thật"}` (icon `Sparkles` in `todayBargainMode`).
  - Inside `filteredItems` when `onlyRealDeals` is active:
    - If `!todayBargainMode`: retain original `GENUINE_DEEP_DEAL` / `GENUINE_MODEST_DEAL` check.
    - If `todayBargainMode`: match items where `(it.peer_count > 0 && it.peer_min_price_vnd !== null && it.effective_public_price_vnd !== null && it.effective_public_price_vnd <= it.peer_min_price_vnd) || ((computeListDiscountPct(it) ?? 0) >= 15)` (or fallback `> 0` if zero items qualify).
- In `handleSearchSubmit`:
  - After `clearResolvedUrl()` for non-URL keyword `raw`: compute local match count across `displayWatchlist` under active `groupFilter`/`platformFilter`/`onlyRealDeals` using `normalizeViSearch(raw)`; if `tab !== "deals"` OR local match count `=== 0`, immediately invoke `void executeLiveCompareQuery(raw)` (Review Focus #5 pinned here).
  - In `tab === "deals"`, when `!hasUrlResolutionBanner && searchInput.trim().length >= 2 && filteredItems.length > 0`, render a compact `.dtp-local-search-hint` bar right above `.dtp-grid`: `"Tìm thấy ${filteredItems.length} sản phẩm trong sổ theo dõi • Muốn dò thêm nơi bán khác?"` + button `Quét thêm đa sàn`.

- [ ] **Step 2: Remove Tab 2 duplicate search `<form>`, hide `"Cần Extension"`/`"Tạm chặn"` boxes, and render Shopee/Lazada bridge strip**

- In `tab === "compare"`, remove the redundant `<form>` around `input[aria-label='Tên sản phẩm cần so sánh đa sàn']` (keeping heading, `Sàn quét` chips, `Tìm nhanh` chips, and a clean inline loading/status line showing `Đang quét giá "${compareQuery}"...` when `compareLoading`).
- Render `.dtp-compare-summaries` ONLY when `okSummaries = compareData.platform_summaries.filter((s) => s.status === "ok" && s.count > 0)` has `>= 1` item.
- Below `.dtp-compare-summaries` (or directly below result header when 0 direct items), render `.dtp-compare-bridge` using Shopee & Lazada `search_url` from `compareData.platform_summaries` + `compareData.bridge_vouchers` (up to 3 one-click copy voucher pills).

- [ ] **Step 3: Compact `renderUrlResolutionCard` for `390x844` mobile & upgrade Tab 3 voucher chips (`PreviewApp.tsx` + `preview.css`)**

- In `preview.css`: set `.dtp-url-card-head { flex-wrap: nowrap; align-items: center; justify-content: space-between; gap: 10px; }`, add `.dtp-compare-bridge`, `.dtp-local-search-hint`, and ensure `.dtp-main` mobile bottom padding keeps cards clear of `.dtp-bottom-nav`.
- In `renderUrlResolutionCard` (`PreviewApp.tsx`):
  - For `resolvedUrlInfo.resolution_status === "resolved_id_only"`: hide `Shop #...`, `Mã SP #...`, and raw URL string; show `"Đã nhận link sản phẩm ${resolvedUrlInfo.platform_label}"` + compact `Đóng` button on the top line; render `.dtp-url-quick-form` (`placeholder="Gõ 2–3 chữ tên món (vd: tai nghe Sony)..."` + button `Dò giá`) above `.dtp-url-vouchers` (only rendered when `matched_vouchers.length > 0`) and CTA button `Mở trên ${resolvedUrlInfo.platform_label}`.
- In Tab `"vouchers"`: change `limit` from `120` to `150` in initial `useEffect`, search `useEffect`, and `handleVoucherPlatChange`; add filter mode state `voucherFilterMode: "all" | "over50k" | "official"` and 3 filter chips (`Tất cả ưu đãi`, `Giảm từ 50K+`, `Chính hãng / Mall`) applied cleanly in `visibleVouchers` (using exact `VoucherOfferItem` fields: `(v.discount_type === "fixed_vnd" && v.discount_value >= 50_000) || (v.max_discount_vnd ?? 0) >= 50_000` for `over50k`, and `v.scope === "platform_public" || /official|mall|chính hãng|trading|flagship/i.test(`${v.shop_name} ${v.title}`)` for `official`).

- [ ] **Step 4: Run full Python test suite + linter, build & deploy Docker stack, and verify live Puppeteer UX walkthrough**

1. Run backend test & lint checks:
   ```bash
   cd /home/quangkhanh/Sale_ecomm && uv run pytest -v && uv run ruff check apps/api/src tests
   ```
   Expected: All tests PASS (`0` failed), `All checks passed!`.
2. Rebuild and start `api`, `worker`, `web` (confirming `tsc --noEmit && vite build` inside `web` passes, `postgres` and `task-4417` Quick Tunnel untouched):
   ```bash
   cd /home/quangkhanh/Sale_ecomm && docker compose up -d --build api worker web
   ```
3. Run headless Puppeteer verification script against `http://127.0.0.1:5173` verifying all 5 Review Focus & 6 Spec journeys on `390x844` mobile & `1366x860` desktop (`0` console/page errors, `"Kèo hời hôm nay"` returns `> 0` cards, `CellphoneS (cellphones)` gone, `1/7 ngày` / `14%` / `bot ẩn danh` / `Extension` gone, 1-step Header `"máy sấy tóc Philips"` search lands straight on compare results including Shopee/Lazada bridge, `"Sony WH 1000XM5"` returns CellphoneS from DB, `vn.shp.ee/ZVrFCekW` fits cleanly on mobile with real Shopee voucher pill, and `Kho mã giảm` displays Tiki + Official Shopee 100k–2M offers at top).
