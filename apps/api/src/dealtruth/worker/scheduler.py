"""APScheduler 24/7 worker for Tiki, VN retail chains, and 23:30 Pre-0h Digest."""

import asyncio
import contextlib
import json
import logging
import random
from datetime import UTC, datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from dealtruth.adapters.accesstrade import fetch_accesstrade_vouchers
from dealtruth.adapters.affiliate import fetch_approved_campaigns
from dealtruth.adapters.base import FetchStatus
from dealtruth.adapters.retail_vn import fetch_retail_product
from dealtruth.adapters.tiki import fetch_tiki_product
from dealtruth.config import Settings, get_settings
from dealtruth.db.repository import (
    has_recent_alert,
    load_approved_campaigns,
    load_cross_shop_quotes,
    load_peer_selling_prices,
    load_sku_observations,
    record_dead_letter,
    record_observation_interval,
    resolve_approved_voucher_platforms,
    save_alert_event,
    select_diverse_vouchers_for_roundup,
    upsert_affiliate_campaigns,
    upsert_listing_and_sku,
    upsert_sku_deal_snapshot,
    upsert_voucher_offers,
)
from dealtruth.db.schema import TrackedListing, TrackedSku
from dealtruth.db.session import create_db_engine, create_session_factory, init_db
from dealtruth.engine.baseline import split_current_and_history
from dealtruth.engine.detector import evaluate_sku_deal
from dealtruth.engine.models import Platform
from dealtruth.notifier.card_renderer import render_voucher_roundup_card
from dealtruth.notifier.telegram import (
    DigestCandidate,
    format_instant_alert,
    format_pre_0h_digest,
    format_voucher_roundup_html,
    poll_telegram_updates_once,
    send_telegram_message,
    send_telegram_photo,
    should_trigger_instant_alert,
)
from dealtruth.platform.bronze_archiver import BronzeSnapshotArchiver
from dealtruth.platform.circuit_breaker import DomainCircuitBreaker
from dealtruth.platform.drift_detector import (
    ParserDriftAlert,
    dispatch_ops_alerts,
    evaluate_parser_drift,
    record_parse_metrics,
)
from dealtruth.platform.frontier import enqueue_due_listings
from dealtruth.platform.queue import PostgresCrawlQueue
from dealtruth.platform.rate_limiter import AsyncDomainRateLimiter
from dealtruth.platform.runner import AsyncCrawlRunner
from dealtruth.vn_sale_calendar import (
    VN_TZ,
    is_double_day,
    is_pre_double_day_digest_date,
    to_vn_time,
)

logger = logging.getLogger("dealtruth.worker")
WORKER_PLATFORMS = {Platform.TIKI.value, Platform.TGDD.value, Platform.CELLPHONES.value, Platform.FPTSHOP.value}


