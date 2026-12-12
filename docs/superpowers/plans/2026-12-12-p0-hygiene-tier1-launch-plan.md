# DealTruth VN — Pre-Revenue P0 Hygiene & Tier 1 Launch Readiness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Eliminate all 8 pre-revenue P0 commercial, tracking, security, and legal blockers identified by the Business Department audit so DealTruth VN can ship Tier 1 (`OPP_04` Tech Retail Radar + `OPP_05` Finance/Wallet CPA) to a 24/7 VPS with accurate `/go/{click_code}` attribution, zero `0đ` unapproved voucher leakage, authenticated ops endpoints, and full Law `122/2025`, `91/2025`, and `75/2025` compliance.

**Architecture:** All changes operate strictly inside the existing FastAPI + SQLAlchemy async backend (`apps/api`), minimal React/Vite frontend hygiene (`apps/web`), and one idempotent CLI helper (`scripts/`). Outbound affiliate attribution shifts from raw `go.isclix.com` decoration to deterministic, idempotent `AffiliateClick` records (`click_code = sha256(platform|source_channel|experiment_group|target_url)[:12]`) served through existing `/go/{click_code}` redirect + bot-deduplicated click counters — requiring **zero new DB tables or Alembic migrations**. Public voucher surfaces are gated dynamically by approved `AffiliateCampaign` rows (plus `SHOPEE_AFF_APP_ID`/`SHOPEE_AFF_SECRET`), so unapproved Shopee/Tiki vouchers stay hidden until partnership approval activates them automatically.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2.x Async (PostgreSQL 16 / SQLite aiosqlite), Pydantic Settings v2, React 18 + TypeScript + Vite 6, pytest, ruff.

