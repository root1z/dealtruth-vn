"""Unit tests for parser health metrics, drift detection, and Telegram Ops cooldown."""

from collections import namedtuple
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import select

from dealtruth.adapters.base import FetchStatus
from dealtruth.config import Settings
from dealtruth.db.repository import upsert_listing_and_sku
from dealtruth.db.schema import DomainCircuitState, ParserHealthMetric, TrackedListing
from dealtruth.db.session import create_db_engine, create_session_factory, init_db
from dealtruth.platform.drift_detector import (
    ParserDriftAlert,
    clear_ops_alert_cooldown_cache,
    dispatch_ops_alerts,
    evaluate_parser_drift,
    record_parse_metrics,
)


async def test_parser_drift_alerts_on_zero_price_spike_with_cooldown(tmp_path: Path, monkeypatch) -> None:
    clear_ops_alert_cooldown_cache()
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'drift.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    t0 = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)

    async with sf() as s:
        for i in range(10):
            await record_parse_metrics(
                s,
                platform="cellphones",
                extractor_version="v1",
                status=FetchStatus.PARSE_ERROR if i < 2 else FetchStatus.OK,
                latency_ms=120 + i,
                zero_price=(i < 2),
                missing_title=(i == 0),
                missing_orig_price=(i == 1),
                missing_thumb=(i == 2),
                missing_specs=(i == 3),
                now_utc=t0 + timedelta(minutes=i),
            )
        await s.commit()

        metric_row = await s.scalar(
            select(ParserHealthMetric).where(ParserHealthMetric.platform == "cellphones")
        )
        assert metric_row is not None
        assert metric_row.requests_total == 10
        assert metric_row.ok_count == 8
        assert metric_row.parse_error_count == 2
        assert metric_row.zero_price_count == 2
        assert metric_row.missing_title_count == 1
        assert metric_row.missing_orig_price_count == 1
        assert metric_row.missing_thumb_count == 1
        assert metric_row.missing_specs_count == 1
        assert metric_row.latency_max_ms == 129

        alerts = await evaluate_parser_drift(s, now_utc=t0)

    assert any(
        a.alert_kind == "PARSER_DRIFT_CRITICAL"
        and a.platform == "cellphones"
        and a.metric_value >= 0.10
        for a in alerts
    )

    sent_msgs: list[str] = []

    async def _fake_send(token: str, chat_id: str, text: str) -> bool:
        sent_msgs.append(text)
        return True

    monkeypatch.setattr("dealtruth.platform.drift_detector.send_telegram_message", _fake_send)
    cfg = Settings(telegram_bot_token="tok", telegram_ops_chat_id="-100123")
    assert await dispatch_ops_alerts(alerts, cfg, cooldown_minutes=60, now_utc=t0) == len(alerts)
    assert await dispatch_ops_alerts(alerts, cfg, cooldown_minutes=60, now_utc=t0 + timedelta(minutes=30)) == 0
    assert await dispatch_ops_alerts(alerts, cfg, cooldown_minutes=60, now_utc=t0 + timedelta(minutes=61)) == len(alerts)
    assert len(sent_msgs) == 2 * len(alerts)

    # Dry-run when telegram_ops_chat_id is blank
    empty_cfg = Settings(telegram_bot_token="tok", telegram_ops_chat_id="")
    assert await dispatch_ops_alerts(alerts, empty_cfg, cooldown_minutes=60, now_utc=t0 + timedelta(hours=3)) == 0
    await engine.dispose()