async def poll_worker_listings_once(session_factory: async_sessionmaker[AsyncSession]) -> dict[str, int]:
    """Poll all active worker_24x7 listings politely with randomized jitter."""
    settings = get_settings()
    stats = {"polled": 0, "ok": 0, "waf_handoff": 0, "errors": 0, "alerts_sent": 0}

    async with session_factory() as session:
        listings = (
            await session.execute(
                select(
                    TrackedListing.id,
                    TrackedListing.platform,
                    TrackedListing.platform_item_id,
                    TrackedListing.url,
                    TrackedListing.canonical_product_id,
                ).where(
                    TrackedListing.poll_mode == "worker_24x7",
                    TrackedListing.platform.in_(WORKER_PLATFORMS),
                )
            )
        ).all()

    for row in listings:
        stats["polled"] += 1
        try:
            plat = Platform(row.platform)
            if plat == Platform.TIKI:
                result = await fetch_tiki_product(row.platform_item_id, url=row.url)
            else:
                result = await fetch_retail_product(plat, row.platform_item_id, row.url)

            async with session_factory() as session:
                listing_obj = await session.get(TrackedListing, row.id)
                now_utc = datetime.now(UTC)
                if listing_obj is not None:
                    listing_obj.last_polled_at = now_utc

                if result.status == FetchStatus.WAF_BLOCKED:
                    stats["waf_handoff"] += 1
                    if listing_obj is not None:
                        listing_obj.poll_mode = "needs_extension_capture"
                        listing_obj.last_error_code = "WAF_BLOCKED"
                    await record_dead_letter(
                        session,
                        source="worker_scheduler",
                        platform=row.platform,
                        error_reason=result.error_message or "WAF blocked",
                        raw_payload=result.raw_snippet or row.url,
                    )
                    await session.commit()
                elif result.status != FetchStatus.OK or not result.skus:
                    stats["errors"] += 1
                    if listing_obj is not None:
                        listing_obj.last_error_code = result.status.value
                    await record_dead_letter(
                        session,
                        source="worker_scheduler",
                        platform=row.platform,
                        error_reason=result.error_message or "Parse failed",
                        raw_payload=result.raw_snippet or json.dumps({"url": row.url}),
                    )
                    await session.commit()
                else:
                    stats["ok"] += 1
                    if listing_obj is not None:
                        listing_obj.last_error_code = None
                    for sku_payload in result.skus:
                        l_id, sku_id = await upsert_listing_and_sku(
                            session,
                            platform=sku_payload.platform.value,
                            platform_item_id=sku_payload.platform_item_id,
                            url=sku_payload.url,
                            thumbnail_url=sku_payload.thumbnail_url,
                            description=sku_payload.description,
                            specs_json=sku_payload.specs,
                            title=sku_payload.title,
                            shop_id=sku_payload.shop_id,
                            shop_name=sku_payload.shop_name,
                            is_official_mall=sku_payload.is_official_mall,
                            poll_mode="worker_24x7",
                            canonical_product_id=row.canonical_product_id,
                            platform_sku_id=sku_payload.platform_sku_id,
                            sku_name=sku_payload.sku_name,
                            attributes_json=sku_payload.attributes_json,
                            pack_quantity=sku_payload.observation.pack_quantity,
                            unit_label=sku_payload.observation.unit_label,
                        )
                        await record_observation_interval(session, sku_id, sku_payload.observation)
                        history = await load_sku_observations(session, sku_id)
                        prior_only = [h for h in history if h.valid_from < sku_payload.observation.valid_from]
                        peers = await load_peer_selling_prices(session, l_id, sku_id)
                        cross = await load_cross_shop_quotes(session, row.canonical_product_id, l_id)
                        analysis = evaluate_sku_deal(
                            sku_payload.observation,
                            prior_only,
                            now_ts=sku_payload.observation.valid_from,
                            listing_peer_selling_prices=peers,
                            cross_shop_quotes=cross,
                        )
                        await upsert_sku_deal_snapshot(
                            session, sku_id, analysis, sku_payload.observation.valid_from
                        )
                        sku_obj = await session.get(TrackedSku, sku_id)
                        if (
                            sku_obj is not None
                            and sku_obj.watch_active
                            and should_trigger_instant_alert(
                                analysis,
                                target_price_vnd=sku_obj.target_price_vnd,
                                min_discount_pct=sku_obj.alert_min_discount_pct,
                            )
                            and not await has_recent_alert(
                                session, sku_id, "instant", settings.alert_cooldown_hours
                            )
                        ):
                            msg = format_instant_alert(
                                sku_payload.title,
                                sku_payload.sku_name,
                                sku_payload.platform.value,
                                sku_payload.shop_name,
                                sku_payload.url,
                                analysis,
                            )
                            sent = await send_telegram_message(
                                settings.telegram_bot_token, settings.telegram_chat_id, msg
                            )
                            if sent:
                                stats["alerts_sent"] += 1
                                await save_alert_event(
                                    session,
                                    sku_id,
                                    "instant",
                                    analysis.verdict.value,
                                    analysis.current_breakdown.effective_public_price_vnd,
                                    analysis.baseline.old_normal_price_vnd if analysis.baseline else None,
                                    msg,
                                )
                    await session.commit()
        except Exception as exc:  # noqa: BLE001
            stats["errors"] += 1
            logger.exception("Error polling listing %s (%s)", row.id, row.url)
            async with session_factory() as err_session:
                listing_obj = await err_session.get(TrackedListing, row.id)
                if listing_obj is not None:
                    listing_obj.last_polled_at = datetime.now(UTC)
                    listing_obj.last_error_code = "WORKER_EXCEPTION"
                await record_dead_letter(
                    err_session,
                    source="worker_scheduler",
                    platform=row.platform,
                    error_reason=str(exc) or type(exc).__name__,
                    raw_payload=row.url,
                )
                await err_session.commit()

        await asyncio.sleep(settings.worker_min_request_interval_sec + random.uniform(0.3, 1.5))

    return stats


