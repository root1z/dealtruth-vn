# DealTruth VN E-Commerce Crawl & Data Platform (Phase 1 MVP) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Nâng cấp DealTruth VN từ vòng lặp crawl tuần tự ~49 listings thành Data Platform 5 lớp tuân thủ pháp lý, chịu tải `2,000–10,000` SKUs trên single-VPS Docker (`<= 2.56 GB RAM / 4.00 vCPU`) với hàng đợi lease phân tầng, bảo vệ theo domain, liên kết canonical SKU chống gộp sai, kho Bronze Parquet tự nén và cảnh báo parser drift.

**Architecture:** Tách toàn bộ hạ tầng dữ liệu mới vào gói `apps/api/src/dealtruth/platform/` (không phá vỡ hợp đồng của `adapters/`, `engine/baseline.py`, `engine/detector.py`). Phase 1 dùng PostgreSQL 16 làm hàng đợi lease (`crawl_jobs` với `FOR UPDATE SKIP LOCKED`), tầng Silver khóa hàng nguyên tử (`price_intervals`), và tầng Gold vật hóa (`sku_deal_snapshots`) phục vụ `/api/v1/watchlist`; song song lưu bản gốc bất biến sang Bronze Parquet ZSTD tại `${DATA_DIR:-/home/quangkhanh/Data/dealtruth_vn}/lake` và nén hằng ngày bằng DuckDB/PyArrow.

**Tech Stack:** Python `>=3.12`, FastAPI `>=0.115.0`, SQLAlchemy `[asyncio]>=2.0.36`, `psycopg[binary]>=3.2.3`, Alembic `>=1.14.0`, Pydantic `>=2.9.0`, `httpx>=0.27.2`, APScheduler `>=3.10.4,<4.0`, `pyarrow>=18.0.0`, `duckdb>=1.1.0`, PostgreSQL 16, Docker Compose, pytest (`uv run pytest`).