async def test_drift_detector_covers_circuit_open_hot_freshness_and_disk_watermark(
    tmp_path: Path, monkeypatch
) -> None:
    clear_ops_alert_cooldown_cache()
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'drift_full.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)

    # Regular VN day (2026-12-10 12:00 UTC): hot SLA=90m -> 2x SLA=180m
    t_regular = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)

    async with sf() as s:
        # 1) Small sample (<10) with high error rate must NOT trigger PARSER_DRIFT_CRITICAL
        for i in range(9):
            await record_parse_metrics(
                s,
                platform="fptshop",
                extractor_version="v1",
                status=FetchStatus.PARSE_ERROR if i < 5 else FetchStatus.OK,
                latency_ms=100,
                now_utc=t_regular,
            )

        # 2) Open domain circuit
        s.add(
            DomainCircuitState(
                domain_host="thegioididong.com",
                platform="tgdd",
                state="open",
                consecutive_waf=3,
                window_requests=6,
                window_waf=3,
                trip_count=1,
                opened_at=t_regular,
                cooldown_until=t_regular + timedelta(minutes=15),
            )
        )

        # 3) Hot listings: 2 of 10 stale (> 180m) -> 20% > 10% -> HOT_FRESHNESS_BREACH
        for i in range(10):
            lid, _ = await upsert_listing_and_sku(
                s,
                platform="tiki",
                platform_item_id=f"hot-{i}",
                url=f"https://tiki.vn/hot-p{i}.html",
                title=f"Hot Item {i}",
                poll_mode="worker_24x7",
            )
            listing = await s.get(TrackedListing, lid)
            assert listing is not None
            listing.crawl_tier = "hot"
            listing.last_polled_at = (
                t_regular - timedelta(minutes=185)
                if i < 2
                else t_regular - timedelta(minutes=30)
            )
        await s.commit()

        DiskUsage = namedtuple("DiskUsage", ["total", "used", "free"])
        monkeypatch.setattr(
            "dealtruth.platform.drift_detector.shutil.disk_usage",
            lambda _path: DiskUsage(total=100_000, used=85_000, free=15_000),
        )

        alerts = await evaluate_parser_drift(s, now_utc=t_regular, lake_root=tmp_path)

    kinds = {(a.alert_kind, a.platform): a for a in alerts}
    assert ("CIRCUIT_OPEN", "tgdd") in kinds
    assert ("HOT_FRESHNESS_BREACH", "tiki") in kinds
    assert kinds[("HOT_FRESHNESS_BREACH", "tiki")].metric_value == 0.2
    assert ("DISK_HIGH_WATERMARK", "system") in kinds
    assert kinds[("DISK_HIGH_WATERMARK", "system")].metric_value == 0.85
    assert ("PARSER_DRIFT_CRITICAL", "fptshop") not in kinds

    assert all(isinstance(a, ParserDriftAlert) for a in alerts)
    await engine.dispose()


async def test_parser_drift_critical_matches_threshold_to_triggered_metric(tmp_path: Path) -> None:
    clear_ops_alert_cooldown_cache()
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'drift_pair.db'}")
    await init_db(engine)
    sf = create_session_factory(engine)
    t0 = datetime(2026, 12, 11, 14, 0, tzinfo=UTC)

    async with sf() as s:
        # Tiki: 20 samples -> parse_err_rate=0.20 (1.33x of 0.15) > zero_price_rate=0.10 (1.00x of 0.10)
        for i in range(20):
            await record_parse_metrics(
                s,
                platform="tiki",
                extractor_version="v1",
                status=FetchStatus.PARSE_ERROR if i < 4 else FetchStatus.OK,
                latency_ms=100,
                zero_price=(i < 2),
                now_utc=t0,
            )
        # FPT: 10 samples -> parse_err_rate=0.20 (1.33x of 0.15) < zero_price_rate=0.20 (2.00x of 0.10)
        for i in range(10):
            await record_parse_metrics(
                s,
                platform="fptshop",
                extractor_version="v1",
                status=FetchStatus.PARSE_ERROR if i < 2 else FetchStatus.OK,
                latency_ms=100,
                zero_price=(i < 2),
                now_utc=t0,
            )
        await s.commit()
        alerts = {a.platform: a for a in await evaluate_parser_drift(s, now_utc=t0)}

    assert alerts["tiki"].alert_kind == "PARSER_DRIFT_CRITICAL"
    assert (alerts["tiki"].metric_value, alerts["tiki"].threshold) == (0.20, 0.15)
    assert alerts["fptshop"].alert_kind == "PARSER_DRIFT_CRITICAL"
    assert (alerts["fptshop"].metric_value, alerts["fptshop"].threshold) == (0.20, 0.10)
    await engine.dispose()
