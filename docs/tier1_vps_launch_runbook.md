# DealTruth VN — Tier 1 VPS Launch Runbook (`OPP_04` + `OPP_05`)

> Operational Day-1 deployment checklist for shipping Tier 1 (`OPP_04` Tech Retail Radar + `OPP_05` Finance/Wallet CPA) to a 24/7 VN VPS with `/go/{click_code}` click attribution, authenticated `/ops` endpoints, and Law `122/2025/QH15`, `91/2025/QH15`, `75/2025/QH15` compliance.

---

## 1. Provision VN VPS (`AZDIGI`) & Docker Runtime

1. Provision an `AZDIGI` (or equivalent VN low-latency) VPS (`2 vCPU / 4 GB RAM`, Ubuntu 24.04 LTS, >= 40 GB SSD).
2. Install Docker Engine + Docker Compose v2 (`docker compose version`), `git`, `openssl`, and `python3`.
3. Create persistent data directory outside root system partitions if mounted separately (default in [docker-compose.yml](file:///home/quangkhanh/Sale_ecomm/docker-compose.yml): `/home/quangkhanh/Data/dealtruth_vn`):
   ```bash
   mkdir -p /home/quangkhanh/Data/dealtruth_vn/postgres /home/quangkhanh/Data/dealtruth_vn/lake
   ```
4. Clone repository and checkout the release commit on `main`.

---

## 2. Configure Production `.env` (Fail-Closed Guards)

Copy `.env.example` to `.env` and populate every required production secret before starting containers:

```bash
cp .env.example .env
openssl rand -hex 32   # Use output for EXT_INGEST_TOKEN (64 hex chars)
```

Verify the following values in `.env`:

- `APP_ENV=production`
- `ALLOW_DEMO_SEED=false` (blocks `POST /api/v1/research/seed-demo` with HTTP `403` per Law `75/2025/QH15`)
- `EXT_INGEST_TOKEN=<64-hex-char random secret>` (app refuses startup if left as `dev-local-ingest-token` or `< 16` chars)
- `POSTGRES_PASSWORD=<strong random password>` and matching `DATABASE_URL=postgresql+psycopg://dealtruth:<password>@postgres:5432/dealtruth`
- `PUBLIC_BASE_URL=https://<fixed-domain>` (e.g. `https://dealtruth.vn`; never `trycloudflare.com`, `localhost`, or `127.0.0.1`)
- `CORS_ALLOWED_ORIGINS=https://<fixed-domain>`
- `ACCESSTRADE_API_KEY=<live key>`
- `ACCESSTRADE_PUB_ID=<live pub id>`
- `TELEGRAM_BOT_TOKEN=<live bot token>`
- `TELEGRAM_CHAT_ID=@affconsole`
- `CLOUDFLARE_TUNNEL_TOKEN=<named tunnel token>`

> Note: [docker-compose.yml](file:///home/quangkhanh/Sale_ecomm/docker-compose.yml) forwards `APP_ENV`, `ALLOW_DEMO_SEED`, `EXT_INGEST_TOKEN`, and `PUBLIC_BASE_URL` directly from `.env` into both `api` and `worker` via `${...}` interpolation (no manual `docker-compose.override.yml` is required).

---

## 3. Attach Cloudflare Named Tunnel (`fixed PUBLIC_BASE_URL`)

1. In Cloudflare Zero Trust -> Networks -> Tunnels, create a Named Tunnel (e.g. `dealtruth-vn-prod`).
2. Route DNS to your fixed domain pointing to local Nginx ingress `http://127.0.0.1:5173`:
   ```bash
   cloudflared tunnel route dns dealtruth-vn-prod <fixed-domain>
   ```
3. Set `CLOUDFLARE_TUNNEL_TOKEN` in `.env` and bring up the full stack including the `tunnel` profile:
   ```bash
   docker compose --profile tunnel up -d --build
   docker compose ps
   ```

---

## 4. Production Smoke Checks (Run Before Posting Any Links)

Set helper variables in your shell (`export BASE="https://<fixed-domain>"`, `export TOKEN="<EXT_INGEST_TOKEN>"`):

1. **Health check (`200`):**
   ```bash
   curl -fsS "$BASE/health"
   # Expect: {"status":"ok","db":"connected"}
   ```
2. **Ops endpoint auth lock (`401` anonymous, `200` with Bearer):**
   ```bash
   test "$(curl -s -o /dev/null -w '%{http_code}' "$BASE/api/v1/affiliate/summary")" = "401"
   curl -fsS -H "Authorization: Bearer $TOKEN" "$BASE/api/v1/affiliate/summary" | head -c 300
   ```
3. **Demo seed lockout (`403` in production):**
   ```bash
   test "$(curl -s -o /dev/null -w '%{http_code}' -X POST -H "Authorization: Bearer $TOKEN" "$BASE/api/v1/research/seed-demo")" = "403"
   ```
4. **Approved-only voucher gating (zero unapproved Shopee/Tiki leakage):**
   ```bash
   curl -fsS "$BASE/api/v1/vouchers" | python3 -c "import sys, json; d=json.load(sys.stdin); print(d['by_platform']); assert 'shopee' not in d['by_platform'] and 'tiki' not in d['by_platform']"
   ```
5. **Sync AccessTrade campaigns & seed `OPP_04` CellphoneS + `FPTShop`/`TGDĐ` peer listings:**
   ```bash
   curl -fsS -X POST -H "Authorization: Bearer $TOKEN" "$BASE/api/v1/affiliate/sync-campaigns"
   curl -fsS -X POST -H "Authorization: Bearer $TOKEN" "$BASE/api/v1/affiliate/seed-opp04-tech"
   ```
   Confirm `attempted` includes all `8` CellphoneS + `8` peer listings (`peer_count >= 1` visible for matched SKUs in `GET /api/v1/watchlist`).
6. **Verify `/go/{click_code}` redirect & counter increment (`302` + `click_count`):**
   - Pick a `click_code` from `GET /api/v1/watchlist` (`affiliate_url` returns `https://<fixed-domain>/go/<click_code>` when `PUBLIC_BASE_URL` is configured, or `/go/<click_code>` when unset).
   - Request with a real browser User-Agent (`Mozilla/5.0 ...`) and verify HTTP `302` Location points to `go.isclix.com` / `shorten.asia` and `total_clicks` in `GET /api/v1/affiliate/summary` increments by `1`.
7. **Legal & `?sim=1` production checks:**
   - `GET "$BASE/chinh-sach"` includes `122/2025/QH15`, `91/2025/QH15`, `75/2025/QH15`.
   - `GET "$BASE/?sim=1"` in browser renders no simulated 90-day overlay.

---

## 5. Rewrite Phase B Telegram Deal Pack to Fixed `/go/` Links

> **Important (`affiliate_clicks` DB requirement):** `exports/phase_b/exp_tg_tech_d14_links.json` contains legacy 9-char `click_code`s exported from the local dev database. On a fresh VPS database, those `click_code` rows will **not** exist yet (every `/go/<legacy_code>` would return `404`). Before running `scripts/rewrite_phase_b_links.py`, either:
> 1. Restore/migrate the `affiliate_clicks` rows from your local Postgres backup into the VPS Postgres `affiliate_clicks` table, **or**
> 2. Re-export fresh tracked links via `POST /api/v1/affiliate/convert` against the live VPS API so the `click_code`s exist in the VPS database before rewriting.

Dry-run first, then generate `exports/phase_b/task6a_telegram_deal_pack_tracked.md` using [rewrite_phase_b_links.py](file:///home/quangkhanh/Sale_ecomm/scripts/rewrite_phase_b_links.py):

```bash
python3 scripts/rewrite_phase_b_links.py --base-url "https://<fixed-domain>" --dry-run
python3 scripts/rewrite_phase_b_links.py --base-url "https://<fixed-domain>"
```

Confirm output reports `replaced=13 remaining_raw=0` (zero `shorten.asia` or `go.isclix.com` raw links remaining), and smoke-test a rewritten link on the live VPS before posting (expect HTTP `302`, never `404`):

```bash
curl -I -A "Mozilla/5.0" "https://<fixed-domain>/go/<code_sample>"
```

---

## 6. Day-1 Business & Channel Verification

1. **AccessTrade Publisher Dashboard Payout Audit:**
   - Verify active commission rate, cookie window, and validation/rejection rules for:
     - `cellphones_cps` (CellphoneS `OPP_04`)
     - `shopeepay_cpr` (Ví ShopeePay `OPP_05`)
     - `beapp_ios` & `beapp_android` (Be `OPP_05`)
     - `mbbank_cpa_android` (MB Bank `OPP_05`)
2. **Telegram `@affconsole` Cleanup & Pin:**
   - Rename channel from `"AccessTrade"` to `"DealTruth Tech — Soi Giá Công Nghệ Thật"`.
   - Update channel bio and pin the intro message from [task6a_telegram_deal_pack.md](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/task6a_telegram_deal_pack.md) (`Phần 0`), including affiliate disclosure (`Liên kết có gắn tiếp thị liên kết`) and `@affconsole_bot` instructions (`/congnghe`, `/tragop`).
   - Publish initial 3 tech posts from `exports/phase_b/task6a_telegram_deal_pack_tracked.md` with matching PNG cards from `exports/phase_b/cards/`.