async def run_pre_0h_digest(
    session_factory: async_sessionmaker[AsyncSession], force: bool = False
) -> str:
    """Build and send the 23:30 Pre-0h double-day digest if tomorrow is a double-day."""
    settings = get_settings()
    now_vn = to_vn_time(datetime.now(UTC))
    if not force and not is_pre_double_day_digest_date(now_vn):
        return ""

    tomorrow = now_vn.date() + timedelta(days=1)
    sale_label = f"{tomorrow.day}.{tomorrow.month}" if not force else f"{now_vn.day}.{now_vn.month}"

    candidates: list[DigestCandidate] = []
    async with session_factory() as session:
        skus = (
            await session.execute(
                select(
                    TrackedSku.id,
                    TrackedSku.sku_name,
                    TrackedListing.id.label("listing_id"),
                    TrackedListing.title,
                    TrackedListing.platform,
                    TrackedListing.shop_name,
                    TrackedListing.url,
                    TrackedListing.poll_mode,
                    TrackedListing.canonical_product_id,
                )
                .join(TrackedListing, TrackedListing.id == TrackedSku.listing_id)
                .where(TrackedSku.watch_active.is_(True))
            )
        ).all()

        for row in skus:
            history = await load_sku_observations(session, row.id)
            if not history:
                continue
            current_obs, prior_history, eval_ts = split_current_and_history(history)
            peers = await load_peer_selling_prices(session, row.listing_id, row.id)
            cross = await load_cross_shop_quotes(session, row.canonical_product_id, row.listing_id)
            analysis = evaluate_sku_deal(
                current_obs,
                prior_history,
                now_ts=eval_ts,
                listing_peer_selling_prices=peers,
                cross_shop_quotes=cross,
            )
            candidates.append(
                DigestCandidate(
                    sku_id=row.id,
                    title=row.title,
                    sku_name=row.sku_name,
                    platform=row.platform,
                    shop_name=row.shop_name or row.platform,
                    url=row.url,
                    poll_mode=row.poll_mode,
                    analysis=analysis,
                )
            )

    digest_text = format_pre_0h_digest(sale_label, candidates)
    await send_telegram_message(settings.telegram_bot_token, settings.telegram_chat_id, digest_text)
    return digest_text


async def _peak_double_day_poll(session_factory: async_sessionmaker[AsyncSession]) -> None:
    if is_double_day(datetime.now(UTC)):
        await poll_worker_listings_once(session_factory)


async def _sync_accesstrade_vouchers_job(session_factory: async_sessionmaker[AsyncSession]) -> None:
    cfg = get_settings()
    if not cfg.accesstrade_api_key.strip():
        return
    try:
        offers, errs = await fetch_accesstrade_vouchers(cfg.accesstrade_api_key)
        if offers:
            async with session_factory() as s:
                ins, upd = await upsert_voucher_offers(s, offers)
                await s.commit()
            logger.info("Synced %d AccessTrade vouchers (%d new, %d updated)", len(offers), ins, upd)
        if errs:
            logger.warning("AccessTrade sync partial errors: %s", errs)
    except Exception:  # noqa: BLE001
        logger.exception("AccessTrade scheduled voucher sync failed")


async def _sync_accesstrade_campaigns_job(session_factory: async_sessionmaker[AsyncSession]) -> None:
    cfg = get_settings()
    if not cfg.accesstrade_api_key.strip():
        return
    try:
        camps = await fetch_approved_campaigns(cfg.accesstrade_api_key)
        if camps:
            async with session_factory() as s:
                ins, upd = await upsert_affiliate_campaigns(s, camps)
                await s.commit()
            logger.info(
                "Synced %d approved AccessTrade campaigns (%d new, %d updated)",
                len(camps),
                ins,
                upd,
            )
    except Exception:  # noqa: BLE001
        logger.exception("AccessTrade scheduled campaign sync failed")


