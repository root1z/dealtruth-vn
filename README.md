# DealTruth VN — E-Commerce Price Intelligence & Fake-Discount Audit Platform

A full-stack **Data Engineering & Price Intelligence Platform** built for Vietnamese e-commerce marketplaces (**Tiki, Shopee, Lazada, TikTok Shop**) and national retail chains (**CellphoneS, FPT Shop, Thế Giới Di Động**).

DealTruth VN continuously ingests public retail pricing, compresses observations into temporal intervals, separates **3 distinct price layers**, detects **5 common fake-discount traps (`T1–T5`)**, and surfaces verified cross-retailer comparisons via a FastAPI + SSR backend, React/TypeScript web app, and Telegram Bot.

---

## System Architecture

```mermaid
flowchart LR
    subgraph Ingestion["24/7 Crawl & Ingestion Pipeline"]
        SCH["APScheduler Worker"] --> FQ["PostgresCrawlQueue<br/>(SKIP LOCKED + Lease Reaper)"]
        FQ --> RUN["Async Crawl Runner<br/>(Token Bucket + Circuit Breaker)"]
        RUN --> ADP["HTTP-First Adapters<br/>(CellphoneS / FPT / TGDĐ / Tiki)"]
        ADP --> CON["CrawlSnapshotContract<br/>(Schema + Anti-PII Guard)"]
    end

    subgraph Storage["Medallion Storage Layer"]
        CON --> BRZ["Bronze Layer<br/>(Parquet Archive + Daily Compaction)"]
        CON --> SLV["Silver Layer<br/>(PostgreSQL 16 price_intervals)"]
        CON --> DLQ["Dead-Letter Queue<br/>(ingest_dead_letters + Drift Detector)"]
        SLV --> ENG["3-Layer Pricing Engine<br/>(Dual-Anchor Baseline + Traps T1-T5)"]
        ENG --> GLD["Gold Serving Layer<br/>(sku_deal_snapshots)"]
    end

    subgraph Delivery["Serving & Distribution"]
        GLD --> API["FastAPI Async API & SSR<br/>(/api/v1/*, /go/{code}, /cong-cu, /deal/{id})"]
        API --> WEB["React 18 + TS + Vite<br/>(Compare Board + /ops Console)"]
        API --> BOT["Telegram Bot & Channel<br/>(/congnghe, /tragop, /tim, /start)"]
    end
```

---

## Engineering Highlights

### 1. Resilient Crawl & Data Platform (`apps/api/src/dealtruth/platform/`)
- **Transactional Job Queue (`queue.py`):** PostgreSQL-backed crawl frontier using `FOR UPDATE SKIP LOCKED`, priority scoring, exponential backoff retries, and automated lease reaping (`_lease_reaper_job`).
- **Polite Protection & Drift Detection (`protection.py`, `drift_detector.py`):** Per-domain token-bucket rate limiting, automatic circuit breakers (`closed` / `open` / `half_open`), and 24-hour parser health monitoring with zero-price / schema-drift alerts.
- **Temporal Compression & Bronze/Gold Storage (`bronze_archiver.py`, `db/repository.py`):** Compresses identical consecutive price ticks into `[valid_from, valid_to]` intervals in PostgreSQL 16, archives immutable Bronze Parquet snapshots with daily compaction, and materializes Gold `sku_deal_snapshots` for low-latency reads.
- **Verified Live Reliability:** Observed `1,326/1,326` successful crawl runs (`0.0%` parse error, `0` WAF blocks, all 4 domain circuits `closed`) across `CellphoneS`, `FPT Shop`, `Thế Giới Di Động`, and `Tiki`.

### 2. Quantitative 3-Layer Pricing & 5-Trap Audit Engine (`apps/api/src/dealtruth/engine/`)
- **3-Layer Price Separation:** Separates (1) displayed selling price, (2) public effective price (after universally claimable vouchers), and (3) conditional promotional price (credit-card cashback, trade-in subsidies, member tiers).
- **Dual-Anchor Baseline & Traps `T1–T5`:** Computes 30-day / 90-day time-weighted mode/median normal prices and flags:
  - `T1`: Pre-sale pump-and-drop inflation
  - `T2`: Inflated MSRP strike-through anchor
  - `T3`: Conditional promo price masking
  - `T4`: Cross-retailer overpricing against canonical peers
  - `T5`: Pack-size / unit shrinkflation
- **Payment-Math Optimizer (`opp04_05.py`):** Quantifies net cash outlay across VietQR/e-wallet discounts, cashback credit cards, and 0%-interest installment plans carrying hidden conversion fees.

### 3. Security, Attribution & Compliance-by-Design
- **Deterministic `/go/{click_code}` Attribution (`adapters/affiliate.py`, `db/repository.py`):** Batch-upserts idempotent 12-character SHA-256 `click_code` records (`on_conflict_do_nothing`, zero write amplification on `GET` endpoints) with tracking-mode precedence protection and IP/UA bot deduplication (`api/tracking.py`).
- **Fail-Closed Production Guards (`config.py`, `api/app.py`, `api/routes.py`):** Enforces Bearer token auth (`hmac.compare_digest`) on all ops/research endpoints, refuses production startup (`APP_ENV=production`) with weak/default `EXT_INGEST_TOKEN`, blocks `/api/v1/research/seed-demo` (`403`) and Vite `?sim=1` overlays in production builds.
- **Zero-Shopper-PII Ingestion Contract (`platform/contracts.py`):** Recursively rejects sensitive keys (`cookie`, `authorization`, `token`, `raw_ip`, `email`, `phone`, `cccd`, `chat_id`, `zalo_id`, `bank_account`) at ingestion boundaries.