**Spec:** `docs/superpowers/specs/2026-12-11-ecommerce-crawl-data-platform-spec.md` ([2026-12-11-ecommerce-crawl-data-platform-spec.md](file:///home/quangkhanh/Sale_ecomm/docs/superpowers/specs/2026-12-11-ecommerce-crawl-data-platform-spec.md))

## Global Constraints

- **Phiên bản tối thiểu:** Python `>=3.12`, FastAPI `>=0.115.0`, SQLAlchemy `[asyncio]>=2.0.36`, `psycopg[binary]>=3.2.3`, Alembic `>=1.14.0`, Pydantic `>=2.9.0`, `httpx>=0.27.2`, APScheduler `>=3.10.4,<4.0`, `pyarrow>=18.0.0`, `duckdb>=1.1.0`.
- **Giới hạn tài nguyên Docker Phase 1:** `postgres` (`1024m` / `1.50` CPU), `api` (`512m` / `1.00` CPU), `worker` (`768m` / `1.00` CPU), `web` (`128m` / `0.25` CPU), `tunnel` (`128m` / `0.25` CPU) — tổng `<= 2.56 GB RAM / 4.00 vCPU`.
- **Thư mục lưu trữ bền vững:** Mọi dữ liệu PostgreSQL và Parquet Lake nằm dưới `${DATA_DIR:-/home/quangkhanh/Data/dealtruth_vn}/` (`postgres/` và `lake/` mount thành `/data/lake`); tuyệt đối không lưu dữ liệu lake trong repo hoặc `/tmp`.
- **Cấm `SELECT *`:** Mọi câu lệnh SQL / SQLAlchemy mới hoặc chỉnh sửa phải chỉ định tường minh danh sách cột (`select(Col1, Col2, ...)`).
- **Thời gian & Idempotency:** Mọi timestamp lưu UTC `TIMESTAMPTZ` (`Asia/Ho_Chi_Minh` chỉ dùng qua `dealtruth.vn_sale_calendar`). Ghi dữ liệu idempotent bằng `uq_crawl_jobs_active_dedupe`, khóa hàng `record_observation_interval`, SHA-256 `event_id` và hoán đổi nguyên tử `*.tmp` + `os.replace()`.
- **Tuân thủ Anti-Bot tuyệt đối:** Zero CAPTCHA solving, zero WAF/anti-bot bypass, zero stealth/TLS spoofing, zero residential proxy evasion. `shopee`, `lazada`, `tiktok_shop` chỉ lấy qua official affiliate APIs và Chrome Extension do người dùng kích hoạt.
- **Bảo mật & Không PII:** Không ghi cookie, Bearer token hoặc raw IP vào `raw_metadata`, `ingest_dead_letters`, hay Parquet; mọi endpoint `/api/v1/platform/*` bắt buộc dùng `Depends(require_ingest_token)`.
- **Migration cộng thêm (Additive-Only):** Chỉ thêm bảng/cột/index qua Alembic (`apps/api/alembic/versions/0001_data_platform_v1.py`, tái sử dụng `apps/api/alembic.ini` & `apps/api/alembic/env.py` có sẵn) và giữ tương thích SQLite trong `init_db()`; bảo toàn toàn bộ test suite hiện có (`uv run pytest`).

## Review Focus

1. **Đợt nổ ngày đôi (Double-Day burst) + hết hạn lease / hai worker giành cùng job:** Đẩy lặp cùng `(listing_id, window_bucket)` phải khử trùng qua `dedupe_key` (`enqueue_batch` chèn `0` bản sao); khi worker chết trước `ack()`, `reap_expired_leases()` phải thu hồi job quá `leased_until`, tăng `attempt_count` kèm backoff, chuyển `dead_letter` khi `attempt_count >= max_attempts`, và không bao giờ cho 2 worker claim trùng 1 job. Pinned in **Task 1** (`test_double_day_burst_dedupe_and_lease_expiry_requeue`).
2. **Bão WAF ngắt mạch domain lỗi nhưng không làm đói domain khỏe:** `3` phản hồi `WAF_BLOCKED` liên tiếp (hoặc `>= 30%` WAF với `>= 5` mẫu) trên `thegioididong.com` phải chuyển mạch sang `OPEN` với cooldown lũy tiến (`15m -> 30m -> 60m -> 240m`), chuyển listing dính `>= 2` WAF sang `needs_extension_capture`, và loại `thegioididong.com` khỏi `claim_batch()` trong khi `tiki.vn` và `cellphones.com.vn` vẫn chạy bình thường; hết cooldown chuyển `HALF_OPEN` cho phép đúng `1` probe. Pinned in **Task 2** (`test_waf_storm_isolates_domain_without_starving_healthy_domains`).
3. **Trôi cấu trúc DOM/JSON-LD trả về giá `0` hoặc lệch trường:** Khi adapter/payload trả `selling_price_vnd == 0`, giá âm, thiếu `title`, hoặc URL lệch sàn, `CrawlSnapshotContract` phải chặn trước `record_observation_interval()`, ghi `ingest_dead_letters` với `error_code="SCHEMA_DRIFT_ZERO_PRICE"` (hoặc `"CONTRACT_VALIDATION_ERROR"`), tăng `parser_health_metrics.zero_price_count`, và phát `ParserDriftAlert` mức `CRITICAL` khi `zero_price_rate >= 0.10` hoặc `parse_error_rate >= 0.15` (`requests_total >= 10`) kèm cooldown 60 phút. Pinned in **Task 2** (`test_zero_price_schema_drift_quarantines_to_dlq_without_corrupting_intervals`) & **Task 5** (`test_parser_drift_alerts_on_zero_price_spike_with_cooldown`).
4. **Gộp nhầm Canonical SKU giữa biến thể Pro/thường, dung lượng, thế hệ hoặc phụ kiện:** `score_canonical_match()` phải hard-veto (`match_score == 0.0`, có `veto_reason`) cho `iPhone 16 128GB` vs `iPhone 16 Pro 128GB`, `128GB` vs `256GB`, `Sony WH-1000XM4` vs `WH-1000XM5`, và `Ốp lưng iPhone 16 Pro` vs `iPhone 16 Pro`, đồng thời tự duyệt (`>= 0.90`) SKU giống nhau xuyên shop và đưa vùng `0.72..0.90` vào `pending_review` với quyết định thủ công sticky. Pinned in **Task 4** (`test_hard_veto_blocks_pro_storage_gen_and_accessory_false_merges`).
5. **Sự cố crash giữa chừng khi nén Bronze Parquet & khôi phục tệp `.tmp` mồ côi:** Nếu compaction ngắt giữa chừng để lại `compacted-<dt>.parquet.tmp` hỏng, toàn bộ `part-*.parquet` gốc phải còn nguyên vẹn; lần chạy lại `compact_partition_date()` phải dọn `*.tmp`, khử trùng chặt theo `event_id`, kiểm tra footer + `num_rows > 0` trước `os.replace()`, chỉ xóa `part-*.parquet` sau khi swap thành công và idempotent nếu chạy lại lần nữa. Pinned in **Task 5** (`test_compaction_recovers_from_crash_tmp_and_preserves_parts_until_swap`).

---

## File Structure (Phase 1 MVP)

| Action | File | Responsibility |
|---|---|---|
| Modify | `apps/api/src/dealtruth/db/schema.py` | Thêm cột cộng thêm cho 4 bảng cũ và 6 ORM model mới (`CrawlJob`, `CrawlRun`, `DomainCircuitState`, `ParserHealthMetric`, `EntityMatchCandidate`, `SkuDealSnapshot`). |
| Modify | `apps/api/src/dealtruth/db/session.py` | Cấu hình `pool_recycle`, `statement_timeout` trên PostgreSQL và đồng bộ helper additive SQLite/PG trong `init_db()`. |
| Modify | `apps/api/src/dealtruth/db/repository.py` | Thêm `normalize_domain_host()`, tự động điền `domain_host` trong `upsert_listing_and_sku()`, thêm khóa hàng PG `FOR UPDATE` trong `record_observation_interval()`, mở rộng `record_dead_letter()` với `error_code`/`job_id`, thêm `upsert_sku_deal_snapshot()`. |
| Modify | `apps/api/src/dealtruth/config.py` | Thêm cấu hình `lake_root_dir`, `telegram_ops_chat_id`, `worker_global_max_concurrency`, `crawl_job_lease_sec`, `bronze_flush_rows`, `bronze_flush_interval_sec`, `db_pool_recycle_sec`, `db_statement_timeout_ms`. |
| Create | `apps/api/alembic/versions/0001_data_platform_v1.py` | Revision Alembic PostgreSQL 16 additive-only (tái sử dụng `apps/api/alembic.ini` & `apps/api/alembic/env.py` sẵn có: `pg_trgm`, GIN, BRIN, partial unique index, 6 bảng mới). |
| Create | `apps/api/src/dealtruth/platform/__init__.py` | Khởi tạo gói nền tảng dữ liệu. |
| Create | `apps/api/src/dealtruth/platform/queue.py` | `JobQueueBackend` Protocol và `PostgresCrawlQueue` (`enqueue_batch`, `claim_batch`, `ack`, `nack`, `reap_expired_leases`). |
| Create | `apps/api/src/dealtruth/platform/contracts.py` | `CrawlSnapshotContract`, `compute_event_id`, bộ chuyển đổi từ Adapter và Extension ingest kèm kiểm duyệt nghiêm ngặt. |
| Create | `apps/api/src/dealtruth/platform/rate_limiter.py` | `DomainPolicy`, `DEFAULT_DOMAIN_POLICIES`, `AsyncDomainRateLimiter` (Semaphore + Token Bucket theo domain). |
| Create | `apps/api/src/dealtruth/platform/circuit_breaker.py` | `CircuitState`, `DomainCircuitBreaker` 3 trạng thái bền vững trên `domain_circuit_states`. |
| Create | `apps/api/src/dealtruth/platform/runner.py` | `AsyncCrawlRunner` dùng chung `httpx.AsyncClient`, thực thi song song có giới hạn, ghi Silver + Gold + gọi hook Bronze/Metrics. |
| Create | `apps/api/src/dealtruth/platform/frontier.py` | `CrawlTier`, phân tầng Hot/Warm/Cold, `enqueue_due_listings`, và `DiscoveryFeeder` (Sitemap tuân thủ `robots.txt`, Tiki Search, Shopee GraphQL). |
| Create | `apps/api/src/dealtruth/platform/extension_trust.py` | `TrustEvaluation` và `evaluate_extension_snapshot` (trọng số `source_confidence`, kiểm tra domain/timestamp/nhảy giá bất thường). |
| Modify | `apps/api/src/dealtruth/worker/scheduler.py` | Nối `frontier_enqueue`, `crawl_runner_batch`, `lease_reaper`, `bronze_daily_compaction`, `parser_drift_check` vào `configure_scheduler()` giữ nguyên tương thích ngược. |
| Modify | `apps/api/src/dealtruth/api/routes.py` | Tích hợp trust guard vào `ingest_snapshot`, tối ưu 1-query + lease cho `extension_pending_sync`, đọc Gold `sku_deal_snapshots` trong `list_watchlist`. |
| Create | `apps/api/src/dealtruth/platform/entity_resolution.py` | Trích xuất `ProductSignature`, blocking, hard-veto, chấm điểm `score_canonical_match`, `resolve_listing_canonical` và `apply_match_decision`. |
| Create | `apps/api/src/dealtruth/api/platform_routes.py` | Ops API (`/api/v1/platform/health`, `/entity-matches`, `/circuits/{domain_host}/reset`, `/compaction/run`) bảo vệ bằng `require_ingest_token`. |
| Modify | `apps/api/src/dealtruth/api/app.py` | Gắn `platform_router` vào `create_app()`. |
| Create | `apps/api/src/dealtruth/platform/bronze_archiver.py` | `BronzeSnapshotArchiver` (ghi đệm ZSTD Parquet nguyên tử + nén hằng ngày bằng DuckDB/PyArrow khôi phục an toàn sau crash). |
| Create | `apps/api/src/dealtruth/platform/drift_detector.py` | `record_parse_metrics`, `evaluate_parser_drift`, `dispatch_ops_alerts` (Telegram Ops + cooldown 60 phút + kiểm tra disk >80%). |
| Modify | `pyproject.toml`, `docker-compose.yml` | Thêm `pyarrow>=18.0.0`, `duckdb>=1.1.0`; cập nhật RAM/CPU Phase 1 (`2.56 GB / 4.00 vCPU`) và mount `/home/quangkhanh/Data/dealtruth_vn/lake:/data/lake`. |
| Create | `tests/unit/test_crawl_queue.py`, `tests/integration/test_platform_schema_migration.py`, `tests/unit/test_contracts_and_protection.py`, `tests/integration/test_async_crawl_runner.py`, `tests/unit/test_frontier_and_trust.py`, `tests/integration/test_extension_trust_and_frontier.py`, `tests/unit/test_entity_resolution.py`, `tests/integration/test_platform_ops_api.py`, `tests/unit/test_bronze_compaction.py`, `tests/unit/test_drift_detector.py`, `tests/integration/test_platform_e2e_pipeline.py` | Bộ kiểm thử TDD đơn vị và tích hợp khóa chặt toàn bộ 5 Review Focus và SLO. |

---

### Task 1: Additive Data Platform Schema, Alembic Migration, `PostgresCrawlQueue` & Atomic Interval/Gold Writes

**Files:**
- Modify: `apps/api/src/dealtruth/db/schema.py:31-155, 236`
- Modify: `apps/api/src/dealtruth/db/session.py:20-84`
- Modify: `apps/api/src/dealtruth/db/repository.py:86-336`
- Modify: `apps/api/src/dealtruth/config.py:9-62`
- Create: `apps/api/alembic/versions/0001_data_platform_v1.py` (tái sử dụng `apps/api/alembic.ini` và `apps/api/alembic/env.py` có sẵn)
- Create: `apps/api/src/dealtruth/platform/__init__.py`
- Create: `apps/api/src/dealtruth/platform/queue.py`
- Test: `tests/unit/test_crawl_queue.py`
- Test: `tests/integration/test_platform_schema_migration.py`

**Interfaces:**
- Consumes: `Base`, `CanonicalProduct`, `TrackedListing`, `TrackedSku`, `PriceInterval`, `IngestDeadLetter` (`dealtruth.db.schema`), `DealAnalysisResult`, `PriceObservation` (`dealtruth.engine.models`), `create_db_engine`, `create_session_factory`, `init_db` (`dealtruth.db.session`), `_ensure_utc` (`dealtruth.db.repository`)
- Produces:
  - In `dealtruth.db.schema`: ORM models `CrawlJob`, `CrawlRun`, `DomainCircuitState`, `ParserHealthMetric`, `EntityMatchCandidate`, `SkuDealSnapshot` + additive columns on `CanonicalProduct`, `TrackedListing`, `IngestDeadLetter` and indexes on `PriceInterval`
  - In `dealtruth.config.Settings`: `lake_root_dir: str = "/data/lake"`, `telegram_ops_chat_id: str = ""`, `worker_global_max_concurrency: int = 8`, `crawl_job_lease_sec: int = 120`, `bronze_flush_rows: int = 500`, `bronze_flush_interval_sec: int = 300`, `db_pool_recycle_sec: int = 1800`, `db_statement_timeout_ms: int = 15_000`
  - In `dealtruth.db.session`:
    - `create_db_engine(database_url: str, *, pool_recycle_sec: int | None = None, statement_timeout_ms: int | None = None) -> AsyncEngine` (mặc định đọc từ `get_settings()` cho PostgreSQL, giữ tương thích ngược với mọi caller 1 tham số `create_db_engine(url)`)
  - In `dealtruth.db.repository`:
    - `normalize_domain_host(url: str) -> str` (tách hostname qua `urlparse`, lowercase, bỏ dấu chấm cuối và tiền tố `www.`)
    - `upsert_listing_and_sku(...)` (tự động điền `tracked_listings.domain_host = normalize_domain_host(url)`)
    - `record_observation_interval(session: AsyncSession, sku_id: int, obs: PriceObservation) -> int` (row-locked on PostgreSQL via `SELECT id FROM tracked_skus WHERE id = :sku_id FOR UPDATE`)
    - `record_dead_letter(session: AsyncSession, source: str, platform: str, error_reason: str, raw_payload: str, *, error_code: str = "UNKNOWN", schema_version: str = "1.0", job_id: int | None = None) -> None`
    - `upsert_sku_deal_snapshot(session: AsyncSession, sku_id: int, analysis: DealAnalysisResult, observed_at: datetime) -> None` (lưu `traps_json = [t.code.value for t in analysis.traps]` khớp `list[str]` của `TrapCode`)
  - In `dealtruth.platform.queue`:
    - `class CrawlJobSpec(BaseModel)` (`job_type`, `dedupe_key`, `listing_id`, `platform`, `domain_host`, `target_url`, `crawl_tier`, `priority`, `scheduled_at`, `max_attempts=3`, `payload_json={}`)
    - `class ClaimedJob(BaseModel)` (`id`, `job_type`, `listing_id`, `platform`, `domain_host`, `target_url`, `crawl_tier`, `attempt_count`, `max_attempts`, `payload_json`)
    - `class JobQueueBackend(Protocol)` & `class PostgresCrawlQueue`:
      - `async def enqueue_batch(self, session: AsyncSession, jobs: Sequence[CrawlJobSpec]) -> int`
      - `async def claim_batch(self, session: AsyncSession, worker_id: str, batch_size: int, lease_sec: int, exclude_domains: set[str] | None = None, half_open_domains: set[str] | None = None, *, now_utc: datetime | None = None) -> list[ClaimedJob]`
      - `async def ack(self, session: AsyncSession, job_id: int) -> None`
      - `async def nack(self, session: AsyncSession, job_id: int, error_code: str, retry_after_sec: int | None = None, *, now_utc: datetime | None = None) -> str`
      - `async def reap_expired_leases(self, session: AsyncSession, now_utc: datetime | None = None) -> dict[str, int]`

- [ ] **Step 1: Write failing queue & schema tests (`tests/unit/test_crawl_queue.py` and `tests/integration/test_platform_schema_migration.py`)**

```python
# tests/unit/test_crawl_queue.py
from datetime import UTC, datetime, timedelta
from dealtruth.db.session import create_db_engine, create_session_factory, init_db
from dealtruth.platform.queue import CrawlJobSpec, PostgresCrawlQueue

async def test_double_day_burst_dedupe_and_lease_expiry_requeue(tmp_path) -> None:
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'q.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    q = PostgresCrawlQueue()
    t0 = datetime(2026, 12, 12, 0, 5, tzinfo=UTC)
    spec = CrawlJobSpec(
        job_type="sku_refresh", dedupe_key="sku_refresh:42:202612120005",
        listing_id=None, platform="tiki", domain_host="tiki.vn",
        target_url="https://tiki.vn/p123.html", crawl_tier="hot", priority=10,
        scheduled_at=t0, max_attempts=2,
    )
    async with sf() as s:
        assert await q.enqueue_batch(s, [spec, spec]) == 1
        assert await q.enqueue_batch(s, [spec]) == 0
        w1 = await q.claim_batch(s, "worker-1", batch_size=10, lease_sec=60, now_utc=t0)
        w2 = await q.claim_batch(s, "worker-2", batch_size=10, lease_sec=60, now_utc=t0)
        assert len(w1) == 1 and len(w2) == 0
        reaped1 = await q.reap_expired_leases(s, now_utc=t0 + timedelta(seconds=61))
        assert reaped1 == {"requeued": 1, "dead_lettered": 0}
        # Re-claim after backoff, crash again -> hits max_attempts=2 -> dead_lettered
        reclaimed = await q.claim_batch(s, "worker-2", batch_size=10, lease_sec=60, now_utc=t0 + timedelta(minutes=10))
        assert len(reclaimed) == 1 and reclaimed[0].attempt_count == 1
        reaped2 = await q.reap_expired_leases(s, now_utc=t0 + timedelta(minutes=12))
        assert reaped2 == {"requeued": 0, "dead_lettered": 1}
        await s.commit()
    await engine.dispose()
```

Trong `tests/integration/test_platform_schema_migration.py`, viết thêm 2 test:
- `test_additive_schema_and_gold_snapshot_upsert`: khởi tạo DB qua `init_db()`, xác nhận đủ 6 bảng mới (`crawl_jobs`, `crawl_runs`, `domain_circuit_states`, `parser_health_metrics`, `entity_match_candidates`, `sku_deal_snapshots`) và các cột cộng thêm trên `canonical_products`, `tracked_listings`, `ingest_dead_letters`; gọi `upsert_sku_deal_snapshot()` 2 lần cho cùng `sku_id` và assert bảng chỉ còn đúng 1 dòng với `effective_public_price_vnd` mới nhất và `clean_observed_days` dạng float.
- `test_alembic_migration_script_parses_with_additive_operations`: nạp module `apps/api/alembic/versions/0001_data_platform_v1.py`, kiểm tra tồn tại hàm `upgrade`/`downgrade`, không chứa `drop_table` trên bảng cũ trong `upgrade()`, và tạo đủ 6 bảng + partial unique index `uq_crawl_jobs_active_dedupe`.

- [ ] **Step 2: Run tests to verify failure**

Run: `cd /home/quangkhanh/Sale_ecomm && uv run pytest tests/unit/test_crawl_queue.py tests/integration/test_platform_schema_migration.py -v`
Expected: FAIL với `ModuleNotFoundError: No module named 'dealtruth.platform'`.

- [ ] **Step 3: Implement additive schema, Alembic revision, `Settings`, and repository updates**

1. Trong `apps/api/src/dealtruth/db/schema.py`: thêm chính xác các cột & index cộng thêm ở Spec §3.5 cho `CanonicalProduct`, `TrackedListing`, `PriceInterval`, `IngestDeadLetter` và định nghĩa 6 ORM model (`CrawlJob`, `CrawlRun`, `DomainCircuitState`, `ParserHealthMetric`, `EntityMatchCandidate`, `SkuDealSnapshot`, dùng `BigInteger().with_variant(Integer(), "sqlite")` cho PK `BIGINT` để autoincrement hoạt động sạch trên cả PostgreSQL 16 và SQLite).
2. Trong `apps/api/src/dealtruth/db/session.py`: đặt `pool_recycle=settings.db_pool_recycle_sec` và `connect_args={"options": f"-c statement_timeout={settings.db_statement_timeout_ms}"}` cho PostgreSQL trong `create_db_engine()`; bổ sung `_ensure_data_platform_columns(sync_conn)` trong `init_db()` để DB cũ nâng cấp idempotent mà không mất dữ liệu.
3. Tạo revision `apps/api/alembic/versions/0001_data_platform_v1.py` (tái sử dụng `apps/api/alembic.ini` và `apps/api/alembic/env.py` sẵn có; kích hoạt `CREATE EXTENSION IF NOT EXISTS pg_trgm`, tạo index GIN `ix_canonical_norm_name_trgm`, index `BRIN(valid_from)` trên `price_intervals`, partial unique index `uq_crawl_jobs_active_dedupe`, và toàn bộ cột/bảng additive theo Spec §3.5).
4. Trong `apps/api/src/dealtruth/config.py`: thêm 8 trường cấu hình mới với ràng buộc `Field(ge=..., le=...)`.
5. Trong `apps/api/src/dealtruth/db/repository.py`: thêm `normalize_domain_host(url: str) -> str`, tự động gán `tracked_listings.domain_host = normalize_domain_host(url)` trong `upsert_listing_and_sku()` (`L86-190`), thêm câu khóa hàng `if session.bind and session.bind.dialect.name == "postgresql": await session.execute(select(TrackedSku.id).where(TrackedSku.id == sku_id).with_for_update())` ở đầu `record_observation_interval()`; thêm tham số tùy chọn `error_code`, `schema_version`, `job_id` vào `record_dead_letter()`; triển khai `upsert_sku_deal_snapshot()` lưu `traps_json = [t.code.value for t in analysis.traps]` với explicit column projection.

- [ ] **Step 4: Implement `apps/api/src/dealtruth/platform/__init__.py` and `apps/api/src/dealtruth/platform/queue.py`**

Triển khai `CrawlJobSpec`, `ClaimedJob`, `JobQueueBackend(Protocol)`, và `PostgresCrawlQueue`:
- `enqueue_batch()`: chuẩn hóa `domain_host` qua `normalize_domain_host()`, lọc trùng `dedupe_key` trong batch và đối chiếu các job `status IN ('queued', 'leased')` (dùng `ON CONFLICT DO NOTHING` trên PostgreSQL với partial unique index, và kiểm tra explicit-column select trên SQLite).
- `claim_batch()`: explicit column select `CrawlJob` với `status == 'queued'`, `scheduled_at <= now`, `domain_host.notin_(exclude_domains)`, sắp theo `(priority ASC, scheduled_at ASC)`, gắn `.with_for_update(skip_locked=True)` trên PostgreSQL; với mọi domain thuộc `half_open_domains`, giới hạn chọn **tối đa đúng `1` job** cho mỗi domain đó trong batch; chuẩn hóa mọi so sánh `DateTime(timezone=True)` qua `_ensure_utc()` để tương thích SQLite; cập nhật `status='leased'`, `leased_until = now + lease_sec`, `leased_by = worker_id`.
- `nack()` & `reap_expired_leases()`: tăng `attempt_count`, nếu `attempt_count >= max_attempts` thì đặt `status='dead_letter'` và ghi `record_dead_letter(..., error_code=error_code, job_id=job_id)`, ngược lại đặt `status='queued'` và `scheduled_at = now + min(60 * (2 ** attempt_count), 1800) + jitter`.

- [ ] **Step 5: Verify Task 1 tests and full existing suite pass**

Run: `cd /home/quangkhanh/Sale_ecomm && uv run pytest tests/unit/test_crawl_queue.py tests/integration/test_platform_schema_migration.py tests/integration/test_repository_and_worker.py -v`
Expected: PASS (`0` failures).

- [ ] **Step 6: Commit Task 1**

```bash
git add apps/api/src/dealtruth/db/ apps/api/src/dealtruth/config.py apps/api/src/dealtruth/platform/ apps/api/alembic/versions/0001_data_platform_v1.py tests/unit/test_crawl_queue.py tests/integration/test_platform_schema_migration.py
git commit -m "feat(platform): add additive crawl schema, alembic migration, and PostgresCrawlQueue"
```

---

### Task 2: Unified `CrawlSnapshotContract`, Per-Domain Rate Limiter, 3-State Circuit Breaker & `AsyncCrawlRunner`

**Files:**
- Create: `apps/api/src/dealtruth/platform/contracts.py`
- Create: `apps/api/src/dealtruth/platform/rate_limiter.py`
- Create: `apps/api/src/dealtruth/platform/circuit_breaker.py`
- Create: `apps/api/src/dealtruth/platform/runner.py`
- Test: `tests/unit/test_contracts_and_protection.py`
- Test: `tests/integration/test_async_crawl_runner.py`

**Interfaces:**
- Consumes: Task 1 (`JobQueueBackend`, `ClaimedJob`, `CrawlJobSpec`, `DomainCircuitState`, `TrackedListing`, `normalize_domain_host`, `_ensure_utc`, `record_observation_interval`, `record_dead_letter`, `upsert_sku_deal_snapshot`); existing (`AdapterSkuPayload`, `AdapterFetchResult`, `FetchStatus`, `is_waf_challenge`, `fetch_tiki_product`, `fetch_retail_product`, `RETAIL_HEADERS`, `parse_product_url`, `evaluate_sku_deal`, `SnapshotIngestRequest`)
- Produces:
  - In `dealtruth.platform.contracts`:
    - `class CrawlSnapshotContract(BaseModel)` (fields per Spec §3.3)
    - `compute_event_id(platform: Platform, item_id: str, sku_id: str, observed_at: datetime, source_type: SourceType) -> str`
    - `adapter_sku_to_contract(payload: AdapterSkuPayload, extractor_version: str, http_status: int = 200) -> CrawlSnapshotContract`
    - `ingest_request_to_contract(req: SnapshotIngestRequest, *, source_confidence: float, client_fingerprint_hash: str | None = None, now_utc: datetime | None = None, strict_clock_skew: bool = False) -> CrawlSnapshotContract`
  - In `dealtruth.platform.rate_limiter`:
    - `class DomainPolicy(BaseModel)` (`max_concurrency: int`, `requests_per_min: int`, `min_delay_sec: float`)
    - `DEFAULT_DOMAIN_POLICIES: dict[str, DomainPolicy]`
    - `class AsyncDomainRateLimiter` (`__init__(self, policies: Mapping[str, DomainPolicy] | None = None)`, `async def acquire(self, domain_host: str) -> AsyncIterator[None]`)
  - In `dealtruth.platform.circuit_breaker`:
    - `class CircuitState(StrEnum)` (`CLOSED = "closed"`, `OPEN = "open"`, `HALF_OPEN = "half_open"`)
    - `class DomainCircuitBreaker`:
      - `async def get_domain_gate(self, session: AsyncSession, *, now_utc: datetime | None = None, probe_lease_sec: int = 120) -> tuple[set[str], set[str]]` (trả `(blocked_domains, half_open_probe_domains)`)
      - `async def mark_probe_started(self, session: AsyncSession, domain_host: str, *, now_utc: datetime | None = None) -> None`
      - `async def record_outcome(self, session: AsyncSession, domain_host: str, platform: str, status: FetchStatus, *, now_utc: datetime | None = None) -> CircuitState`
      - `async def reset_to_half_open(self, session: AsyncSession, domain_host: str) -> bool`
  - In `dealtruth.platform.runner`:
    - `class ParseMetricHook(Protocol)`: `async def __call__(self, session: AsyncSession, *, platform: str, extractor_version: str, status: FetchStatus, latency_ms: int, zero_price: bool = False, missing_title: bool = False, missing_orig_price: bool = False, missing_thumb: bool = False, missing_specs: bool = False, now_utc: datetime | None = None) -> None`
    - `class AsyncCrawlRunner`:
      - `__init__(self, session_factory: async_sessionmaker[AsyncSession], queue: JobQueueBackend, rate_limiter: AsyncDomainRateLimiter, circuit_breaker: DomainCircuitBreaker, *, http_client: httpx.AsyncClient | None = None, global_max_concurrency: int = 8, lease_sec: int = 120, extractor_version: str = "v1", on_snapshot: Callable[[CrawlSnapshotContract], None] | None = None, on_parse_metric: ParseMetricHook | None = None)`
      - `async def run_batch_once(self, worker_id: str, batch_size: int = 24, *, now_utc: datetime | None = None) -> dict[str, int]`

- [ ] **Step 1: Write failing unit & integration tests (`tests/unit/test_contracts_and_protection.py`, `tests/integration/test_async_crawl_runner.py`)**

```python
# tests/unit/test_contracts_and_protection.py (khóa Review Focus #2)
async def test_waf_storm_isolates_domain_without_starving_healthy_domains(tmp_path) -> None:
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'cb.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    cb = DomainCircuitBreaker()
    q = PostgresCrawlQueue()
    t0 = datetime(2026, 12, 11, 10, 0, tzinfo=UTC)
    async with sf() as s:
        for _ in range(3):
            state = await cb.record_outcome(s, "thegioididong.com", "tgdd", FetchStatus.WAF_BLOCKED, now_utc=t0)
        assert state == CircuitState.OPEN
        blocked, half_open = await cb.get_domain_gate(s, now_utc=t0 + timedelta(minutes=5))
        assert "thegioididong.com" in blocked and "thegioididong.com" not in half_open
        await q.enqueue_batch(s, [
            CrawlJobSpec(job_type="sku_refresh", dedupe_key="tgdd:1", listing_id=None, platform="tgdd",
                         domain_host="www.thegioididong.com", target_url="https://www.thegioididong.com/dtdd/a",
                         crawl_tier="hot", priority=10, scheduled_at=t0),
            CrawlJobSpec(job_type="sku_refresh", dedupe_key="tgdd:2", listing_id=None, platform="tgdd",
                         domain_host="www.thegioididong.com", target_url="https://www.thegioididong.com/dtdd/b",
                         crawl_tier="hot", priority=10, scheduled_at=t0),
            CrawlJobSpec(job_type="sku_refresh", dedupe_key="tiki:1", listing_id=None, platform="tiki",
                         domain_host="tiki.vn", target_url="https://tiki.vn/p1.html",
                         crawl_tier="hot", priority=10, scheduled_at=t0),
        ])
        claimed = await q.claim_batch(s, "w1", batch_size=10, lease_sec=60, exclude_domains=blocked, half_open_domains=half_open, now_utc=t0)
        assert [j.domain_host for j in claimed] == ["tiki.vn"]

        # Sau 15m cooldown -> HALF_OPEN: chỉ claim đúng 1/2 job TGDD & khóa probe đồng thời
        t1 = t0 + timedelta(minutes=16)
        blocked1, half_open1 = await cb.get_domain_gate(s, now_utc=t1, probe_lease_sec=120)
        assert "thegioididong.com" in half_open1 and "thegioididong.com" not in blocked1
        probe_jobs = await q.claim_batch(s, "w1", batch_size=10, lease_sec=60, exclude_domains=blocked1, half_open_domains=half_open1, now_utc=t1)
        assert len(probe_jobs) == 1 and probe_jobs[0].domain_host == "thegioididong.com"
        await cb.mark_probe_started(s, "thegioididong.com", now_utc=t1)
        blocked_during, _ = await cb.get_domain_gate(s, now_utc=t1 + timedelta(seconds=10), probe_lease_sec=120)
        assert "thegioididong.com" in blocked_during
        assert await q.claim_batch(s, "w2", batch_size=10, lease_sec=60, exclude_domains=blocked_during, now_utc=t1 + timedelta(seconds=10)) == []

        # Probe dính WAF -> quay lại OPEN với cooldown gấp đôi (30m); sau 31m probe OK -> CLOSED
        assert await cb.record_outcome(s, "thegioididong.com", "tgdd", FetchStatus.WAF_BLOCKED, now_utc=t1) == CircuitState.OPEN
        blocked_reopen, _ = await cb.get_domain_gate(s, now_utc=t1 + timedelta(minutes=25))
        assert "thegioididong.com" in blocked_reopen
        t2 = t1 + timedelta(minutes=31)
        assert await cb.record_outcome(s, "thegioididong.com", "tgdd", FetchStatus.OK, now_utc=t2) == CircuitState.CLOSED
    await engine.dispose()
```

Trong `tests/integration/test_async_crawl_runner.py`, viết 2 test:
- `test_zero_price_schema_drift_quarantines_to_dlq_without_corrupting_intervals` (Review Focus #3): giả lập adapter trả `AdapterSkuPayload` với `selling_price_vnd=0`; chạy `AsyncCrawlRunner.run_batch_once("w1")`, assert `stats["errors"] == 1`, bảng `price_intervals` có `0` dòng, bảng `ingest_dead_letters` có `1` dòng mang `error_code == "SCHEMA_DRIFT_ZERO_PRICE"`, và callback `on_parse_metric` nhận `zero_price=True`.
- `test_async_runner_reuses_shared_http_client_and_updates_gold_snapshot`: seed 2 listing (`tiki.vn`, `cellphones.com.vn`), monkeypatch `fetch_tiki_product` & `fetch_retail_product` ghi nhận đối tượng `client` được truyền vào; assert `client` không phải `None`, cùng `id(client)` giữa 2 cuộc gọi và có header `User-Agent` từ `RETAIL_HEADERS`; bảng `price_intervals`, `sku_deal_snapshots` và `crawl_runs` được ghi đúng; và khi listing dính `2` lần `WAF_BLOCKED` thì `tracked_listings.poll_mode == "needs_extension_capture"`.

- [ ] **Step 2: Run tests to verify failure**

Run: `cd /home/quangkhanh/Sale_ecomm && uv run pytest tests/unit/test_contracts_and_protection.py tests/integration/test_async_crawl_runner.py -v`
Expected: FAIL với `ModuleNotFoundError: No module named 'dealtruth.platform.contracts'`.

- [ ] **Step 3: Implement `contracts.py`, `rate_limiter.py`, and `circuit_breaker.py`**

1. `contracts.py`: `compute_event_id()` băm SHA-256 trên `utc_minute_bucket = observed_at.astimezone(UTC).strftime("%Y%m%d%H%M")`. `CrawlSnapshotContract` kiểm tra `selling_price_vnd` trong `[1_000, 500_000_000]`, `original_price_vnd` trong `[0, 1_000_000_000]`, `pack_quantity` trong `(0.0, 500.0]`, `observed_at` UTC-aware, và xác thực URL trùng `platform` qua `parse_product_url()`. Chỉ áp đặt kiểm tra độ lệch đồng hồ live (`<= +300s` và `>= -30d`) trong `ingest_request_to_contract()` khi `strict_clock_skew=True` để bảo toàn fixture/backfill lịch sử (`tests/integration/test_api_e2e.py:47`). Phân biệt lỗi giá `<= 0` để caller gắn `error_code="SCHEMA_DRIFT_ZERO_PRICE"` so với `"CONTRACT_VALIDATION_ERROR"`.
2. `rate_limiter.py`: `DEFAULT_DOMAIN_POLICIES` khớp bảng Spec §3.2 (`tiki.vn`, `cellphones.com.vn`, `fptshop.com.vn`, `thegioididong.com`, `open-api.affiliate.shopee.vn`, `api.accesstrade.vn`). `AsyncDomainRateLimiter.acquire(domain_host)` chuẩn hóa key qua `normalize_domain_host()`, kết hợp `asyncio.Semaphore(policy.max_concurrency)` và token bucket / `min_delay_sec` per domain theo monotonic clock.
3. `circuit_breaker.py`: `DomainCircuitBreaker` đọc/ghi `domain_circuit_states` bằng explicit columns (chuẩn hóa `domain_host` qua `normalize_domain_host()` và mốc thời gian qua `_ensure_utc()`); mở mạch khi `consecutive_waf >= 3` hoặc (`window_requests >= 5` và `window_waf / window_requests >= 0.30`); bảng cooldown lũy tiến `(15, 30, 60, 240)` phút theo `trip_count`. `get_domain_gate()` trả `(blocked_domains, half_open_probe_domains)`: mọi domain `open` còn `cooldown_until > now_utc` hoặc `half_open` có `last_probe_at + probe_lease_sec > now_utc` vào `blocked_domains`; domain `open` đã hết `cooldown_until` chuyển `half_open` (xóa `last_probe_at`) và vào `half_open_probe_domains`; `mark_probe_started()` đóng dấu `last_probe_at = now_utc`.

- [ ] **Step 4: Implement `apps/api/src/dealtruth/platform/runner.py`**

Triển khai `ParseMetricHook(Protocol)` và `AsyncCrawlRunner`:
- Tạo (hoặc tái sử dụng) một `httpx.AsyncClient(headers=RETAIL_HEADERS, limits=httpx.Limits(max_connections=20, max_keepalive_connections=10), timeout=httpx.Timeout(connect=5.0, read=15.0, write=10.0, pool=5.0), follow_redirects=True)` (vì `adapters/tiki.py:241` và `adapters/retail_vn.py:338` chỉ tự gắn header khi `client is None`).
- Trong `run_batch_once()`: (a) mở session ngắn gọi `blocked, half_open = await circuit_breaker.get_domain_gate(session, now_utc=now, probe_lease_sec=self.lease_sec)` → `queue.claim_batch(exclude_domains=blocked, half_open_domains=half_open)` → với mỗi job thuộc `half_open`, gọi `circuit_breaker.mark_probe_started(session, job.domain_host, now_utc=now)` trong cùng transaction rồi commit & đóng session; (b) chạy song song bằng `asyncio.gather()` dưới `asyncio.Semaphore(global_max_concurrency)` + `rate_limiter.acquire(job.domain_host)` **không giữ DB session trong suốt lúc HTTP fetch**; (c) mở session ngắn để cập nhật `circuit_breaker.record_outcome()`, kiểm định `adapter_sku_to_contract()` (lỗi → `record_dead_letter` + `queue.nack()`), ghi `upsert_listing_and_sku()`, `record_observation_interval()`, `evaluate_sku_deal()`, `upsert_sku_deal_snapshot()`, `queue.ack()`, gọi `on_snapshot` / `on_parse_metric` và ghi `CrawlRun`. Nếu `WAF_BLOCKED` làm `listing.consecutive_failures >= 2`, chuyển `poll_mode = "needs_extension_capture"`.

- [ ] **Step 5: Verify Task 2 tests pass**

Run: `cd /home/quangkhanh/Sale_ecomm && uv run pytest tests/unit/test_contracts_and_protection.py tests/integration/test_async_crawl_runner.py -v`
Expected: PASS (`0` failures).

- [ ] **Step 6: Commit Task 2**

```bash
git add apps/api/src/dealtruth/platform/contracts.py apps/api/src/dealtruth/platform/rate_limiter.py apps/api/src/dealtruth/platform/circuit_breaker.py apps/api/src/dealtruth/platform/runner.py tests/unit/test_contracts_and_protection.py tests/integration/test_async_crawl_runner.py
git commit -m "feat(platform): add CrawlSnapshotContract, per-domain rate limiter, circuit breaker, and AsyncCrawlRunner"
```

---

### Task 3: Tiered Frontier Scheduler, Discovery Feeder, Extension Trust Loop & Gold Watchlist Serving

**Files:**
- Create: `apps/api/src/dealtruth/platform/frontier.py`
- Create: `apps/api/src/dealtruth/platform/extension_trust.py`
- Modify: `apps/api/src/dealtruth/worker/scheduler.py:63-216, 353-432`
- Modify: `apps/api/src/dealtruth/api/routes.py:234-348, 383-465, 623-648, 833-874`
- Test: `tests/unit/test_frontier_and_trust.py`
- Test: `tests/integration/test_extension_trust_and_frontier.py`

**Interfaces:**
- Consumes: Task 1 (`JobQueueBackend`, `CrawlJobSpec`, `PostgresCrawlQueue`, `SkuDealSnapshot`, `normalize_domain_host`, `_ensure_utc`, `upsert_sku_deal_snapshot`, `record_dead_letter`); Task 2 (`AsyncCrawlRunner`, `AsyncDomainRateLimiter`, `DomainCircuitBreaker`, `ingest_request_to_contract`); existing (`vn_sale_calendar.is_campaign_day`, `vn_sale_calendar.to_vn_time`, `search_tiki_catalog`, `fetch_shopee_xtra_offers`, `parse_product_url`, `evaluate_sku_deal`, `SnapshotIngestRequest`)
- Produces:
  - In `dealtruth.platform.frontier`:
    - `class CrawlTier(StrEnum)` (`HOT = "hot"`, `WARM = "warm"`, `COLD = "cold"`)
    - `classify_listing_tier(has_target_price: bool, is_campaign: bool, recent_clicks_7d: int, clean_observed_days: float, days_since_price_change: float) -> CrawlTier`
    - `compute_next_poll_at(tier: CrawlTier, now_utc: datetime) -> datetime`
    - `async def enqueue_due_listings(session: AsyncSession, queue: JobQueueBackend, now_utc: datetime | None = None, limit: int = 500) -> int`
    - `class DiscoveryFeeder`:
      - `async def feed_tiki_queries(self, session: AsyncSession, queries: Sequence[tuple[str, str, int]], *, now_utc: datetime | None = None) -> int`
      - `async def feed_sitemap_urls(self, session: AsyncSession, sitemap_url: str, platform: Platform, *, robots_txt: str | None = None, max_urls: int = 500, now_utc: datetime | None = None) -> int`
      - `async def feed_shopee_affiliate_offers(self, session: AsyncSession, app_id: str, secret: str, *, limit: int = 50, now_utc: datetime | None = None) -> int`
  - In `dealtruth.platform.extension_trust`:
    - `class TrustEvaluation(BaseModel)` (`accepted: bool`, `source_confidence: float`, `suppress_instant_alert: bool`, `quarantine_reason: str | None = None`)
    - `async def evaluate_extension_snapshot(session: AsyncSession, req: SnapshotIngestRequest, *, client_fingerprint_hash: str, now_utc: datetime | None = None, strict_clock_skew: bool = False) -> TrustEvaluation`
  - In `dealtruth.worker.scheduler`: `configure_scheduler(...)` giữ nguyên các job ID cũ (`regular_worker_poll`, `peak_double_day_*`, `pre_0h_digest`, `accesstrade_*`, `golden_hour_broadcast_*`) và bổ sung `frontier_enqueue` (mỗi 5 phút), `crawl_runner_batch` (mỗi 1 phút), `lease_reaper` (mỗi 2 phút).
  - In `dealtruth.api.routes`: `ingest_snapshot` áp dụng `evaluate_extension_snapshot` + `upsert_sku_deal_snapshot`; `import_backfill` làm mới `upsert_sku_deal_snapshot` sau khi tính lại `analysis` để Gold không bị cũ; `extension_pending_sync(limit: int = 20)` chạy 1 câu SQL + gắn lease 5 phút `extension_claimed_until`; `list_watchlist` ưu tiên đọc Gold `sku_deal_snapshots` (fallback tính động nếu chưa có snapshot).

- [ ] **Step 1: Write failing tests (`tests/unit/test_frontier_and_trust.py`, `tests/integration/test_extension_trust_and_frontier.py`)**

```python
# tests/unit/test_frontier_and_trust.py
from datetime import UTC, datetime, timedelta
from dealtruth.platform.frontier import CrawlTier, classify_listing_tier, compute_next_poll_at

def test_tier_classification_and_double_day_cadence() -> None:
    assert classify_listing_tier(True, False, 0, 30.0, 20.0) == CrawlTier.HOT
    assert classify_listing_tier(False, False, 0, 10.0, 20.0) == CrawlTier.WARM
    assert classify_listing_tier(False, False, 0, 30.0, 20.0) == CrawlTier.COLD
    # 12.12 00:05 VN == 2026-12-11 17:05 UTC (double-day peak -> HOT <= 30m)
    peak_utc = datetime(2026, 12, 11, 17, 5, tzinfo=UTC)
    assert compute_next_poll_at(CrawlTier.HOT, peak_utc) - peak_utc <= timedelta(minutes=30)
    normal_utc = datetime(2026, 12, 8, 3, 0, tzinfo=UTC)
    assert compute_next_poll_at(CrawlTier.HOT, normal_utc) - normal_utc == timedelta(minutes=60)
    assert compute_next_poll_at(CrawlTier.COLD, normal_utc) - normal_utc == timedelta(hours=24)
```

Trong `tests/integration/test_extension_trust_and_frontier.py`, viết 4 test:
- `test_extension_trust_rejects_domain_mismatch_and_quarantines_uncorroborated_crash_price`: (1) gửi `platform="shopee"` kèm URL `https://tiki.vn/p1.html` → `accepted=False`, `quarantine_reason="DOMAIN_PLATFORM_MISMATCH"`; (2) gửi `observed_at` lệch `>600s` với `strict_clock_skew=True` → `accepted=False`, `quarantine_reason="TIMESTAMP_SKEW"` (và với `strict_clock_skew=False` → `accepted=True`, `source_confidence == 0.50`, `suppress_instant_alert is True` để bảo toàn fixture lịch sử); (3) SKU đã có lịch sử median `10_000_000đ`, gửi snapshot `3_000_000đ` (giảm `70%` > `60%`) chưa có xác nhận độc lập → `accepted=True`, `source_confidence == 0.30`, `suppress_instant_alert is True`, `quarantine_reason == "PRICE_ANOMALY_QUARANTINE"`; (4) gửi snapshot khớp `±2%` từ client khác trong `24h` → `source_confidence == 0.95`.
- `test_discovery_feeder_respects_robots_disallow_and_dedupes_sitemap`: truyền `robots_txt="User-agent: *\nDisallow: /private/\n"` và XML sitemap chứa 1 URL `/private/x` + 2 URL sản phẩm hợp lệ; assert chỉ `2` job hợp lệ được đẩy vào `crawl_jobs` (chạy lại trả `0`).
- `test_extension_pending_prioritizes_hot_and_stamps_5min_lease`: seed 3 listing `extension_only` (`cold`, `warm`, `hot`); gọi `GET /api/v1/extension/pending?limit=2` lần 1 trả `[hot, warm]` và gắn `extension_claimed_until`; gọi lại ngay lập tức lần 2 trả chỉ `[cold]` (không trả lặp listing đang lease).
- `test_watchlist_reads_materialized_gold_snapshot_and_scheduler_registers_frontier_jobs`: xác nhận `GET /api/v1/watchlist` trả kết quả khớp `sku_deal_snapshots` và `configure_scheduler()` đăng ký đủ `frontier_enqueue`, `crawl_runner_batch`, `lease_reaper` cùng toàn bộ job cũ.

- [ ] **Step 2: Run tests to verify failure**

Run: `cd /home/quangkhanh/Sale_ecomm && uv run pytest tests/unit/test_frontier_and_trust.py tests/integration/test_extension_trust_and_frontier.py -v`
Expected: FAIL với `ModuleNotFoundError: No module named 'dealtruth.platform.frontier'`.

- [ ] **Step 3: Implement `frontier.py` and `extension_trust.py`**

1. `frontier.py`:
   - `classify_listing_tier()` và `compute_next_poll_at()` dùng `is_campaign_day()` & `to_vn_time()` theo Spec §3.2 (`HOT`: `15m` ở khung giờ `0h/12h/20h` ngày chiến dịch, `30m` giờ khác ngày chiến dịch, `60m` ngày thường; `WARM`: `4h` chiến dịch / `6h` thường; `COLD`: `24h`).
   - `enqueue_due_listings()`: truy vấn explicit columns từ `tracked_listings` có `poll_mode == "worker_24x7"` và `(next_poll_at IS NULL OR next_poll_at <= now_utc)`, bỏ qua `shopee`/`lazada`/`tiktok_shop`, chuẩn hóa `domain_host` qua `normalize_domain_host()`, đẩy `CrawlJobSpec` với `dedupe_key = f"sku_refresh:{listing_id}:{bucket}"` và cập nhật `next_poll_at`.
   - `DiscoveryFeeder`: dùng `urllib.robotparser.RobotFileParser` + `xml.etree.ElementTree` cho `feed_sitemap_urls()`, tái sử dụng `search_tiki_catalog()` và `fetch_shopee_xtra_offers()`, chuẩn hóa `domain_host` qua `normalize_domain_host()` trước khi đẩy job vào `queue.enqueue_batch()`.
2. `extension_trust.py`: triển khai `evaluate_extension_snapshot()` thực hiện đủ 3 rào kiểm tra (domain/platform match qua `parse_product_url()`, `abs(skew) <= 600s`, so median 30 ngày của SKU — lệch `>60%` giảm hoặc `>300%` tăng thì trả `source_confidence=0.30, suppress_instant_alert=True, quarantine_reason="PRICE_ANOMALY_QUARANTINE"`), nâng `0.85 -> 0.95` khi có quan sát độc lập chênh `<= ±2%` trong `24h`.

- [ ] **Step 4: Wire into `worker/scheduler.py` and `api/routes.py`**

1. `apps/api/src/dealtruth/worker/scheduler.py`: bổ sung `_frontier_enqueue_job`, `_crawl_runner_batch_job`, `_lease_reaper_job` vào `configure_scheduler()` (`misfire_grace_time=1800`, `coalesce=True`, `max_instances=1`), giữ nguyên các job cũ và `regular_worker_poll` (vẫn pass `test_configure_scheduler_sets_misfire_grace_and_immediate_startup_poll`).
2. `apps/api/src/dealtruth/api/routes.py`:
   - Trong `ingest_snapshot` (`L234-348`): băm client fingerprint (salted SHA-256 từ IP/UA header, không lưu raw), bật `strict_clock_skew = (request.headers.get("x-dealtruth-client") == "chrome-extension")`, gọi `evaluate_extension_snapshot()`; nếu `not eval.accepted` thì ghi `record_dead_letter(..., error_code=eval.quarantine_reason)` và trả HTTP `422`; nếu `accepted` thì gọi `ingest_request_to_contract(payload, source_confidence=eval.source_confidence, client_fingerprint_hash=fp_hash, strict_clock_skew=strict_clock_skew)` để kiểm định contract thống nhất (lỗi `ValidationError` → ghi `record_dead_letter(..., error_code="CONTRACT_VALIDATION_ERROR")` & trả `422`), gán `obs.source_confidence = eval.source_confidence`, tắt instant alert khi `eval.suppress_instant_alert`, và gọi `upsert_sku_deal_snapshot()`.
   - Trong `import_backfill` (`L383-465`): ngay sau khi tính lại `analysis` (`L459-461`), gọi `upsert_sku_deal_snapshot(session, payload.sku_id, analysis, eval_ts)` và `await session.commit()` để Gold snapshot không bị lệch so với dữ liệu backfill mới nhập (bảo toàn `tests/integration/test_api_e2e.py:102`).
   - Trong `extension_pending_sync` (`L833-874`): thay vòng lặp N+1 bằng 1 câu SQL `LEFT OUTER JOIN` tổng hợp `MAX(PriceInterval.last_confirmed_at)`, lọc `extension_claimed_until IS NULL OR extension_claimed_until < now_utc`, sắp `CASE crawl_tier WHEN 'hot' THEN 1 WHEN 'warm' THEN 2 ELSE 3 END`, `last_confirmed_at ASC NULLS FIRST`, nhận query param `limit: int = 20` (giới hạn `1..50`), cập nhật `extension_claimed_until = now_utc + 5 phút`.
   - Trong `list_watchlist` (`L623-648`): đọc batch `SkuDealSnapshot` theo `sku_id IN (...)` bằng explicit columns để dựng `WatchlistItemSummary` tức thì (quy đổi tường minh `clean_observed_days=max(1, round(snap.clean_observed_days))` cho `schemas.py:115` và `traps=[TrapCode(c) for c in snap.traps_json]` cho `schemas.py:113`), chỉ fallback chạy `_build_watchlist_summaries_batch` cho các `sku_id` chưa có dòng Gold.

- [ ] **Step 5: Verify Task 3 tests and existing E2E suite pass**

Run: `cd /home/quangkhanh/Sale_ecomm && uv run pytest tests/unit/test_frontier_and_trust.py tests/integration/test_extension_trust_and_frontier.py tests/integration/test_api_e2e.py tests/integration/test_repository_and_worker.py -v`
Expected: PASS (`0` failures).

- [ ] **Step 6: Commit Task 3**

```bash
git add apps/api/src/dealtruth/platform/frontier.py apps/api/src/dealtruth/platform/extension_trust.py apps/api/src/dealtruth/worker/scheduler.py apps/api/src/dealtruth/api/routes.py tests/unit/test_frontier_and_trust.py tests/integration/test_extension_trust_and_frontier.py
git commit -m "feat(platform): add tiered frontier, discovery feeder, extension trust guard, and gold watchlist serving"
```

---

### Task 4: Cross-Platform Canonical SKU Entity Resolution Engine & Platform Ops Review API

**Files:**
- Create: `apps/api/src/dealtruth/platform/entity_resolution.py`
- Create: `apps/api/src/dealtruth/api/platform_routes.py`
- Modify: `apps/api/src/dealtruth/api/app.py:10-60`
- Test: `tests/unit/test_entity_resolution.py`
- Test: `tests/integration/test_platform_ops_api.py`

**Interfaces:**
- Consumes: Task 1 (`CanonicalProduct`, `TrackedListing`, `EntityMatchCandidate`, `CrawlJob`, `DomainCircuitState`, `ParserHealthMetric`); Task 2 (`DomainCircuitBreaker.reset_to_half_open`); existing (`normalize_vi_ascii`, `_ACCESSORY_QUERY_TERMS`, `extract_pack_info` từ `dealtruth.adapters.discovery`; `require_ingest_token`, `get_db_session` từ `dealtruth.api.routes`)
- Produces:
  - In `dealtruth.platform.entity_resolution`:
    - `class ProductSignature(BaseModel)` (`brand`, `model_code`, `generation_num`, `tier_modifiers: frozenset[str]`, `ram_gb: int | None`, `storage_gb: int | None`, `volume_ml: float | None`, `pack_quantity: float`, `gtin_mpn: str | None`, `is_accessory: bool`, `variant_key: str`, `normalized_name: str`, `tokens: frozenset[str]`, `price_vnd: int | None`)
    - `class MatchCandidateScore(BaseModel)` (`candidate_canonical_id: int | None`, `match_score: float`, `veto_reason: str | None`, `decision: Literal["auto_approved", "pending_review", "rejected"]`, `feature_breakdown: dict[str, float]`)
    - `extract_product_signature(title: str, specs: list[dict[str, str]] | None, category: str, price_vnd: int | None = None) -> ProductSignature`
    - `score_canonical_match(listing_sig: ProductSignature, canonical_sig: ProductSignature) -> MatchCandidateScore`
    - `async def resolve_listing_canonical(session: AsyncSession, listing_id: int) -> MatchCandidateScore | None`
    - `async def apply_match_decision(session: AsyncSession, candidate_id: int, decision: Literal["approved", "rejected"], reviewed_by: str) -> dict`
  - In `dealtruth.api.platform_routes`: `platform_router` (mounted in `create_app()`) exposing:
    - `GET /api/v1/platform/health`
    - `GET /api/v1/platform/entity-matches`
    - `POST /api/v1/platform/entity-matches/{candidate_id}/decision`
    - `POST /api/v1/platform/circuits/{domain_host}/reset`

- [ ] **Step 1: Write failing entity-resolution & Ops API tests (`tests/unit/test_entity_resolution.py`, `tests/integration/test_platform_ops_api.py`)**

```python
# tests/unit/test_entity_resolution.py (khóa Review Focus #4)
from dealtruth.platform.entity_resolution import extract_product_signature, score_canonical_match

def test_hard_veto_blocks_pro_storage_gen_and_accessory_false_merges() -> None:
    ip16_128 = extract_product_signature("iPhone 16 128GB Chính hãng VN/A", [], "tech_appliance", 21_990_000)
    ip16_pro_128 = extract_product_signature("iPhone 16 Pro 128GB Chính hãng VN/A", [], "tech_appliance", 28_490_000)
    ip16_256 = extract_product_signature("iPhone 16 256GB Chính hãng VN/A", [], "tech_appliance", 24_990_000)
    case_ip16 = extract_product_signature("Ốp lưng MagSafe iPhone 16 Pro 128GB", [], "tech_appliance", 490_000)
    xm4 = extract_product_signature("Tai nghe Sony WH-1000XM4 Chính hãng", [], "tech_appliance", 4_990_000)
    xm5 = extract_product_signature("Tai nghe Sony WH-1000XM5 Chính hãng", [], "tech_appliance", 5_990_000)
    xm5_fpt = extract_product_signature("Tai nghe Bluetooth choàng đầu Sony WH-1000XM5", [], "tech_appliance", 6_490_000)

    for a, b, expected_veto in (
        (ip16_128, ip16_pro_128, "TIER_MISMATCH"),
        (ip16_128, ip16_256, "STORAGE_MISMATCH"),
        (case_ip16, ip16_pro_128, "ACCESSORY_MISMATCH"),
        (xm4, xm5, "GENERATION_MISMATCH"),
    ):
        res = score_canonical_match(a, b)
        assert res.match_score == 0.0 and res.decision == "rejected" and res.veto_reason == expected_veto

    same = score_canonical_match(xm5, xm5_fpt)
    assert same.veto_reason is None and same.match_score >= 0.90 and same.decision == "auto_approved"
```

Trong `tests/integration/test_platform_ops_api.py`, viết 2 test:
- `test_platform_ops_endpoints_require_bearer_and_apply_sticky_match_decision`: gọi không có Bearer token tới `/api/v1/platform/health` và `/api/v1/platform/entity-matches` đều trả `401`; với Bearer token hợp lệ: (a) duyệt `POST /api/v1/platform/entity-matches/{id}/decision` (`decision="approved"`) cập nhật `tracked_listings.canonical_product_id` và `reviewed_by`; (b) từ chối (`decision="rejected"`) không bị `resolve_listing_canonical()` ghi đè khi chạy lại; (c) `POST /api/v1/platform/circuits/thegioididong.com/reset` chuyển trạng thái từ `open` sang `half_open`.
- `test_resolve_listing_canonical_routes_borderline_to_pending_review`: tạo ứng viên không dính veto có điểm `0.72 <= score < 0.90`, assert `resolve_listing_canonical()` ghi dòng `status="pending_review"` vào `entity_match_candidates` mà không tự động gán `canonical_product_id`.

- [ ] **Step 2: Run tests to verify failure**

Run: `cd /home/quangkhanh/Sale_ecomm && uv run pytest tests/unit/test_entity_resolution.py tests/integration/test_platform_ops_api.py -v`
Expected: FAIL với `ModuleNotFoundError: No module named 'dealtruth.platform.entity_resolution'`.

- [ ] **Step 3: Implement `apps/api/src/dealtruth/platform/entity_resolution.py`**

Triển khai 3 giai đoạn khớp Spec §3.4:
- `extract_product_signature()`: chuẩn hóa chuỗi qua `normalize_vi_ascii()`, loại cụm noise VN, phát hiện `is_accessory` bằng `_ACCESSORY_QUERY_TERMS`, tách regex cho `storage_gb` (`128gb`/`256gb`/`512gb`/`1tb` → `1024`), `ram_gb`, `tier_modifiers` (`pro`, `max`, `plus`, `ultra`, `mini`, `lite`, `fe`, `se`, `air`, `anc`), `model_code` & `generation_num`, `pack_quantity` qua `extract_pack_info()`, và tạo `variant_key`.
- `score_canonical_match()`: kiểm tra đủ 7 hard vetoes trước (trả `match_score=0.0`, `decision="rejected"`), rồi tính điểm `0.99` nếu khớp `gtin_mpn` hoặc `0.40 * model_code_sim + 0.30 * token_jaccard + 0.20 * trigram_sim + 0.10 * spec_overlap`; phân ngưỡng `>= 0.90` + khớp `(brand, model_code, variant_key)` → `auto_approved`, `0.72..0.90` → `pending_review`, `< 0.72` → `rejected`.
- `resolve_listing_canonical()` & `apply_match_decision()`: dùng PG `pg_trgm` `similarity >= 0.30` (top 15) trên PostgreSQL và Python token overlap trên SQLite; bảo vệ quyết định `approved`/`rejected` thủ công không bị ghi đè.

- [ ] **Step 4: Implement `apps/api/src/dealtruth/api/platform_routes.py` and mount in `apps/api/src/dealtruth/api/app.py`**

Tạo `platform_router = APIRouter(prefix="/api/v1/platform", tags=["platform-ops"], dependencies=[Depends(require_ingest_token)])` với 4 endpoint (`GET /health`, `GET /entity-matches`, `POST /entity-matches/{candidate_id}/decision`, `POST /circuits/{domain_host}/reset`), dùng 100% explicit column projections, và đăng ký `app.include_router(platform_router)` trong `apps/api/src/dealtruth/api/app.py`.

- [ ] **Step 5: Verify Task 4 tests pass**

Run: `cd /home/quangkhanh/Sale_ecomm && uv run pytest tests/unit/test_entity_resolution.py tests/integration/test_platform_ops_api.py -v`
Expected: PASS (`0` failures).

- [ ] **Step 6: Commit Task 4**

```bash
git add apps/api/src/dealtruth/platform/entity_resolution.py apps/api/src/dealtruth/api/platform_routes.py apps/api/src/dealtruth/api/app.py tests/unit/test_entity_resolution.py tests/integration/test_platform_ops_api.py
git commit -m "feat(platform): add cross-platform canonical SKU entity resolution and ops review API"
```

---

### Task 5: Bronze Parquet Snapshot Archiver, Atomic Daily Compaction, Parser Drift Observability & Docker Tuning

**Files:**
- Create: `apps/api/src/dealtruth/platform/bronze_archiver.py`
- Create: `apps/api/src/dealtruth/platform/drift_detector.py`
- Modify: `pyproject.toml:11-27`
- Modify: `docker-compose.yml:2-86`
- Modify: `apps/api/src/dealtruth/platform/runner.py`
- Modify: `apps/api/src/dealtruth/worker/scheduler.py:353-432`
- Modify: `apps/api/src/dealtruth/api/platform_routes.py`
- Test: `tests/unit/test_bronze_compaction.py`
- Test: `tests/unit/test_drift_detector.py`
- Test: `tests/integration/test_platform_e2e_pipeline.py`

**Interfaces:**
- Consumes: Task 1 (`ParserHealthMetric`, `Settings.lake_root_dir`, `Settings.telegram_ops_chat_id`, `Settings.bronze_flush_rows`, `Settings.bronze_flush_interval_sec`); Task 2 (`CrawlSnapshotContract`, `FetchStatus`, `AsyncCrawlRunner`, `ParseMetricHook`); Task 3 (`configure_scheduler`); Task 4 (`platform_router`, `require_ingest_token`); existing (`send_telegram_message` từ `dealtruth.notifier.telegram`, `VN_TZ`, `to_vn_time` từ `dealtruth.vn_sale_calendar`)
- Produces:
  - In `dealtruth.platform.bronze_archiver`:
    - `BRONZE_SNAPSHOT_COLUMNS: tuple[str, ...]` (danh sách cột tường minh dùng cho ghi PyArrow và DuckDB compaction, cấm `SELECT *`)
    - `class BronzeSnapshotArchiver`:
      - `__init__(self, lake_root: Path | str, *, flush_rows: int = 500, flush_interval_sec: int = 300)`
      - `def append(self, contract: CrawlSnapshotContract) -> None`
      - `def flush(self, *, force: bool = False) -> list[Path]`
      - `def compact_partition_date(self, platform: str, dt_iso: str) -> dict[str, int]`
      - `def compact_pending_dates(self, before_dt_iso: str) -> list[dict[str, int]]`
  - In `dealtruth.platform.drift_detector`:
    - `class ParserDriftAlert(BaseModel)` (`alert_kind: str`, `platform: str`, `severity: Literal["warning", "critical"]`, `metric_value: float`, `threshold: float`, `sample_size: int`, `message: str`)
    - `async def record_parse_metrics(session: AsyncSession, *, platform: str, extractor_version: str, status: FetchStatus, latency_ms: int, zero_price: bool = False, missing_title: bool = False, missing_orig_price: bool = False, missing_thumb: bool = False, missing_specs: bool = False, now_utc: datetime | None = None) -> None` (khớp đúng `ParseMetricHook` Protocol)
    - `async def evaluate_parser_drift(session: AsyncSession, now_utc: datetime | None = None, *, lake_root: Path | str | None = None) -> list[ParserDriftAlert]`
    - `async def dispatch_ops_alerts(alerts: Sequence[ParserDriftAlert], settings: Settings, *, cooldown_minutes: int = 60, now_utc: datetime | None = None) -> int`
  - In `dealtruth.api.platform_routes`: thêm `POST /api/v1/platform/compaction/run` và trả danh sách `drift_alerts` trong `GET /api/v1/platform/health`.
  - In `dealtruth.worker.scheduler`: bổ sung job `bronze_daily_compaction` (`03:15` VN) và `parser_drift_check` (mỗi 15 phút) trong `configure_scheduler()`, gọi `archiver.flush()` sau mỗi batch runner và `archiver.flush(force=True)` trong `finally:` khi shutdown `run_scheduler_forever()`.

- [ ] **Step 1: Write failing compaction, drift, and E2E pipeline tests (`tests/unit/test_bronze_compaction.py`, `tests/unit/test_drift_detector.py`, `tests/integration/test_platform_e2e_pipeline.py`)**

```python
# tests/unit/test_bronze_compaction.py (khóa Review Focus #5)
from datetime import UTC, datetime
import pyarrow.parquet as pq
from dealtruth.engine.models import Platform, SourceType
from dealtruth.platform.bronze_archiver import BronzeSnapshotArchiver
from dealtruth.platform.contracts import CrawlSnapshotContract, compute_event_id

def test_compaction_recovers_from_crash_tmp_and_preserves_parts_until_swap(tmp_path) -> None:
    obs1 = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)  # to_vn_time -> 2026-12-10
    obs2 = datetime(2026, 12, 10, 11, 0, tzinfo=UTC)
    c1 = CrawlSnapshotContract(
        schema_version="1.0", event_id=compute_event_id(Platform.TIKI, "101", "s1", obs1, SourceType.WORKER_API),
        observed_at=obs1, platform=Platform.TIKI, platform_item_id="101", platform_sku_id="s1",
        title="Sony WH-1000XM5", url="https://tiki.vn/p101.html", selling_price_vnd=5_990_000,
        original_price_vnd=7_990_000, pack_quantity=1.0, unit_label="sản phẩm",
        source_type=SourceType.WORKER_API, source_confidence=1.0, extractor_version="v1",
    )
    c2 = c1.model_copy(update={
        "event_id": compute_event_id(Platform.TIKI, "101", "s1", obs2, SourceType.WORKER_API),
        "observed_at": obs2, "selling_price_vnd": 5_890_000,
    })
    archiver = BronzeSnapshotArchiver(tmp_path, flush_rows=2)
    archiver.append(c1)
    archiver.append(c2)  # auto-flush part 1
    archiver.append(c1)  # duplicate event_id in part 2
    archiver.flush(force=True)
    part_dir = tmp_path / "bronze" / "snapshots" / "platform=tiki" / "dt=2026-12-10"
    assert len(list(part_dir.glob("part-*.parquet"))) == 2

    # Simulate crashed previous run leaving corrupt .tmp file
    (part_dir / "compacted-2026-12-10.parquet.tmp").write_bytes(b"CORRUPT_PARTIAL")
    res = archiver.compact_partition_date("tiki", "2026-12-10")
    assert res["rows_in"] == 3 and res["rows_out"] == 2 and res["parts_removed"] == 2
    assert list(part_dir.glob("*.tmp")) == []
    assert list(part_dir.glob("part-*.parquet")) == []
    compacted = part_dir / "compacted-2026-12-10.parquet"
    assert pq.read_table(compacted).num_rows == 2
    # Idempotent rerun
    rerun = archiver.compact_partition_date("tiki", "2026-12-10")
    assert rerun["rows_out"] == 2 and rerun["parts_removed"] == 0
```

```python
# tests/unit/test_drift_detector.py (khóa Review Focus #3b)
async def test_parser_drift_alerts_on_zero_price_spike_with_cooldown(tmp_path, monkeypatch) -> None:
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'drift.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    t0 = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    async with sf() as s:
        for i in range(10):
            await record_parse_metrics(
                s, platform="cellphones", extractor_version="v1",
                status=FetchStatus.PARSE_ERROR if i < 2 else FetchStatus.OK,
                latency_ms=120, zero_price=(i < 2), now_utc=t0,
            )
        await s.commit()
        alerts = await evaluate_parser_drift(s, now_utc=t0)
    assert any(a.alert_kind == "PARSER_DRIFT_CRITICAL" and a.platform == "cellphones" and a.metric_value >= 0.10 for a in alerts)
    sent_msgs: list[str] = []
    async def _fake_send(token: str, chat_id: str, text: str) -> bool:
        sent_msgs.append(text); return True
    monkeypatch.setattr("dealtruth.platform.drift_detector.send_telegram_message", _fake_send)
    cfg = Settings(telegram_bot_token="tok", telegram_ops_chat_id="-100123")
    assert await dispatch_ops_alerts(alerts, cfg, cooldown_minutes=60, now_utc=t0) == len(alerts)
    assert await dispatch_ops_alerts(alerts, cfg, cooldown_minutes=60, now_utc=t0 + timedelta(minutes=30)) == 0
    await engine.dispose()
```

Trong `tests/integration/test_platform_e2e_pipeline.py`, viết 1 test `test_end_to_end_frontier_crawl_silver_gold_bronze_and_compaction_api`: chạy trọn luồng từ `enqueue_due_listings` → `AsyncCrawlRunner.run_batch_once` (gắn `BronzeSnapshotArchiver.append` & `record_parse_metrics`) → `POST /api/v1/platform/compaction/run` → `GET /api/v1/platform/health` và kiểm tra đủ `price_intervals`, `sku_deal_snapshots`, `parser_health_metrics`, và tệp `compacted-*.parquet` hợp lệ.

- [ ] **Step 2: Run tests to verify failure**

Run: `cd /home/quangkhanh/Sale_ecomm && uv run pytest tests/unit/test_bronze_compaction.py tests/unit/test_drift_detector.py tests/integration/test_platform_e2e_pipeline.py -v`
Expected: FAIL với `ModuleNotFoundError: No module named 'dealtruth.platform.bronze_archiver'`.

- [ ] **Step 3: Add `pyarrow>=18.0.0` & `duckdb>=1.1.0` to `pyproject.toml`, then implement `bronze_archiver.py` and `drift_detector.py`**

1. Cập nhật `pyproject.toml:11-27` thêm `"pyarrow>=18.0.0"` và `"duckdb>=1.1.0"`, sau đó chạy `uv sync` cập nhật `uv.lock`.
2. `bronze_archiver.py`: định nghĩa `BRONZE_SNAPSHOT_COLUMNS: tuple[str, ...]` tường minh; tính khóa phân vùng `dt = to_vn_time(contract.observed_at).date().isoformat()` (`Asia/Ho_Chi_Minh`) trong khi giữ cột `observed_at` ở UTC `TIMESTAMPTZ`; ghi ZSTD Parquet (`compression="zstd", compression_level=3`) qua `*.tmp` + `os.replace()`; `compact_partition_date()` xóa `*.tmp` mồ côi trước, xử lý nhánh crash-sau-swap idempotent, chạy DuckDB (`SET memory_limit='256MB'; SET threads=2;`) truy vấn tường minh `SELECT {', '.join(BRONZE_SNAPSHOT_COLUMNS)} FROM read_parquet(...) QUALIFY ROW_NUMBER() OVER (PARTITION BY event_id ORDER BY observed_at ASC) = 1 ORDER BY platform_item_id, platform_sku_id, observed_at` (cấm `SELECT *`) ra `compacted-<dt>.parquet.tmp`, xác minh footer + `num_rows > 0` bằng `pyarrow.parquet.ParquetFile`, thực hiện `os.replace()`, rồi mới xóa `part-*.parquet` đã gộp.
3. `drift_detector.py`: `record_parse_metrics()` gom vào bucket giờ (`window_start = now_utc.replace(minute=0, second=0, microsecond=0)`) trong `parser_health_metrics`; `evaluate_parser_drift()` phát `PARSER_DRIFT_CRITICAL` khi `requests_total >= 10` và (`parse_error_rate >= 0.15` hoặc `zero_price_rate >= 0.10`), `CIRCUIT_OPEN` cho các domain đang `open`, `HOT_FRESHNESS_BREACH` khi `>10%` listing `hot` trễ `>2x` SLA, và `DISK_HIGH_WATERMARK` khi `shutil.disk_usage(lake_root)` vượt `80%`; `dispatch_ops_alerts()` giữ cache cooldown 60 phút theo `(alert_kind, platform)`.

- [ ] **Step 4: Wire archiver & drift detector into `runner.py`, `scheduler.py`, `platform_routes.py`, and tune `docker-compose.yml`**

1. Trong `runner.py` & `worker/scheduler.py`: nối `BronzeSnapshotArchiver` (từ `settings.lake_root_dir`, `bronze_flush_rows`, `bronze_flush_interval_sec`) và `record_parse_metrics` vào `AsyncCrawlRunner`; gọi `archiver.flush()` sau mỗi batch crawl và `archiver.flush(force=True)` trong khối `finally:` khi shutdown `run_scheduler_forever()`; thêm job `bronze_daily_compaction` (`CronTrigger(hour=3, minute=15, timezone=VN_TZ)`) và `parser_drift_check` (`IntervalTrigger(minutes=15)`) trong `configure_scheduler()`.
2. Trong `api/platform_routes.py`: thêm `POST /api/v1/platform/compaction/run` và trả `drift_alerts` trong `GET /api/v1/platform/health`.
3. Trong `docker-compose.yml:2-86`: nâng `postgres` lên `mem_limit: 1024m`, `cpus: "1.50"` với command tuning (`shared_buffers=256MB`, `effective_cache_size=640MB`, `work_mem=8MB`, `max_connections=60`); nâng `worker` lên `mem_limit: 768m`, `cpus: "1.00"`; gắn volume `${DATA_DIR:-/home/quangkhanh/Data/dealtruth_vn}/lake:/data/lake` và chuyển tiếp env `LAKE_ROOT_DIR=/data/lake`, `TELEGRAM_OPS_CHAT_ID: ${TELEGRAM_OPS_CHAT_ID:-}` cho `api` và `worker`, cộng thêm `WORKER_GLOBAL_MAX_CONCURRENCY: ${WORKER_GLOBAL_MAX_CONCURRENCY:-8}` cho `worker`. Trước khi `docker compose up`, tạo sẵn thư mục host `${DATA_DIR:-/home/quangkhanh/Data/dealtruth_vn}/lake` với quyền ghi cho non-root `USER dealtruth` (`apps/api/Dockerfile:19`).

- [ ] **Step 5: Run full test suite, linter, and Docker Compose validation**

Run:
```bash
cd /home/quangkhanh/Sale_ecomm && uv run pytest -v && uv run ruff check apps/api/src tests && docker compose config -q
```
Expected: Toàn bộ test cũ + test mới PASS (`0` failures), `ruff check` báo `0` lỗi, `docker compose config -q` thoát mã `0`.

- [ ] **Step 6: Commit Task 5**

```bash
git add pyproject.toml uv.lock docker-compose.yml apps/api/src/dealtruth/platform/bronze_archiver.py apps/api/src/dealtruth/platform/drift_detector.py apps/api/src/dealtruth/platform/runner.py apps/api/src/dealtruth/worker/scheduler.py apps/api/src/dealtruth/api/platform_routes.py tests/unit/test_bronze_compaction.py tests/unit/test_drift_detector.py tests/integration/test_platform_e2e_pipeline.py
git commit -m "feat(platform): add Bronze Parquet archiver, atomic compaction, drift detector, and Phase 1 Docker tuning"
```