async def _golden_hour_broadcast_job(session_factory: async_sessionmaker[AsyncSession]) -> None:
    cfg = get_settings()
    if (
        not cfg.telegram_auto_broadcast
        or not cfg.telegram_bot_token.strip()
        or not cfg.telegram_chat_id.strip()
    ):
        return
    try:
        async with session_factory() as s:
            approved_plats = await resolve_approved_voucher_platforms(s, cfg)
            vouchers = await select_diverse_vouchers_for_roundup(
                s, limit=6, max_per_shop=1, allowed_platforms=approved_plats
            )
        if not vouchers:
            return
        head = "SĂN MÃ KHUNG GIỜ VÀNG — DEALTRUTH VN"
        png = render_voucher_roundup_card(vouchers, heading=head, platform="ALL")
        caption, buttons = format_voucher_roundup_html(vouchers, [], heading=head)
        await send_telegram_photo(
            cfg.telegram_bot_token,
            cfg.telegram_chat_id,
            png,
            caption,
            parse_mode="HTML",
            reply_markup={"inline_keyboard": buttons} if buttons else None,
        )
    except Exception:  # noqa: BLE001
        logger.exception("Golden-hour Telegram broadcast failed")


async def _frontier_enqueue_job(session_factory: async_sessionmaker[AsyncSession]) -> int:
    try:
        async with session_factory() as session:
            count = await enqueue_due_listings(
                session, PostgresCrawlQueue(), now_utc=datetime.now(UTC)
            )
            await session.commit()
        if count > 0:
            logger.info("Frontier enqueued %d due crawl jobs", count)
        return count
    except Exception:  # noqa: BLE001
        logger.exception("Frontier enqueue job failed")
        return 0


async def _crawl_runner_batch_job(
    session_factory: async_sessionmaker[AsyncSession],
    rate_limiter: AsyncDomainRateLimiter | None = None,
    settings: Settings | None = None,
    archiver: BronzeSnapshotArchiver | None = None,
) -> dict[str, int]:
    cfg = settings or get_settings()
    limiter = rate_limiter or AsyncDomainRateLimiter()
    owns_archiver = archiver is None
    bronze = archiver or BronzeSnapshotArchiver(
        cfg.lake_root_dir,
        flush_rows=cfg.bronze_flush_rows,
        flush_interval_sec=cfg.bronze_flush_interval_sec,
    )
    try:
        async with AsyncCrawlRunner(
            session_factory=session_factory,
            queue=PostgresCrawlQueue(),
            rate_limiter=limiter,
            circuit_breaker=DomainCircuitBreaker(),
            global_max_concurrency=cfg.worker_global_max_concurrency,
            lease_sec=cfg.crawl_job_lease_sec,
            on_snapshot=bronze.append,
            on_parse_metric=record_parse_metrics,
            settings=cfg,
        ) as runner:
            stats = await runner.run_batch_once(
                worker_id="scheduler-worker-1",
                batch_size=max(1, cfg.worker_global_max_concurrency * 3),
            )
        if stats.get("claimed", 0) > 0:
            logger.info("Crawl runner batch stats: %s", stats)
        return stats
    except Exception:  # noqa: BLE001
        logger.exception("Crawl runner batch job failed")
        return {"claimed": 0, "ok": 0, "waf": 0, "errors": 0, "snapshots": 0}
    finally:
        try:
            bronze.flush(force=owns_archiver)
        except Exception:  # noqa: BLE001
            logger.exception("Failed to flush BronzeSnapshotArchiver after crawl batch")


async def _frontier_and_crawl_cycle_job(
    session_factory: async_sessionmaker[AsyncSession],
    rate_limiter: AsyncDomainRateLimiter | None = None,
    settings: Settings | None = None,
    archiver: BronzeSnapshotArchiver | None = None,
) -> dict[str, int]:
    enqueued = await _frontier_enqueue_job(session_factory)
    stats = await _crawl_runner_batch_job(
        session_factory,
        rate_limiter=rate_limiter,
        settings=settings,
        archiver=archiver,
    )
    return {"enqueued": enqueued, **stats}


