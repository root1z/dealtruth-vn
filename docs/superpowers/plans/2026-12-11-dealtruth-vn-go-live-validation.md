# DealTruth VN Pragmatic Go-Live & 30-Day Field Validation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement Phase A (Tasks 1–4) task-by-task, then track Phase B (Tasks 5–8) operationally. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the three live telemetry and uptime blind spots in DealTruth VN (`<= 2` engineering hours, Phase A) and execute a zero-ad 30-day empirical validation roadmap (Phase B) that yields hard Go / Pivot / Kill evidence before writing any further product code.

**Architecture:** Keep the frozen web SPA, SSR pages, and Chrome Extension untouched. Add a small, pure-Python click filter/deduplicator module (`api/tracking.py`) wired into `/go/{click_code}`, centralize tracked link selection (`resolve_tracked_buy_link`) so `/affiliate/convert` and the Telegram bot route through `/go/{click_code}` whenever `PUBLIC_BASE_URL` is configured, and extract a testable `configure_scheduler()` helper in `worker/scheduler.py` with `misfire_grace_time` and immediate startup polling so `price_intervals` reaches `>= 7.0` days on a 24/7 host. Follow immediately with zero-code field validation across commercial rights, Telegram/short-video distribution, and manual B2B price-monitoring discovery.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy async, APScheduler 3.x, PostgreSQL 16, Nginx, Docker Compose + Cloudflare Named Tunnel, pytest (`uv run pytest`).