**Spec:**
- [keep_kill_pivot_audit.md](file:///home/quangkhanh/Sale_ecomm/docs/keep_kill_pivot_audit.md) (§3 Pre-Revenue P0 Hygiene Checklist: P0-1 through P0-8)
- [dealtruth_vn_3tier_business_strategy.md](file:///home/quangkhanh/Sale_ecomm/docs/dealtruth_vn_3tier_business_strategy.md) (§1 Tier 1 Go-Live, Legal & Compliance Guardrails)
- [business_department_sop.md](file:///home/quangkhanh/Sale_ecomm/docs/business_department_sop.md) (SOP-01 Hard-Ban Registry & SOP-02 Branch/Feature Freeze)

---

## Global Constraints

1. **SOP-01 / SOP-02 Strict Scope Freeze:** Zero new CSS rules, zero UI redesigns, zero multi-tenant schema (`users`/`tenants`/`billing`), zero Tier 2 SaaS or Tier 3 MCP coding, zero Chrome Extension CWS packaging (`apps/extension/` stays untouched/dormant), zero Playwright mass-crawling.
2. **Zero DB Schema Migrations:** Reuse existing `affiliate_clicks.click_code` (`String(24), unique=True, index=True`) for deterministic idempotency. Do not alter existing table columns.
3. **Zero Shopper PII (Law `91/2025/QH15`):** Block `email`, `phone`, `cccd`, `chat_id`, `zalo_id`, `bank_account` in `CrawlSnapshotContract` metadata; never store personal shopper identifiers.
4. **Zero Synthetic Data in Production (Law `75/2025/QH15`):** Production builds (`import.meta.env.DEV === false`) must ignore `?sim=1`, and `APP_ENV=production` must reject `/api/v1/research/seed-demo` (`403`) and refuse startup with default `EXT_INGEST_TOKEN`.
5. **Backward Compatibility:** Keep `len(OPP04_VERIFIED_TECH_CATALOG) == 8` intact (`tests/unit/test_opp04_05_and_shopee.py`); every existing test suite (`pytest`, `ruff`, `tsc --noEmit && vite build`) must pass cleanly before completion.

---

## Review Focus

Reviewers MUST explicitly verify these 5 high-risk failure modes against their owning tasks:

1. **Write Amplification & N+1 Queries on `GET` Tracking (`Task 1`):** Routing `/api/v1/watchlist`, `/api/v1/skus/{id}/analysis`, `/api/v1/compare/live`, and SSR routes through `/go/{click_code}` MUST batch-lookup and deterministically reuse 1 `AffiliateClick` row per `(platform, source_channel, experiment_group, target_url)`. Pinning test: calling `GET /api/v1/watchlist` twice keeps `AffiliateClick` row count constant, and `GET /go/{click_code}` returns `302` and increments `click_count` from `0 -> 1`.
2. **Unapproved `0đ` Voucher Leakage Across All 4 Public Surfaces (`Task 2`):** Gating `/api/v1/vouchers` alone would still leak Shopee/Tiki vouchers through `/api/v1/compare/live` (`bridge_vouchers`), `/api/v1/discover/resolve-url` (`matched_vouchers`), and Telegram `/ma`. Pinning test: with only `cellphones` approved in `affiliate_campaigns`, all 4 surfaces return zero Shopee/Tiki vouchers; adding an approved `shopee` campaign (or `SHOPEE_AFF_APP_ID`+`SECRET`) restores them automatically.
3. **Unauthenticated Admin Leak or `/ops` Frontend Lockout (`Task 3`):** Adding `Depends(require_ingest_token)` to `/api/v1/affiliate/summary`, `/api/v1/alerts/digest-preview`, `/api/v1/research/benchmark`, and `/api/v1/research/affiliate-viability` must reject unauthenticated calls with `401` while `/ops` UI (`api.ts`, `App.tsx`, `AffiliateHubView.tsx`) sends `Authorization: Bearer <token>` so admin dashboards keep functioning. Pinning test: all 4 routes return `401` without Bearer header and `200` with valid Bearer header.
4. **Production Security & Synthetic-Data Escape Hatch (`Task 3` & `Task 4`):** `APP_ENV=production` with default `EXT_INGEST_TOKEN="dev-local-ingest-token"` must fail fast (`RuntimeError`); `POST /api/v1/research/seed-demo` in production must return `403`; Vite production bundle must gate `?sim=1` behind `import.meta.env.DEV`. Pinning tests cover startup validation, `403` seed lockout, and `PreviewApp.tsx` static check/build.
5. **Cross-Shop Peer Seeding Without Breaking `OPP_04` Contracts (`Task 5`):** Adding `FPTShop`/`TGDĐ` peer URLs must attach to the exact canonical `slug`s of `OPP04_VERIFIED_TECH_CATALOG` via a separate `OPP04_PEER_RETAIL_CATALOG` tuple without altering `len(OPP04_VERIFIED_TECH_CATALOG) == 8`, and `scripts/rewrite_phase_b_links.py` must refuse temporary `trycloudflare.com` or blank `PUBLIC_BASE_URL` values.

---

## File Structure Map

| File | Action | Responsibility |
|---|---|---|
| `apps/api/src/dealtruth/db/repository.py` | Modify | Add deterministic `get_or_create_affiliate_click` & `batch_get_or_create_affiliate_clicks`; add `allowed_platforms` filtering to `query_voucher_offers`, `load_active_vouchers_for_platforms`, `count_active_vouchers_by_platform` |
| `apps/api/src/dealtruth/api/routes.py` | Modify | Replace all 9 `_decorate_affiliate_url` call sites with tracked `/go/{click_code}` helpers; gate vouchers by approved platforms; split `has_major_marketplace_approved`; protect 4 ops/research endpoints with `require_ingest_token`; gate `/research/seed-demo` in prod; extend `seed-opp04-tech` with `FPTShop`/`TGDĐ` peers |
| `apps/api/src/dealtruth/notifier/telegram.py` | Modify | Route `/congnghe` and `/tim` buy links through deterministic `/go/{click_code}` + `resolve_tracked_buy_link`; gate `/ma` and `/tim` vouchers to approved platforms; handle `/start watch_<sku_id>` deep-link |
| `apps/api/src/dealtruth/config.py` | Modify | Add `app_env`, `allow_demo_seed`, `is_production`, and `validate_production_security()` fail-closed check for default `EXT_INGEST_TOKEN` |
| `apps/api/src/dealtruth/api/app.py` | Modify | Call `settings.validate_production_security(effective_token=token)` on app initialization / lifespan |
| `apps/api/src/dealtruth/platform/contracts.py` | Modify | Add `email`, `phone`, `cccd`, `chat_id`, `zalo_id`, `bank_account` to `_FORBIDDEN_METADATA_KEYS` (Law `91/2025/QH15`) |
| `apps/api/src/dealtruth/api/ssr_pages.py` | Modify | Update `/chinh-sach` disclosures for Law `122/2025`, `91/2025` (Điều 20 Telegram cross-border notice, zero shopper PII), `75/2025` (real snapshot evidence), and internal-only extension clarification |
| `apps/api/src/dealtruth/opp04_05.py` | Modify | Add `OPP04_PEER_RETAIL_CATALOG` (`FPTShop`/`TGDĐ` peer URLs sharing canonical slugs with `OPP04_VERIFIED_TECH_CATALOG`) |
| `apps/web/vite.config.ts` | Modify | Add `"/go": "http://127.0.0.1:8000"` dev proxy matching `nginx.conf` |
| `apps/web/src/api.ts` | Modify | Pass Bearer `token` to `fetchBenchmark`, `fetchAffiliateViability`, `fetchDigestPreview`, `fetchAffiliateSummary` |
| `apps/web/src/App.tsx` | Modify | Pass `token` from `/ops` auth state to `loadResearchData` and `fetchDigestPreview` |
| `apps/web/src/components/AffiliateHubView.tsx` | Modify | Pass `token` to `api.fetchAffiliateSummary(token)` and refresh when token authenticates |
| `apps/web/src/types.ts` | Modify | Add granular `cellphones_cps_approved`, `shopee_direct_approved`, `tiktok_web_only_approved`, `tiktok_native_cart_ready` optional fields on `AffiliateViabilityReport.live_audit` |
| `apps/web/src/preview/PreviewApp.tsx` | Modify | Gate `?sim=1` behind `import.meta.env.DEV`; remove `localStorage` `dealtruth_watch_alerts` fake-alert handler |
| `apps/web/src/preview/PreviewDetailDrawer.tsx` | Modify | Replace `localStorage` alert button with honest Telegram Bot deep-link (`https://t.me/affconsole_bot?start=watch_<sku_id>`) |
| `scripts/rewrite_phase_b_links.py` | Create | Idempotent CLI tool to rewrite the 13 raw `shorten.asia`/`go.isclix.com` links in `exports/phase_b/task6a_telegram_deal_pack.md` to `{PUBLIC_BASE_URL}/go/{click_code}` once fixed domain is configured |
| `docs/tier1_vps_launch_runbook.md` | Create | Concise Day-1 VPS (`AZDIGI` + Cloudflare Named Tunnel + AccessTrade payout check + Telegram `@affconsole` launch) operational checklist |
| `tests/integration/test_p0_hygiene.py` | Create | End-to-end TDD suite covering P0-1 through P0-8 (tracking idempotency, voucher gating, auth lockouts, `has_major_marketplace_approved`, prod seed/token fail-closed, PII metadata guard, `/chinh-sach` legal text, Telegram `/start watch_<sku_id>`, Phase B link rewriter) |
| `tests/integration/test_api_e2e.py`, `tests/integration/test_shopper_conversion_ux.py`, `tests/integration/test_url_resolution.py`, `tests/integration/test_platform_pg_qc_e2e.py` | Modify | Update existing assertions that previously called the 4 locked ops endpoints anonymously or asserted unapproved Shopee/Tiki vouchers / raw `go.isclix.com` URLs |

---

## Task 0: SOP-02 Baseline Commit (Clean Branch Snapshot)

**Why:** Per `docs/business_department_sop.md` (`SOP-02`), uncommitted UI edits (`feat/compare-board-v1`) and the 4 Business Department strategy/audit documents must be committed cleanly before starting P0 hygiene diffs so every P0 commit is isolated and auditable.

**Files:**
- Commit existing working tree: `apps/web/src/preview/PreviewApp.tsx`, `apps/web/src/preview/preview.css`, `apps/web/src/preview/previewData.ts`, `docs/business_department_sop.md`, `docs/dealtruth_vn_3tier_business_strategy.md`, `docs/keep_kill_pivot_audit.md`, `research/external_market_dossier_2026.md`

- [ ] **Step 1: Verify current build & test baseline before committing**

Run:
```bash
PYTHONPATH=apps/api/src pytest -q tests/unit tests/integration/test_shopper_conversion_ux.py
cd apps/web && npx tsc --noEmit && cd ..
```
Expected: All unit + shopper UX tests pass; TypeScript compiles with `0` errors.

- [ ] **Step 2: Commit Compare Board UI + Business Strategy docs in two clean commits**

```bash
git add apps/web/src/preview/PreviewApp.tsx apps/web/src/preview/preview.css apps/web/src/preview/previewData.ts
git commit -m "feat(web): add multi-platform Compare Board v1 on preview surface"
git add docs/business_department_sop.md docs/dealtruth_vn_3tier_business_strategy.md docs/keep_kill_pivot_audit.md research/external_market_dossier_2026.md
git commit -m "docs(strategy): add Business Dept 3-tier strategy, keep/kill/pivot audit, SOP, and market dossier"
```
Expected: `git status -s` shows clean working tree (only this plan file untracked until committed).

---

## Task 1: Deterministic `/go/{click_code}` Attribution Across All API, SSR & Telegram Buy Links (P0-1)

**Files:**
- Modify: `apps/api/src/dealtruth/db/repository.py`
- Modify: `apps/api/src/dealtruth/api/routes.py`
- Modify: `apps/api/src/dealtruth/notifier/telegram.py`
- Modify: `apps/web/vite.config.ts`
- Modify: `tests/integration/test_shopper_conversion_ux.py`
- Create: `tests/integration/test_p0_hygiene.py`

**Interfaces:**
- *Consumes:* `AffiliateClick` model (`db/schema.py`), `build_deeplink_url`, `resolve_tracked_buy_link` (`adapters/affiliate.py`), `get_settings()` (`config.py`).
- *Produces:*
  - `compute_deterministic_click_code(platform: str, source_channel: str, experiment_group: str, target_url: str) -> str` (12-char lowercase hex SHA-256 prefix)
  - `batch_get_or_create_affiliate_clicks(session: AsyncSession, specs: list[dict]) -> dict[str, AffiliateClick]` (1 `SELECT ... WHERE click_code IN (...)` + batch `INSERT`/update, zero N+1, race-safe)
  - `get_or_create_affiliate_click(session: AsyncSession, ...) -> AffiliateClick` (thin single-item wrapper around batch)
  - `_tracked_outbound_url(public_base_url: str, click_row: AffiliateClick, *, absolute_required: bool = False) -> str`
    - When `absolute_required=False` (Web API JSON + SSR HTML): returns `f"{base}/go/{code}"` if `public_base_url` is `http(s)://`, else relative `f"/go/{code}"` (which Nginx & Vite proxy directly to FastAPI `/go/{click_code}`).
    - When `absolute_required=True` (Telegram Bot + Broadcast inline buttons): delegates to `resolve_tracked_buy_link(public_base_url, tracked_go_path=f"/go/{code}", short_link=click_row.short_link, affiliate_url=click_row.affiliate_url)`.

- [ ] **Step 1: Write failing tests (RED) in `tests/integration/test_p0_hygiene.py`**

Add tests covering:
1. `test_p0_1_watchlist_and_sku_analysis_route_through_go_and_are_idempotent`:
   - Seed 1 CellphoneS SKU + 1 approved `cellphones_cps` campaign + `ACCESSTRADE_PUB_ID="5072843838151560533"`.
   - Call `GET /api/v1/watchlist` twice -> verify `item["affiliate_url"]` matches `^/go/[0-9a-f]{12}$` (NOT raw `go.isclix.com`), verify `AffiliateClick` row count is identical across both calls (no write amplification), and follow `GET {affiliate_url}` (`follow_redirects=False`) -> assert `302` with `Location` containing `go.isclix.com/deep_link/5072843838151560533/` and `AffiliateClick.click_count == 1`.
   - Call `GET /api/v1/skus/{sku_id}/analysis` -> assert `sku_info["affiliate_url"]` starts with `/go/`.
2. `test_p0_1_compare_live_resolve_url_ssr_and_broadcast_route_through_go`:
   - Verify `POST /api/v1/discover/resolve-url`, `GET /api/v1/compare/live` (`items[*].affiliate_url` and `platform_summaries[*].search_url`), `GET /cong-cu` (HTML `href`), `GET /deal/{sku_id}` (HTML cross-shop `href`), and `POST /api/v1/affiliate/broadcast-preview` (with `PUBLIC_BASE_URL="https://dealtruth.vn"`) all emit `/go/{click_code}` links rather than raw `go.isclix.com`.
3. `test_p0_1_telegram_congnghe_and_tim_use_tracked_go_when_public_base_url_set`:
   - Invoke `handle_telegram_bot_text("/congnghe", session, settings_with_public_url)` -> verify reply contains `https://dealtruth.vn/go/` and persists an `AffiliateClick` row with `source_channel="telegram_bot"`.
   - Invoke `handle_telegram_bot_text("/tim sony", session, settings_with_public_url)` (with mocked catalog search) -> verify reply contains `https://dealtruth.vn/go/`.

- [ ] **Step 2: Run tests to verify RED**

Run:
```bash
PYTHONPATH=apps/api/src pytest -q tests/integration/test_p0_hygiene.py -k "p0_1"
```
Expected: FAIL (`affiliate_url` currently returns `https://go.isclix.com/...` instead of `/go/{click_code}`).

- [ ] **Step 3: Implement deterministic `/go/{click_code}` batch tracking (GREEN)**

1. In `apps/api/src/dealtruth/db/repository.py`:
   - Add `compute_deterministic_click_code(platform: str, source_channel: str, experiment_group: str, target_url: str) -> str` using `hashlib.sha256(f"{platform.strip().lower()}|{source_channel.strip().lower()}|{experiment_group.strip().lower()}|{target_url.strip()}".encode("utf-8")).hexdigest()[:12]`.
   - Add `batch_get_or_create_affiliate_clicks(session: AsyncSession, specs: list[dict]) -> dict[str, AffiliateClick]`:
     - Deduplicate `specs` by computed `click_code`.
     - Execute 1 `SELECT AffiliateClick WHERE click_code IN (...)`.
     - For existing rows: if `spec["affiliate_url"]` is non-empty and differs from `row.affiliate_url` (e.g., `pub_id` or `campaign_id` was newly configured), update `row.affiliate_url` and `row.tracking_mode` in place.
     - For missing rows: insert with dialect-safe `on_conflict_do_nothing` (PostgreSQL/SQLite `click_code` unique index) and re-select any concurrent race winners so concurrent `GET` requests never raise `IntegrityError`.
     - Return `{code: row}` map and set a `dirty` flag (or let caller `await session.commit()` once at the end of the request if any rows were created/updated).
   - Add `get_or_create_affiliate_click(...) -> AffiliateClick` delegating to `batch_get_or_create_affiliate_clicks`.
2. In `apps/api/src/dealtruth/api/routes.py`:
   - Add `_build_tracked_click_spec(...)` (builds raw `go.isclix.com` deeplink via `_decorate_affiliate_url`, computes `tracking_mode`: `"accesstrade_approved_deeplink"` if campaign matched + `pub_id`, `"accesstrade_deeplink"` if `pub_id` only, else `"direct_unmonetized"`).
   - Add `async def _batch_tracked_affiliate_urls(session, items_specs, *, public_base_url: str, absolute_required: bool = False) -> dict[str, str]` which calls `batch_get_or_create_affiliate_clicks`, commits once if modified, and returns `{key: tracked_url}`.
   - Replace all 9 direct `_decorate_affiliate_url` assignments:
     1. `GET /api/v1/watchlist` (`routes.py:872`) — batch across all returned items.
     2. `GET /api/v1/skus/{sku_id}/analysis` (`routes.py:992`) — single tracked click for `sku_info.affiliate_url`.
     3. `POST /api/v1/discover/resolve-url` (`routes.py:1650`) — single tracked click for `aff_url`.
     4. `GET /api/v1/compare/live` (`routes.py:2580` + `:2603`) — single batch call for all `all_items` + all `platform_summaries[*].search_url`.
     5. `POST /api/v1/affiliate/broadcast-preview` (`routes.py:3265-3274` + `:3317-3326`) — batch with `absolute_required=True` (`public_base_url=settings.public_base_url`).
     6. `GET /cong-cu` (`routes.py:3592-3600`) — batch across `scored_tech[:18]`.
     7. `GET /deal/{sku_id}` (`routes.py:3669-3677`) — batch across `cross_shop_quotes`.
   - Note: Keep `_decorate_affiliate_url` as an internal helper to construct the underlying `affiliate_url` stored inside `AffiliateClick.affiliate_url` so `/go/{click_code}` redirects to the decorated `go.isclix.com` deeplink!
3. In `apps/api/src/dealtruth/notifier/telegram.py`:
   - Update `_build_bot_tech_radar_lines` (`telegram.py:564-575`) and `/tim` (`telegram.py:700`) to batch-persist deterministic `AffiliateClick` rows (`source_channel="telegram_bot"`, `experiment_group="exp_opp04_tech_cpa"` for `/congnghe` and `"exp_bot_tim"` for `/tim`), `await session.commit()`, and resolve final `buy_link` via `resolve_tracked_buy_link(settings.public_base_url, tracked_go_path=f"/go/{row.click_code}", short_link=row.short_link, affiliate_url=row.affiliate_url)`.
4. In `apps/web/vite.config.ts`:
   - Add `"/go": "http://127.0.0.1:8000"` to `server.proxy`.
5. Update `tests/integration/test_shopper_conversion_ux.py:375-377`:
   - Assert `sums["tgdd"]["search_url"].startswith("/go/")`, `sums["shopee"]["search_url"].startswith("/go/")`, `sums["lazada"]["search_url"].startswith("/go/")`, AND verify following `client.get(sums["tgdd"]["search_url"], follow_redirects=False)` yields `302` to `go.isclix.com`.

- [ ] **Step 4: Run tests & linter to verify GREEN**

Run:
```bash
PYTHONPATH=apps/api/src pytest -q tests/integration/test_p0_hygiene.py tests/integration/test_shopper_conversion_ux.py tests/integration/test_api_e2e.py
ruff check apps/api/src tests/
```
Expected: All tests pass, `ruff` reports `0` issues.

- [ ] **Step 5: Commit Task 1**

```bash
git add apps/api/src/dealtruth/db/repository.py apps/api/src/dealtruth/api/routes.py apps/api/src/dealtruth/notifier/telegram.py apps/web/vite.config.ts tests/integration/test_p0_hygiene.py tests/integration/test_shopper_conversion_ux.py
git commit -m "feat(affiliate): route all API, SSR, and Telegram buy links through deterministic /go/{click_code} (P0-1)"
```

---

## Task 2: Gate Unapproved `0đ` Vouchers & Fix `has_major_marketplace_approved` (P0-2 & P0-4)

**Files:**
- Modify: `apps/api/src/dealtruth/db/repository.py`
- Modify: `apps/api/src/dealtruth/api/routes.py`
- Modify: `apps/api/src/dealtruth/notifier/telegram.py`
- Modify: `apps/web/src/types.ts`
- Modify: `tests/integration/test_p0_hygiene.py`
- Modify: `tests/integration/test_shopper_conversion_ux.py`
- Modify: `tests/integration/test_api_e2e.py`
- Modify: `tests/integration/test_url_resolution.py`
- Modify: `tests/integration/test_platform_pg_qc_e2e.py`

**Interfaces:**
- *Consumes:* `load_approved_campaigns(session)` (`db/repository.py`), `Settings.shopee_direct_configured` (`config.py`).
- *Produces:*
  - `resolve_approved_voucher_platforms(session: AsyncSession, settings: Settings) -> set[str]` returning `{c.platform for c in approved_campaigns if c.platform != "other"} | ({"shopee"} if settings.shopee_direct_configured else set())`.
  - Optional `allowed_platforms: set[str] | None = None` parameter on `query_voucher_offers`, `load_active_vouchers_for_platforms`, and `count_active_vouchers_by_platform` (when `allowed_platforms is not None` and empty -> return `[]` / `({}, None)` without querying).
  - `GET /api/v1/vouchers` accepts `include_unapproved: bool = False`; if `include_unapproved=True`, requires valid `Authorization: Bearer <token>` (else `401`). Default `False` restricts `items`, `by_platform`, and `total_active` strictly to `approved_platforms`.
  - Updated `live_audit` keys in `GET /api/v1/research/affiliate-viability`:
    - `has_major_marketplace_approved: bool` (`("shopee" in approved_set) or ("lazada" in approved_set)` — excludes web-only `tiktok_shop`!)
    - `cellphones_cps_approved: bool`
    - `shopee_direct_approved: bool`
    - `tiktok_web_only_approved: bool`
    - `tiktok_native_cart_ready: bool` (`False`)

- [ ] **Step 1: Write failing tests (RED) in `tests/integration/test_p0_hygiene.py`**

Add tests covering:
1. `test_p0_2_unapproved_shopee_tiki_vouchers_hidden_across_all_4_public_surfaces`:
   - Seed `VoucherOffer` rows for `shopee`, `tiki`, and `cellphones`, and seed ONLY `AffiliateCampaign(platform="cellphones", approval="successful")`.
   - Assert `GET /api/v1/vouchers` returns ONLY `cellphones` (`"shopee"` and `"tiki"` absent from `by_platform` and `items`).
   - Assert `GET /api/v1/vouchers?include_unapproved=true` without token returns `401`, and with valid Bearer token returns all 3 platforms (for `/ops` audit visibility).
   - Assert `GET /api/v1/compare/live?q=Sony&platforms=cellphones,shopee,tiki` returns `bridge_vouchers == []` and zero Shopee/Tiki `vault_voucher_count`.
   - Assert `POST /api/v1/discover/resolve-url` for a Shopee URL returns `matched_vouchers == []`.
   - Assert Telegram `handle_telegram_bot_text("/ma shopee", session, settings)` returns the honest unapproved notice instead of `0đ` Shopee vouchers, and `/ma` returns only `cellphones`.
   - Then add `AffiliateCampaign(platform="shopee", approval="successful")` (or set `SHOPEE_AFF_APP_ID` + `SHOPEE_AFF_SECRET`) -> assert `GET /api/v1/vouchers` and `compare/live` `bridge_vouchers` automatically include Shopee vouchers again!
2. `test_p0_4_has_major_marketplace_approved_excludes_tiktok_web_only`:
   - Seed `AffiliateCampaign` rows for `cellphones` (`cellphones_cps`) and `tiktok_shop` (`tiktok_cps`), with NO `shopee` or `lazada`.
   - Call `GET /api/v1/research/affiliate-viability` (with valid Bearer token or helper — note Task 3 adds auth, so test helper can pass `headers` already!).
   - Assert `live_audit["has_major_marketplace_approved"] is False`, `live_audit["cellphones_cps_approved"] is True`, `live_audit["tiktok_web_only_approved"] is True`, `live_audit["tiktok_native_cart_ready"] is False`, `live_audit["shopee_direct_approved"] is False`.
   - Then add `AffiliateCampaign(platform="shopee", approval="successful")` -> assert `has_major_marketplace_approved is True` and `shopee_direct_approved is True`.

- [ ] **Step 2: Run tests to verify RED**

Run:
```bash
PYTHONPATH=apps/api/src pytest -q tests/integration/test_p0_hygiene.py -k "p0_2 or p0_4"
```
Expected: FAIL (Shopee/Tiki vouchers currently leak on all 4 surfaces, and `has_major_marketplace_approved` returns `True` when only `tiktok_shop` is approved).

- [ ] **Step 3: Implement voucher gating & `has_major_marketplace_approved` fix (GREEN)**

1. In `apps/api/src/dealtruth/db/repository.py`:
   - Add `allowed_platforms: set[str] | None = None` to `query_voucher_offers`, `load_active_vouchers_for_platforms`, and `count_active_vouchers_by_platform`.
   - In `query_voucher_offers`: if `allowed_platforms is not None`: if not `allowed_platforms` return `[]`; append `VoucherOffer.platform.in_(sorted(allowed_platforms))` to `base_filters`.
   - In `load_active_vouchers_for_platforms`: intersect `platforms` with `allowed_platforms` when provided.
   - In `count_active_vouchers_by_platform`: filter `VoucherOffer.platform.in_(sorted(allowed_platforms))` when provided (return `({}, None)` if empty).
2. In `apps/api/src/dealtruth/api/routes.py`:
   - Add `async def resolve_approved_voucher_platforms(session: AsyncSession, settings: Settings) -> set[str]`.
   - In `GET /api/v1/vouchers` (`routes.py:2777`): accept `include_unapproved: bool = False` and `request: Request` + optional `authorization: Annotated[str | None, Header()] = None`. If `include_unapproved` is `True`, call `require_ingest_token(request, authorization)`. Compute `allowed = None if include_unapproved else await resolve_approved_voucher_platforms(session, settings)` and pass `allowed_platforms=allowed` to `count_active_vouchers_by_platform` and `query_voucher_offers`.
   - In `GET /api/v1/compare/live`: resolve `approved_voucher_plats = await resolve_approved_voucher_platforms(session, settings)` and pass `allowed_platforms=approved_voucher_plats` to `count_active_vouchers_by_platform` and `load_active_vouchers_for_platforms` (which automatically suppresses `bridge_vouchers` when `"shopee"` is not approved).
   - In `POST /api/v1/discover/resolve-url` (`routes.py:1649`): pass `allowed_platforms=approved_voucher_plats` to `load_active_vouchers_for_platforms`.
   - In `POST /api/v1/affiliate/broadcast-preview`: pass `allowed_platforms=approved_voucher_plats` to `query_voucher_offers`.
   - In `GET /api/v1/research/affiliate-viability` (`routes.py:1197-1208`): replace `has_major_marketplace_approved` with `any(p in approved_set for p in ("shopee", "lazada"))` and add `cellphones_cps_approved`, `shopee_direct_approved`, `tiktok_web_only_approved`, `tiktok_native_cart_ready`.
3. In `apps/api/src/dealtruth/notifier/telegram.py`:
   - In `/ma` (`telegram.py:662-668`): compute approved platforms via `load_approved_campaigns(session)` + `settings.shopee_direct_configured`. If user passed explicit `plat_filter` not in `approved_plats`, return `"Sàn {plat_filter.upper()} hiện chưa mở chương trình đối tác chính thức trên hệ thống. Dùng /congnghe để xem kèo công nghệ chính hãng đang kiểm toán."`. Otherwise query with `allowed_platforms=approved_plats`.
   - In `/tim` (`telegram.py:688`): pass `allowed_platforms=approved_plats` to `load_active_vouchers_for_platforms`.
4. In `apps/web/src/types.ts`:
   - Add optional booleans `cellphones_cps_approved?: boolean`, `shopee_direct_approved?: boolean`, `tiktok_web_only_approved?: boolean`, `tiktok_native_cart_ready?: boolean` to `AffiliateViabilityReport["live_audit"]`.
5. Update existing integration tests that intentionally test voucher ranking / bridge vouchers (`tests/integration/test_shopper_conversion_ux.py`, `tests/integration/test_api_e2e.py`, `tests/integration/test_url_resolution.py`, `tests/integration/test_platform_pg_qc_e2e.py`) to seed matching approved `AffiliateCampaign` rows when asserting Shopee/Tiki voucher ranking so those tests verify the approved-partner voucher path accurately.

- [ ] **Step 4: Run tests & linter to verify GREEN**

Run:
```bash
PYTHONPATH=apps/api/src pytest -q tests/integration/test_p0_hygiene.py tests/integration/test_shopper_conversion_ux.py tests/integration/test_api_e2e.py tests/integration/test_url_resolution.py
ruff check apps/api/src tests/
```
Expected: All tests pass, `ruff` clean.

- [ ] **Step 5: Commit Task 2**

```bash
git add apps/api/src/dealtruth/db/repository.py apps/api/src/dealtruth/api/routes.py apps/api/src/dealtruth/notifier/telegram.py apps/web/src/types.ts tests/integration/
git commit -m "fix(monetization): gate unapproved 0d vouchers and fix has_major_marketplace_approved flag (P0-2, P0-4)"
```

---

## Task 3: Ops Endpoint Auth, Prod Lockouts, PII Guard & Legal `/chinh-sach` Updates (P0-3, P0-5 Backend, P0-7)

**Files:**
- Modify: `apps/api/src/dealtruth/config.py`
- Modify: `apps/api/src/dealtruth/api/app.py`
- Modify: `apps/api/src/dealtruth/api/routes.py`
- Modify: `apps/api/src/dealtruth/platform/contracts.py`
- Modify: `apps/api/src/dealtruth/api/ssr_pages.py`
- Modify: `apps/web/src/api.ts`
- Modify: `apps/web/src/App.tsx`
- Modify: `apps/web/src/components/AffiliateHubView.tsx`
- Modify: `tests/integration/test_p0_hygiene.py`
- Modify: `tests/integration/test_api_e2e.py`

**Interfaces:**
- *Consumes:* `require_ingest_token` (`routes.py:226`), `Settings` (`config.py`), `CrawlSnapshotContract` (`platform/contracts.py`).
- *Produces:*
  - `Settings.app_env: str = "development"`, `Settings.allow_demo_seed: bool = False`, `Settings.is_production -> bool`, `Settings.validate_production_security(effective_token: str | None = None) -> None`.
  - Bearer auth (`Depends(require_ingest_token)`) enforced on:
    - `GET /api/v1/affiliate/summary`
    - `GET /api/v1/alerts/digest-preview`
    - `GET /api/v1/research/benchmark`
    - `GET /api/v1/research/affiliate-viability`
  - `POST /api/v1/research/seed-demo` returns `403` whenever `settings.is_production and not settings.allow_demo_seed`.
  - `_FORBIDDEN_METADATA_KEYS` blocks `"email"`, `"phone"`, `"cccd"`, `"chat_id"`, `"zalo_id"`, `"bank_account"` (in addition to existing 11 auth/IP keys).
  - `/ops` frontend API client signatures updated to accept `token: string`:
    - `api.fetchBenchmark(token: string)`
    - `api.fetchAffiliateViability(token: string)`
    - `api.fetchDigestPreview(token: string)`
    - `api.fetchAffiliateSummary(token: string)`

- [ ] **Step 1: Write failing tests (RED) in `tests/integration/test_p0_hygiene.py`**

Add tests covering:
1. `test_p0_3_ops_and_research_endpoints_require_bearer_token`:
   - Call `GET /api/v1/affiliate/summary`, `GET /api/v1/alerts/digest-preview`, `GET /api/v1/research/benchmark`, `GET /api/v1/research/affiliate-viability` with NO `Authorization` header -> assert all 4 return `401`.
   - Call all 4 with invalid Bearer token -> assert `401`.
   - Call all 4 with valid `Authorization: Bearer <token>` -> assert `200`.
2. `test_p0_5_seed_demo_blocked_in_production`:
   - Monkeypatch `APP_ENV=production` (clearing `get_settings.cache_clear()`), create app with non-default token `"prod-strong-secret-2026"`, call `POST /api/v1/research/seed-demo` with valid Bearer token -> assert `403`.
3. `test_p0_7_default_ingest_token_rejected_in_production_startup`:
   - Monkeypatch `APP_ENV=production` and `EXT_INGEST_TOKEN="dev-local-ingest-token"` -> assert `create_app()` raises `RuntimeError` mentioning `EXT_INGEST_TOKEN`.
4. `test_p0_7_contracts_reject_vietnam_pii_metadata_keys`:
   - For each key in `("email", "phone", "cccd", "chat_id", "zalo_id", "bank_account")`, construct `CrawlSnapshotContract` with `metadata={key: "sensitive"}` -> assert `ValidationError` is raised.
5. `test_p0_7_policy_page_includes_2025_vn_law_disclosures`:
   - `GET /chinh-sach` -> assert HTTP `200` and response body contains references to `122/2025/QH15`, `91/2025/QH15`, `75/2025/QH15`, Telegram cross-border notice (`Điều 20` / xuyên biên giới), and internal-only extension clarification (no consumer CWS distribution).

- [ ] **Step 2: Run tests to verify RED**

Run:
```bash
PYTHONPATH=apps/api/src pytest -q tests/integration/test_p0_hygiene.py -k "p0_3 or p0_5 or p0_7"
```
Expected: FAIL across all 5 test cases.

- [ ] **Step 3: Implement backend security, PII guard, `/chinh-sach` updates, and `/ops` Bearer wiring (GREEN)**

1. In `apps/api/src/dealtruth/config.py`:
   - Add `app_env: str = Field(default="development", description="Runtime environment: development | staging | production")` and `allow_demo_seed: bool = Field(default=False, description="Explicit opt-in to permit /research/seed-demo in production (must remain False)")`.
   - Add `is_production` property (`self.app_env.strip().lower() in {"prod", "production"}`).
   - Add `validate_production_security(self, effective_token: str | None = None) -> None`:
     - `tok = (effective_token if effective_token is not None else self.ext_ingest_token).strip()`
     - If `self.is_production` and (`not tok` or `tok == "dev-local-ingest-token"` or `len(tok) < 16`): raise `RuntimeError("Refusing to start in production with weak or default EXT_INGEST_TOKEN (>= 16 chars required).")`.
     - If not `self.is_production` and `tok == "dev-local-ingest-token"`: log `logging.getLogger(__name__).warning("Using default local EXT_INGEST_TOKEN; set a strong random token before production deployment.")`.
2. In `apps/api/src/dealtruth/api/app.py`:
   - Call `settings.validate_production_security(effective_token=token)` inside `create_app(...)` before creating the engine.
3. In `apps/api/src/dealtruth/api/routes.py`:
   - Add `_: Annotated[None, Depends(require_ingest_token)]` to:
     - `get_research_benchmark` (`/api/v1/research/benchmark`, line `1143`) — also change `Cache-Control` from `public` to `private, no-store` since it is now authenticated!
     - `get_affiliate_viability_report` (`/api/v1/research/affiliate-viability`, line `1167`)
     - `preview_pre_0h_digest` (`/api/v1/alerts/digest-preview`, line `1230`)
     - `get_affiliate_summary` (`/api/v1/affiliate/summary`, line `2962`)
   - In `seed_demo_watchlist` (`/api/v1/research/seed-demo`, line `1279`): check `settings = get_settings(); if settings.is_production and not settings.allow_demo_seed: raise HTTPException(status_code=403, detail="Không cho phép nạp dữ liệu giả lập trên môi trường production (tuân thủ Luật 75/2025/QH15).")`.
4. In `apps/api/src/dealtruth/platform/contracts.py`:
   - Add `"email"`, `"phone"`, `"cccd"`, `"chat_id"`, `"zalo_id"`, `"bank_account"` to `_FORBIDDEN_METADATA_KEYS`.
5. In `apps/api/src/dealtruth/api/ssr_pages.py`:
   - Update `render_public_policy_html` (`/chinh-sach`):
     - Under section 2 (`#affiliate`): add explicit compliance note with **Luật Thương mại điện tử 122/2025/QH15** & **Luật Quảng cáo sửa đổi 75/2025/QH15** (công bố minh bạch tiếp thị liên kết, kết quả kiểm toán dựa trên lịch sử chụp giá thực có dấu thời gian, không hiển thị dữ liệu giả lập trên bản vận hành); clarify that Chrome Extension MV3 là công cụ nội bộ kiểm thử, không phát hành công khai cho người tiêu dùng.
     - Under section 4 (`#faq` / Quyền riêng tư): add **Luật Bảo vệ Dữ liệu Cá nhân 91/2025/QH15** (hiệu lực `01/01/2026`): DealTruth VN không thu thập dữ liệu cá nhân người tiêu dùng B2C (không lưu email, số điện thoại, CCCD, tài khoản ngân hàng, hay `chat_id` trên máy chủ); lưu ý theo **Điều 20** rằng việc người dùng chủ động tham gia kênh/bot Telegram `@affconsole` sử dụng hạ tầng nhắn tin xuyên biên giới theo chính sách riêng tư của Telegram.
6. Update `/ops` frontend callers so authenticated admin users continue to work seamlessly:
   - `apps/web/src/api.ts`: update `fetchBenchmark(token: string)`, `fetchAffiliateViability(token: string)`, `fetchDigestPreview(token: string)`, and `fetchAffiliateSummary(token: string)` to send `{ headers: { Authorization: \`Bearer \${token}\` } }`.
   - `apps/web/src/App.tsx`: update `loadResearchData` and digest preview call to pass `token` (skip auto-calling if `!token`).
   - `apps/web/src/components/AffiliateHubView.tsx`: pass `token` into `api.fetchAffiliateSummary(token)` and add `token` to its `useEffect` dependency array (only call when `token.trim()` is present).
7. Update `tests/integration/test_api_e2e.py` lines `117`, `124`, `722`, `772`, `793`, `979`, `996`, `1086` to pass `headers=headers` to those 4 protected routes (and keep explicit `401` assertions in `test_p0_hygiene.py`).

- [ ] **Step 4: Run backend tests, linter & frontend TypeScript check to verify GREEN**

Run:
```bash
PYTHONPATH=apps/api/src pytest -q tests/unit tests/integration/test_p0_hygiene.py tests/integration/test_api_e2e.py
ruff check apps/api/src tests/
cd apps/web && npx tsc --noEmit && cd ..
```
Expected: All unit + integration tests pass, `ruff` clean, `tsc --noEmit` exits `0`.

- [ ] **Step 5: Commit Task 3**

```bash
git add apps/api/src/dealtruth/config.py apps/api/src/dealtruth/api/app.py apps/api/src/dealtruth/api/routes.py apps/api/src/dealtruth/platform/contracts.py apps/api/src/dealtruth/api/ssr_pages.py apps/web/src/api.ts apps/web/src/App.tsx apps/web/src/components/AffiliateHubView.tsx tests/integration/test_p0_hygiene.py tests/integration/test_api_e2e.py
git commit -m "fix(security): lock ops endpoints, enforce prod token/seed guard, add VN PII filter & policy updates (P0-3, P0-5, P0-7)"
```

---

## Task 4: Frontend P0 Hygiene — Prod `?sim=1` Lockout & Honest Telegram Deep-Link Watch CTA (P0-5 Frontend & P0-6)

**Files:**
- Modify: `apps/web/src/preview/PreviewApp.tsx`
- Modify: `apps/web/src/preview/PreviewDetailDrawer.tsx`
- Modify: `apps/api/src/dealtruth/notifier/telegram.py`
- Modify: `tests/integration/test_p0_hygiene.py`

**Interfaces:**
- *Consumes:* `import.meta.env.DEV` (Vite compile-time constant), Telegram Bot URL `https://t.me/affconsole_bot?start=watch_<sku_id>`, `WatchlistItem.affiliate_url` (`/go/{click_code}`).
- *Produces:*
  - `PreviewApp.tsx`: `initialSim` evaluates to `false` in production builds (`const initialSim = import.meta.env.DEV && initialParams?.get("sim") === "1";`), removing synthetic 90-day overlay access in prod.
  - `PreviewDetailDrawer.tsx`: replaces the fake `localStorage` alert toggle (`onToggleAlert` / `dealtruth_watch_alerts`) with an anchor link (`<a href="https://t.me/affconsole_bot?start=watch_${item.sku_id}" target="_blank" rel="noopener noreferrer" className="dtp-btn-secondary">`) reusing existing `.dtp-btn-secondary` styles (zero CSS edits per `SOP-02`).
  - `notifier/telegram.py`: `/start watch_<sku_id>` replies with that SKU's real 3-layer price summary + tracked `/go/{click_code}` buy link + invite to `@affconsole` channel (instead of generic help text).

- [ ] **Step 1: Write failing test (RED) in `tests/integration/test_p0_hygiene.py`**

Add tests covering:
1. `test_p0_6_telegram_start_watch_deep_link_replies_with_sku_audit`:
   - Seed 1 CellphoneS SKU (`sku_id`), invoke `handle_telegram_bot_text(f"/start watch_{sku_id}", session, settings_with_public_url)`.
   - Assert reply contains the product title, real effective price, tracked `https://dealtruth.vn/go/` link, and `@affconsole` channel pointer.
   - Invoke `handle_telegram_bot_text("/start watch_999999", session, settings)` -> assert graceful fallback message without error.
2. `test_p0_5_and_p0_6_frontend_source_guards`:
   - Assert `apps/web/src/preview/PreviewApp.tsx` gates `sim` behind `import.meta.env.DEV` and does NOT reference `dealtruth_watch_alerts` (the fake `localStorage` alert store).
   - Assert `apps/web/src/preview/PreviewDetailDrawer.tsx` contains `t.me/affconsole_bot?start=watch_` and does NOT call `onToggleAlert`.

- [ ] **Step 2: Run tests to verify RED**

Run:
```bash
PYTHONPATH=apps/api/src pytest -q tests/integration/test_p0_hygiene.py -k "p0_6 or frontend_source_guards"
```
Expected: FAIL (`handle_telegram_bot_text` returns generic help; `PreviewApp.tsx` still uses `dealtruth_watch_alerts` and unguarded `?sim=1`).

- [ ] **Step 3: Apply surgical frontend edits & Telegram `/start watch_<sku_id>` handler (GREEN)**

1. In `apps/web/src/preview/PreviewApp.tsx`:
   - Line `252`: change `const initialSim = initialParams?.get("sim") === "1";` to `const initialSim = import.meta.env.DEV && initialParams?.get("sim") === "1";`.
   - Remove `loadSavedAlerts()`, `alerts` state (`dealtruth_watch_alerts`), `handleToggleAlert`, and `alertEnabled`/`onToggleAlert` props passed to `PreviewDetailDrawer` (keep zero dead code and zero CSS edits!).
   - Verify all outbound CTA `href` attributes (Deal cards, Compare Board `:2063`, Compare rows `:2168`, URL Resolve banner, Voucher cards) preserve `affiliate_url || url` without stripping relative `/go/{click_code}` paths.
2. In `apps/web/src/preview/PreviewDetailDrawer.tsx`:
   - Remove `alertEnabled` and `onToggleAlert` from `PreviewDetailDrawerProps`.
   - Compute `const telegramWatchUrl = \`https://t.me/affconsole_bot?start=watch_\${item.sku_id}\`;`.
   - Replace both alert `<button>` elements (desktop `:266-273` and mobile sticky bar `:488-496`) with `<a href={telegramWatchUrl} target="_blank" rel="noopener noreferrer" className="dtp-btn-secondary" ...>` labeled `"Theo dõi trên Telegram"` (desktop) and `aria-label="Theo dõi giá trên Telegram"` (mobile).
3. In `apps/api/src/dealtruth/notifier/telegram.py`:
   - In `handle_telegram_bot_text`: before returning generic `/start` help, check `m = re.match(r"^/start\s+watch_(\d+)$", low)`. If matched, load that `TrackedSku` + `TrackedListing` + latest observations, build a deterministic tracked `/go/{click_code}` link (`source_channel="telegram_bot"`, `experiment_group="exp_web_to_tg_watch"`), and return a concise 3-layer price snapshot + `"Tham gia kênh @affconsole để nhận báo động khi giá rớt đáy thực."`. If SKU is not found, fall back cleanly to the `/start` intro with a note.

- [ ] **Step 4: Run tests, linter & production Vite build to verify GREEN**

Run:
```bash
PYTHONPATH=apps/api/src pytest -q tests/integration/test_p0_hygiene.py
ruff check apps/api/src tests/
cd apps/web && npm run build && cd ..
```
Expected: All tests pass, `ruff` clean, `npm run build` (`tsc --noEmit && vite build`) succeeds and strips `sim=1` via Vite `DEV=false` dead-code elimination.

- [ ] **Step 5: Commit Task 4**

```bash
git add apps/web/src/preview/PreviewApp.tsx apps/web/src/preview/PreviewDetailDrawer.tsx apps/api/src/dealtruth/notifier/telegram.py tests/integration/test_p0_hygiene.py
git commit -m "fix(web): disable ?sim=1 in prod build and route price-watch CTA to Telegram bot (P0-5, P0-6)"
```

---

## Task 5: `OPP_04` Cross-Shop Peer Catalog (`FPTShop`/`TGDĐ`), Phase B `/go/` Link Rewriter & VPS Launch Runbook (P0-8)

**Files:**
- Modify: `apps/api/src/dealtruth/opp04_05.py`
- Modify: `apps/api/src/dealtruth/api/routes.py`
- Create: `scripts/rewrite_phase_b_links.py`
- Create: `docs/tier1_vps_launch_runbook.md`
- Modify: `tests/integration/test_p0_hygiene.py`

**Interfaces:**
- *Consumes:* `OPP04_VERIFIED_TECH_CATALOG` (`opp04_05.py`), `parse_product_url`, `_fetch_platform_product`, `_persist_fetched_sku` (`routes.py`), `exports/phase_b/exp_tg_tech_d14_links.json`, `exports/phase_b/task6a_telegram_deal_pack.md`.
- *Produces:*
  - `OPP04_PEER_RETAIL_CATALOG: tuple[dict[str, str], ...]` in `opp04_05.py` (`8–12` `FPTShop`/`TGDĐ` peer product URLs mapped to the exact `slug`s of `OPP04_VERIFIED_TECH_CATALOG`, keeping `len(OPP04_VERIFIED_TECH_CATALOG) == 8` unchanged).
  - `POST /api/v1/affiliate/seed-opp04-tech` (`routes.py:3036`) accepts optional `include_peers: bool = True` query parameter and seeds both CellphoneS SKUs and their `FPTShop`/`TGDĐ` peer listings under the shared `canonical_product_id` so cross-shop comparison (`peer_count >= 1`) works on real retail data (`0đ` proxy).
  - `scripts/rewrite_phase_b_links.py`: CLI (`--base-url`, `--dry-run`, `--input`, `--links-json`) + importable `rewrite_deal_pack_links(markdown_text: str, link_map: dict[str, str], public_base_url: str) -> tuple[str, int]` function that replaces all 13 `shorten.asia`/`go.isclix.com` links in `task6a_telegram_deal_pack.md` with `{public_base_url}/go/{click_code}`, rejecting empty, `localhost`, `127.0.0.1`, or `trycloudflare.com` URLs with exit code `2`.
  - `docs/tier1_vps_launch_runbook.md`: concrete Day-1 VPS launch steps (`AZDIGI` VPS setup, `.env` hardening with `APP_ENV=production` & random `EXT_INGEST_TOKEN`, Cloudflare Named Tunnel fixed `PUBLIC_BASE_URL`, AccessTrade payout verification for `cellphones_cps`/`shopeepay_cpr`/`beapp_*`, Telegram `@affconsole` rename & pin, and running `rewrite_phase_b_links.py`).

- [ ] **Step 1: Write failing tests (RED) in `tests/integration/test_p0_hygiene.py`**

Add tests covering:
1. `test_p0_8_opp04_peer_catalog_shares_canonical_slugs_without_breaking_primary_tuple`:
   - Import `OPP04_VERIFIED_TECH_CATALOG` and `OPP04_PEER_RETAIL_CATALOG` from `dealtruth.opp04_05`.
   - Assert `len(OPP04_VERIFIED_TECH_CATALOG) == 8` (backward compatibility).
   - Assert `len(OPP04_PEER_RETAIL_CATALOG) >= 8`, every peer `slug` exists in `{s["slug"] for s in OPP04_VERIFIED_TECH_CATALOG}`, every peer URL parses via `parse_product_url(...)` to `Platform.FPTSHOP` or `Platform.TGDD`.
2. `test_p0_8_phase_b_link_rewriter_swaps_all_13_links_and_rejects_temp_domains`:
   - Call `rewrite_deal_pack_links(sample_md, link_map, "https://foo.trycloudflare.com")` -> assert raises `ValueError`.
   - Call `rewrite_deal_pack_links(sample_md, link_map, "")` -> assert raises `ValueError`.
   - Load real `exports/phase_b/task6a_telegram_deal_pack.md` + `exports/phase_b/exp_tg_tech_d14_links.json` (plus the 4 OPP_05 `go.isclix.com` entries) -> assert `rewrite_deal_pack_links(..., "https://dealtruth.vn")` replaces all 13 raw `shorten.asia`/`go.isclix.com` links with `https://dealtruth.vn/go/{click_code}` leaving `0` raw `shorten.asia` or `go.isclix.com` links in the rendered output.

- [ ] **Step 2: Run tests to verify RED**

Run:
```bash
PYTHONPATH=apps/api/src pytest -q tests/integration/test_p0_hygiene.py -k "p0_8"
```
Expected: FAIL (`OPP04_PEER_RETAIL_CATALOG` and `scripts/rewrite_phase_b_links.py` do not exist yet).

- [ ] **Step 3: Implement peer catalog, CLI rewriter, and VPS launch runbook (GREEN)**

1. In `apps/api/src/dealtruth/opp04_05.py`:
   - Keep `OPP04_VERIFIED_TECH_CATALOG` untouched (8 CellphoneS items).
   - Add `OPP04_PEER_RETAIL_CATALOG: tuple[dict[str, str], ...]` with `8–12` verified `FPTShop` / `TGDĐ` peer URLs sharing the exact `slug`, `brand`, `model_code`, `category`, `standard_unit` of the 8 `OPP_04` products (covering iPhone 16 Pro Max, Galaxy S24 Ultra, MacBook Air M3 13, Sony WH-1000XM5, Marshall Emberton II, Logitech MX Master 3S, Xiaomi Air Purifier 4 Compact, JBL Go 4).
2. In `apps/api/src/dealtruth/api/routes.py`:
   - Update `POST /api/v1/affiliate/seed-opp04-tech` (`routes.py:3036`) to accept `include_peers: bool = True`, iterate `OPP04_VERIFIED_TECH_CATALOG` plus (`OPP04_PEER_RETAIL_CATALOG` if `include_peers` else `()`), upsert each under its shared `canonical_product_id`, and return `attempted=len(specs)` and `saved=saved`.
3. Create `scripts/rewrite_phase_b_links.py`:
   - Validate `public_base_url` matches fixed HTTPS domain (`http(s)://` and NOT `trycloudflare.com`, `localhost`, `127.0.0.1`).
   - Build replacement map (`build_link_map_from_export(data: dict) -> dict[str, str]`) directly from `exports/phase_b/exp_tg_tech_d14_links.json`:
     - From `data["cellphones_deals"]`: map each non-empty `best_buy_link`, `short_link`, and `affiliate_url` -> `f"/go/{item['click_code']}"`.
     - From nested `offers` lists (e.g., `opp05_calculator.*.offers`): map each `affiliate_url` -> `item["tracked_go_path"]` (or `f"/go/{item['click_code']}"`).
   - Support `--dry-run` (prints replacement summary without mutating disk) and `--output` (defaults to writing `exports/phase_b/task6a_telegram_deal_pack_tracked.md` or `--in-place` when requested).
4. Create `docs/tier1_vps_launch_runbook.md`:
   - Document exact Day-1 operational sequence:
     1. Provision `AZDIGI` / VN VPS (`2 vCPU / 4 GB RAM`, Docker + Compose).
     2. Configure `.env` with `APP_ENV=production`, `ALLOW_DEMO_SEED=false`, strong 32+ char `EXT_INGEST_TOKEN` (`openssl rand -hex 24`), `PUBLIC_BASE_URL=https://<fixed-domain>`, `ACCESSTRADE_API_KEY`, `ACCESSTRADE_PUB_ID`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID=@affconsole`.
     3. Attach Cloudflare Named Tunnel (`cloudflared tunnel route dns`) pointing fixed domain to `http://127.0.0.1:5173`.
     4. Run smoke checks: `/health` (`200`), `/api/v1/affiliate/summary` (`401` anonymous, `200` with Bearer), `/api/v1/research/seed-demo` (`403`), `/api/v1/vouchers` (zero unapproved Shopee/Tiki), `/api/v1/affiliate/seed-opp04-tech` (seeds CellphoneS + `FPTShop`/`TGDĐ` peers), `/go/{click_code}` (`302` + `click_count` increments).
     5. Run `python3 scripts/rewrite_phase_b_links.py --base-url https://<fixed-domain>` to generate ready-to-post Telegram pack with `/go/{click_code}` tracking.
     6. Complete Day-1 Business verification: check AccessTrade dashboard payout terms for `cellphones_cps`, `shopeepay_cpr`, `beapp_ios`, `beapp_android`; rename Telegram channel from `"AccessTrade"` -> `"DealTruth Tech — Soi Giá Công Nghệ Thật"` and pin intro message.

- [ ] **Step 4: Run full verification suite (tests, linter, frontend build)**

Run:
```bash
PYTHONPATH=apps/api/src pytest -q tests/unit tests/integration/test_p0_hygiene.py tests/integration/test_api_e2e.py tests/integration/test_shopper_conversion_ux.py tests/integration/test_url_resolution.py
ruff check apps/api/src tests/ scripts/
cd apps/web && npm run build && cd ..
```
Expected: Full test suite passes with `0` failures, `ruff` reports `0` issues, `npm run build` succeeds.

- [ ] **Step 5: Commit Task 5**

```bash
git add apps/api/src/dealtruth/opp04_05.py apps/api/src/dealtruth/api/routes.py scripts/rewrite_phase_b_links.py docs/tier1_vps_launch_runbook.md tests/integration/test_p0_hygiene.py
git commit -m "feat(launch): add OPP_04 retail peers, Phase B /go/ link rewriter, and Tier 1 VPS runbook (P0-8)"
```

---

## Final Verification Gate (Before Merging `feat/compare-board-v1` -> `main`)

- [ ] Run full backend unit + integration test suite: `PYTHONPATH=apps/api/src pytest -q` (and `test_platform_pg_qc_e2e.py` against local Docker PG16 if running).
- [ ] Run `ruff check apps/api/src tests/ scripts/`.
- [ ] Rebuild Docker `api` + `web` (`docker compose up -d --build api web`) and verify live endpoints on `http://127.0.0.1:5173`:
  - `GET /api/v1/watchlist` -> `affiliate_url` starts with `/go/`
  - `GET /api/v1/vouchers` -> `0` unapproved Shopee/Tiki vouchers
  - `GET /api/v1/affiliate/summary` -> `401` without token, `200` with Bearer token
  - `GET /chinh-sach` -> includes `122/2025/QH15`, `91/2025/QH15`, `75/2025/QH15`
  - `GET /?sim=1` on prod Nginx bundle -> no simulated 90-day overlay
- [ ] Confirm `git status` is clean and all commits trace directly to `P0-1..P0-8` / `SOP-02` with zero out-of-scope UI or Tier 2/3 changes.