async def _peak_double_day_frontier_job(
    session_factory: async_sessionmaker[AsyncSession],
    rate_limiter: AsyncDomainRateLimiter | None = None,
    settings: Settings | None = None,
    archiver: BronzeSnapshotArchiver | None = None,
) -> dict[str, int]:
    if not is_double_day(datetime.now(UTC)):
        return {"enqueued": 0, "claimed": 0, "ok": 0, "waf": 0, "errors": 0, "snapshots": 0}
    return await _frontier_and_crawl_cycle_job(
        session_factory,
        rate_limiter=rate_limiter,
        settings=settings,
        archiver=archiver,
    )


async def _bronze_daily_compaction_job(
    archiver: BronzeSnapshotArchiver,
    settings: Settings | None = None,
) -> list[dict[str, int]]:
    cfg = settings or get_settings()
    today_vn = to_vn_time(datetime.now(UTC)).date().isoformat()
    try:
        archiver.flush(force=True)
        summaries = await asyncio.to_thread(archiver.compact_pending_dates, today_vn)
        if summaries:
            logger.info("Bronze daily compaction completed: %s", summaries)
        return summaries
    except Exception as exc:  # noqa: BLE001
        logger.exception("Bronze daily compaction failed")
        await dispatch_ops_alerts(
            [
                ParserDriftAlert(
                    alert_kind="COMPACTION_ERROR",
                    platform="system",
                    severity="critical",
                    metric_value=1.0,
                    threshold=0.0,
                    sample_size=1,
                    message=f"Bronze compaction failed before {today_vn}: {exc}",
                )
            ],
            cfg,
            cooldown_minutes=60,
        )
        return []


async def _parser_drift_check_job(
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings | None = None,
) -> int:
    cfg = settings or get_settings()
    now_utc = datetime.now(UTC)
    try:
        async with session_factory() as session:
            alerts = await evaluate_parser_drift(
                session,
                now_utc=now_utc,
                lake_root=cfg.lake_root_dir,
            )
        if not alerts:
            return 0
        return await dispatch_ops_alerts(alerts, cfg, cooldown_minutes=60, now_utc=now_utc)
    except Exception:  # noqa: BLE001
        logger.exception("Parser drift check job failed")
        return 0


async def _lease_reaper_job(session_factory: async_sessionmaker[AsyncSession]) -> dict[str, int]:
    try:
        async with session_factory() as session:
            res = await PostgresCrawlQueue().reap_expired_leases(
                session, now_utc=datetime.now(UTC)
            )
            await session.commit()
        if res.get("requeued", 0) > 0 or res.get("dead_lettered", 0) > 0:
            logger.warning("Lease reaper recovered jobs: %s", res)
        return res
    except Exception:  # noqa: BLE001
        logger.exception("Lease reaper job failed")
        return {"requeued": 0, "dead_lettered": 0}