**Spec:** [dealtruth_vn_market_audit_and_action_plan.md](file:///home/quangkhanh/Sale_ecomm/docs/dealtruth_vn_market_audit_and_action_plan.md)

## Global Constraints

- **Strict Code Freeze (8-Item Cut List from Spec §2.4):** Do NOT modify `apps/web/src/*` (Web SPA/CSS), `apps/api/src/dealtruth/api/ssr_pages.py` (`/cong-cu`, `/deal/*`, `/chinh-sach`), or `apps/extension/*` (Chrome Extension); do NOT expand Tiki scraping or unapproved Shopee/Tiki voucher UI; do NOT write specs or code for `OPP_01`, `OPP_02` multi-tenant, or `OPP_03`; do NOT tune `research/generate_benchmark.py`; do NOT rely on `trycloudflare.com` or `?sim=1`.
- **Engineering Cap:** Phase A code changes stay strictly within `<= 2` hours and preserve all `74` existing tests in `uv run pytest`.
- **Safety & Privacy:** Never commit or log `.env` secrets (`TELEGRAM_BOT_TOKEN`, `ACCESSTRADE_API_KEY`, `CLOUDFLARE_TUNNEL_TOKEN`), never store raw client IPs in memory or PostgreSQL (hash with SHA-256), and never delete existing DB rows.
- **Measurement Discipline:** Never count self-clicks or friend/operator test orders toward KPIs. Separate the **D14/D30 Leading Gate** (`Pending EPC_adj = Pending_Commission * 0.70 * 0.90 / unique_non_bot_clicks >= 400đ/click`) from the mandatory **D45–60 Settlement Gate** (`Approved / Pending >= 65%`).
- **Repository Note:** `/home/quangkhanh/Sale_ecomm` is not currently a Git repository (`git status` returns not a git repo); run `uv run pytest` as the gate at the end of each task and only run `git commit` if the workspace is initialized with Git.

## Review Focus

1. **Backwards compatibility when `PUBLIC_BASE_URL` is empty (`""`):** `/api/v1/affiliate/convert` and Telegram bot MUST fall back to `short_link` (then `affiliate_url`) rather than emitting broken relative `/go/<code>` paths (preserves `tests/integration/test_api_e2e.py:759`). Pinned in **Task 2**.
2. **Reverse-proxy IP collapse behind Cloudflare Tunnel + Nginx:** Reading `request.client.host` directly behind `web` (`nginx`) collapses all distinct external users onto Docker bridge IP `172.x.x.x`; client IP extraction MUST prioritize `CF-Connecting-IP` → first hop of `X-Forwarded-For` → `X-Real-IP` → `request.client.host`. Pinned in **Task 1**.
3. **Preview bots & duplicate hits must still redirect (`302`) without polluting `click_count`:** Link-preview bots (`TelegramBot`, `WhatsApp`, `facebookexternalhit`, `Twitterbot`, `Discordbot`, `Slackbot`, `Zalo`) and duplicate same-IP clicks within `3600s` MUST receive `302 RedirectResponse` to `dest` without incrementing `click_count`, while normal browsers and FastAPI `testclient` increment normally. Pinned in **Task 1**.
4. **Worker sleep recovery & cold-start gap:** `configure_scheduler()` MUST set `misfire_grace_time=3600`, `coalesce=True`, `max_instances=1`, and an immediate `next_run_time` on `regular_worker_poll` (and `misfire_grace_time >= 1800` on periodic sync/digest jobs) without disabling `baseline.py:190` double-day (`12.12`) filtering. Pinned in **Task 3**.
5. **Bounded memory & missing client socket in click deduplicator:** `ClickDeduplicator` MUST evict expired entries and enforce `max_entries=10_000`, never crash when `fallback_host` is `None` or empty, and never keep raw IP strings in memory. Pinned in **Task 1**.

---

## File Structure (Phase A — Technical Hygiene)

| Action | File | Responsibility |
|---|---|---|
| Create | `apps/api/src/dealtruth/api/tracking.py` | Pure-Python bot User-Agent detection, proxy-aware client IP extraction, and bounded 1-hour SHA-256 `(click_code, ip_hash)` click deduplicator. |
| Modify | `apps/api/src/dealtruth/api/routes.py` | Wire `tracking.py` into `redirect_tracked_affiliate_link` (`L2159-2177`) and use `resolve_tracked_buy_link` in `convert_product_link` (`L2369-2372`). |
| Modify | `apps/web/nginx.conf` | Add `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;` inside `location /go/` (`L42-49`) so reverse-proxied clicks carry real client IPs. |
| Modify | `apps/api/src/dealtruth/adapters/affiliate.py` | Add shared `resolve_tracked_buy_link(...)` helper prioritizing `PUBLIC_BASE_URL + tracked_go_path` when configured. |
| Modify | `apps/api/src/dealtruth/notifier/telegram.py` | Replace inline `buy_link` priority at `L724-727` and `L1072-1075` with `resolve_tracked_buy_link(...)`. |
| Modify | `apps/api/src/dealtruth/worker/scheduler.py` | Extract `configure_scheduler(...)` setting `misfire_grace_time` and immediate startup `next_run_time` on `regular_worker_poll`. |
| Create | `tests/unit/test_click_tracking.py` | Unit tests for bot filtering, proxy header precedence, 1-hour IP-hash deduplication, expiry, and `max_entries` cap. |
| Modify | `tests/unit/test_affiliate_and_bot.py` | Unit tests for `resolve_tracked_buy_link` with and without `PUBLIC_BASE_URL`. |
| Modify | `tests/integration/test_api_e2e.py` | E2E tests for `/go/{click_code}` bot/dedup handling and `/api/v1/affiliate/convert` routing with `PUBLIC_BASE_URL` set. |
| Modify | `tests/integration/test_repository_and_worker.py` | Integration test pinning `configure_scheduler()` job trigger & `misfire_grace_time` guarantees. |

---

## Phase A — Bước 0: Technical Telemetry & 24/7 Uptime Hygiene (`<= 2` giờ công)

### Task 1: Bot-Aware & 1-Hour IP-Hashed Click Filter on `/go/{click_code}`

**Files:**
- Create: `apps/api/src/dealtruth/api/tracking.py`
- Modify: `apps/api/src/dealtruth/api/routes.py:2159-2177`
- Modify: `apps/web/nginx.conf:42-49`
- Test: `tests/unit/test_click_tracking.py`
- Test: `tests/integration/test_api_e2e.py`

**Interfaces:**
- Consumes: `AffiliateClick`, `record_click_hit` (`dealtruth.db.repository`), FastAPI `Request`
- Produces in `dealtruth.api.tracking`:
  - `is_bot_user_agent(user_agent: str) -> bool`
  - `extract_client_ip(headers: Mapping[str, str], fallback_host: str | None) -> str`
  - `class ClickDeduplicator` (`__init__(self, window_seconds: int = 3600, max_entries: int = 10_000)`, `should_count(self, click_code: str, client_ip: str, user_agent: str, *, now_mono: float | None = None) -> bool`, `reset(self) -> None`)
  - `click_deduplicator: ClickDeduplicator` (module-level singleton used by `routes.py` and resettable in tests)

- [x] **Step 1: Write failing unit tests in `tests/unit/test_click_tracking.py`**

```python
"""Unit tests for /go/ bot filtering, proxy IP extraction, and 1-hour click deduplication."""

from dealtruth.api.tracking import ClickDeduplicator, extract_client_ip, is_bot_user_agent


def test_is_bot_user_agent_filters_preview_bots_but_allows_browsers_and_testclient() -> None:
    for ua in (
        "TelegramBot (like TwitterBot)",
        "WhatsApp/2.24.10 A",
        "facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)",
        "Twitterbot/1.0",
        "Discordbot/2.0",
        "Slackbot-LinkExpanding 1.0",
        "ZaloPC-WebPreview/1.0",
        "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
    ):
        assert is_bot_user_agent(ua) is True, ua

    for ua in (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
        "testclient",
        "",
    ):
        assert is_bot_user_agent(ua) is False, ua


def test_extract_client_ip_precedence_and_missing_fallback() -> None:
    assert extract_client_ip(
        {"CF-Connecting-IP": "203.113.1.10", "X-Forwarded-For": "1.2.3.4, 5.6.7.8", "X-Real-IP": "9.9.9.9"},
        "172.18.0.5",
    ) == "203.113.1.10"
    assert extract_client_ip({"x-forwarded-for": "118.70.12.34, 172.18.0.5"}, "172.18.0.5") == "118.70.12.34"
    assert extract_client_ip({"X-Real-IP": "14.232.9.8"}, "172.18.0.5") == "14.232.9.8"
    assert extract_client_ip({}, "127.0.0.1") == "127.0.0.1"
    assert extract_client_ip({}, None) == "unknown"


def test_click_deduplicator_1h_window_privacy_and_bounded_size() -> None:
    dedup = ClickDeduplicator(window_seconds=3600, max_entries=3)
    ua = "Mozilla/5.0 Mobile"

    assert dedup.should_count("abc123", "118.70.12.34", "TelegramBot (like TwitterBot)", now_mono=100.0) is False
    assert dedup.should_count("abc123", "118.70.12.34", ua, now_mono=100.0) is True
    assert dedup.should_count("abc123", "118.70.12.34", ua, now_mono=1200.0) is False
    assert dedup.should_count("abc123", "14.232.9.8", ua, now_mono=1200.0) is True
    assert dedup.should_count("abc123", "118.70.12.34", ua, now_mono=3701.0) is True

    # Never store raw IP strings as keys
    assert all("118.70.12.34" not in k for k in dedup._seen)

    # Bounded size eviction
    dedup.reset()
    for i in range(5):
        assert dedup.should_count(f"code{i}", f"10.0.0.{i}", ua, now_mono=float(i)) is True
    assert len(dedup._seen) <= 3
```

- [x] **Step 2: Run unit test to verify it fails**

Run: `cd /home/quangkhanh/Sale_ecomm && uv run pytest tests/unit/test_click_tracking.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'dealtruth.api.tracking'`.

- [x] **Step 3: Implement `apps/api/src/dealtruth/api/tracking.py`**

Implement `is_bot_user_agent`, `extract_client_ip`, `ClickDeduplicator` (storing `dict[str, float]` keyed by `hashlib.sha256(f"{salt}:{click_code}:{client_ip}".encode()).hexdigest()` using a per-instance random `secrets.token_hex(8)` salt, pruning expired entries when `len(self._seen) >= self.max_entries` and dropping the oldest key if still full), and module singleton `click_deduplicator = ClickDeduplicator()`. Bot tokens (case-insensitive substring match): `("telegrambot", "whatsapp", "facebookexternalhit", "facebot", "twitterbot", "discordbot", "slackbot", "linkedinbot", "googlebot", "bingbot", "yandexbot", "applebot", "zalo", "crawler", "spider", "preview")`.

- [x] **Step 4: Wire `click_deduplicator` into `apps/api/src/dealtruth/api/routes.py:2159-2177` and forward `X-Forwarded-For` in `apps/web/nginx.conf:42-49`**

In `redirect_tracked_affiliate_link`:
- Compute `client_ip = extract_client_ip(request.headers, request.client.host if request.client else None)` and `user_agent = request.headers.get("user-agent", "")`.
- On `GET`, call `record_click_hit(session, click_code)` + `await session.commit()` ONLY when `click_deduplicator.should_count(click_code.strip(), client_ip, user_agent)` is `True`; otherwise load `AffiliateClick` read-only (same path as `HEAD`). Always return `RedirectResponse(url=dest, status_code=302)` (or `404` if not found).
- In `apps/web/nginx.conf` inside `location /go/`, add `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;`.

- [x] **Step 5: Add E2E assertions in `tests/integration/test_api_e2e.py`**

Right after line `768` in `test_api_e2e.py` (where `cps_body["tracked_go_path"]` already recorded 1 click from `testclient`):
- Reset `click_deduplicator` only before the test block or assert explicitly:
  - `GET` with `headers={"User-Agent": "TelegramBot (like TwitterBot)", "CF-Connecting-IP": "198.51.100.1"}` returns `302` to `https://shorten.asia/test123` and does NOT increment `total_clicks`.
  - Repeat `GET` with same default `testclient` IP within 1 hour returns `302` and does NOT increment `total_clicks` (stays `1`).
  - `GET` with `headers={"User-Agent": "Mozilla/5.0 Mobile", "CF-Connecting-IP": "198.51.100.2"}` returns `302` and increments `total_clicks` to `2` (adjust lines `771-779` or assert the new delta after line `779` so lines `770-779` remain intact!).
  Placing the bot/dedup/distinct-IP assertions right **after** line `779` keeps lines `770-779` untouched and asserts `total_clicks == 1` after bot + duplicate hit, then `total_clicks == 2` after distinct `CF-Connecting-IP`.

- [x] **Step 6: Verify tests pass**

Run: `cd /home/quangkhanh/Sale_ecomm && uv run pytest tests/unit/test_click_tracking.py tests/integration/test_api_e2e.py -v`
Expected: PASS (0 failures).

---

### Task 2: Route `/affiliate/convert` & Telegram Bot Links Through `/go/{click_code}` When `PUBLIC_BASE_URL` Is Set

**Files:**
- Modify: `apps/api/src/dealtruth/adapters/affiliate.py`
- Modify: `apps/api/src/dealtruth/api/routes.py:2369-2372`
- Modify: `apps/api/src/dealtruth/notifier/telegram.py:724-727, 1072-1075`
- Test: `tests/unit/test_affiliate_and_bot.py`
- Test: `tests/integration/test_api_e2e.py`

**Interfaces:**
- Consumes: `settings.public_base_url`, `conv["tracked_go_path"]`, `conv["short_link"]`, `conv["affiliate_url"]`
- Produces in `dealtruth.adapters.affiliate`:
  - `resolve_tracked_buy_link(public_base_url: str, *, tracked_go_path: str, short_link: str, affiliate_url: str) -> str`

- [x] **Step 1: Write failing unit test in `tests/unit/test_affiliate_and_bot.py`**

```python
def test_resolve_tracked_buy_link_prefers_go_path_when_public_base_url_set() -> None:
    assert (
        aff_mod.resolve_tracked_buy_link(
            "https://dealtruth.example.com/",
            tracked_go_path="/go/abc12345",
            short_link="https://shorten.asia/abc123",
            affiliate_url="https://go.isclix.com/deep_link/123",
        )
        == "https://dealtruth.example.com/go/abc12345"
    )
    assert (
        aff_mod.resolve_tracked_buy_link(
            "",
            tracked_go_path="/go/abc12345",
            short_link="https://shorten.asia/abc123",
            affiliate_url="https://go.isclix.com/deep_link/123",
        )
        == "https://shorten.asia/abc123"
    )
    assert (
        aff_mod.resolve_tracked_buy_link(
            "   ",
            tracked_go_path="/go/abc12345",
            short_link="",
            affiliate_url="https://go.isclix.com/deep_link/123",
        )
        == "https://go.isclix.com/deep_link/123"
    )
```

- [x] **Step 2: Run unit test to verify it fails**

Run: `cd /home/quangkhanh/Sale_ecomm && uv run pytest tests/unit/test_affiliate_and_bot.py::test_resolve_tracked_buy_link_prefers_go_path_when_public_base_url_set -v`
Expected: FAIL with `AttributeError: module 'dealtruth.adapters.affiliate' has no attribute 'resolve_tracked_buy_link'`.

- [x] **Step 3: Implement `resolve_tracked_buy_link` and wire the 3 call sites**

1. Add `resolve_tracked_buy_link(public_base_url: str, *, tracked_go_path: str, short_link: str, affiliate_url: str) -> str` in `apps/api/src/dealtruth/adapters/affiliate.py`: strip `public_base_url` and trailing `/`; if both `base` and `tracked_go_path.strip()` are non-empty return `f"{base}{tracked_go_path.strip()}"`; else return `(short_link or affiliate_url).strip()`.
2. Replace the inline `buy_link = conv["short_link"] or ...` assignment in:
   - `apps/api/src/dealtruth/api/routes.py:2369-2372`
   - `apps/api/src/dealtruth/notifier/telegram.py:724-727`
   - `apps/api/src/dealtruth/notifier/telegram.py:1072-1075`

- [x] **Step 4: Add E2E check in `tests/integration/test_api_e2e.py` with `PUBLIC_BASE_URL` configured**

Using `monkeypatch.setenv("PUBLIC_BASE_URL", "https://dealtruth.example.com")` and `get_settings.cache_clear()` inside a dedicated test (or cleanup block): call `POST /api/v1/affiliate/convert` for a CellphoneS URL and assert `f"https://dealtruth.example.com{body['tracked_go_path']}" in body["post_template_telegram"]`, while `GET body["tracked_go_path"]` returns `302` with `location == body["short_link"]`. Always clear `get_settings.cache_clear()` afterwards.

- [x] **Step 5: Verify tests pass**

Run: `cd /home/quangkhanh/Sale_ecomm && uv run pytest tests/unit/test_affiliate_and_bot.py tests/integration/test_api_e2e.py -v`
Expected: PASS (0 failures).

---

### Task 3: Resilient 24/7 Worker Scheduling (`misfire_grace_time` + Immediate Startup Poll)

**Files:**
- Modify: `apps/api/src/dealtruth/worker/scheduler.py:280-425`
- Test: `tests/integration/test_repository_and_worker.py`

**Interfaces:**
- Consumes: `get_settings()` / `Settings` (`dealtruth.config`), `poll_worker_listings_once`, `run_pre_0h_digest`, `VN_TZ`
- Produces in `dealtruth.worker.scheduler`:
  - `configure_scheduler(session_factory: async_sessionmaker[AsyncSession], settings: Settings, *, now_vn: datetime | None = None) -> AsyncIOScheduler`

- [x] **Step 1: Write failing scheduler test in `tests/integration/test_repository_and_worker.py`**

```python
async def test_configure_scheduler_sets_misfire_grace_and_immediate_startup_poll(tmp_path):
    from dealtruth.config import Settings

    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'sched_cfg.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    now_vn = datetime(2026, 12, 11, 8, 0, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))

    sched = scheduler.configure_scheduler(sf, Settings(), now_vn=now_vn)
    reg = sched.get_job("regular_worker_poll")
    assert reg is not None
    assert reg.misfire_grace_time == 3600
    assert reg.coalesce is True
    assert reg.max_instances == 1
    assert reg.next_run_time == now_vn

    for job_id in ("accesstrade_voucher_sync", "accesstrade_campaign_sync", "pre_0h_digest", "peak_double_day_0"):
        job = sched.get_job(job_id)
        assert job is not None, job_id
        assert job.misfire_grace_time is not None and job.misfire_grace_time >= 1800

    await engine.dispose()
```

- [x] **Step 2: Run test to verify it fails**

Run: `cd /home/quangkhanh/Sale_ecomm && uv run pytest tests/integration/test_repository_and_worker.py::test_configure_scheduler_sets_misfire_grace_and_immediate_startup_poll -v`
Expected: FAIL with `AttributeError: module 'dealtruth.worker.scheduler' has no attribute 'configure_scheduler'`.

- [x] **Step 3: Extract `configure_scheduler(...)` in `apps/api/src/dealtruth/worker/scheduler.py`**

Move all `scheduler.add_job(...)` calls from `run_scheduler_forever` into `configure_scheduler(session_factory, settings, *, now_vn: datetime | None = None) -> AsyncIOScheduler`:
- `start_ts = now_vn or datetime.now(VN_TZ)`.
- On `regular_worker_poll`: set `next_run_time=start_ts`, `misfire_grace_time=3600`, `coalesce=True`, `max_instances=1`.
- On `peak_double_day_{0,12,20}`, `pre_0h_digest`, `accesstrade_voucher_sync`, `accesstrade_campaign_sync`, `golden_hour_broadcast_{8,11,19,23}`: set `misfire_grace_time=1800`, `coalesce=True`, `max_instances=1`.
- Call `scheduler = configure_scheduler(session_factory, settings)` inside `run_scheduler_forever()`.

- [x] **Step 4: Run full pytest suite**

Run: `cd /home/quangkhanh/Sale_ecomm && uv run pytest -v`
Expected: All existing `74` tests + all new unit/integration tests PASS (`0` failures, `0` new warnings).

---

### Task 4: Local Docker Runtime & Telemetry Verification (No VPS / No Named Tunnel)

**Files:**
- Runtime config (not committed): `/home/quangkhanh/Sale_ecomm/.env`
- Existing Compose stack (local only): `/home/quangkhanh/Sale_ecomm/docker-compose.yml`

- [x] **Step 1: Keep runtime on Local Docker (`127.0.0.1`) with `PUBLIC_BASE_URL=""`**
  - Keep `postgres`, `api`, `worker`, `web` running locally via Docker Compose (`--profile tunnel` disabled; `CLOUDFLARE_TUNNEL_TOKEN` not required).
  - Keep `PUBLIC_BASE_URL=""` intentionally on local Docker so `resolve_tracked_buy_link` emits always-on AccessTrade `short_link` / `go.isclix.com` links (`utm_content` tagged) that continue opening `24/7` even if the local machine sleeps or shuts down.

- [x] **Step 2: Run & verify local Docker Compose services**

Run:
```bash
docker compose -f /home/quangkhanh/Sale_ecomm/docker-compose.yml up -d --no-deps --build api worker web
docker compose -f /home/quangkhanh/Sale_ecomm/docker-compose.yml ps
```
Verified on `2026-12-11`: `postgres` healthy (`5432`), `api` healthy (`127.0.0.1:8000`), `worker` running, `web` running (`127.0.0.1:5173`).

- [x] **Step 3: Verify local `/health`, worker schedule & `/go/` bot/dedup readiness**

Verified on `2026-12-11`:
- `curl --noproxy '*' -sS http://127.0.0.1:8000/health` returns `{"status":"ok","db":"connected"}`.
- `price_intervals` actively advances (`115` rows up to `2026-12-10 23:53:13 UTC` / `06:53 +07` on `2026-12-11`; CellphoneS SKUs span `3.22–4.37` days toward `>= 7.0`).
- Local Nginx `http://127.0.0.1:5173/go/nonexistent99` returns `404` without polluting `ClickDeduplicator`; `/go/D4ScYDiLV` with `TelegramBot` UA returns `302` while preserving `click_count = 2`. Local `/go/` bot/dedup tracking remains ready whenever a fixed domain is attached later.

- [x] **Step 4: Seed matching FPTShop peer URLs for CellphoneS SKUs (`Option A` selected & verified on `2026-12-11`)**
  - Seeded `4` live **FPT Shop** URLs via `POST /api/v1/watchlist/from-url` (`category="tech_appliance"`, `fetch_now=true`), all returning HTTP `200`, `fetch_status="ok"`, and `peer_count=1` on both `/api/v1/watchlist` and `/api/v1/skus/{id}/analysis`:
    1. `sony-wh-1000xm5`: CellphoneS `sku_id=53` (`5.990.000đ`) ↔ FPT Shop `sku_id=58` (`6.490.000đ`, `https://fptshop.com.vn/phu-kien/tai-nghe-bluetooth-choang-dau-wh-1000xm5`)
    2. `logitech-mx-master-3s`: CellphoneS `sku_id=55` (`2.190.000đ`) ↔ FPT Shop `sku_id=59` (`2.290.000đ`, `https://fptshop.com.vn/phu-kien/chuot-bluetooth-logitech-mx-master-3s`)
    3. `xiaomi-air-purifier-4-compact`: CellphoneS `sku_id=56` (`1.890.000đ`) ↔ FPT Shop `sku_id=60` (`1.990.000đ`, `https://fptshop.com.vn/may-loc-khong-khi/may-loc-khong-khi-xiaomi-smart-air-purifier-4-compact`)
    4. `jbl-go-4`: CellphoneS `sku_id=57` (`970.000đ`) ↔ FPT Shop `sku_id=61` (`1.070.000đ`, `https://fptshop.com.vn/phu-kien/loa-bluetooth-jbl-go-4`)
  - Updated local PostgreSQL totals: `57` `tracked_skus`, `119` `price_intervals`, `tracked_listings` by platform (`tiki: 30`, `cellphones: 10`, `fptshop: 7`, `tgdd: 2`).

---

## Phase B — Bước 1–4: 30-Day Zero-Code Empirical Field Validation Playbook

### Task 5 (Bước 1 — Ngày 1–7 | `0đ`, `4–6h`): Commercial Rights, Native Cart Unlock & 7-Day Volatility Audit

> Ready-to-execute field checklist & baseline snapshot: [task5_commercial_rights_checklist.md](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/task5_commercial_rights_checklist.md) (synced `2026-12-11`: `7` approved AccessTrade campaigns, `1,742` unapproved Shopee/Tiki vouchers flagged do-not-promote, baseline `3.34–4.49` days across `10` CellphoneS SKUs).

- [ ] **Step 1 (Ngày 1–3, Hard Prerequisite for Task 6B): Test TikTok Shop Creator Native Yellow-Basket Unlock**
  - Register/open **TikTok Shop Creator Affiliate** directly inside TikTok (separate from AccessTrade `tiktok_cps` deeplinks, which cannot attach an in-video yellow basket).
  - Verify whether an account with `< 1,000` followers can attach an Open Collaboration product basket to a draft/test video without requiring linked Seller verification.
  - Record binary outcome: `NATIVE_CART_UNLOCKED = True | False`. If `False`, skip Task 6B rather than wasting video production time.

- [ ] **Step 2 (Ngày 1–7): Register Personal Shopee Affiliate (`affiliate.shopee.vn`)**
  - Apply directly using the active Telegram/social channel (do NOT wait for enterprise Shopee Open GraphQL API approval).
  - Verify actual personal per-order cap (`40k–50k đ`), accessible **Shopee Xtra** high-commission products (`10–35%`), and manual link generation (`s.shopee.vn`).
  - Note: Existing `1,644` active Shopee rows in `voucher_offers` (`2026-12-11` snapshot) point to unapproved AccessTrade `go.isclix.com` links and MUST NOT be promoted until swapped or approved.

- [ ] **Step 3 (Ngày 9): Run 7-Day Real Price Volatility Audit on CellphoneS SKUs**

Run read-only SQL after `>= 7.0` continuous days of worker uptime (note `12.12` double-day is excluded from `clean_observed_days` by `baseline.py:190`):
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
ORDER BY span_days DESC;
"
```
- **Decision Rule:** If `10/10` target SKUs reach `span_days >= 7.0` with `>= 2` meaningful moves (`<= -4.0%` or clear cross-shop gap), keep tech SKUs. If prices are `100%` flat across all ticks, pivot tracked SKUs to higher-volatility accessories/cosmetics (`150k–400k đ`).

---

### Task 6 (Bước 2 — Ngày 3–14 | `0đ`, `12–16h`): Zero-Ad Distribution Tests (Telegram 2A & Conditional Short Video 2B)

> Ready-to-publish deal pack (`10` CellphoneS links tagged `utm_content=exp_tg_tech_d14` with `0` self-clicks + `10` Deal Card PNGs + `12` Telegram posts + `6` non-spam FB/Threads discussion posts + `3` conditional short-video scripts): [task6a_telegram_deal_pack.md](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/task6a_telegram_deal_pack.md) and [exp_tg_tech_d14_links.json](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/exp_tg_tech_d14_links.json).

- [ ] **Step 1 (Track 2A — Telegram Tech/Deal Channel, `6–8h`):**
  - Grow initial `30–100` real members organically from relevant Vietnamese tech/deal discussions on Facebook/Threads (discussion-first, no raw spam links on Facebook).
  - Publish `10–15` verified deals (`cellphones_cps` + `OPP_05` payment offers + personal Shopee Xtra if approved in Task 5), generating every link via `/api/v1/affiliate/convert` with `experiment_group="exp_tg_tech_d14"` and `utm_campaign="exp_tg_tech_d14"`. On local Docker (`PUBLIC_BASE_URL=""`), `resolve_tracked_buy_link` automatically emits always-on AccessTrade `short_link` / `go.isclix.com` URLs tagged with `utm_content=exp_tg_tech_d14` so links keep working 24/7 even when the local host sleeps (or `/go/<code>` if `PUBLIC_BASE_URL` is added later).
  - At Day 14, measure clean external clicks & `Pending` orders directly from the AccessTrade Publisher Dashboard filtered by `utm_content = exp_tg_tech_d14` / `utm_campaign = exp_tg_tech_d14` (and if `PUBLIC_BASE_URL` is ever set, also check local `affiliate_clicks` excluding `smoke_step0` and operator tests):
    ```bash
    docker compose -f /home/quangkhanh/Sale_ecomm/docker-compose.yml exec -T postgres psql -U dealtruth -d dealtruth -c "
    SELECT experiment_group, platform, COUNT(*) AS links, SUM(click_count) AS unique_non_bot_clicks
    FROM affiliate_clicks
    WHERE experiment_group = 'exp_tg_tech_d14'
    GROUP BY experiment_group, platform;
    "
    ```
  - **D14 Leading Gate (Track 2A):**
    - **GO:** `>= 50` real members, `>= 200–300` unique non-bot external clicks, `CTR >= 2.0%`, and `>= 5` `Pending` orders (excluding operator/friends).
    - **PIVOT:** `>= 200` clicks (`CTR >= 2.0%`) but `0` `Pending` orders → shift focus to `OPP_05` finance offers or `150k–400k` Xtra items.
    - **KILL:** `< 20` new members or `< 50` unique non-bot clicks after `14` days.

- [ ] **Step 2 (Track 2B — Short Video KOC, `6–8h`, ONLY if `NATIVE_CART_UNLOCKED = True` in Task 5 Step 1):**
  - Produce `6–10` faceless short videos (`30–60s` screen-recording exposing fake MSRP vs 3-shop real price) with native yellow-basket links on TikTok Shop Creator or Shopee Video Xtra (never AccessTrade `tiktok_cps`).
  - **D14 Leading Gate (Track 2B):**
    - **GO:** `>= 1` video `> 2,000` organic views, `>= 3` `Pending` orders in native Creator Center, and `< 1` hour production per video.
    - **PIVOT:** `>= 1,000` views/video with `0` orders → switch product niche to `150k–400k` Xtra beauty/home items (`15–25%` commission).
    - **KILL:** Basket locked, `< 200` views/video, repeated shadowbans, or `0` `Pending` orders after `10` videos.

---

### Task 7 (Bước 3 — Ngày 7–21 | `0đ`, `6–10h`): Manual B2B Price-Monitoring WTP Pilot (`OPP_02` Concierge — Zero Code)

- [x] **Step 1: Export a real 7–14 day sample price & promotion CSV (read-only, zero code)**
  - Exported `120` live 14-day `price_intervals` rows on `2026-12-11` (`cellphones: 22`, `fptshop: 14`, `tgdd: 5`, `tiki: 79`) to:
    - `/tmp/dealtruth_b2b_sample_14d.csv` (`120` rows)
    - [dealtruth_b2b_price_history_14d.csv](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/dealtruth_b2b_price_history_14d.csv) (`120` rows, UTF-8 BOM)
    - [dealtruth_b2b_cross_shop_matrix.csv](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/dealtruth_b2b_cross_shop_matrix.csv) (`7` multi-shop products, UTF-8 BOM)
    - Executive visual sample brief PNG: [dealtruth_b2b_sample_brief.png](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/dealtruth_b2b_sample_brief.png)

- [ ] **Step 2: Direct Outreach to `25–30` Target Prospects (`>= 15` Completed Conversations)**
  - Use the outreach templates & prospect log in [task7_b2b_outreach_kit.md](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/task7_b2b_outreach_kit.md) and [task7_b2b_crm_tracker.csv](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/task7_b2b_crm_tracker.csv) (`30` prospect rows).
  - Targets: small/medium electronics/accessories retail sellers, brand/e-commerce ops managers, and tech/beauty KOCs who monitor competitor promos.
  - Share the real sample CSV/screenshot (`dealtruth_b2b_sample_brief.png`) and close with the verbatim *Mom Test* question:
    > *"Nếu mỗi sáng hoặc mỗi tuần tôi gửi đúng file/cảnh báo biến động giá & khuyến mãi của 20 đối thủ/SKU bạn chỉ định với phí 199.000đ/tháng (hoặc gói thử 99.000đ), bạn có chuyển khoản dùng thử tháng đầu ngay tuần này không?"*

- [ ] **Step 3: Score B2B WTP Gate**
  - **GO:** `>= 3` paying/deposit trial customers on manual delivery (only THEN authorize building multi-tenant B2B features).
  - **PIVOT:** Prospects reject public retail-chain data and demand Shopee/TikTok seller data → price proxy costs (`$3–$6/GB`) / opt-in extension economics before committing to code.
  - **KILL:** `< 1` paying customer across `>= 15` completed interviews with live sample data → permanently kill `OPP_02`.

---

### Task 8 (Bước 4 — Ngày 21–30 Leading Gate & Ngày 45–60 Settlement Gate | `0đ`, `4h`): Quantitative Go / Pivot / Kill Decision

> Pre-populated Day 0 scorecard: [task8_kpi_gate_tracker.csv](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/task8_kpi_gate_tracker.csv) (index of all Phase B assets at [README.md](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/README.md)).

- [ ] **Step 1 (Day 30 — Leading Gate):**
  - Compute normalized Leading EPC across verified external clicks:
    `Pending EPC_adj = Pending_Commission * 0.70 * 0.90 / unique_non_bot_clicks`
  - **GO (Provisional):** At least 1 track hits GO (`Pending EPC_adj >= 400đ/click` on `>= 200–300` unique non-bot external clicks, OR `>= 3` paying B2B pilot customers in Task 7).
  - **KILL (Project Freeze):** All three tracks (`2A`, `2B`, `3`) hit KILL at Day 30 → freeze the DealTruth VN B2C deal-site as a technical portfolio case study and pivot directly to productized B2B scraping/automation/dashboard services (`1–4` weeks to cashflow, `25–40%` net margin).

- [ ] **Step 2 (Day 45–60 — Mandatory Settlement Gate Before Any Scale Engineering):**
  - Track every Day 3–30 `Pending` order through TikTok's `15–30` day return window and AccessTrade/Shopee's `30–90` day reconciliation cycle.
  - Authorize further product/infrastructure engineering **ONLY IF** `Approved / Pending >= 65%` (or B2B pilot customers renew Month 2).
  - Freeze or sunset each module strictly by evidence:
    - Web SPA/SSR (`/`, `/cong-cu`, `/deal/*`) & `apps/extension`: keep frozen unless organic return demand appears or repurposed as a B2B landing page.
    - Telegram Bot / Short Video KOC: keep only tracks passing both D30 Leading Gate and D45–60 Settlement Gate.