### 4. Full-Stack Delivery & Automated Verification
- **Frontend (`apps/web/`):** React 18, TypeScript, Vite 6, ECharts step-price charts, multi-platform side-by-side Compare Board, shortlink URL resolver, and authenticated `/ops` management console served behind Nginx with `/api` and `/go` proxying.
- **Automated Test Suite (`tests/`):** **`180` automated tests** (`pytest` unit + FastAPI integration + live ephemeral Docker PostgreSQL 16 E2E suite in `tests/integration/test_platform_pg_qc_e2e.py`), `ruff` linting, and strict `tsc --noEmit && vite build`.

---

## Tech Stack

| Layer | Technologies |
|---|---|
| **Backend & Worker** | Python 3.12, FastAPI, SQLAlchemy 2.x (Async), Pydantic v2, APScheduler, httpx, BeautifulSoup4 |
| **Storage & Data Lake** | PostgreSQL 16 (production / Docker), SQLite `aiosqlite` (local tests), PyArrow / Parquet (Bronze lake) |
| **Frontend** | React 18, TypeScript, Vite 6, ECharts, Lucide Icons, Nginx 1.27 |
| **Messaging & Ops** | Telegram Bot API (long-polling + inline keyboards + Pillow image cards), Docker Compose |
| **Quality & Testing** | pytest, pytest-asyncio, Ruff, TypeScript strict check (`tsc --noEmit`) |

---

## Repository Structure

```text
.
├── apps/
│   ├── api/src/dealtruth/
│   │   ├── adapters/       # Retail & marketplace HTTP adapters, URL resolver, affiliate helpers
│   │   ├── api/            # FastAPI routes, SSR pages (/cong-cu, /deal/{id}, /chinh-sach), auth & tracking
│   │   ├── db/             # SQLAlchemy async schema & repository (PostgreSQL 16 / SQLite)
│   │   ├── engine/         # 3-layer pricing breakdown, Dual-Anchor baseline, 5-trap detector
│   │   ├── notifier/       # Telegram bot handlers, channel formatters, PNG card renderer
│   │   ├── platform/       # Crawl frontier queue, rate limiter, circuit breaker, drift detector, Parquet archiver
│   │   └── worker/         # 24/7 APScheduler worker & Telegram long-polling loop
│   ├── web/                # React 18 + TypeScript + Vite SPA (Shopper Preview, Compare Board, /ops)
│   └── extension/          # Internal Chrome MV3 extension prototype (unpacked dev only)
├── docs/                   # Methodology, architecture plans, VPS launch runbook, business strategy & SOP
├── research/               # Benchmark datasets, evaluation scripts, Vietnam e-commerce market dossier
├── scripts/                # Operational utilities (e.g., Phase B /go/ link rewriter)
├── tests/                  # 180 unit, integration, and Docker PostgreSQL 16 E2E tests
└── docker-compose.yml      # Full 4-service stack (postgres, api, worker, web)
```

---

## Quick Start

### 1. Local Development & Testing

```bash
# Install Python dependencies
uv sync --group dev

# Run unit + integration tests (SQLite, no Docker required)
PYTHONPATH=apps/api/src .venv/bin/pytest -q -m "not postgres"

# Run full suite including live Docker PostgreSQL 16 E2E (180 tests)
PYTHONPATH=apps/api/src .venv/bin/pytest -q

# Lint Python & type-check/build Frontend
.venv/bin/ruff check apps/api/src tests/ scripts/
npm --prefix apps/web ci && npm --prefix apps/web run build
```

### 2. Run Locally Without Docker

```bash
cp .env.example .env

# Start FastAPI backend (port 8000, defaults to local SQLite)
uv run uvicorn dealtruth.api.app:create_app --factory --reload --port 8000

# Start React/Vite frontend (port 5173, proxies /api, /go, /health)
npm --prefix apps/web run dev
```

### 3. Full Stack with Docker Compose

```bash
cp .env.example .env
# Configure POSTGRES_PASSWORD, EXT_INGEST_TOKEN, APP_ENV, and optional integration keys
docker compose up -d --build
```

- Web UI & Compare Board: `http://127.0.0.1:5173/`
- Ops Console: `http://127.0.0.1:5173/ops`
- SSR Tools & Policy Pages: `http://127.0.0.1:5173/cong-cu`, `http://127.0.0.1:5173/chinh-sach`
- API Health: `http://127.0.0.1:5173/health`

---

## Documentation

- **Pricing Engine & Methodology:** [docs/research_methodology.md](docs/research_methodology.md)
- **Production VPS Deployment Runbook:** [docs/tier1_vps_launch_runbook.md](docs/tier1_vps_launch_runbook.md)
- **System Audit & Live Operations Report:** [exports/phase_b/day2_ops_audit_report.md](exports/phase_b/day2_ops_audit_report.md)
- **Business Strategy & Technical Keep/Kill Audit:** [docs/dealtruth_vn_3tier_business_strategy.md](docs/dealtruth_vn_3tier_business_strategy.md), [docs/keep_kill_pivot_audit.md](docs/keep_kill_pivot_audit.md)