def configure_scheduler(
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    *,
    now_vn: datetime | None = None,
    archiver: BronzeSnapshotArchiver | None = None,
) -> AsyncIOScheduler:
    """Build and configure all worker jobs with resilient misfire_grace_time settings."""
    start_ts = now_vn or datetime.now(VN_TZ)
    scheduler = AsyncIOScheduler(timezone=VN_TZ)
    rate_limiter = AsyncDomainRateLimiter()
    bronze_archiver = archiver or BronzeSnapshotArchiver(
        settings.lake_root_dir,
        flush_rows=settings.bronze_flush_rows,
        flush_interval_sec=settings.bronze_flush_interval_sec,
    )

    scheduler.add_job(
        _frontier_and_crawl_cycle_job,
        trigger=IntervalTrigger(hours=settings.worker_regular_hours),
        args=[session_factory, rate_limiter, settings, bronze_archiver],
        id="regular_worker_poll",
        next_run_time=start_ts,
        misfire_grace_time=3600,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    scheduler.add_job(
        _frontier_enqueue_job,
        trigger=IntervalTrigger(minutes=5),
        args=[session_factory],
        id="frontier_enqueue",
        misfire_grace_time=1800,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    scheduler.add_job(
        _crawl_runner_batch_job,
        trigger=IntervalTrigger(minutes=1),
        args=[session_factory, rate_limiter, settings, bronze_archiver],
        id="crawl_runner_batch",
        misfire_grace_time=1800,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    scheduler.add_job(
        _lease_reaper_job,
        trigger=IntervalTrigger(minutes=2),
        args=[session_factory],
        id="lease_reaper",
        misfire_grace_time=1800,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    scheduler.add_job(
        _bronze_daily_compaction_job,
        trigger=CronTrigger(hour=3, minute=15, timezone=VN_TZ),
        args=[bronze_archiver, settings],
        id="bronze_daily_compaction",
        misfire_grace_time=1800,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    scheduler.add_job(
        _parser_drift_check_job,
        trigger=IntervalTrigger(minutes=15),
        args=[session_factory, settings],
        id="parser_drift_check",
        misfire_grace_time=1800,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    for hour in (0, 12, 20):
        scheduler.add_job(
            _peak_double_day_frontier_job,
            trigger=CronTrigger(hour=hour, minute=5, timezone=VN_TZ),
            args=[session_factory, rate_limiter, settings, bronze_archiver],
            id=f"peak_double_day_{hour}",
            misfire_grace_time=1800,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )

    scheduler.add_job(
        run_pre_0h_digest,
        trigger=CronTrigger(hour=23, minute=30, timezone=VN_TZ),
        args=[session_factory],
        id="pre_0h_digest",
        misfire_grace_time=1800,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    scheduler.add_job(
        _sync_accesstrade_vouchers_job,
        trigger=IntervalTrigger(hours=settings.accesstrade_sync_hours),
        args=[session_factory],
        id="accesstrade_voucher_sync",
        misfire_grace_time=1800,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    scheduler.add_job(
        _sync_accesstrade_campaigns_job,
        trigger=IntervalTrigger(hours=12),
        args=[session_factory],
        id="accesstrade_campaign_sync",
        misfire_grace_time=1800,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    for gh_hour in (8, 11, 19, 23):
        scheduler.add_job(
            _golden_hour_broadcast_job,
            trigger=CronTrigger(hour=gh_hour, minute=50, timezone=VN_TZ),
            args=[session_factory],
            id=f"golden_hour_broadcast_{gh_hour}",
            misfire_grace_time=1800,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )

    return scheduler


async def run_scheduler_forever() -> None:
    """Entry point for the 24/7 Docker worker container."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # Prevent httpx INFO logs from emitting Telegram bot token inside request URLs
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    settings = get_settings()
    engine = create_db_engine(settings.database_url)
    await init_db(engine)
    session_factory = create_session_factory(engine)
    archiver = BronzeSnapshotArchiver(
        settings.lake_root_dir,
        flush_rows=settings.bronze_flush_rows,
        flush_interval_sec=settings.bronze_flush_interval_sec,
    )

    scheduler = configure_scheduler(session_factory, settings, archiver=archiver)

    if settings.accesstrade_api_key.strip():
        async with session_factory() as s:
            existing_camps = await load_approved_campaigns(s)
        if not existing_camps:
            await _sync_accesstrade_campaigns_job(session_factory)

    async def _telegram_bot_loop() -> None:
        offset: int | None = None
        while True:
            cfg = get_settings()
            token = cfg.telegram_bot_token.strip()
            if not token:
                await asyncio.sleep(60)
                continue
            offset = await poll_telegram_updates_once(token, offset, session_factory, cfg)
            await asyncio.sleep(1.5)

    bot_task: asyncio.Task | None = None
    if settings.telegram_bot_token.strip():
        bot_task = asyncio.create_task(_telegram_bot_loop())
        logger.info("Telegram Bot long-polling loop started")

    scheduler.start()
    logger.info("DealTruth 24/7 worker started (TZ=%s)", settings.tz)
    try:
        while True:
            await asyncio.sleep(3600)
    finally:
        if bot_task is not None:
            bot_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await bot_task
        scheduler.shutdown(wait=False)
        try:
            archiver.flush(force=True)
        except Exception:  # noqa: BLE001
            logger.exception("Failed to flush BronzeSnapshotArchiver on shutdown")
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(run_scheduler_forever())
