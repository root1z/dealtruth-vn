"""Unit tests for PostgresCrawlQueue, domain host normalization, and platform settings."""

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from dealtruth.config import Settings
from dealtruth.db.repository import normalize_domain_host
from dealtruth.db.schema import CrawlJob, IngestDeadLetter
from dealtruth.db.session import create_db_engine, create_session_factory, init_db
from dealtruth.platform.queue import CrawlJobSpec, PostgresCrawlQueue


async def test_double_day_burst_dedupe_and_lease_expiry_requeue(tmp_path) -> None:
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'q.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    q = PostgresCrawlQueue()
    t0 = datetime(2026, 12, 12, 0, 5, tzinfo=UTC)
    spec = CrawlJobSpec(
        job_type="sku_refresh",
        dedupe_key="sku_refresh:42:202612120005",
        listing_id=None,
        platform="tiki",
        domain_host="tiki.vn",
        target_url="https://tiki.vn/p123.html",
        crawl_tier="hot",
        priority=10,
        scheduled_at=t0,
        max_attempts=2,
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
        reclaimed = await q.claim_batch(
            s, "worker-2", batch_size=10, lease_sec=60, now_utc=t0 + timedelta(minutes=10)
        )
        assert len(reclaimed) == 1 and reclaimed[0].attempt_count == 1
        reaped2 = await q.reap_expired_leases(s, now_utc=t0 + timedelta(minutes=12))
        assert reaped2 == {"requeued": 0, "dead_lettered": 1}

        dl_rows = (
            await s.execute(
                select(IngestDeadLetter.job_id, IngestDeadLetter.error_code, IngestDeadLetter.platform)
            )
        ).all()
        assert len(dl_rows) == 1
        assert dl_rows[0].job_id == w1[0].id
        assert dl_rows[0].platform == "tiki"
        await s.commit()
    await engine.dispose()


async def test_claim_batch_domain_filters_half_open_cap_ack_and_nack(tmp_path) -> None:
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'q_ops.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    q = PostgresCrawlQueue()
    t0 = datetime(2026, 12, 11, 10, 0, tzinfo=UTC)

    specs = [
        CrawlJobSpec(
            job_type="sku_refresh",
            dedupe_key="tgdd:1",
            listing_id=None,
            platform="tgdd",
            domain_host="www.thegioididong.com",
            target_url="https://www.thegioididong.com/dtdd/a",
            crawl_tier="hot",
            priority=10,
            scheduled_at=t0,
            max_attempts=2,
        ),
        CrawlJobSpec(
            job_type="sku_refresh",
            dedupe_key="tgdd:2",
            listing_id=None,
            platform="tgdd",
            domain_host="www.thegioididong.com",
            target_url="https://www.thegioididong.com/dtdd/b",
            crawl_tier="hot",
            priority=10,
            scheduled_at=t0,
            max_attempts=2,
        ),
        CrawlJobSpec(
            job_type="sku_refresh",
            dedupe_key="cps:1",
            listing_id=None,
            platform="cellphones",
            domain_host="cellphones.com.vn",
            target_url="https://cellphones.com.vn/p1.html",
            crawl_tier="hot",
            priority=20,
            scheduled_at=t0,
            max_attempts=2,
        ),
        CrawlJobSpec(
            job_type="sku_refresh",
            dedupe_key="tiki:1",
            listing_id=None,
            platform="tiki",
            domain_host="tiki.vn",
            target_url="https://tiki.vn/p1.html",
            crawl_tier="warm",
            priority=50,
            scheduled_at=t0,
            max_attempts=2,
        ),
    ]

    async with sf() as s:
        assert await q.enqueue_batch(s, specs) == 4
        claimed = await q.claim_batch(
            s,
            "worker-a",
            batch_size=10,
            lease_sec=60,
            exclude_domains={"cellphones.com.vn"},
            half_open_domains={"thegioididong.com"},
            now_utc=t0,
        )
        claimed_domains = [j.domain_host for j in claimed]
        assert claimed_domains.count("thegioididong.com") == 1
        assert "cellphones.com.vn" not in claimed_domains
        assert "tiki.vn" in claimed_domains

        tiki_job = next(j for j in claimed if j.domain_host == "tiki.vn")
        tgdd_job = next(j for j in claimed if j.domain_host == "thegioididong.com")

        # ack marks job done and frees dedupe_key for future scheduled cycles
        await q.ack(s, tiki_job.id)
        status_after_ack = await s.scalar(select(CrawlJob.status).where(CrawlJob.id == tiki_job.id))
        assert status_after_ack == "done"
        assert await q.enqueue_batch(s, [specs[3]]) == 1

        # nack requeues once, then dead-letters on second failure (max_attempts=2)
        res1 = await q.nack(s, tgdd_job.id, error_code="WAF_BLOCKED", retry_after_sec=30, now_utc=t0)
        assert res1 == "queued"
        reclaimed = await q.claim_batch(
            s,
            "worker-b",
            batch_size=10,
            lease_sec=60,
            exclude_domains={"cellphones.com.vn", "tiki.vn"},
            now_utc=t0 + timedelta(seconds=31),
        )
        reclaimed_tgdd = next(j for j in reclaimed if j.id == tgdd_job.id)
        assert reclaimed_tgdd.attempt_count == 1
        res2 = await q.nack(s, tgdd_job.id, error_code="WAF_BLOCKED", now_utc=t0 + timedelta(seconds=35))
        assert res2 == "dead_letter"

        dl_row = (
            await s.execute(
                select(IngestDeadLetter.error_code, IngestDeadLetter.job_id).where(
                    IngestDeadLetter.job_id == tgdd_job.id
                )
            )
        ).first()
        assert dl_row is not None
        assert dl_row.error_code == "WAF_BLOCKED"
        await s.commit()
    await engine.dispose()


async def test_stale_ack_and_nack_after_reap_or_ack_are_ignored(tmp_path) -> None:
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'q_stale.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    q = PostgresCrawlQueue()
    t0 = datetime(2026, 12, 12, 1, 0, tzinfo=UTC)

    spec_reap = CrawlJobSpec(
        job_type="sku_refresh",
        dedupe_key="stale:reap",
        listing_id=None,
        platform="tiki",
        domain_host="tiki.vn",
        target_url="https://tiki.vn/stale-reap.html",
        crawl_tier="hot",
        priority=10,
        scheduled_at=t0,
        max_attempts=2,
    )
    spec_done = CrawlJobSpec(
        job_type="sku_refresh",
        dedupe_key="stale:done",
        listing_id=None,
        platform="tiki",
        domain_host="tiki.vn",
        target_url="https://tiki.vn/stale-done.html",
        crawl_tier="hot",
        priority=20,
        scheduled_at=t0,
        max_attempts=3,
    )

    async with sf() as s:
        assert await q.enqueue_batch(s, [spec_reap, spec_done]) == 2
        claimed = await q.claim_batch(s, "slow-worker", batch_size=2, lease_sec=60, now_utc=t0)
        assert len(claimed) == 2
        reap_job, done_job = claimed[0], claimed[1]

        # Complete done_job normally, then verify late nack does NOT resurrect it
        await q.ack(s, done_job.id)
        late_nack_after_done = await q.nack(
            s, done_job.id, error_code="LATE_ERR", now_utc=t0 + timedelta(seconds=10)
        )
        assert late_nack_after_done == "stale"
        done_row = (
            await s.execute(
                select(CrawlJob.status, CrawlJob.attempt_count).where(CrawlJob.id == done_job.id)
            )
        ).one()
        assert done_row.status == "done" and done_row.attempt_count == 0

        # Let reap_job lease expire -> requeued (attempt_count == 1)
        assert await q.reap_expired_leases(s, now_utc=t0 + timedelta(seconds=61)) == {
            "requeued": 1,
            "dead_lettered": 0,
        }
        # Stale worker tries ack() then nack() while job is in 'queued'
        await q.ack(s, reap_job.id)
        assert await s.scalar(select(CrawlJob.status).where(CrawlJob.id == reap_job.id)) == "queued"
        late_nack_queued = await q.nack(
            s, reap_job.id, error_code="LATE_ERR", now_utc=t0 + timedelta(seconds=65)
        )
        assert late_nack_queued == "stale"
        queued_row = (
            await s.execute(
                select(CrawlJob.status, CrawlJob.attempt_count).where(CrawlJob.id == reap_job.id)
            )
        ).one()
        assert queued_row.status == "queued" and queued_row.attempt_count == 1

        # Re-claim and expire again -> transitions to 'dead_letter' with 1 DLQ row
        reclaimed = await q.claim_batch(
            s, "worker-2", batch_size=5, lease_sec=60, now_utc=t0 + timedelta(minutes=10)
        )
        assert len(reclaimed) == 1 and reclaimed[0].id == reap_job.id
        assert await q.reap_expired_leases(s, now_utc=t0 + timedelta(minutes=12)) == {
            "requeued": 0,
            "dead_lettered": 1,
        }

        # Stale nack/ack on 'dead_letter' must be ignored without duplicating DLQ row
        late_nack_dl = await q.nack(
            s, reap_job.id, error_code="LATE_ERR", now_utc=t0 + timedelta(minutes=13)
        )
        assert late_nack_dl == "stale"
        await q.ack(s, reap_job.id)
        dl_job = (
            await s.execute(
                select(CrawlJob.status, CrawlJob.attempt_count).where(CrawlJob.id == reap_job.id)
            )
        ).one()
        assert dl_job.status == "dead_letter" and dl_job.attempt_count == 2
        dl_ids = (
            await s.scalars(select(IngestDeadLetter.id).where(IngestDeadLetter.job_id == reap_job.id))
        ).all()
        assert len(dl_ids) == 1
        await s.commit()
    await engine.dispose()


def test_normalize_domain_host_and_settings_defaults() -> None:
    assert normalize_domain_host("https://www.thegioididong.com/dtdd/iphone-16") == "thegioididong.com"
    assert normalize_domain_host("http://TIKI.VN./p123.html") == "tiki.vn"
    assert normalize_domain_host("www.cellphones.com.vn") == "cellphones.com.vn"
    assert normalize_domain_host("https://shop.tiktok.com:443/view/product/123") == "shop.tiktok.com"
    assert normalize_domain_host("javascript:alert(1)") == ""
    assert normalize_domain_host("") == ""

    settings = Settings()
    assert settings.lake_root_dir == "/data/lake"
    assert settings.telegram_ops_chat_id == ""
    assert settings.worker_global_max_concurrency == 8
    assert settings.crawl_job_lease_sec == 120
    assert settings.bronze_flush_rows == 500
    assert settings.bronze_flush_interval_sec == 300
    assert settings.db_pool_recycle_sec == 1800
    assert settings.db_statement_timeout_ms == 15_000

    with pytest.raises(ValidationError):
        Settings(worker_global_max_concurrency=0)
    with pytest.raises(ValidationError):
        Settings(db_statement_timeout_ms=10)


async def test_claim_batch_prioritizes_half_open_probes_over_hot_normal_backlog(tmp_path) -> None:
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'q_probe_prio.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    q = PostgresCrawlQueue()
    t0 = datetime(2026, 12, 12, 2, 0, tzinfo=UTC)

    specs = [
        CrawlJobSpec(
            job_type="sku_refresh",
            dedupe_key=f"hot:tiki:{i}",
            listing_id=None,
            platform="tiki",
            domain_host="tiki.vn",
            target_url=f"https://tiki.vn/hot-p{i}.html",
            crawl_tier="hot",
            priority=10,
            scheduled_at=t0,
        )
        for i in range(25)
    ]
    specs.append(
        CrawlJobSpec(
            job_type="sku_refresh",
            dedupe_key="cold:tgdd:probe",
            listing_id=None,
            platform="tgdd",
            domain_host="www.thegioididong.com",
            target_url="https://www.thegioididong.com/dtdd/cold-probe",
            crawl_tier="cold",
            priority=90,
            scheduled_at=t0,
        )
    )

    async with sf() as s:
        assert await q.enqueue_batch(s, specs) == 26
        claimed = await q.claim_batch(
            s,
            "worker-probe",
            batch_size=5,
            lease_sec=60,
            half_open_domains={"thegioididong.com"},
            now_utc=t0,
        )
        assert len(claimed) == 5
        domains = [j.domain_host for j in claimed]
        assert domains.count("thegioididong.com") == 1
        assert domains.count("tiki.vn") == 4
        await s.commit()
    await engine.dispose()


async def test_reap_expired_leases_ignores_concurrently_acked_jobs(tmp_path) -> None:
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'q_reap_race.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    q = PostgresCrawlQueue()
    t0 = datetime(2026, 12, 12, 3, 0, tzinfo=UTC)

    specs = [
        CrawlJobSpec(
            job_type="sku_refresh",
            dedupe_key="race:requeue",
            listing_id=None,
            platform="tiki",
            domain_host="tiki.vn",
            target_url="https://tiki.vn/race-1.html",
            crawl_tier="hot",
            priority=10,
            scheduled_at=t0,
            max_attempts=3,
        ),
        CrawlJobSpec(
            job_type="sku_refresh",
            dedupe_key="race:dlq",
            listing_id=None,
            platform="tiki",
            domain_host="tiki.vn",
            target_url="https://tiki.vn/race-2.html",
            crawl_tier="hot",
            priority=10,
            scheduled_at=t0,
            max_attempts=1,
        ),
    ]

    async with sf() as s:
        assert await q.enqueue_batch(s, specs) == 2
        claimed = await q.claim_batch(s, "w-fast", batch_size=5, lease_sec=60, now_utc=t0)
        assert len(claimed) == 2
        await s.commit()

    class _ConcurrentAckSession:
        def __init__(self, inner, queue_obj: PostgresCrawlQueue, job_ids: list[int]) -> None:
            self._inner = inner
            self._queue = queue_obj
            self._job_ids = job_ids
            self._triggered = False

        async def execute(self, statement, *args, **kwargs):
            res = await self._inner.execute(statement, *args, **kwargs)
            if not self._triggered and "SELECT " in str(statement).upper():
                self._triggered = True
                for jid in self._job_ids:
                    await self._queue.ack(self._inner, jid)
            return res

        def __getattr__(self, name: str):
            return getattr(self._inner, name)

    async with sf() as s:
        wrapper = _ConcurrentAckSession(s, q, [j.id for j in claimed])
        reaped = await q.reap_expired_leases(wrapper, now_utc=t0 + timedelta(seconds=61))  # type: ignore[arg-type]
        assert reaped == {"requeued": 0, "dead_lettered": 0}
        await s.commit()

        statuses = (await s.scalars(select(CrawlJob.status).order_by(CrawlJob.id.asc()))).all()
        assert statuses == ["done", "done"]
        dl_rows = (await s.scalars(select(IngestDeadLetter.id))).all()
        assert dl_rows == []
    await engine.dispose()
