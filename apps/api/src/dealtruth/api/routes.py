"""FastAPI route definitions for ingestion, analysis, watchlist, and research lab."""

import asyncio
import base64
import binascii
import hashlib
import hmac
import json
import re
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from pydantic import ValidationError
from sqlalchemy import case, delete, func, literal, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from dealtruth.adapters.accesstrade import (
    fetch_accesstrade_shopee_datafeed_item,
    fetch_accesstrade_vouchers,
    match_vouchers_for_product,
    parse_pasted_vouchers_text,
)
from dealtruth.adapters.affiliate import (
    build_deeplink_url,
    build_platform_readiness,
    convert_product_link_core,
    detect_platform_from_host,
    extract_product_slug_query,
    fetch_accesstrade_orders,
    fetch_approved_campaigns,
    resolve_commerce_url,
    resolve_tracked_buy_link,
    select_best_campaigns_by_platform,
    select_vouchers_without_price,
    strip_tracking_query_params,
)
from dealtruth.adapters.backfill import parse_backfill_csv, parse_backfill_records
from dealtruth.adapters.base import (
    AdapterFetchResult,
    FetchStatus,
    clean_product_description,
    normalize_product_specs,
)
from dealtruth.adapters.discovery import (
    LIVE_CROSS_RETAILER_GROUPS,
    LIVE_TIKI_QUERIES,
    DiscoveredProduct,
    build_platform_search_url,
    filter_relevant_compare_items,
    infer_category_from_query,
    normalize_vi_ascii,
    parse_product_url,
    search_fptshop_catalog,
    search_lazada_catalog,
    search_tiki_catalog,
    select_primary_tiki_sku,
)
from dealtruth.adapters.retail_vn import RETAIL_HEADERS, fetch_retail_product
from dealtruth.adapters.shopee_graphql import fetch_shopee_offer_by_item
from dealtruth.adapters.tiki import TIKI_HEADERS, fetch_tiki_product
from dealtruth.affiliate_economics import evaluate_viability_gates, run_affiliate_economics_model
from dealtruth.api.schemas import (
    AffiliateCampaignSyncResponse,
    AffiliateClickItem,
    AffiliateConvertRequest,
    AffiliateConvertResponse,
    AffiliateOrderItem,
    AffiliateOrdersResponse,
    AffiliateSummaryResponse,
    ApprovedCampaignItem,
    BackfillImportRequest,
    BackfillImportResponse,
    BroadcastPreviewRequest,
    BroadcastPreviewResponse,
    BroadcastSendRequest,
    BroadcastSendResponse,
    CompareTrackRequest,
    CompareTrackResponse,
    DiscoveredProductItem,
    EpcSummary,
    ExperimentClickStatsItem,
    ExperimentEpcItem,
    ExtensionPendingItem,
    LiveCompareResponse,
    MatchedVoucherHint,
    Opp04SeedResponse,
    PlatformCompareSummary,
    PlatformReadinessItem,
    ProductSpecItem,
    SeedLiveRequest,
    SeedLiveResponse,
    SeriesPoint,
    SkuDeepDiveResponse,
    SkuInfoDetail,
    SkuPollResponse,
    SnapshotIngestRequest,
    SnapshotIngestResponse,
    UrlResolveRequest,
    UrlResolveResponse,
    VoucherImportTextRequest,
    VoucherImportTextResponse,
    VoucherOfferItem,
    VoucherSyncRequest,
    VoucherSyncResponse,
    VoucherVaultResponse,
    WatchlistCreateRequest,
    WatchlistFromUrlRequest,
    WatchlistFromUrlResponse,
    WatchlistItemSummary,
)
from dealtruth.api.ssr_pages import (
    render_public_deal_detail_html,
    render_public_policy_html,
    render_public_tools_hub_html,
    resolve_public_base_url,
)
from dealtruth.api.tracking import click_deduplicator, extract_client_ip
from dealtruth.config import get_settings
from dealtruth.db.repository import (
    _ensure_utc,
    batch_get_or_create_affiliate_clicks,
    compute_deterministic_click_code,
    count_active_vouchers_by_platform,
    discover_accesstrade_pub_id,
    get_affiliate_click_stats,
    has_recent_alert,
    load_active_vouchers_for_platforms,
    load_approved_campaigns,
    load_cross_shop_quotes,
    load_cross_shop_quotes_for_canonicals,
    load_observations_for_skus,
    load_peer_prices_for_listings,
    load_peer_selling_prices,
    load_sku_observations,
    query_voucher_offers,
    record_click_hit,
    record_dead_letter,
    record_observation_interval,
    save_alert_event,
    select_diverse_vouchers_for_roundup,
    upsert_affiliate_campaigns,
    upsert_canonical_product,
    upsert_listing_and_sku,
    upsert_sku_deal_snapshot,
    upsert_voucher_offers,
)
from dealtruth.db.schema import (
    AffiliateClick,
    AlertEvent,
    CanonicalProduct,
    PriceInterval,
    SkuDealSnapshot,
    TrackedListing,
    TrackedSku,
    VoucherOffer,
)
from dealtruth.engine.baseline import split_current_and_history
from dealtruth.engine.detector import evaluate_sku_deal
from dealtruth.engine.models import (
    ConditionalOffer,
    ConfidenceLevel,
    DealAnalysisResult,
    DealVerdict,
    Platform,
    PriceObservation,
    SourceType,
    TrapCode,
    VoucherItem,
    VoucherScope,
)
from dealtruth.engine.voucher import calculate_price_layers
from dealtruth.notifier.card_renderer import (
    fetch_product_image_bytes,
    png_bytes_to_data_url,
    render_deal_card,
    render_voucher_roundup_card,
)
from dealtruth.notifier.telegram import (
    DigestCandidate,
    format_affiliate_posts,
    format_deal_card_html,
    format_instant_alert,
    format_pre_0h_digest,
    format_voucher_roundup_html,
    format_voucher_roundup_post,
    send_telegram_message,
    send_telegram_message_detailed,
    send_telegram_photo_detailed,
    should_trigger_instant_alert,
)
from dealtruth.opp04_05 import (
    OPP04_VERIFIED_TECH_CATALOG,
    compute_opp05_checkout_optimization,
    ensure_approved_opp05_offers,
)
from dealtruth.platform.contracts import classify_contract_error, ingest_request_to_contract
from dealtruth.platform.extension_trust import (
    evaluate_extension_snapshot,
    record_corroborated_observation,
)
from dealtruth.research_eval import load_seed_watchlist_summary, run_benchmark_evaluation
from dealtruth.vn_sale_calendar import is_campaign_day
from dealtruth.worker.scheduler import WORKER_PLATFORMS, poll_worker_listings_once

router = APIRouter()


def _repo_root() -> Path:
    # Works whether launched from repo root or installed editable package
    candidates = [Path.cwd(), Path(__file__).resolve().parents[4]]
    for c in candidates:
        if (c / "research").exists():
            return c
    return Path.cwd()


async def get_db_session(request: Request):
    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        yield session


def require_ingest_token(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
) -> None:
    expected = getattr(request.app.state, "ext_ingest_token", None) or get_settings().ext_ingest_token
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Bearer token",
        )
    provided = authorization.removeprefix("Bearer ").strip()
    if not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Bearer token",
        )


@router.get("/health")
async def health_check(session: Annotated[AsyncSession, Depends(get_db_session)]) -> dict:
    await session.execute(text("SELECT 1"))
    return {"status": "ok", "db": "connected"}


@router.get("/api/v1/auth/verify")
async def verify_ingest_token(
    _: Annotated[None, Depends(require_ingest_token)],
) -> dict:
    return {"status": "ok", "authenticated": True}


def _coerce_optional_utc(val: datetime | str | None) -> datetime | None:
    if val is None:
        return None
    if isinstance(val, str):
        return _ensure_utc(datetime.fromisoformat(val))
    return _ensure_utc(val)


def _client_fingerprint_hash(request: Request, token: str) -> str:
    client_ip = extract_client_ip(request.headers, request.client.host if request.client else None)
    client_ua = request.headers.get("user-agent", "")
    salt = hashlib.sha256(token.encode()).hexdigest()[:16]
    return hashlib.sha256(f"{salt}:{client_ip}|{client_ua}".encode()).hexdigest()


@router.post("/api/v1/ingest/snapshot", response_model=SnapshotIngestResponse)
async def ingest_snapshot(
    request: Request,
    payload: SnapshotIngestRequest,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    _: Annotated[None, Depends(require_ingest_token)],
) -> SnapshotIngestResponse:
    settings = get_settings()
    req_now = datetime.now(UTC)
    fp_hash = _client_fingerprint_hash(request, settings.ext_ingest_token)
    strict_clock_skew = request.headers.get("x-dealtruth-client") == "chrome-extension"

    sanitized_raw = json.dumps(
        {
            "platform": payload.platform.value,
            "platform_item_id": payload.platform_item_id,
            "platform_sku_id": payload.platform_sku_id,
            "url": payload.url,
            "selling_price_vnd": payload.selling_price_vnd,
            "observed_at": payload.observed_at.isoformat() if payload.observed_at else None,
            "client_fingerprint_hash": fp_hash,
        }
    )

    trust_eval = await evaluate_extension_snapshot(
        session,
        payload,
        client_fingerprint_hash=fp_hash,
        now_utc=req_now,
        strict_clock_skew=strict_clock_skew,
    )
    if not trust_eval.accepted:
        err_code = trust_eval.quarantine_reason or "TRUST_REJECTED"
        await record_dead_letter(
            session,
            source="extension_trust",
            platform=payload.platform.value,
            error_reason=f"Extension snapshot rejected by trust guard: {err_code}",
            raw_payload=sanitized_raw,
            error_code=err_code,
        )
        await session.commit()
        raise HTTPException(
            status_code=422,
            detail=f"Snapshot rejected by trust guard: {err_code}",
        )

    try:
        contract = ingest_request_to_contract(
            payload,
            source_confidence=trust_eval.source_confidence,
            client_fingerprint_hash=fp_hash,
            now_utc=req_now,
            strict_clock_skew=strict_clock_skew,
        )
    except (ValidationError, ValueError) as exc:
        err_code = classify_contract_error(exc)
        await record_dead_letter(
            session,
            source="extension_contract",
            platform=payload.platform.value,
            error_reason=str(exc),
            raw_payload=sanitized_raw,
            error_code=err_code,
            schema_version="1.0",
        )
        await session.commit()
        raise HTTPException(
            status_code=422,
            detail=f"Contract validation failed ({err_code}): {exc}",
        ) from exc

    if trust_eval.quarantine_reason == "PRICE_ANOMALY_QUARANTINE":
        await record_dead_letter(
            session,
            source="extension_trust_audit",
            platform=payload.platform.value,
            error_reason="Uncorroborated price anomaly quarantined at confidence=0.30",
            raw_payload=sanitized_raw,
            error_code="PRICE_ANOMALY_QUARANTINE",
        )

    obs_ts = contract.observed_at

    canonical_id: int | None = None
    if payload.canonical_slug:
        canonical_id = await upsert_canonical_product(
            session,
            slug=payload.canonical_slug,
            name=payload.title,
            brand=payload.title.split(" ")[0],
            model_code=payload.canonical_slug.upper(),
            category=payload.category,
            standard_unit=payload.unit_label,
        )

    poll_mode = (
        "extension_only"
        if payload.platform in (Platform.SHOPEE, Platform.LAZADA, Platform.TIKTOK_SHOP)
        else "worker_24x7"
    )
    listing_id, sku_id = await upsert_listing_and_sku(
        session,
        platform=payload.platform.value,
        platform_item_id=payload.platform_item_id,
        url=payload.url,
        title=payload.title,
        shop_id=payload.shop_id,
        shop_name=payload.shop_name,
        is_official_mall=payload.is_official_mall,
        poll_mode=poll_mode,
        canonical_product_id=canonical_id,
        platform_sku_id=payload.platform_sku_id,
        sku_name=payload.sku_name,
        attributes_json=payload.attributes_json,
        pack_quantity=payload.pack_quantity,
        unit_label=payload.unit_label,
        target_price_vnd=payload.target_price_vnd,
    )
    listing_obj = await session.get(TrackedListing, listing_id)
    if listing_obj is not None:
        listing_obj.source_trust_score = trust_eval.source_confidence
        listing_obj.last_error_code = None
        listing_obj.consecutive_failures = 0
        if listing_obj.last_polled_at is None or obs_ts > _ensure_utc(listing_obj.last_polled_at):
            listing_obj.last_polled_at = obs_ts

    obs = PriceObservation(
        valid_from=obs_ts,
        original_price_vnd=max(payload.original_price_vnd, payload.selling_price_vnd),
        selling_price_vnd=payload.selling_price_vnd,
        public_vouchers=payload.public_vouchers,
        conditional_offers=payload.conditional_offers,
        est_shipping_vnd=payload.est_shipping_vnd,
        pack_quantity=payload.pack_quantity,
        unit_label=payload.unit_label,
        gifts=payload.gifts,
        stock_status=payload.stock_status,
        source_type=SourceType.EXTENSION_CAPTURE,
        source_confidence=trust_eval.source_confidence,
    )
    interval_id = await record_observation_interval(session, sku_id, obs)

    history = await load_sku_observations(session, sku_id)
    prior_only = [h for h in history if h.valid_from < obs_ts]
    peers = payload.peer_selling_prices or await load_peer_selling_prices(session, listing_id, sku_id)
    effective_canon_id = listing_obj.canonical_product_id if listing_obj is not None else canonical_id
    cross = await load_cross_shop_quotes(session, effective_canon_id, listing_id)
    analysis = evaluate_sku_deal(
        obs,
        prior_only,
        now_ts=obs_ts,
        listing_peer_selling_prices=peers,
        cross_shop_quotes=cross,
    )
    await upsert_sku_deal_snapshot(session, sku_id, analysis, obs_ts)

    alert_sent = False
    sku_obj = await session.get(TrackedSku, sku_id)
    if (
        not trust_eval.suppress_instant_alert
        and sku_obj is not None
        and sku_obj.watch_active
        and should_trigger_instant_alert(
            analysis,
            target_price_vnd=sku_obj.target_price_vnd,
            min_discount_pct=sku_obj.alert_min_discount_pct,
        )
        and not await has_recent_alert(session, sku_id, "instant", settings.alert_cooldown_hours)
    ):
        msg = format_instant_alert(
            payload.title,
            payload.sku_name,
            payload.platform.value,
            payload.shop_name or payload.platform.value,
            payload.url,
            analysis,
        )
        sent = await send_telegram_message(settings.telegram_bot_token, settings.telegram_chat_id, msg)
        if sent:
            alert_sent = True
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
    record_corroborated_observation(
        session,
        payload,
        client_fingerprint_hash=fp_hash,
        now_utc=req_now,
    )
    return SnapshotIngestResponse(
        listing_id=listing_id,
        sku_id=sku_id,
        interval_id=interval_id,
        analysis=analysis,
        alert_sent=alert_sent,
    )


@router.post("/api/v1/ingest/dead-letter")
async def ingest_dead_letter(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    _: Annotated[None, Depends(require_ingest_token)],
) -> dict:
    raw_body = (await request.body()).decode("utf-8", errors="replace")
    platform = "unknown"
    error_reason = "Extension reported parse failure"
    try:
        parsed = json.loads(raw_body)
        if isinstance(parsed, dict):
            plat_val = parsed.get("platform")
            if isinstance(plat_val, str) and plat_val.strip():
                platform = plat_val.strip()[:32]
            reason_val = parsed.get("error_reason") or parsed.get("reason") or parsed.get("error")
            if isinstance(reason_val, str) and reason_val.strip():
                error_reason = reason_val.strip()[:512]
    except json.JSONDecodeError:
        pass

    await record_dead_letter(
        session,
        source="extension_error",
        platform=platform,
        error_reason=error_reason,
        raw_payload=raw_body,
    )
    await session.commit()
    return {"status": "logged"}


async def _refresh_gold_snapshot_for_sku(
    session: AsyncSession,
    sku_id: int,
    listing_id: int,
    canonical_product_id: int | None,
) -> DealAnalysisResult | None:
    history = await load_sku_observations(session, sku_id)
    if not history:
        return None
    cur, prior, eval_ts = split_current_and_history(history)
    peers = await load_peer_selling_prices(session, listing_id, sku_id)
    cross = await load_cross_shop_quotes(session, canonical_product_id, listing_id)
    analysis = evaluate_sku_deal(
        cur,
        prior,
        now_ts=eval_ts,
        listing_peer_selling_prices=peers,
        cross_shop_quotes=cross,
    )
    await upsert_sku_deal_snapshot(session, sku_id, analysis, eval_ts)
    return analysis


@router.post("/api/v1/backfill/import", response_model=BackfillImportResponse)
async def import_backfill(
    payload: BackfillImportRequest,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    _: Annotated[None, Depends(require_ingest_token)],
) -> BackfillImportResponse:
    sku_obj = await session.get(TrackedSku, payload.sku_id)
    if sku_obj is None:
        raise HTTPException(status_code=404, detail="SKU not found")

    listing_obj = await session.get(TrackedListing, sku_obj.listing_id)
    plat_name = listing_obj.platform if listing_obj is not None else "unknown"

    earliest_live = await session.scalar(
        select(PriceInterval.valid_from)
        .where(
            PriceInterval.sku_id == payload.sku_id,
            PriceInterval.source_type != SourceType.BACKFILL_IMPORT.value,
        )
        .order_by(PriceInterval.valid_from.asc())
        .limit(1)
    )
    stop_before_ts = (
        earliest_live.replace(tzinfo=UTC)
        if earliest_live is not None and earliest_live.tzinfo is None
        else earliest_live
    )

    try:
        if payload.csv_text:
            observations = parse_backfill_csv(
                payload.csv_text,
                expand_step_series=payload.expand_step_series,
                stop_before_ts=stop_before_ts,
            )
        else:
            observations = parse_backfill_records(
                payload.records,
                expand_step_series=payload.expand_step_series,
                stop_before_ts=stop_before_ts,
            )
    except ValueError as exc:
        await record_dead_letter(
            session,
            source="backfill_import",
            platform=plat_name,
            error_reason=f"Invalid backfill payload: {exc}",
            raw_payload=json.dumps(payload.model_dump(mode="json"))[:10000],
        )
        await session.commit()
        raise HTTPException(status_code=400, detail=f"Invalid backfill payload: {exc}") from exc

    if not observations:
        await record_dead_letter(
            session,
            source="backfill_import",
            platform=plat_name,
            error_reason="No valid price records in backfill payload",
            raw_payload=json.dumps(payload.model_dump(mode="json"))[:10000],
        )
        await session.commit()
        raise HTTPException(status_code=400, detail="No valid historical price records found")

    for obs in observations:
        await record_observation_interval(session, payload.sku_id, obs)
    await session.commit()

    listing_obj = await session.get(TrackedListing, sku_obj.listing_id)
    analysis = await _refresh_gold_snapshot_for_sku(
        session,
        payload.sku_id,
        sku_obj.listing_id,
        listing_obj.canonical_product_id if listing_obj else None,
    )
    if analysis is not None:
        await session.commit()

    return BackfillImportResponse(
        sku_id=payload.sku_id, imported_count=len(observations), analysis=analysis
    )


def _watchlist_select_stmt():
    return (
        select(
            TrackedSku.id.label("sku_id"),
            TrackedSku.sku_name,
            TrackedSku.target_price_vnd,
            TrackedListing.id.label("listing_id"),
            TrackedListing.platform,
            TrackedListing.title,
            TrackedListing.shop_name,
            TrackedListing.is_official_mall,
            TrackedListing.url,
            TrackedListing.thumbnail_url,
            TrackedListing.poll_mode,
            TrackedListing.canonical_product_id,
            CanonicalProduct.slug.label("canonical_slug"),
            CanonicalProduct.category.label("canonical_category"),
        )
        .join(TrackedListing, TrackedListing.id == TrackedSku.listing_id)
        .outerjoin(CanonicalProduct, CanonicalProduct.id == TrackedListing.canonical_product_id)
    )


def _assemble_watchlist_summary(
    r,
    history: list[PriceObservation],
    peers: list[int],
    cross: list,
) -> WatchlistItemSummary:
    if not history:
        return WatchlistItemSummary(
            sku_id=r.sku_id,
            listing_id=r.listing_id,
            canonical_slug=r.canonical_slug,
            category=r.canonical_category or "tech_appliance",
            platform=Platform(r.platform),
            title=r.title,
            sku_name=r.sku_name,
            shop_name=r.shop_name or r.platform,
            is_official_mall=r.is_official_mall,
            url=r.url,
            thumbnail_url=getattr(r, "thumbnail_url", "") or "",
            poll_mode=r.poll_mode,
            target_price_vnd=r.target_price_vnd,
            summary_vi="Chưa có dữ liệu quan sát.",
        )

    cur, prior, eval_ts = split_current_and_history(history)
    res = evaluate_sku_deal(
        cur, prior, now_ts=eval_ts, listing_peer_selling_prices=peers, cross_shop_quotes=cross
    )
    vn_tz = timezone(timedelta(hours=7))
    if res.baseline is not None:
        clean_days_int = max(1, round(res.baseline.clean_observed_days))
    else:
        distinct_dates = {
            (obs.valid_from.replace(tzinfo=UTC) if obs.valid_from.tzinfo is None else obs.valid_from)
            .astimezone(vn_tz)
            .date()
            for obs in history
        }
        clean_days_int = max(1, len(distinct_dates))
    return WatchlistItemSummary(
        sku_id=r.sku_id,
        listing_id=r.listing_id,
        canonical_slug=r.canonical_slug,
        category=r.canonical_category or "tech_appliance",
        platform=Platform(r.platform),
        title=r.title,
        sku_name=r.sku_name,
        shop_name=r.shop_name or r.platform,
        is_official_mall=r.is_official_mall,
        url=r.url,
        thumbnail_url=getattr(r, "thumbnail_url", "") or "",
        poll_mode=r.poll_mode,
        last_updated_at=eval_ts,
        target_price_vnd=r.target_price_vnd,
        effective_public_price_vnd=res.current_breakdown.effective_public_price_vnd,
        selling_price_vnd=res.current_breakdown.selling_price_vnd,
        original_price_vnd=res.current_breakdown.original_price_vnd,
        conditional_promo_price_vnd=res.current_breakdown.conditional_promo_price_vnd,
        old_normal_price_vnd=res.baseline.old_normal_price_vnd if res.baseline else None,
        min_30d_price_vnd=res.baseline.min_30d_price_vnd if res.baseline else None,
        min_90d_price_vnd=res.baseline.min_90d_price_vnd if res.baseline else None,
        delta_vs_old_vnd=res.delta_vs_old_vnd,
        delta_vs_old_pct=res.delta_vs_old_pct,
        verdict=res.verdict,
        confidence=res.confidence,
        traps=[t.code for t in res.traps],
        summary_vi=res.summary_vi,
        clean_observed_days=clean_days_int,
        peer_count=res.cross_shop.peer_count,
        peer_min_price_vnd=res.cross_shop.min_peer_price_vnd,
        peer_min_shop=res.cross_shop.min_peer_shop,
    )


async def _row_to_watchlist_summary(session: AsyncSession, r) -> WatchlistItemSummary:
    history = await load_sku_observations(session, r.sku_id)
    if not history:
        return _assemble_watchlist_summary(r, [], [], [])
    peers = await load_peer_selling_prices(session, r.listing_id, r.sku_id)
    cross = await load_cross_shop_quotes(session, r.canonical_product_id, r.listing_id)
    return _assemble_watchlist_summary(r, history, peers, cross)


async def _build_watchlist_summaries_batch(
    session: AsyncSession, rows: list
) -> list[WatchlistItemSummary]:
    if not rows:
        return []
    sku_ids = [r.sku_id for r in rows]
    listing_ids = [r.listing_id for r in rows]
    canonical_ids = [r.canonical_product_id for r in rows if r.canonical_product_id is not None]

    obs_by_sku = await load_observations_for_skus(session, sku_ids)
    peers_by_listing = await load_peer_prices_for_listings(session, listing_ids)
    cross_by_canonical = await load_cross_shop_quotes_for_canonicals(session, canonical_ids)

    items: list[WatchlistItemSummary] = []
    for r in rows:
        history = obs_by_sku.get(r.sku_id, [])
        if not history:
            items.append(_assemble_watchlist_summary(r, [], [], []))
            continue
        peers = [
            price
            for peer_sid, price in peers_by_listing.get(r.listing_id, {}).items()
            if peer_sid != r.sku_id
        ]
        cross = (
            [
                quote
                for lid, quote in cross_by_canonical.get(r.canonical_product_id, [])
                if lid != r.listing_id
            ]
            if r.canonical_product_id is not None
            else []
        )
        items.append(_assemble_watchlist_summary(r, history, peers, cross))
    return items


async def _fetch_platform_product(
    platform: Platform,
    item_id: str,
    url: str,
    tiki_client: httpx.AsyncClient | None = None,
    retail_client: httpx.AsyncClient | None = None,
) -> AdapterFetchResult:
    if platform == Platform.TIKI:
        return await fetch_tiki_product(item_id, url=url, client=tiki_client)
    return await fetch_retail_product(platform, item_id, url, client=retail_client)


@router.get("/api/v1/watchlist", response_model=list[WatchlistItemSummary])
async def list_watchlist(
    response: Response,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    limit: int = 200,
    offset: int = 0,
) -> list[WatchlistItemSummary]:
    clean_limit = max(1, min(int(limit), 500))
    clean_offset = max(0, int(offset))
    rows = list(
        (
            await session.execute(
                _watchlist_select_stmt()
                .where(TrackedSku.watch_active.is_(True))
                .order_by(TrackedSku.id.desc())
                .offset(clean_offset)
                .limit(clean_limit)
            )
        ).all()
    )
    pub_id, best_camps = await _load_aff_context(session)

    sku_ids = [r.sku_id for r in rows]
    snap_by_sku: dict[int, object] = {}
    if sku_ids:
        snap_rows = (
            await session.execute(
                select(
                    SkuDealSnapshot.sku_id,
                    SkuDealSnapshot.verdict,
                    SkuDealSnapshot.confidence,
                    SkuDealSnapshot.effective_public_price_vnd,
                    SkuDealSnapshot.selling_price_vnd,
                    SkuDealSnapshot.original_price_vnd,
                    SkuDealSnapshot.conditional_promo_price_vnd,
                    SkuDealSnapshot.old_normal_price_vnd,
                    SkuDealSnapshot.min_30d_price_vnd,
                    SkuDealSnapshot.min_90d_price_vnd,
                    SkuDealSnapshot.delta_vs_old_vnd,
                    SkuDealSnapshot.delta_vs_old_pct,
                    SkuDealSnapshot.traps_json,
                    SkuDealSnapshot.summary_vi,
                    SkuDealSnapshot.clean_observed_days,
                    SkuDealSnapshot.peer_count,
                    SkuDealSnapshot.peer_min_price_vnd,
                    SkuDealSnapshot.peer_min_shop,
                    SkuDealSnapshot.last_observed_at,
                ).where(SkuDealSnapshot.sku_id.in_(sku_ids))
            )
        ).all()
        snap_by_sku = {s.sku_id: s for s in snap_rows}

    missing_rows = [r for r in rows if r.sku_id not in snap_by_sku]
    fallback_by_sku = (
        {
            item.sku_id: item
            for item in await _build_watchlist_summaries_batch(session, missing_rows)
        }
        if missing_rows
        else {}
    )

    items: list[WatchlistItemSummary] = []
    for r in rows:
        snap = snap_by_sku.get(r.sku_id)
        if snap is not None:
            item = WatchlistItemSummary(
                sku_id=r.sku_id,
                listing_id=r.listing_id,
                canonical_slug=r.canonical_slug,
                category=r.canonical_category or "tech_appliance",
                platform=Platform(r.platform),
                title=r.title,
                sku_name=r.sku_name,
                shop_name=r.shop_name or r.platform,
                is_official_mall=r.is_official_mall,
                url=r.url,
                thumbnail_url=getattr(r, "thumbnail_url", "") or "",
                poll_mode=r.poll_mode,
                last_updated_at=_coerce_optional_utc(snap.last_observed_at),
                target_price_vnd=r.target_price_vnd,
                effective_public_price_vnd=snap.effective_public_price_vnd,
                selling_price_vnd=snap.selling_price_vnd,
                original_price_vnd=snap.original_price_vnd,
                conditional_promo_price_vnd=snap.conditional_promo_price_vnd,
                old_normal_price_vnd=snap.old_normal_price_vnd,
                min_30d_price_vnd=snap.min_30d_price_vnd,
                min_90d_price_vnd=snap.min_90d_price_vnd,
                delta_vs_old_vnd=snap.delta_vs_old_vnd,
                delta_vs_old_pct=snap.delta_vs_old_pct,
                verdict=DealVerdict(snap.verdict),
                confidence=ConfidenceLevel(snap.confidence),
                traps=[TrapCode(c) for c in (snap.traps_json or [])],
                summary_vi=snap.summary_vi,
                clean_observed_days=max(1, round(snap.clean_observed_days)),
                peer_count=snap.peer_count,
                peer_min_price_vnd=snap.peer_min_price_vnd,
                peer_min_shop=snap.peer_min_shop,
            )
        else:
            item = fallback_by_sku[r.sku_id]
        items.append(item)

    settings = get_settings()
    wl_specs = [
        spec
        for idx, item in enumerate(items)
        if (
            spec := _build_tracked_click_spec(
                key=f"wl:{idx}",
                target_url=item.url,
                platform=item.platform.value,
                pub_id=pub_id,
                best_camps=best_camps,
                source_channel="watchlist",
                medium="watchlist",
                title=item.title,
            )
        )
        is not None
    ]
    tracked_wl = await _batch_tracked_affiliate_urls(
        session,
        wl_specs,
        public_base_url=settings.public_base_url,
        absolute_required=False,
    )
    for idx, item in enumerate(items):
        item.affiliate_url = tracked_wl.get(f"wl:{idx}", "")

    response.headers["Cache-Control"] = "public, max-age=0, s-maxage=30, stale-while-revalidate=60"
    return items


@router.post("/api/v1/watchlist", response_model=WatchlistItemSummary)
async def add_to_watchlist(
    payload: WatchlistCreateRequest,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    _: Annotated[None, Depends(require_ingest_token)],
) -> WatchlistItemSummary:
    canonical_id: int | None = None
    if payload.canonical_slug:
        canonical_id = await upsert_canonical_product(
            session,
            slug=payload.canonical_slug,
            name=payload.title,
            brand=payload.brand,
            model_code=payload.model_code,
            category=payload.category,
            standard_unit=payload.unit_label,
        )

    poll_mode = (
        "extension_only"
        if payload.platform in (Platform.SHOPEE, Platform.LAZADA, Platform.TIKTOK_SHOP)
        else "worker_24x7"
    )
    listing_id, sku_id = await upsert_listing_and_sku(
        session,
        platform=payload.platform.value,
        platform_item_id=payload.platform_item_id,
        url=payload.url,
        title=payload.title,
        shop_name=payload.shop_name,
        is_official_mall=payload.is_official_mall,
        poll_mode=poll_mode,
        canonical_product_id=canonical_id,
        platform_sku_id=payload.platform_sku_id,
        sku_name=payload.sku_name,
        pack_quantity=payload.pack_quantity,
        unit_label=payload.unit_label,
        target_price_vnd=payload.target_price_vnd,
        alert_min_discount_pct=payload.alert_min_discount_pct,
    )
    await session.commit()
    persisted_sku = await session.get(TrackedSku, sku_id)
    return WatchlistItemSummary(
        sku_id=sku_id,
        listing_id=listing_id,
        canonical_slug=payload.canonical_slug,
        category=payload.category,
        platform=payload.platform,
        title=payload.title,
        sku_name=payload.sku_name,
        shop_name=payload.shop_name or payload.platform.value,
        is_official_mall=payload.is_official_mall,
        url=payload.url,
        poll_mode=poll_mode,
        target_price_vnd=persisted_sku.target_price_vnd if persisted_sku is not None else payload.target_price_vnd,
        summary_vi="Đã thêm vào Watchlist, đang chờ snapshot đầu tiên.",
    )


@router.get("/api/v1/skus/{sku_id}/analysis", response_model=SkuDeepDiveResponse)
async def get_sku_analysis(
    sku_id: int,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> SkuDeepDiveResponse:
    row = (
        await session.execute(
            select(
                TrackedSku.id.label("sku_id"),
                TrackedSku.sku_name,
                TrackedSku.pack_quantity,
                TrackedSku.unit_label,
                TrackedSku.target_price_vnd,
                TrackedListing.id.label("listing_id"),
                TrackedListing.platform,
                TrackedListing.title,
                TrackedListing.shop_name,
                TrackedListing.is_official_mall,
                TrackedListing.url,
                TrackedListing.thumbnail_url,
                TrackedListing.description,
                TrackedListing.specs_json,
                TrackedListing.poll_mode,
                TrackedListing.canonical_product_id,
                CanonicalProduct.slug.label("canonical_slug"),
            )
            .join(TrackedListing, TrackedListing.id == TrackedSku.listing_id)
            .outerjoin(CanonicalProduct, CanonicalProduct.id == TrackedListing.canonical_product_id)
            .where(TrackedSku.id == sku_id)
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="SKU not found")

    settings = get_settings()
    pub_id, best_camps = await _load_aff_context(session)
    deepdive_spec = _build_tracked_click_spec(
        key="sku",
        target_url=row.url,
        platform=row.platform,
        pub_id=pub_id,
        best_camps=best_camps,
        source_channel="deepdive",
        medium="deepdive",
        title=row.title,
    )
    tracked_deep = (
        await _batch_tracked_affiliate_urls(
            session,
            [deepdive_spec],
            public_base_url=settings.public_base_url,
            absolute_required=False,
        )
        if deepdive_spec
        else {}
    )
    sku_info = SkuInfoDetail(
        sku_id=row.sku_id,
        listing_id=row.listing_id,
        canonical_slug=row.canonical_slug,
        platform=Platform(row.platform),
        title=row.title,
        sku_name=row.sku_name,
        shop_name=row.shop_name or row.platform,
        is_official_mall=row.is_official_mall,
        url=row.url,
        thumbnail_url=row.thumbnail_url or "",
        description=row.description or "",
        specs=[
            ProductSpecItem(label=str(s["label"]), value=str(s["value"]))
            for s in (row.specs_json or [])
            if isinstance(s, dict) and s.get("label") and s.get("value")
        ],
        affiliate_url=tracked_deep.get("sku", ""),
        poll_mode=row.poll_mode,
        pack_quantity=row.pack_quantity,
        unit_label=row.unit_label,
        target_price_vnd=row.target_price_vnd,
    )
    cross = await load_cross_shop_quotes(session, row.canonical_product_id, row.listing_id)

    history = await load_sku_observations(session, sku_id)
    if not history:
        return SkuDeepDiveResponse(
            sku_info=sku_info,
            analysis=None,
            series=[],
            cross_shop_quotes=cross,
        )

    cur, prior, eval_ts = split_current_and_history(history)
    peers = await load_peer_selling_prices(session, row.listing_id, sku_id)
    analysis = evaluate_sku_deal(
        cur, prior, now_ts=eval_ts, listing_peer_selling_prices=peers, cross_shop_quotes=cross
    )

    series_rows = (
        await session.execute(
            select(
                PriceInterval.valid_from,
                PriceInterval.valid_to,
                PriceInterval.original_price_vnd,
                PriceInterval.selling_price_vnd,
                PriceInterval.effective_public_price_vnd,
                PriceInterval.conditional_promo_price_vnd,
                PriceInterval.unit_effective_price_vnd,
                PriceInterval.shop_voucher_vnd,
                PriceInterval.platform_public_voucher_vnd,
                PriceInterval.gift_summary,
                PriceInterval.source_type,
                PriceInterval.source_confidence,
            )
            .where(PriceInterval.sku_id == sku_id)
            .order_by(PriceInterval.valid_from.asc())
        )
    ).all()

    series = [
        SeriesPoint(
            timestamp=s.valid_from,
            valid_to=s.valid_to,
            original_price_vnd=s.original_price_vnd,
            selling_price_vnd=s.selling_price_vnd,
            effective_public_price_vnd=s.effective_public_price_vnd,
            conditional_promo_price_vnd=s.conditional_promo_price_vnd,
            unit_effective_price_vnd=s.unit_effective_price_vnd,
            shop_voucher_vnd=s.shop_voucher_vnd,
            platform_public_voucher_vnd=s.platform_public_voucher_vnd,
            gift_summary=s.gift_summary,
            source_type=s.source_type,
            source_confidence=s.source_confidence,
            is_campaign_day=is_campaign_day(s.valid_from),
        )
        for s in series_rows
    ]

    return SkuDeepDiveResponse(
        sku_info=sku_info,
        analysis=analysis,
        series=series,
        cross_shop_quotes=cross,
    )


@router.get("/api/v1/extension/pending", response_model=list[ExtensionPendingItem])
async def extension_pending_sync(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    _: Annotated[None, Depends(require_ingest_token)],
    limit: int = 20,
) -> list[ExtensionPendingItem]:
    clean_limit = max(1, min(int(limit), 50))
    now_utc = datetime.now(UTC)
    tier_rank = case(
        (TrackedListing.crawl_tier == "hot", 1),
        (TrackedListing.crawl_tier == "warm", 2),
        else_=3,
    )
    last_conf_col = func.max(PriceInterval.last_confirmed_at).label("last_confirmed_at")

    rows = (
        await session.execute(
            select(
                TrackedSku.id.label("sku_id"),
                TrackedListing.id.label("listing_id"),
                TrackedListing.platform,
                TrackedListing.title,
                TrackedListing.url,
                TrackedListing.poll_mode,
                last_conf_col,
            )
            .join(TrackedListing, TrackedListing.id == TrackedSku.listing_id)
            .outerjoin(PriceInterval, PriceInterval.sku_id == TrackedSku.id)
            .where(
                TrackedSku.watch_active.is_(True),
                TrackedListing.poll_mode.in_(("extension_only", "needs_extension_capture")),
                or_(
                    TrackedListing.extension_claimed_until.is_(None),
                    TrackedListing.extension_claimed_until < now_utc,
                ),
            )
            .group_by(
                TrackedSku.id,
                TrackedListing.id,
                TrackedListing.platform,
                TrackedListing.title,
                TrackedListing.url,
                TrackedListing.poll_mode,
                TrackedListing.crawl_tier,
            )
            .order_by(
                tier_rank.asc(),
                last_conf_col.asc().nulls_first(),
                TrackedSku.id.asc(),
            )
            .limit(clean_limit)
        )
    ).all()

    listing_ids = list({r.listing_id for r in rows})
    if listing_ids:
        await session.execute(
            update(TrackedListing)
            .where(TrackedListing.id.in_(listing_ids))
            .values(extension_claimed_until=now_utc + timedelta(minutes=5))
            .execution_options(synchronize_session="fetch")
        )
        await session.commit()

    return [
        ExtensionPendingItem(
            sku_id=r.sku_id,
            platform=Platform(r.platform),
            title=r.title,
            url=r.url,
            poll_mode=r.poll_mode,
            last_confirmed_at=_coerce_optional_utc(r.last_confirmed_at),
        )
        for r in rows
    ]


_BENCHMARK_CACHE: tuple[tuple[int, int], dict] | None = None


@router.get("/api/v1/research/benchmark")
async def get_research_benchmark(response: Response) -> dict:
    global _BENCHMARK_CACHE
    root = _repo_root()
    dataset_path = root / "research" / "benchmark_dataset.json"
    seed_path = root / "research" / "seed_watchlist.yaml"
    if not dataset_path.exists():
        raise HTTPException(status_code=404, detail="Benchmark dataset not found")

    cache_key = (
        dataset_path.stat().st_mtime_ns,
        seed_path.stat().st_mtime_ns if seed_path.exists() else 0,
    )
    if _BENCHMARK_CACHE is not None and _BENCHMARK_CACHE[0] == cache_key:
        report = _BENCHMARK_CACHE[1]
    else:
        report = run_benchmark_evaluation(dataset_path)
        report["seed_watchlist"] = load_seed_watchlist_summary(seed_path)
        _BENCHMARK_CACHE = (cache_key, report)

    response.headers["Cache-Control"] = "public, max-age=300, s-maxage=3600"
    return report


@router.get("/api/v1/research/affiliate-viability")
async def get_affiliate_viability_report(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict:
    listing_rows = (
        await session.execute(
            select(TrackedListing.platform, func.count(TrackedListing.id).label("cnt")).group_by(
                TrackedListing.platform
            )
        )
    ).all()
    listings_by_platform = {r.platform: int(r.cnt or 0) for r in listing_rows}
    total_listings = sum(listings_by_platform.values())

    settings = get_settings()
    voucher_counts, _ = await count_active_vouchers_by_platform(session)
    campaigns = await load_approved_campaigns(session)
    approved_set = {c.platform for c in campaigns if c.platform != "other"}
    if settings.shopee_direct_configured:
        approved_set.add("shopee")
    approved_platforms = sorted(approved_set)
    missing_major = [
        p
        for p in ("shopee", "tiktok_shop", "lazada", "tiki", "cellphones", "fptshop")
        if p not in approved_set
    ]
    click_stats = await get_affiliate_click_stats(session, recent_limit=20)
    shopee_tiktok_count = listings_by_platform.get("shopee", 0) + listings_by_platform.get("tiktok_shop", 0)

    model = run_affiliate_economics_model(_repo_root() / "research" / "competitor_benchmark.yaml")
    return {
        "live_audit": {
            "listings_by_platform": listings_by_platform,
            "total_listings": total_listings,
            "active_vouchers_by_platform": voucher_counts,
            "total_vouchers": sum(voucher_counts.values()),
            "approved_platforms": approved_platforms,
            "approved_campaigns_total": len(campaigns),
            "missing_major_platforms": missing_major,
            "has_major_marketplace_approved": any(
                p in approved_set for p in ("shopee", "tiktok_shop", "lazada")
            ),
            "shopee_tiktok_tracked_share_pct": (
                round(100.0 * shopee_tiktok_count / total_listings, 1) if total_listings > 0 else 0.0
            ),
            "total_links": click_stats["total_links"],
            "total_clicks": click_stats["total_clicks"],
            "clicks_by_experiment": click_stats["by_experiment"],
        },
        "economics": {
            "assumptions": model["assumptions"],
            "niches": model["niches"],
            "cap_impact": model["cap_impact"],
            "sensitivity_grid": model["sensitivity_grid"],
            "vn_market_context": model["vn_market_context"],
        },
        "competitors": model["competitors"],
        "hypotheses": model["hypotheses"],
        "experiment_groups": model["experiment_groups"],
        "gate_thresholds": model["gate_thresholds"],
    }


@router.get("/api/v1/alerts/digest-preview")
async def preview_pre_0h_digest(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict:
    rows = (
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

    candidates: list[DigestCandidate] = []
    for r in rows:
        history = await load_sku_observations(session, r.id)
        if not history:
            continue
        cur, prior, eval_ts = split_current_and_history(history)
        peers = await load_peer_selling_prices(session, r.listing_id, r.id)
        cross = await load_cross_shop_quotes(session, r.canonical_product_id, r.listing_id)
        analysis = evaluate_sku_deal(
            cur, prior, now_ts=eval_ts, listing_peer_selling_prices=peers, cross_shop_quotes=cross
        )
        candidates.append(
            DigestCandidate(
                sku_id=r.id,
                title=r.title,
                sku_name=r.sku_name,
                platform=r.platform,
                shop_name=r.shop_name or r.platform,
                url=r.url,
                poll_mode=r.poll_mode,
                analysis=analysis,
            )
        )

    return {"digest_text": format_pre_0h_digest("12.12", candidates), "count": len(candidates)}


@router.post("/api/v1/research/seed-demo")
async def seed_demo_watchlist(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    _: Annotated[None, Depends(require_ingest_token)],
) -> dict:
    """Populate illustrative multi-trap SKU histories for interactive dashboard walkthrough."""
    now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)

    # 1. Cross-shop Canon: Apple AirPods 4 ANC (Tiki, CellphoneS, Shopee Mall)
    canon_ap4 = await upsert_canonical_product(
        session,
        slug="apple-airpods-4-anc",
        name="Apple AirPods 4 Chống Ồn Chủ Động (ANC)",
        brand="Apple",
        model_code="MXP93ZA/A",
        category="tech_appliance",
        standard_unit="chiếc",
    )

    # 1a. Shopee Mall genuine deep deal (normal 4.290k -> 12.12 selling 3.890k - voucher 300k = 3.590k)
    lid_ap4_shp, sku_ap4_shp = await upsert_listing_and_sku(
        session,
        platform="shopee",
        platform_item_id="demo-ap4-shp",
        url="https://shopee.vn/apple-airpods-4-anc-demo",
        title="Tai nghe Apple AirPods 4 Chống ồn chủ động (ANC)",
        shop_name="Apple Flagship Store",
        is_official_mall=True,
        poll_mode="extension_only",
        canonical_product_id=canon_ap4,
        platform_sku_id="MXP93-VN",
        sku_name="Trắng (Chính hãng VN/A)",
        target_price_vnd=3_700_000,
    )
    for d in range(45, 0, -1):
        ts = now - timedelta(days=d)
        sell = 3_950_000 if d == 31 else 4_290_000  # 11.11 was 3.950k
        await record_observation_interval(
            session,
            sku_ap4_shp,
            PriceObservation(
                valid_from=ts,
                original_price_vnd=4_790_000,
                selling_price_vnd=sell,
                source_type=SourceType.EXTENSION_CAPTURE,
            ),
        )
    await record_observation_interval(
        session,
        sku_ap4_shp,
        PriceObservation(
            valid_from=now,
            original_price_vnd=4_790_000,
            selling_price_vnd=3_890_000,
            public_vouchers=[
                VoucherItem(
                    code="ELHA1212",
                    title="Mã sàn Điện tử 300k",
                    scope=VoucherScope.PLATFORM_PUBLIC,
                    discount_type="fixed_vnd",
                    discount_value=300_000,
                    min_spend_vnd=3_000_000,
                )
            ],
            conditional_offers=[
                ConditionalOffer(title="Mở thẻ VPBank giảm thêm 200k", kind="bank_card", estimated_discount_vnd=200_000)
            ],
            source_type=SourceType.EXTENSION_CAPTURE,
        ),
    )

    # 1b. CellphoneS conditional mask demo (shows 3.790k with VNPay/Thu cũ)
    lid_ap4_cps, sku_ap4_cps = await upsert_listing_and_sku(
        session,
        platform="cellphones",
        platform_item_id="demo-ap4-cps",
        url="https://cellphones.com.vn/airpods-4-anc-demo.html",
        title="Tai nghe Apple AirPods 4 ANC",
        shop_name="CellphoneS",
        is_official_mall=True,
        poll_mode="worker_24x7",
        canonical_product_id=canon_ap4,
        platform_sku_id="CPS-MXP93",
        sku_name="Chính hãng VN/A",
    )
    for d in range(30, -1, -1):
        ts = now - timedelta(days=d)
        sell = 3_990_000 if d == 0 else 4_190_000
        await record_observation_interval(
            session,
            sku_ap4_cps,
            PriceObservation(
                valid_from=ts,
                original_price_vnd=4_790_000,
                selling_price_vnd=sell,
                conditional_offers=[
                    ConditionalOffer(title="Thu cũ đổi mới trợ giá 500k", kind="trade_in", estimated_discount_vnd=500_000),
                    ConditionalOffer(title="Giảm thêm 200k qua VNPay-QR", kind="ewallet", estimated_discount_vnd=200_000),
                ],
                source_type=SourceType.WORKER_HTML,
            ),
        )

    # 2. Fake Pump & Drop Demo (La Roche-Posay Duo+ M 40ml)
    canon_lrp = await upsert_canonical_product(
        session,
        slug="laroche-posay-duo-m-40ml",
        name="Kem giảm mụn La Roche-Posay Effaclar Duo+ M 40ml",
        brand="La Roche-Posay",
        model_code="LRP-DUO-M-40ML",
        category="cosmetics_fmcg",
        standard_unit="tuýp 40ml",
    )
    lid_lrp, sku_lrp = await upsert_listing_and_sku(
        session,
        platform="lazada",
        platform_item_id="demo-lrp-laz",
        url="https://www.lazada.vn/lrp-duo-m-40ml-demo",
        title="La Roche-Posay Kem Dưỡng Giảm Mụn Effaclar Duo+ M 40ml",
        shop_name="La Roche-Posay LazMall",
        is_official_mall=True,
        poll_mode="extension_only",
        canonical_product_id=canon_lrp,
        platform_sku_id="LRP-40ML-SINGLE",
        sku_name="Tuýp 40ml",
    )
    for d in range(40, 0, -1):
        ts = now - timedelta(days=d)
        # Normal 345k, pumped to 445k on T-9..T-2, dropped back to 342k on 12.12!
        sell = 445_000 if 2 <= d <= 9 else 345_000
        await record_observation_interval(
            session,
            sku_lrp,
            PriceObservation(
                valid_from=ts,
                original_price_vnd=495_000,
                selling_price_vnd=sell,
                gifts=["Sữa rửa mặt mini 15ml"] if d >= 10 else [],
                source_type=SourceType.EXTENSION_CAPTURE,
            ),
        )
    await record_observation_interval(
        session,
        sku_lrp,
        PriceObservation(
            valid_from=now,
            original_price_vnd=495_000,
            selling_price_vnd=342_000,
            gifts=[],  # Gift stripped on 12.12!
            source_type=SourceType.EXTENSION_CAPTURE,
        ),
    )

    # 3. Voucher Offset Demo (Anker Zolo PowerBank 20.000mAh)
    canon_anker = await upsert_canonical_product(
        session,
        slug="anker-zolo-a1689",
        name="Pin sạc dự phòng Anker Zolo 20.000mAh 30W A1689",
        brand="Anker",
        model_code="A1689",
        category="tech_appliance",
        standard_unit="chiếc",
    )
    lid_anker, sku_anker = await upsert_listing_and_sku(
        session,
        platform="tiki",
        platform_item_id="demo-anker-tiki",
        url="https://tiki.vn/anker-zolo-a1689-demo",
        title="Pin Sạc Dự Phòng Anker Zolo 20.000mAh 30W A1689",
        shop_name="Anker Official Store",
        is_official_mall=True,
        poll_mode="worker_24x7",
        canonical_product_id=canon_anker,
        platform_sku_id="A1689-BLACK",
        sku_name="Đen - 20.000mAh",
    )
    for d in range(35, 0, -1):
        ts = now - timedelta(days=d)
        await record_observation_interval(
            session,
            sku_anker,
            PriceObservation(
                valid_from=ts,
                original_price_vnd=850_000,
                selling_price_vnd=590_000,
                source_type=SourceType.WORKER_API,
            ),
        )
    await record_observation_interval(
        session,
        sku_anker,
        PriceObservation(
            valid_from=now,
            original_price_vnd=850_000,
            selling_price_vnd=640_000,
            public_vouchers=[
                VoucherItem(
                    code="ANKER50K",
                    title="Shop Voucher giảm 50k",
                    scope=VoucherScope.SHOP_PUBLIC,
                    discount_type="fixed_vnd",
                    discount_value=50_000,
                    min_spend_vnd=500_000,
                )
            ],
            source_type=SourceType.WORKER_API,
        ),
    )

    for demo_sid, demo_lid, demo_cid in (
        (sku_ap4_shp, lid_ap4_shp, canon_ap4),
        (sku_ap4_cps, lid_ap4_cps, canon_ap4),
        (sku_lrp, lid_lrp, canon_lrp),
        (sku_anker, lid_anker, canon_anker),
    ):
        await _refresh_gold_snapshot_for_sku(session, demo_sid, demo_lid, demo_cid)

    await session.commit()
    return {"status": "seeded", "skus_created": [sku_ap4_shp, sku_ap4_cps, sku_lrp, sku_anker]}


async def _persist_fetched_sku(
    session: AsyncSession,
    *,
    chosen,
    poll_mode: str,
    canonical_product_id: int | None,
    target_price_vnd: int | None = None,
) -> tuple[int, int]:
    """Upsert listing + primary SKU from a fetched adapter payload and record observation."""
    listing_id, sku_id = await upsert_listing_and_sku(
        session,
        platform=chosen.platform.value,
        platform_item_id=chosen.platform_item_id,
        url=chosen.url,
        thumbnail_url=chosen.thumbnail_url,
        description=chosen.description,
        specs_json=chosen.specs,
        title=chosen.title,
        shop_id=chosen.shop_id,
        shop_name=chosen.shop_name,
        is_official_mall=chosen.is_official_mall,
        poll_mode=poll_mode,
        canonical_product_id=canonical_product_id,
        platform_sku_id=chosen.platform_sku_id,
        sku_name=chosen.sku_name,
        attributes_json=chosen.attributes_json,
        pack_quantity=chosen.observation.pack_quantity,
        unit_label=chosen.observation.unit_label,
        target_price_vnd=target_price_vnd,
    )
    listing_obj = await session.get(TrackedListing, listing_id)
    if listing_obj is not None:
        listing_obj.last_polled_at = datetime.now(UTC)
        listing_obj.last_error_code = None
        if chosen.title:
            listing_obj.title = chosen.title
        if chosen.shop_name:
            listing_obj.shop_name = chosen.shop_name
        if canonical_product_id is not None:
            listing_obj.canonical_product_id = canonical_product_id
    sku_obj = await session.get(TrackedSku, sku_id)
    if sku_obj is not None:
        sku_obj.watch_active = True
    await record_observation_interval(session, sku_id, chosen.observation)
    effective_canon_id = (
        listing_obj.canonical_product_id if listing_obj is not None else canonical_product_id
    )
    await _refresh_gold_snapshot_for_sku(session, sku_id, listing_id, effective_canon_id)
    return listing_id, sku_id


def _to_discovered_item_schema(
    it: DiscoveredProduct, tracked_keys: set[tuple[str, str]]
) -> DiscoveredProductItem:
    return DiscoveredProductItem(
        platform=it.platform,
        platform_item_id=it.platform_item_id,
        title=it.title,
        url=it.url,
        shop_name=it.shop_name,
        is_official_mall=it.is_official_mall,
        selling_price_vnd=it.selling_price_vnd,
        original_price_vnd=it.original_price_vnd,
        discount_rate_pct=it.discount_rate_pct,
        rating_average=it.rating_average,
        quantity_sold=it.quantity_sold,
        thumbnail_url=it.thumbnail_url,
        category=it.category,
        already_tracked=(it.platform.value, it.platform_item_id) in tracked_keys,
        promo_badges=list(it.promo_badges),
        voucher_discount_vnd=it.voucher_discount_vnd,
        effective_price_vnd=it.effective_price_vnd,
        has_freeship=it.has_freeship,
        pack_quantity=it.pack_quantity,
        unit_label=it.unit_label,
        unit_price_vnd=it.unit_price_vnd,
    )


async def _load_active_tracked_keys(session: AsyncSession) -> set[tuple[str, str]]:
    rows = (
        await session.execute(
            select(TrackedListing.platform, TrackedListing.platform_item_id)
            .join(TrackedSku, TrackedSku.listing_id == TrackedListing.id)
            .where(TrackedSku.watch_active.is_(True))
        )
    ).all()
    return {(r.platform, r.platform_item_id) for r in rows}


@router.get("/api/v1/discover/search", response_model=list[DiscoveredProductItem])
async def discover_products_search(
    q: str,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    limit: int = 12,
    category: str = "tech_appliance",
) -> list[DiscoveredProductItem]:
    if category not in ("tech_appliance", "cosmetics_fmcg"):
        raise HTTPException(status_code=400, detail="Category phải là tech_appliance hoặc cosmetics_fmcg.")
    try:
        items = await search_tiki_catalog(q, limit=limit, category=category)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Lỗi tìm kiếm trên Tiki: {exc}") from exc

    tracked_keys = await _load_active_tracked_keys(session)
    return [_to_discovered_item_schema(it, tracked_keys) for it in items]


@router.post("/api/v1/discover/resolve-url", response_model=UrlResolveResponse)
async def resolve_discover_url(
    payload: UrlResolveRequest,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> UrlResolveResponse:
    """Resolve shortlinks safely, match local watchlist / live official feeds, and return vouchers."""
    raw_input = payload.url.strip()
    try:
        resolved_url = await resolve_commerce_url(raw_input)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    parsed = None
    try:
        parsed = parse_product_url(resolved_url)
    except ValueError:
        detected = detect_platform_from_host(resolved_url)
        if not detected:
            raise HTTPException(
                status_code=400,
                detail="Liên kết chưa thuộc các sàn hỗ trợ (Shopee, Tiki, Lazada, TikTok, TGDĐ, CellphoneS, FPT Shop).",
            ) from None
        plat = Platform(detected)
        platform_item_id = ""
        clean_url = strip_tracking_query_params(resolved_url)
    else:
        plat = parsed.platform
        platform_item_id = parsed.platform_item_id
        clean_url = strip_tracking_query_params(parsed.normalized_url)

    shop_id, item_id = (
        platform_item_id.split(".", 1)
        if "." in platform_item_id
        else ("", platform_item_id)
    )
    plat_label = _PLATFORM_DISPLAY_LABELS.get(plat, plat.value)
    slug_title = extract_product_slug_query(resolved_url)

    settings = get_settings()
    pub_id, best_camps = await _load_aff_context(session)
    active_vouchers = await load_active_vouchers_for_platforms(session, [plat.value])
    resolve_spec = _build_tracked_click_spec(
        key="resolve",
        target_url=clean_url,
        platform=plat.value,
        pub_id=pub_id,
        best_camps=best_camps,
        source_channel="url_lookup",
        medium="url_lookup",
        title=slug_title or clean_url,
    )
    tracked_resolve = (
        await _batch_tracked_affiliate_urls(
            session,
            [resolve_spec],
            public_base_url=settings.public_base_url,
            absolute_required=False,
        )
        if resolve_spec
        else {}
    )
    aff_url = tracked_resolve.get("resolve", "")

    # 1) Check existing active watchlist SKU first
    if platform_item_id:
        if plat == Platform.SHOPEE and item_id:
            id_filter = or_(
                TrackedListing.platform_item_id == platform_item_id,
                TrackedListing.platform_item_id == item_id,
                TrackedListing.platform_item_id.like(f"%.{item_id}"),
            )
        else:
            id_filter = TrackedListing.platform_item_id == platform_item_id

        sku_order = (
            case((TrackedSku.platform_sku_id == parsed.platform_sku_id, 0), else_=1)
            if parsed and parsed.platform_sku_id
            else literal(0)
        )
        db_row = (
            await session.execute(
                select(
                    TrackedSku.id.label("sku_id"),
                    TrackedListing.title,
                    TrackedListing.shop_name,
                    TrackedListing.thumbnail_url,
                    CanonicalProduct.category,
                )
                .join(TrackedListing, TrackedListing.id == TrackedSku.listing_id)
                .outerjoin(CanonicalProduct, CanonicalProduct.id == TrackedListing.canonical_product_id)
                .where(
                    TrackedListing.platform == plat.value,
                    TrackedSku.watch_active.is_(True),
                    id_filter,
                )
                .order_by(sku_order.asc(), TrackedSku.id.desc())
                .limit(1)
            )
        ).first()

        if db_row is not None:
            snap_row = (
                await session.execute(
                    select(
                        SkuDealSnapshot.selling_price_vnd,
                        SkuDealSnapshot.original_price_vnd,
                        SkuDealSnapshot.effective_public_price_vnd,
                    ).where(SkuDealSnapshot.sku_id == db_row.sku_id)
                )
            ).first()
            if snap_row is None:
                snap_row = (
                    await session.execute(
                        select(
                            PriceInterval.selling_price_vnd,
                            PriceInterval.original_price_vnd,
                            PriceInterval.effective_public_price_vnd,
                        )
                        .where(PriceInterval.sku_id == db_row.sku_id)
                        .order_by(PriceInterval.last_confirmed_at.desc(), PriceInterval.id.desc())
                        .limit(1)
                    )
                ).first()

            sell_vnd = int(snap_row.selling_price_vnd) if snap_row and snap_row.selling_price_vnd else None
            orig_vnd = int(snap_row.original_price_vnd) if snap_row and snap_row.original_price_vnd else None
            eff_db = (
                int(snap_row.effective_public_price_vnd)
                if snap_row and snap_row.effective_public_price_vnd
                else sell_vnd
            )
            raw_title = (db_row.title or "").strip()
            has_real_title = bool(raw_title and raw_title not in (platform_item_id, item_id))
            resolved_title = raw_title if has_real_title else slug_title

            if sell_vnd is not None or resolved_title:
                cat = db_row.category or (infer_category_from_query(resolved_title) if resolved_title else "all")
                if sell_vnd and sell_vnd > 0:
                    matched_dicts, best_cash = match_vouchers_for_product(
                        plat.value, db_row.shop_name or "", sell_vnd, cat, active_vouchers
                    )
                    eff_vnd = (
                        max(0, min(eff_db or sell_vnd, max(0, sell_vnd - best_cash)))
                        if best_cash > 0
                        else (eff_db or sell_vnd)
                    )
                    disc_vnd = max(0, sell_vnd - eff_vnd)
                else:
                    cand_vouchers = (
                        active_vouchers
                        if db_row.shop_name
                        else [v for v in active_vouchers if v.scope != "shop_public"]
                    )
                    matched_dicts = select_vouchers_without_price(
                        plat.value, db_row.shop_name or "", cat, cand_vouchers, limit=4
                    )
                    eff_vnd = None
                    disc_vnd = 0
                return UrlResolveResponse(
                    input_url=raw_input,
                    resolved_url=resolved_url,
                    clean_url=clean_url,
                    platform=plat,
                    platform_label=plat_label,
                    shop_id=shop_id,
                    item_id=item_id,
                    platform_item_id=platform_item_id,
                    resolution_status="matched_watchlist",
                    matched_sku_id=int(db_row.sku_id),
                    title=resolved_title,
                    shop_name=db_row.shop_name or plat_label,
                    thumbnail_url=db_row.thumbnail_url or "",
                    selling_price_vnd=sell_vnd,
                    original_price_vnd=orig_vnd,
                    voucher_discount_vnd=disc_vnd,
                    effective_price_vnd=eff_vnd,
                    affiliate_url=aff_url,
                    suggested_query=resolved_title,
                    note_vi=f"Đã tìm thấy sản phẩm trong sổ theo dõi {plat_label}.",
                    matched_vouchers=[MatchedVoucherHint(**h) for h in matched_dicts],
                )

    # 2) Live worker fetch for Tiki & VN retail chains (JSON/HTML sanctioned paths)
    if plat in (Platform.TIKI, Platform.CELLPHONES, Platform.FPTSHOP, Platform.TGDD) and platform_item_id:
        try:
            res = await _fetch_platform_product(plat, platform_item_id, clean_url)
        except Exception:  # noqa: BLE001
            res = AdapterFetchResult(status=FetchStatus.HTTP_ERROR)
        if res.status == FetchStatus.OK and res.skus:
            chosen = (
                select_primary_tiki_sku(res.skus, parsed.platform_sku_id if parsed else None)
                if plat == Platform.TIKI
                else res.skus[0]
            )
            sell_vnd = chosen.observation.selling_price_vnd
            orig_vnd = max(chosen.observation.original_price_vnd, sell_vnd)
            eff_base = calculate_price_layers(chosen.observation).effective_public_price_vnd
            cat = infer_category_from_query(chosen.title)
            matched_dicts, best_cash = match_vouchers_for_product(
                plat.value, chosen.shop_name, sell_vnd, cat, active_vouchers
            )
            eff_vnd = max(0, min(eff_base, max(0, sell_vnd - best_cash))) if best_cash > 0 else eff_base
            disc_vnd = max(0, sell_vnd - eff_vnd)
            return UrlResolveResponse(
                input_url=raw_input,
                resolved_url=resolved_url,
                clean_url=clean_url,
                platform=plat,
                platform_label=plat_label,
                shop_id=shop_id,
                item_id=item_id,
                platform_item_id=platform_item_id,
                resolution_status="fetched_live",
                title=chosen.title,
                shop_name=chosen.shop_name or plat_label,
                thumbnail_url=chosen.thumbnail_url or "",
                selling_price_vnd=sell_vnd,
                original_price_vnd=orig_vnd,
                voucher_discount_vnd=disc_vnd,
                effective_price_vnd=eff_vnd,
                affiliate_url=aff_url,
                suggested_query=chosen.title,
                note_vi=f"Đã lấy giá công khai mới nhất từ {plat_label}.",
                matched_vouchers=[MatchedVoucherHint(**h) for h in matched_dicts],
            )

    # 3) Official Shopee API lookup only (GraphQL productOfferV2 or AccessTrade /v1/datafeeds)
    if plat == Platform.SHOPEE and platform_item_id:
        api_item: dict | None = None
        if settings.shopee_direct_configured:
            gql_res = await fetch_shopee_offer_by_item(
                settings.shopee_aff_app_id,
                settings.shopee_aff_secret,
                platform_item_id,
            )
            if gql_res and gql_res.get("product_name") and (gql_res.get("price_min_vnd") or 0) > 0:
                offer_link = str(gql_res.get("offer_link") or "").strip()
                tracked_api_url = aff_url
                if offer_link and resolve_spec is not None:
                    override_spec = {
                        **resolve_spec,
                        "title": str(gql_res["product_name"])[:512],
                        "affiliate_url": offer_link[:1536],
                        "short_link": offer_link[:512],
                        "tracking_mode": "shopee_direct_xtra_graphql",
                    }
                    tracked_override = await _batch_tracked_affiliate_urls(
                        session,
                        [override_spec],
                        public_base_url=settings.public_base_url,
                        absolute_required=False,
                    )
                    tracked_api_url = tracked_override.get("resolve", aff_url)
                api_item = {
                    "title": str(gql_res["product_name"]),
                    "shop_name": str(gql_res.get("shop_name") or "Shopee"),
                    "thumbnail_url": str(gql_res.get("image_url") or ""),
                    "selling_price_vnd": int(gql_res["price_min_vnd"]),
                    "original_price_vnd": int(gql_res["price_min_vnd"]),
                    "affiliate_url": tracked_api_url,
                }
        elif settings.accesstrade_api_key.strip():
            at_res = await fetch_accesstrade_shopee_datafeed_item(
                settings.accesstrade_api_key, platform_item_id
            )
            if at_res and at_res.get("title") and (at_res.get("selling_price_vnd") or 0) > 0:
                at_link = str(at_res.get("aff_link") or "").strip()
                tracked_api_url = aff_url
                if at_link and resolve_spec is not None:
                    override_spec = {
                        **resolve_spec,
                        "title": str(at_res["title"])[:512],
                        "affiliate_url": at_link[:1536],
                        "tracking_mode": "accesstrade_datafeed",
                    }
                    tracked_override = await _batch_tracked_affiliate_urls(
                        session,
                        [override_spec],
                        public_base_url=settings.public_base_url,
                        absolute_required=False,
                    )
                    tracked_api_url = tracked_override.get("resolve", aff_url)
                api_item = {
                    "title": str(at_res["title"]),
                    "shop_name": "Shopee",
                    "thumbnail_url": str(at_res.get("thumbnail_url") or ""),
                    "selling_price_vnd": int(at_res["selling_price_vnd"]),
                    "original_price_vnd": int(at_res.get("original_price_vnd") or at_res["selling_price_vnd"]),
                    "affiliate_url": tracked_api_url,
                }

        if api_item is not None:
            sell_vnd = api_item["selling_price_vnd"]
            cat = infer_category_from_query(api_item["title"])
            matched_dicts, best_cash = match_vouchers_for_product(
                plat.value, api_item["shop_name"], sell_vnd, cat, active_vouchers
            )
            eff_vnd = max(0, sell_vnd - best_cash)
            return UrlResolveResponse(
                input_url=raw_input,
                resolved_url=resolved_url,
                clean_url=clean_url,
                platform=plat,
                platform_label=plat_label,
                shop_id=shop_id,
                item_id=item_id,
                platform_item_id=platform_item_id,
                resolution_status="fetched_live",
                title=api_item["title"],
                shop_name=api_item["shop_name"],
                thumbnail_url=api_item["thumbnail_url"],
                selling_price_vnd=sell_vnd,
                original_price_vnd=api_item["original_price_vnd"],
                voucher_discount_vnd=best_cash,
                effective_price_vnd=eff_vnd,
                affiliate_url=api_item["affiliate_url"],
                suggested_query=api_item["title"],
                note_vi="Đã lấy thông tin sản phẩm qua API chính thức của Shopee / AccessTrade.",
                matched_vouchers=[MatchedVoucherHint(**h) for h in matched_dicts],
            )

    # 4) Fallback: match platform-wide vouchers (or Official/high-value shop vouchers if none) + slug keywords
    pub_vouchers = [v for v in active_vouchers if v.scope != "shop_public"]
    fallback_pool = pub_vouchers if pub_vouchers else active_vouchers
    fb_cat = infer_category_from_query(slug_title) if slug_title else "all"
    matched_dicts = select_vouchers_without_price(
        plat.value, "", fb_cat, fallback_pool, limit=4
    )

    if slug_title:
        return UrlResolveResponse(
            input_url=raw_input,
            resolved_url=resolved_url,
            clean_url=clean_url,
            platform=plat,
            platform_label=plat_label,
            shop_id=shop_id,
            item_id=item_id,
            platform_item_id=platform_item_id,
            resolution_status="resolved_slug_only",
            title=slug_title,
            affiliate_url=aff_url,
            suggested_query=slug_title,
            note_vi=f"Đã trích xuất tên sản phẩm từ link {plat_label}; có thể quét giá đối chiếu ngay.",
            matched_vouchers=[MatchedVoucherHint(**h) for h in matched_dicts],
        )

    return UrlResolveResponse(
        input_url=raw_input,
        resolved_url=resolved_url,
        clean_url=clean_url,
        platform=plat,
        platform_label=plat_label,
        shop_id=shop_id,
        item_id=item_id,
        platform_item_id=platform_item_id,
        resolution_status="resolved_id_only",
        title="",
        affiliate_url=aff_url,
        suggested_query="",
        note_vi=(
            f"Link rút gọn của {plat_label} không đính kèm sẵn tên sản phẩm. Bạn có thể chép mã giảm gợi ý "
            f"bên dưới rồi mở xem trên {plat_label}, hoặc gõ 2–3 chữ tên món để dò xem Tiki, FPT Shop, "
            "CellphoneS có rẻ hơn không."
        ),
        matched_vouchers=[MatchedVoucherHint(**h) for h in matched_dicts],
    )


@router.post("/api/v1/watchlist/from-url", response_model=WatchlistFromUrlResponse)
async def add_watchlist_from_url(
    payload: WatchlistFromUrlRequest,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    _: Annotated[None, Depends(require_ingest_token)],
) -> WatchlistFromUrlResponse:
    try:
        resolved_url = await resolve_commerce_url(payload.url)
        parsed = parse_product_url(resolved_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    clean_url = strip_tracking_query_params(parsed.normalized_url)
    fallback_title = (
        payload.title or extract_product_slug_query(resolved_url) or parsed.platform_item_id
    )[:512]
    canon_slug = (payload.canonical_slug or f"{parsed.platform.value}-{parsed.platform_item_id}")[:120]
    canonical_id = await upsert_canonical_product(
        session,
        slug=canon_slug,
        name=fallback_title[:255],
        brand="Generic",
        model_code=canon_slug.upper()[:100],
        category=payload.category,
    )

    fetch_status = parsed.poll_mode
    fetch_message = ""
    sku_id: int

    if parsed.poll_mode == "worker_24x7" and payload.fetch_now:
        res = await _fetch_platform_product(parsed.platform, parsed.platform_item_id, clean_url)
        if res.status == FetchStatus.OK and res.skus:
            chosen = (
                select_primary_tiki_sku(res.skus, parsed.platform_sku_id)
                if parsed.platform == Platform.TIKI
                else res.skus[0]
            )
            _, sku_id = await _persist_fetched_sku(
                session,
                chosen=chosen,
                poll_mode=parsed.poll_mode,
                canonical_product_id=canonical_id,
                target_price_vnd=payload.target_price_vnd,
            )
            canon_obj = await session.get(CanonicalProduct, canonical_id)
            if canon_obj is not None and chosen.title:
                canon_obj.name = chosen.title[:255]
                canon_obj.category = payload.category
            fetch_status = "ok"
            price_fmt = f"{chosen.observation.selling_price_vnd:,.0f}đ".replace(",", ".")
            fetch_message = f"Đã cào giá thật {price_fmt} từ {chosen.shop_name}."
        else:
            listing_id, sku_id = await upsert_listing_and_sku(
                session,
                platform=parsed.platform.value,
                platform_item_id=parsed.platform_item_id,
                url=clean_url,
                title=fallback_title,
                poll_mode="needs_extension_capture" if res.status == FetchStatus.WAF_BLOCKED else parsed.poll_mode,
                canonical_product_id=canonical_id,
                platform_sku_id=parsed.platform_sku_id or "default",
                target_price_vnd=payload.target_price_vnd,
            )
            listing_obj = await session.get(TrackedListing, listing_id)
            if listing_obj is not None:
                listing_obj.last_polled_at = datetime.now(UTC)
                listing_obj.last_error_code = res.status.value
            sku_obj = await session.get(TrackedSku, sku_id)
            if sku_obj is not None:
                sku_obj.watch_active = True
            await record_dead_letter(
                session,
                source="from_url_fetch",
                platform=parsed.platform.value,
                error_reason=res.error_message or f"Fetch failed: {res.status.value}",
                raw_payload=res.raw_snippet or clean_url,
            )
            fetch_status = res.status.value
            fetch_message = res.error_message or "Không cào được ngay; đã lưu Watchlist để worker thử lại."
    else:
        _, sku_id = await upsert_listing_and_sku(
            session,
            platform=parsed.platform.value,
            platform_item_id=parsed.platform_item_id,
            url=clean_url,
            title=fallback_title,
            poll_mode=parsed.poll_mode,
            canonical_product_id=canonical_id,
            platform_sku_id=parsed.platform_sku_id or "default",
            target_price_vnd=payload.target_price_vnd,
        )
        sku_obj = await session.get(TrackedSku, sku_id)
        if sku_obj is not None:
            sku_obj.watch_active = True
        fetch_message = (
            "Đã thêm sàn cần Chrome Extension; mở link bằng trình duyệt có cài Extension để gửi giá thật."
            if parsed.poll_mode == "extension_only"
            else "Đã lưu sản phẩm vào Watchlist."
        )

    await session.commit()
    row = (await session.execute(_watchlist_select_stmt().where(TrackedSku.id == sku_id))).first()
    if row is None:
        raise HTTPException(status_code=500, detail="Không tải được SKU vừa tạo.")
    summary = await _row_to_watchlist_summary(session, row)
    return WatchlistFromUrlResponse(item=summary, fetch_status=fetch_status, fetch_message=fetch_message)


@router.post("/api/v1/skus/{sku_id}/poll", response_model=SkuPollResponse)
async def poll_single_sku_now(
    sku_id: int,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    _: Annotated[None, Depends(require_ingest_token)],
) -> SkuPollResponse:
    sku_obj = await session.get(TrackedSku, sku_id)
    if sku_obj is None:
        raise HTTPException(status_code=404, detail="SKU not found")
    listing_obj = await session.get(TrackedListing, sku_obj.listing_id)
    if listing_obj is None:
        raise HTTPException(status_code=404, detail="Listing not found")
    if listing_obj.platform not in WORKER_PLATFORMS:
        raise HTTPException(
            status_code=400,
            detail=f"Sàn {listing_obj.platform} cần thu thập bằng Chrome Extension, không hỗ trợ poll từ server.",
        )

    plat = Platform(listing_obj.platform)
    res = await _fetch_platform_product(plat, listing_obj.platform_item_id, listing_obj.url)
    listing_obj.last_polled_at = datetime.now(UTC)

    if res.status != FetchStatus.OK or not res.skus:
        listing_obj.last_error_code = res.status.value
        if res.status == FetchStatus.WAF_BLOCKED:
            listing_obj.poll_mode = "needs_extension_capture"
        await record_dead_letter(
            session,
            source="manual_poll",
            platform=listing_obj.platform,
            error_reason=res.error_message or f"Fetch status {res.status.value}",
            raw_payload=res.raw_snippet or listing_obj.url,
        )
        await session.commit()
        raise HTTPException(
            status_code=502,
            detail=res.error_message or f"Không cào được giá từ {listing_obj.platform} ({res.status.value}).",
        )

    chosen = (
        select_primary_tiki_sku(res.skus, sku_obj.platform_sku_id)
        if plat == Platform.TIKI
        else res.skus[0]
    )
    listing_obj.last_error_code = None
    clean_thumb = (chosen.thumbnail_url or "").strip()
    if clean_thumb.startswith(("http://", "https://")):
        listing_obj.thumbnail_url = clean_thumb[:1024]
    clean_desc = clean_product_description(chosen.description)
    if clean_desc and clean_desc != listing_obj.description:
        listing_obj.description = clean_desc
    clean_specs = normalize_product_specs(chosen.specs)
    if clean_specs and clean_specs != (listing_obj.specs_json or []):
        listing_obj.specs_json = clean_specs
    if chosen.title and (not listing_obj.title or listing_obj.title == listing_obj.platform_item_id):
        listing_obj.title = chosen.title
    if chosen.shop_name and not listing_obj.shop_name:
        listing_obj.shop_name = chosen.shop_name

    await record_observation_interval(session, sku_obj.id, chosen.observation)
    await _refresh_gold_snapshot_for_sku(
        session, sku_obj.id, listing_obj.id, listing_obj.canonical_product_id
    )
    await session.commit()
    bd = calculate_price_layers(chosen.observation)
    return SkuPollResponse(
        status="ok",
        sku_id=sku_obj.id,
        selling_price_vnd=bd.selling_price_vnd,
        effective_public_price_vnd=bd.effective_public_price_vnd,
        original_price_vnd=bd.original_price_vnd,
        observed_at=chosen.observation.valid_from,
        message=f"Đã cập nhật giá mới từ {chosen.shop_name}.",
    )


@router.post("/api/v1/worker/poll-now")
async def trigger_worker_poll_now(
    request: Request,
    _: Annotated[None, Depends(require_ingest_token)],
) -> dict[str, int]:
    return await poll_worker_listings_once(request.app.state.session_factory)


@router.post("/api/v1/discover/seed-live", response_model=SeedLiveResponse)
async def seed_live_catalog(
    payload: SeedLiveRequest,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    _: Annotated[None, Depends(require_ingest_token)],
) -> SeedLiveResponse:
    demo_removed = 0
    if payload.clear_demo:
        demo_listing_ids = list(
            (
                await session.scalars(
                    select(TrackedListing.id).where(TrackedListing.platform_item_id.like("demo-%"))
                )
            ).all()
        )
        if demo_listing_ids:
            demo_sku_ids = list(
                (
                    await session.scalars(
                        select(TrackedSku.id).where(TrackedSku.listing_id.in_(demo_listing_ids))
                    )
                ).all()
            )
            if demo_sku_ids:
                await session.execute(delete(SkuDealSnapshot).where(SkuDealSnapshot.sku_id.in_(demo_sku_ids)))
                await session.execute(delete(AlertEvent).where(AlertEvent.sku_id.in_(demo_sku_ids)))
                await session.execute(delete(PriceInterval).where(PriceInterval.sku_id.in_(demo_sku_ids)))
                await session.execute(delete(TrackedSku).where(TrackedSku.id.in_(demo_sku_ids)))
            await session.execute(delete(TrackedListing).where(TrackedListing.id.in_(demo_listing_ids)))
            demo_removed = len(demo_listing_ids)
        await session.flush()

    errors: list[str] = []
    # Deduplicated crawl targets: (platform, item_id) -> metadata + fetch params
    targets: dict[tuple[Platform, str], dict] = {}
    canonical_cache: dict[str, int] = {}

    async with (
        httpx.AsyncClient(timeout=15.0, headers=TIKI_HEADERS, follow_redirects=True) as tiki_client,
        httpx.AsyncClient(timeout=20.0, headers=RETAIL_HEADERS, follow_redirects=True) as retail_client,
    ):
        for group in LIVE_CROSS_RETAILER_GROUPS:
            cid = await upsert_canonical_product(
                session,
                slug=group["slug"],
                name=group["name"],
                brand=group["brand"],
                model_code=group["model_code"],
                category=group["category"],
                standard_unit=group["standard_unit"],
            )
            canonical_cache[group["slug"]] = cid
            for url in group["urls"]:
                try:
                    p = parse_product_url(url)
                    targets[(p.platform, p.platform_item_id)] = {
                        "platform": p.platform,
                        "item_id": p.platform_item_id,
                        "sku_id": p.platform_sku_id,
                        "url": p.normalized_url,
                        "poll_mode": p.poll_mode,
                        "canon_id": cid,
                    }
                except ValueError as exc:
                    errors.append(f"{url}: {exc}")

            tiki_q = group.get("tiki_query")
            if tiki_q:
                try:
                    found = await search_tiki_catalog(
                        tiki_q, limit=3, category=group["category"], client=tiki_client
                    )
                    if found:
                        top = found[0]
                        targets[(Platform.TIKI, top.platform_item_id)] = {
                            "platform": Platform.TIKI,
                            "item_id": top.platform_item_id,
                            "sku_id": None,
                            "url": top.url,
                            "poll_mode": "worker_24x7",
                            "canon_id": cid,
                        }
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"Tiki query '{tiki_q}': {exc}")

        for query, cat, pick_count in LIVE_TIKI_QUERIES:
            try:
                found = await search_tiki_catalog(query, limit=6, category=cat, client=tiki_client)
                picked = 0
                for item in found:
                    key = (Platform.TIKI, item.platform_item_id)
                    if key in targets:
                        continue
                    cid = await upsert_canonical_product(
                        session,
                        slug=f"tiki-{item.platform_item_id}",
                        name=item.title[:255],
                        brand="Generic",
                        model_code=f"TIKI-{item.platform_item_id}",
                        category=cat,
                    )
                    targets[key] = {
                        "platform": Platform.TIKI,
                        "item_id": item.platform_item_id,
                        "sku_id": None,
                        "url": item.url,
                        "poll_mode": "worker_24x7",
                        "canon_id": cid,
                    }
                    picked += 1
                    if picked >= pick_count:
                        break
            except Exception as exc:  # noqa: BLE001
                errors.append(f"Tiki query '{query}': {exc}")

        sem = asyncio.Semaphore(4)

        async def _fetch_one(spec: dict) -> tuple[dict, AdapterFetchResult]:
            async with sem:
                res = await _fetch_platform_product(
                    spec["platform"],
                    spec["item_id"],
                    spec["url"],
                    tiki_client=tiki_client,
                    retail_client=retail_client,
                )
                return spec, res

        fetched_pairs = await asyncio.gather(*(_fetch_one(spec) for spec in targets.values()))

    skus_saved = 0
    for spec, res in fetched_pairs:
        if res.status != FetchStatus.OK or not res.skus:
            errors.append(f"{spec['platform'].value}:{spec['item_id']} -> {res.error_message or res.status.value}")
            continue
        chosen = (
            select_primary_tiki_sku(res.skus, spec.get("sku_id"))
            if spec["platform"] == Platform.TIKI
            else res.skus[0]
        )
        await _persist_fetched_sku(
            session,
            chosen=chosen,
            poll_mode=spec["poll_mode"],
            canonical_product_id=spec["canon_id"],
        )
        skus_saved += 1

    await session.commit()
    return SeedLiveResponse(
        status="ok",
        demo_removed=demo_removed,
        listings_fetched=len(targets),
        skus_saved=skus_saved,
        errors=errors[:20],
    )


@router.delete("/api/v1/skus/{sku_id}")
async def remove_sku_from_watchlist(
    sku_id: int,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    _: Annotated[None, Depends(require_ingest_token)],
) -> dict[str, int | str]:
    sku_obj = await session.get(TrackedSku, sku_id)
    if sku_obj is None:
        raise HTTPException(status_code=404, detail="SKU not found")
    sku_obj.watch_active = False
    await session.commit()
    return {"status": "removed", "sku_id": sku_id}


_PLATFORM_DISPLAY_LABELS: dict[Platform, str] = {
    Platform.TIKI: "Tiki",
    Platform.LAZADA: "Lazada",
    Platform.FPTSHOP: "FPT Shop",
    Platform.SHOPEE: "Shopee",
    Platform.TIKTOK_SHOP: "TikTok Shop",
    Platform.TGDD: "Thế Giới Di Động",
    Platform.CELLPHONES: "CellphoneS",
}


async def _search_local_watchlist_compare(
    session: AsyncSession,
    plat: Platform,
    query: str,
    limit: int,
) -> tuple[PlatformCompareSummary, list[DiscoveredProduct]]:
    search_url = build_platform_search_url(plat, query)
    label = _PLATFORM_DISPLAY_LABELS.get(plat, plat.value)
    norm_q = normalize_vi_ascii(query)
    tokens = [t for t in re.findall(r"[a-z0-9]+", norm_q) if len(t) >= 2]
    if not tokens:
        tokens = re.findall(r"[a-z0-9]+", norm_q)
    if not tokens:
        return (
            PlatformCompareSummary(
                platform=plat,
                label=label,
                status="empty",
                search_url=search_url,
                note_vi=f"Chưa có mẫu này trong danh mục theo dõi {label}; bấm để tìm trực tiếp tại cửa hàng.",
            ),
            [],
        )

    rows = (
        await session.execute(
            select(
                TrackedListing.platform_item_id,
                TrackedListing.title,
                TrackedListing.url,
                TrackedListing.shop_name,
                TrackedListing.is_official_mall,
                TrackedListing.thumbnail_url,
                CanonicalProduct.category,
                SkuDealSnapshot.selling_price_vnd,
                SkuDealSnapshot.original_price_vnd,
                SkuDealSnapshot.effective_public_price_vnd,
            )
            .join(TrackedSku, TrackedSku.listing_id == TrackedListing.id)
            .join(SkuDealSnapshot, SkuDealSnapshot.sku_id == TrackedSku.id)
            .outerjoin(CanonicalProduct, CanonicalProduct.id == TrackedListing.canonical_product_id)
            .where(
                TrackedListing.platform == plat.value,
                TrackedSku.watch_active.is_(True),
                SkuDealSnapshot.selling_price_vnd > 0,
            )
            .order_by(SkuDealSnapshot.effective_public_price_vnd.asc())
        )
    ).all()

    matched: list[DiscoveredProduct] = []
    seen_item_ids: set[str] = set()
    for r in rows:
        if r.platform_item_id in seen_item_ids:
            continue
        norm_title = normalize_vi_ascii(r.title or "")
        title_tokens = set(re.findall(r"[a-z0-9]+", norm_title))
        if tokens and not all(tok in title_tokens or tok in norm_title for tok in tokens):
            continue
        seen_item_ids.add(r.platform_item_id)
        sell = int(r.selling_price_vnd)
        orig = max(int(r.original_price_vnd or sell), sell)
        eff = max(0, min(sell, int(r.effective_public_price_vnd or sell)))
        disc_pct = round((orig - eff) * 100 / orig) if orig > eff else 0
        matched.append(
            DiscoveredProduct(
                platform=plat,
                platform_item_id=r.platform_item_id,
                title=r.title,
                url=r.url,
                shop_name=r.shop_name or label,
                is_official_mall=bool(r.is_official_mall),
                selling_price_vnd=sell,
                original_price_vnd=orig,
                discount_rate_pct=disc_pct,
                rating_average=0.0,
                quantity_sold=0,
                thumbnail_url=r.thumbnail_url or "",
                category=str(r.category or "tech_appliance"),
                promo_badges=("Chính hãng",) if r.is_official_mall else (),
                voucher_discount_vnd=max(0, sell - eff),
                effective_price_vnd=eff,
            )
        )
        if len(matched) >= limit:
            break

    if not matched:
        return (
            PlatformCompareSummary(
                platform=plat,
                label=label,
                status="empty",
                search_url=search_url,
                note_vi=f"Chưa có mẫu này trong danh mục theo dõi {label}; bấm để tìm trực tiếp tại cửa hàng.",
            ),
            [],
        )

    eff_prices = sorted(it.effective_price_vnd for it in matched)
    return (
        PlatformCompareSummary(
            platform=plat,
            label=label,
            status="ok",
            count=len(matched),
            min_price_vnd=eff_prices[0],
            median_price_vnd=round(median(eff_prices)),
            mall_count=sum(1 for it in matched if it.is_official_mall),
            search_url=search_url,
            note_vi="Giá công khai chính hãng từ hệ thống theo dõi định kỳ.",
        ),
        matched,
    )


async def _crawl_one_platform_compare(
    plat: Platform,
    query: str,
    limit: int,
    category: str,
) -> tuple[PlatformCompareSummary, list[DiscoveredProduct]]:
    search_url = build_platform_search_url(plat, query)
    label = _PLATFORM_DISPLAY_LABELS.get(plat, plat.value)

    if plat in (Platform.SHOPEE, Platform.TIKTOK_SHOP):
        return (
            PlatformCompareSummary(
                platform=plat,
                label=label,
                status="extension_required",
                search_url=search_url,
                note_vi="Mở trực tiếp kết quả tìm kiếm kèm kho mã giảm để xem giá thực tế trên sàn.",
            ),
            [],
        )

    if plat in (Platform.TGDD, Platform.CELLPHONES):
        return (
            PlatformCompareSummary(
                platform=plat,
                label=label,
                status="direct_url_only",
                search_url=search_url,
                note_vi=f"Chưa có mẫu này trong danh mục theo dõi {label}; mở trực tiếp tại trang cửa hàng.",
            ),
            [],
        )

    try:
        if plat == Platform.TIKI:
            items = await search_tiki_catalog(query, limit=limit, category=category, enrich_top=3)
            note = "Giá bán công khai, Giao 2h, Freeship & giảm trực tiếp trên Tiki."
        elif plat == Platform.LAZADA:
            items = await search_lazada_catalog(query, limit=limit, category=category)
            note = "Giá bán, LazMall & Freeship công khai trên Lazada."
        else:
            items = await search_fptshop_catalog(query, limit=limit, category=category)
            note = "Giá niêm yết, giá giảm trực tiếp & nhãn chính hãng trên FPT Shop."
    except Exception:  # noqa: BLE001
        return (
            PlatformCompareSummary(
                platform=plat,
                label=label,
                status="error",
                search_url=search_url,
                note_vi=f"Mở trực tiếp trên {label} để kiểm tra giá bán và mã giảm hiện hành.",
            ),
            [],
        )

    if not items:
        return (
            PlatformCompareSummary(
                platform=plat,
                label=label,
                status="empty",
                search_url=search_url,
                note_vi=f"Không có sản phẩm phù hợp trên {label} cho từ khóa này.",
            ),
            [],
        )

    eff_prices = sorted(it.effective_price_vnd for it in items)
    return (
        PlatformCompareSummary(
            platform=plat,
            label=label,
            status="ok",
            count=len(items),
            min_price_vnd=eff_prices[0],
            median_price_vnd=round(median(eff_prices)),
            freeship_count=sum(1 for it in items if it.has_freeship),
            mall_count=sum(1 for it in items if it.is_official_mall),
            search_url=search_url,
            note_vi=note,
        ),
        items,
    )


@router.get("/api/v1/compare/live", response_model=LiveCompareResponse)
async def compare_live_across_platforms(
    q: str,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    platforms: str = "tiki,lazada",
    limit_per_platform: int = 8,
    category: str = "auto",
) -> LiveCompareResponse:
    cleaned = q.strip()
    if len(cleaned) < 2:
        raise HTTPException(status_code=400, detail="Từ khóa tìm kiếm cần ít nhất 2 ký tự.")

    resolved_cat = infer_category_from_query(cleaned) if category == "auto" else category
    if resolved_cat not in ("tech_appliance", "cosmetics_fmcg"):
        raise HTTPException(status_code=400, detail="Category phải là auto, tech_appliance hoặc cosmetics_fmcg.")

    raw_plats = [p.strip().lower() for p in platforms.split(",") if p.strip()]
    if not raw_plats:
        raw_plats = ["tiki", "lazada"]
    selected_plats: list[Platform] = []
    for p_str in raw_plats:
        try:
            plat = Platform(p_str)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Sàn không hợp lệ: {p_str}") from exc
        if plat not in selected_plats:
            selected_plats.append(plat)

    capped_limit = max(1, min(limit_per_platform, 16))
    fetch_limit = min(16, max(capped_limit, 14))
    tracked_keys = await _load_active_tracked_keys(session)
    voucher_plats = sorted({*[p.value for p in selected_plats], Platform.SHOPEE.value})
    active_vouchers = await load_active_vouchers_for_platforms(session, voucher_plats)
    vault_counts, _ = await count_active_vouchers_by_platform(session)
    pub_id, best_camps = await _load_aff_context(session)

    local_plats = (Platform.CELLPHONES, Platform.TGDD)
    live_plats = [p for p in selected_plats if p not in local_plats]
    live_results = await asyncio.gather(
        *(_crawl_one_platform_compare(plat, cleaned, fetch_limit, resolved_cat) for plat in live_plats)
    )
    results_by_plat: dict[Platform, tuple[PlatformCompareSummary, list[DiscoveredProduct]]] = {
        plat: res for plat, res in zip(live_plats, live_results, strict=True)
    }
    for plat in selected_plats:
        if plat in local_plats:
            results_by_plat[plat] = await _search_local_watchlist_compare(
                session, plat, cleaned, fetch_limit
            )
    crawl_results = [results_by_plat[plat] for plat in selected_plats]
    summaries: list[PlatformCompareSummary] = []
    all_items: list[DiscoveredProductItem] = []
    for summary, plat_items in crawl_results:
        relevant_items, dropped_count = filter_relevant_compare_items(cleaned, plat_items)
        relevant_items = relevant_items[:capped_limit]
        if plat_items and not relevant_items and dropped_count > 0:
            summary.status = "empty"
            summary.count = 0
            summary.min_price_vnd = None
            summary.median_price_vnd = None
            summary.freeship_count = 0
            summary.mall_count = 0
            summary.note_vi = (
                f"{summary.label} chỉ trả về {dropped_count} phụ kiện/linh kiện thay thế "
                f"cho từ khóa này; mở trực tiếp trên {summary.label} để kiểm tra thêm."
            )
        else:
            if relevant_items:
                summary.count = len(relevant_items)
                summary.freeship_count = sum(1 for it in relevant_items if it.has_freeship)
                summary.mall_count = sum(1 for it in relevant_items if it.is_official_mall)
                if dropped_count > 0:
                    summary.note_vi = f"{summary.note_vi} (Đã lọc {dropped_count} phụ kiện)."
        summaries.append(summary)

        for it in relevant_items:
            schema_it = _to_discovered_item_schema(it, tracked_keys)
            matched_dicts, best_cash = match_vouchers_for_product(
                schema_it.platform.value,
                schema_it.shop_name,
                schema_it.selling_price_vnd,
                resolved_cat,
                active_vouchers,
            )
            if matched_dicts:
                schema_it.matched_vouchers = [MatchedVoucherHint(**h) for h in matched_dicts]
            if best_cash > 0:
                total_v = max(schema_it.voucher_discount_vnd, best_cash)
                eff = max(0, schema_it.selling_price_vnd - total_v)
                schema_it.voucher_discount_vnd = total_v
                schema_it.effective_price_vnd = eff
                if schema_it.pack_quantity > 0:
                    schema_it.unit_price_vnd = round(eff / schema_it.pack_quantity)
            all_items.append(schema_it)

    settings = get_settings()
    compare_specs: list[dict] = []
    for idx, schema_it in enumerate(all_items):
        spec = _build_tracked_click_spec(
            key=f"item:{idx}",
            target_url=schema_it.url,
            platform=schema_it.platform.value,
            pub_id=pub_id,
            best_camps=best_camps,
            source_channel="compare",
            medium="compare",
            title=schema_it.title,
        )
        if spec is not None:
            compare_specs.append(spec)
    for idx, sum_obj in enumerate(summaries):
        if sum_obj.search_url:
            spec = _build_tracked_click_spec(
                key=f"sum:{idx}",
                target_url=sum_obj.search_url,
                platform=sum_obj.platform.value,
                pub_id=pub_id,
                best_camps=best_camps,
                source_channel="compare_search",
                medium="compare_search",
                title=f"Tìm {cleaned} trên {sum_obj.label}",
            )
            if spec is not None:
                compare_specs.append(spec)
    tracked_cmp = await _batch_tracked_affiliate_urls(
        session,
        compare_specs,
        public_base_url=settings.public_base_url,
        absolute_required=False,
    )
    for idx, schema_it in enumerate(all_items):
        schema_it.affiliate_url = tracked_cmp.get(f"item:{idx}", "")

    for idx, sum_obj in enumerate(summaries):
        sum_obj.vault_voucher_count = vault_counts.get(sum_obj.platform.value, 0)
        decorated_search = tracked_cmp.get(f"sum:{idx}", "")
        if decorated_search:
            sum_obj.search_url = decorated_search
        plat_eff = sorted(
            x.effective_price_vnd for x in all_items if x.platform == sum_obj.platform
        )
        if plat_eff:
            sum_obj.min_price_vnd = plat_eff[0]
            sum_obj.median_price_vnd = round(median(plat_eff))

    shopee_bridge_raw = select_vouchers_without_price(
        Platform.SHOPEE.value, "", resolved_cat, active_vouchers, limit=3
    )
    all_items.sort(key=lambda x: (x.effective_price_vnd or x.selling_price_vnd))
    return LiveCompareResponse(
        query=cleaned,
        inferred_category=resolved_cat,
        crawled_at=datetime.now(UTC),
        total_items=len(all_items),
        cheapest_item=all_items[0] if all_items else None,
        platform_summaries=summaries,
        items=all_items,
        bridge_vouchers=[MatchedVoucherHint(**h) for h in shopee_bridge_raw],
    )


def _slugify_ascii(text_val: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text_val or "").lower()).strip("-")
    return s[:96] or "compare-group"


@router.post("/api/v1/compare/track", response_model=CompareTrackResponse)
async def track_compared_items(
    payload: CompareTrackRequest,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    _: Annotated[None, Depends(require_ingest_token)],
) -> CompareTrackResponse:
    parsed_items = []
    for item in payload.items:
        try:
            parsed = parse_product_url(item.url)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"URL không hợp lệ ({item.url}): {exc}") from exc
        parsed_items.append((item, parsed))

    shared_canon_id: int | None = None
    canonical_slug_out: str | None = None
    if payload.group_slug or len(parsed_items) >= 2:
        canonical_slug_out = _slugify_ascii(
            payload.group_slug or f"compare-{parsed_items[0][1].platform_item_id}"
        )
        shared_canon_id = await upsert_canonical_product(
            session,
            slug=canonical_slug_out,
            name=(payload.group_name or parsed_items[0][0].title)[:255],
            brand="Generic",
            model_code=canonical_slug_out.upper()[:100],
            category=payload.category,
            standard_unit=parsed_items[0][0].unit_label or "sản phẩm",
        )

    now_ts = datetime.now(UTC)
    sku_ids: list[int] = []
    tracked_meta: list[tuple[int, int, int | None]] = []
    for item, parsed in parsed_items:
        if shared_canon_id is not None:
            canon_id = shared_canon_id
        else:
            item_slug = _slugify_ascii(
                item.canonical_slug or f"{parsed.platform.value}-{parsed.platform_item_id}"
            )
            canon_id = await upsert_canonical_product(
                session,
                slug=item_slug,
                name=item.title[:255],
                brand="Generic",
                model_code=item_slug.upper()[:100],
                category=item.category,
                standard_unit=item.unit_label or "sản phẩm",
            )

        vouchers = []
        if item.voucher_discount_vnd > 0:
            vouchers.append(
                VoucherItem(
                    code="PUBLIC",
                    title=next((b for b in item.promo_badges if "voucher" in b.lower() or "giảm" in b.lower()), "Voucher công khai"),
                    scope=VoucherScope.SHOP_PUBLIC,
                    discount_type="fixed_vnd",
                    discount_value=float(item.voucher_discount_vnd),
                    min_spend_vnd=0,
                )
            )
        src_type = SourceType.WORKER_HTML if parsed.platform == Platform.FPTSHOP else SourceType.WORKER_API
        obs = PriceObservation(
            valid_from=now_ts,
            original_price_vnd=max(item.original_price_vnd, item.selling_price_vnd),
            selling_price_vnd=item.selling_price_vnd,
            public_vouchers=vouchers,
            pack_quantity=item.pack_quantity,
            unit_label=item.unit_label,
            stock_status="in_stock",
            source_type=src_type,
        )
        listing_id, sku_id = await upsert_listing_and_sku(
            session,
            platform=parsed.platform.value,
            platform_item_id=parsed.platform_item_id,
            url=parsed.normalized_url,
            thumbnail_url=item.thumbnail_url,
            title=item.title[:512],
            shop_name=item.shop_name[:255],
            is_official_mall=item.is_official_mall,
            poll_mode=parsed.poll_mode,
            canonical_product_id=canon_id,
            platform_sku_id=parsed.platform_sku_id or "default",
            sku_name="Tiêu chuẩn",
            pack_quantity=item.pack_quantity,
            unit_label=item.unit_label,
        )
        listing_obj = await session.get(TrackedListing, listing_id)
        if listing_obj is not None:
            listing_obj.last_polled_at = now_ts
            listing_obj.last_error_code = None
            listing_obj.canonical_product_id = canon_id
            if item.title:
                listing_obj.title = item.title[:512]
            if item.shop_name:
                listing_obj.shop_name = item.shop_name[:255]
        sku_obj = await session.get(TrackedSku, sku_id)
        if sku_obj is not None:
            sku_obj.watch_active = True
        await record_observation_interval(session, sku_id, obs)
        sku_ids.append(sku_id)
        tracked_meta.append((sku_id, listing_id, canon_id))

    for s_id, l_id, c_id in tracked_meta:
        await _refresh_gold_snapshot_for_sku(session, s_id, l_id, c_id)

    await session.commit()
    return CompareTrackResponse(
        status="ok",
        saved_count=len(sku_ids),
        canonical_slug=canonical_slug_out,
        sku_ids=sku_ids,
    )


def _voucher_to_schema(v: VoucherOffer) -> VoucherOfferItem:
    return VoucherOfferItem(
        id=v.id,
        external_id=v.external_id,
        source=v.source,
        platform=Platform(v.platform),
        scope=v.scope,
        shop_name=v.shop_name,
        coupon_code=v.coupon_code,
        title=v.title,
        description=v.description,
        discount_type=v.discount_type,
        discount_value=v.discount_value,
        max_discount_vnd=v.max_discount_vnd,
        min_spend_vnd=v.min_spend_vnd,
        category_hint=v.category_hint,
        link=v.link,
        aff_link=v.aff_link,
        start_time=v.start_time,
        end_time=v.end_time,
        synced_at=v.synced_at,
    )


@router.get("/api/v1/vouchers", response_model=VoucherVaultResponse)
async def list_voucher_vault(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    platform: str | None = None,
    q: str | None = None,
    scope: str | None = None,
    limit: int = 80,
) -> VoucherVaultResponse:
    settings = get_settings()
    by_platform, last_synced = await count_active_vouchers_by_platform(session)
    rows = await query_voucher_offers(session, platform=platform, q=q, scope=scope, limit=limit)
    return VoucherVaultResponse(
        total_active=sum(by_platform.values()),
        by_platform=by_platform,
        last_synced_at=last_synced,
        accesstrade_configured=bool(settings.accesstrade_api_key.strip()),
        items=[_voucher_to_schema(v) for v in rows],
    )


@router.post("/api/v1/vouchers/sync-accesstrade", response_model=VoucherSyncResponse)
async def sync_accesstrade_vouchers(
    payload: VoucherSyncRequest,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    _: Annotated[None, Depends(require_ingest_token)],
) -> VoucherSyncResponse:
    settings = get_settings()
    api_key = settings.accesstrade_api_key.strip()
    if not api_key:
        raise HTTPException(
            status_code=400,
            detail="ACCESSTRADE_API_KEY chưa được cấu hình trong .env.",
        )

    merchants = tuple(m.strip().lower() for m in payload.merchants if m.strip()) or ("tikivn", "shopee")
    try:
        offers, errs = await fetch_accesstrade_vouchers(
            api_key,
            merchants=merchants,
            max_pages_per_merchant=payload.max_pages_per_merchant,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Lỗi đồng bộ ACCESSTRADE: {exc}") from exc

    inserted, updated = await upsert_voucher_offers(session, offers)
    await session.commit()
    by_platform, _ = await count_active_vouchers_by_platform(session)
    return VoucherSyncResponse(
        status="ok",
        fetched=len(offers),
        inserted=inserted,
        updated=updated,
        by_platform=by_platform,
        errors=errs,
    )


@router.post("/api/v1/vouchers/import-text", response_model=VoucherImportTextResponse)
async def import_vouchers_from_text(
    payload: VoucherImportTextRequest,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    _: Annotated[None, Depends(require_ingest_token)],
) -> VoucherImportTextResponse:
    parsed_offers = parse_pasted_vouchers_text(
        payload.raw_text,
        default_platform=payload.default_platform,
        default_scope=payload.default_scope,
        default_category=payload.default_category,
    )
    if not parsed_offers:
        raise HTTPException(
            status_code=400,
            detail="Không tách được mã giảm giá hợp lệ từ đoạn văn bản đã dán (cần có mức giảm như 50k hoặc 10%).",
        )

    inserted, updated = await upsert_voucher_offers(session, parsed_offers)
    await session.commit()
    ext_ids = [o["external_id"] for o in parsed_offers]
    saved_rows = (
        await session.scalars(select(VoucherOffer).where(VoucherOffer.external_id.in_(ext_ids)))
    ).all()
    return VoucherImportTextResponse(
        status="ok",
        parsed_count=len(parsed_offers),
        inserted=inserted,
        updated=updated,
        items=[_voucher_to_schema(v) for v in saved_rows],
    )


@router.delete("/api/v1/vouchers/{voucher_id}")
async def deactivate_voucher_offer(
    voucher_id: int,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    _: Annotated[None, Depends(require_ingest_token)],
) -> dict[str, int | str]:
    row = await session.get(VoucherOffer, voucher_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Voucher not found")
    row.active = False
    await session.commit()
    return {"status": "removed", "voucher_id": voucher_id}


async def _load_aff_context(session: AsyncSession) -> tuple[str, dict[str, object]]:
    settings = get_settings()
    pub_id = await discover_accesstrade_pub_id(session, settings.accesstrade_pub_id)
    camps = await load_approved_campaigns(session)
    return pub_id, select_best_campaigns_by_platform(camps)


def _decorate_affiliate_url(
    target_url: str,
    platform: str,
    pub_id: str,
    best_camps: dict[str, object],
    medium: str,
    utm_campaign: str = "",
    utm_content: str = "",
) -> str:
    if not pub_id or not target_url:
        return ""
    camp = best_camps.get(platform)
    cid = str(getattr(camp, "campaign_id", "") or "")
    return build_deeplink_url(
        target_url,
        pub_id,
        campaign_id=cid,
        utm_source="dealtruth",
        utm_medium=medium,
        utm_campaign=utm_campaign or platform,
        utm_content=utm_content,
    )


def _tracked_outbound_url(
    public_base_url: str,
    click_row: AffiliateClick,
    *,
    absolute_required: bool = False,
) -> str:
    go_path = f"/go/{click_row.click_code}"
    if absolute_required:
        return resolve_tracked_buy_link(
            public_base_url,
            tracked_go_path=go_path,
            short_link=click_row.short_link,
            affiliate_url=click_row.affiliate_url,
        )
    base = (public_base_url or "").strip().rstrip("/")
    if base.lower().startswith(("http://", "https://")):
        return f"{base}{go_path}"
    return go_path


def _build_tracked_click_spec(
    *,
    key: str,
    target_url: str,
    platform: str,
    pub_id: str,
    best_camps: dict[str, object],
    source_channel: str,
    medium: str = "",
    experiment_group: str = "organic",
    title: str = "",
    utm_campaign: str = "",
    utm_content: str = "",
    voucher_code: str = "",
) -> dict | None:
    clean_target = (target_url or "").strip()
    if not clean_target:
        return None
    clean_plat = (platform or "").strip()[:32] or "other"
    clean_pub = (pub_id or "").strip()
    camp = best_camps.get(clean_plat)
    has_camp = bool(camp is not None and str(getattr(camp, "campaign_id", "") or "").strip())
    raw_aff = _decorate_affiliate_url(
        clean_target,
        clean_plat,
        clean_pub,
        best_camps,
        medium or source_channel,
        utm_campaign=utm_campaign,
        utm_content=utm_content,
    )
    if clean_pub and has_camp:
        tracking_mode = "accesstrade_approved_deeplink"
    elif clean_pub:
        tracking_mode = "accesstrade_deeplink"
    else:
        tracking_mode = "direct_unmonetized"
    ch_clean = (source_channel or "web").strip()[:32] or "web"
    exp_clean = (experiment_group or "organic").strip()[:64] or "organic"
    return {
        "key": key,
        "platform": clean_plat,
        "source_channel": ch_clean,
        "experiment_group": exp_clean,
        "title": (title or "").strip()[:512],
        "target_url": clean_target,
        "affiliate_url": (raw_aff or clean_target)[:1536],
        "short_link": "",
        "tracking_mode": tracking_mode,
        "voucher_code": (voucher_code or "").strip()[:64],
        "utm_campaign": (utm_campaign or clean_plat).strip()[:128],
    }


async def _batch_tracked_affiliate_urls(
    session: AsyncSession,
    items_specs: list[dict],
    *,
    public_base_url: str,
    absolute_required: bool = False,
) -> dict[str, str]:
    valid_specs = [s for s in items_specs if s and str(s.get("target_url") or "").strip()]
    if not valid_specs:
        return {}
    code_by_key = {
        str(s["key"]): compute_deterministic_click_code(
            str(s.get("platform") or "").strip()[:32] or "other",
            str(s.get("source_channel") or "web").strip()[:32] or "web",
            str(s.get("experiment_group") or "organic").strip()[:64] or "organic",
            str(s.get("target_url") or "").strip(),
        )
        for s in valid_specs
    }
    rows_by_code = await batch_get_or_create_affiliate_clicks(session, valid_specs)
    if session.info.pop("_aff_clicks_dirty", False):
        await session.commit()
    return {
        key: _tracked_outbound_url(
            public_base_url,
            rows_by_code[code],
            absolute_required=absolute_required,
        )
        for key, code in code_by_key.items()
        if code in rows_by_code
    }


def _mask_pub_id(pub_id: str) -> str:
    clean = pub_id.strip()
    if len(clean) >= 10:
        return f"{clean[:4]}...{clean[-4:]}"
    return clean


def _campaign_to_schema(c) -> ApprovedCampaignItem:
    return ApprovedCampaignItem(
        campaign_id=c.campaign_id,
        merchant=c.merchant,
        platform=c.platform,
        name=c.name,
        domain=c.domain,
        approval=c.approval,
        synced_at=c.synced_at,
    )


@router.api_route("/go/{click_code}", methods=["GET", "HEAD"])
async def redirect_tracked_affiliate_link(
    click_code: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> RedirectResponse:
    cleaned_code = click_code.strip()
    row = await session.scalar(
        select(AffiliateClick).where(AffiliateClick.click_code == cleaned_code)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Liên kết theo dõi không tồn tại.")

    if request.method == "GET":
        client_ip = extract_client_ip(
            request.headers,
            request.client.host if request.client else None,
        )
        user_agent = request.headers.get("user-agent", "")
        if click_deduplicator.should_count(cleaned_code, client_ip, user_agent):
            updated = await record_click_hit(session, cleaned_code)
            if updated is not None:
                row = updated
            await session.commit()

    dest = (row.short_link or row.affiliate_url or row.target_url).strip()
    return RedirectResponse(url=dest, status_code=302)


@router.get("/api/v1/affiliate/summary", response_model=AffiliateSummaryResponse)
async def get_affiliate_summary(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AffiliateSummaryResponse:
    settings = get_settings()
    pub_id = await discover_accesstrade_pub_id(session, settings.accesstrade_pub_id)
    campaigns = await load_approved_campaigns(session)
    readiness = build_platform_readiness(
        campaigns,
        shopee_direct_configured=settings.shopee_direct_configured,
    )
    opp05_offers = await ensure_approved_opp05_offers(session, settings.accesstrade_pub_id)
    stats = await get_affiliate_click_stats(session, recent_limit=30)

    return AffiliateSummaryResponse(
        accesstrade_configured=bool(settings.accesstrade_api_key.strip()),
        pub_id_configured=bool(pub_id),
        pub_id_masked=_mask_pub_id(pub_id),
        telegram_bot_configured=bool(settings.telegram_bot_token.strip()),
        telegram_channel_configured=bool(
            settings.telegram_bot_token.strip() and settings.telegram_chat_id.strip()
        ),
        telegram_auto_broadcast=bool(settings.telegram_auto_broadcast),
        public_base_url=settings.public_base_url.strip(),
        fixed_domain_configured=settings.fixed_domain_configured,
        shopee_direct_configured=settings.shopee_direct_configured,
        opp05_offers=opp05_offers,
        approved_campaigns=[_campaign_to_schema(c) for c in campaigns],
        platform_readiness=[PlatformReadinessItem(**item) for item in readiness],
        total_links=stats["total_links"],
        total_clicks=stats["total_clicks"],
        clicks_by_platform=stats["by_platform"],
        clicks_by_channel=stats["by_channel"],
        clicks_by_experiment=[ExperimentClickStatsItem(**row) for row in stats["by_experiment"]],
        recent_links=[
            AffiliateClickItem(
                id=r.id,
                click_code=r.click_code,
                platform=r.platform,
                source_channel=r.source_channel,
                experiment_group=getattr(r, "experiment_group", "organic") or "organic",
                is_golden_hour=bool(getattr(r, "is_golden_hour", False)),
                title=r.title,
                target_url=r.target_url,
                affiliate_url=r.affiliate_url,
                short_link=r.short_link,
                tracked_go_path=f"/go/{r.click_code}",
                tracking_mode=r.tracking_mode,
                voucher_code=r.voucher_code,
                utm_campaign=r.utm_campaign,
                click_count=r.click_count,
                created_at=r.created_at,
                last_clicked_at=r.last_clicked_at,
            )
            for r in stats["recent_links"]
        ],
    )


@router.get("/api/v1/affiliate/opp05-calculate")
async def calculate_opp05_payment(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    price_vnd: int = 18_990_000,
    months: int = 6,
) -> dict:
    settings = get_settings()
    calc = compute_opp05_checkout_optimization(
        item_price_vnd=price_vnd,
        installment_months=months,
    )
    offers = await ensure_approved_opp05_offers(session, settings.accesstrade_pub_id)
    return {**calc, "offers": offers}


@router.post("/api/v1/affiliate/seed-opp04-tech", response_model=Opp04SeedResponse)
async def seed_opp04_tech_catalog(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    _: Annotated[None, Depends(require_ingest_token)],
) -> Opp04SeedResponse:
    settings = get_settings()
    errors: list[str] = []
    saved = 0

    async with httpx.AsyncClient(timeout=20.0, headers=RETAIL_HEADERS, follow_redirects=True) as retail_client:
        for spec in OPP04_VERIFIED_TECH_CATALOG:
            try:
                parsed = parse_product_url(spec["url"])
                canon_id = await upsert_canonical_product(
                    session,
                    slug=spec["slug"],
                    name=spec["name"],
                    brand=spec["brand"],
                    model_code=spec["model_code"],
                    category=spec["category"],
                    standard_unit=spec["standard_unit"],
                )
                res = await _fetch_platform_product(
                    parsed.platform,
                    parsed.platform_item_id,
                    parsed.normalized_url,
                    retail_client=retail_client,
                )
                if res.status != FetchStatus.OK or not res.skus:
                    errors.append(f"{spec['slug']}: {res.error_message or res.status.value}")
                    continue
                await _persist_fetched_sku(
                    session,
                    chosen=res.skus[0],
                    poll_mode=parsed.poll_mode,
                    canonical_product_id=canon_id,
                )
                saved += 1
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{spec['slug']}: {exc}")

    opp05_offers = await ensure_approved_opp05_offers(session, settings.accesstrade_pub_id)
    await session.commit()
    return Opp04SeedResponse(
        status="ok",
        attempted=len(OPP04_VERIFIED_TECH_CATALOG),
        saved=saved,
        opp05_links_ready=len(opp05_offers),
        errors=errors,
    )


@router.post("/api/v1/affiliate/sync-campaigns", response_model=AffiliateCampaignSyncResponse)
async def sync_affiliate_campaigns(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    _: Annotated[None, Depends(require_ingest_token)],
) -> AffiliateCampaignSyncResponse:
    settings = get_settings()
    api_key = settings.accesstrade_api_key.strip()
    if not api_key:
        raise HTTPException(
            status_code=400,
            detail="ACCESSTRADE_API_KEY chưa được cấu hình trong .env.",
        )

    try:
        raw_camps = await fetch_approved_campaigns(api_key)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Lỗi lấy chiến dịch ACCESSTRADE: {exc}") from exc

    inserted, updated = await upsert_affiliate_campaigns(session, raw_camps)
    await session.commit()

    campaigns = await load_approved_campaigns(session)
    pub_id = await discover_accesstrade_pub_id(session, settings.accesstrade_pub_id)
    return AffiliateCampaignSyncResponse(
        status="ok",
        total_approved=len(campaigns),
        inserted=inserted,
        updated=updated,
        pub_id_masked=_mask_pub_id(pub_id),
        campaigns=[_campaign_to_schema(c) for c in campaigns],
    )


@router.post("/api/v1/affiliate/convert", response_model=AffiliateConvertResponse)
async def convert_product_link(
    payload: AffiliateConvertRequest,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    _: Annotated[None, Depends(require_ingest_token)],
) -> AffiliateConvertResponse:
    settings = get_settings()
    try:
        conv = await convert_product_link_core(
            session,
            settings,
            url=payload.url,
            title=payload.title,
            shop_name=payload.shop_name,
            price_vnd=payload.price_vnd,
            thumbnail_url=payload.thumbnail_url,
            source_channel=payload.source_channel,
            utm_campaign=payload.utm_campaign,
            experiment_group=payload.experiment_group,
            create_short_link=payload.create_short_link,
            tiki_fetcher=fetch_tiki_product,
            retail_fetcher=fetch_retail_product,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    await session.commit()

    buy_link = resolve_tracked_buy_link(
        settings.public_base_url,
        tracked_go_path=conv["tracked_go_path"],
        short_link=conv["short_link"],
        affiliate_url=conv["affiliate_url"],
    )
    tg_post, fb_post = format_affiliate_posts(
        title=conv["title"],
        platform=conv["platform"],
        shop_name=conv["shop_name"],
        selling_price_vnd=conv["selling_price_vnd"],
        effective_price_vnd=conv["effective_price_vnd"],
        voucher_discount_vnd=conv["voucher_discount_vnd"],
        matched_vouchers=conv["matched_vouchers"],
        buy_link=buy_link,
        original_price_vnd=conv["original_price_vnd"],
    )

    thumb_url = conv.get("thumbnail_url") or ""
    thumb_bytes = await fetch_product_image_bytes(thumb_url) if thumb_url else None
    top_mv = conv["matched_vouchers"][0] if conv["matched_vouchers"] else {}
    deal_png = render_deal_card(
        title=conv["title"],
        platform=conv["platform"],
        shop_name=conv["shop_name"],
        selling_price_vnd=conv["selling_price_vnd"],
        effective_price_vnd=conv["effective_price_vnd"],
        original_price_vnd=conv["original_price_vnd"],
        voucher_discount_vnd=conv["voucher_discount_vnd"],
        top_voucher_code=str(top_mv.get("code") or ""),
        top_voucher_label=str(top_mv.get("label") or ""),
        product_image_bytes=thumb_bytes,
    )
    post_html, inline_btns = format_deal_card_html(
        title=conv["title"],
        platform=conv["platform"],
        shop_name=conv["shop_name"],
        selling_price_vnd=conv["selling_price_vnd"],
        effective_price_vnd=conv["effective_price_vnd"],
        voucher_discount_vnd=conv["voucher_discount_vnd"],
        matched_vouchers=conv["matched_vouchers"],
        buy_link=buy_link,
        original_price_vnd=conv["original_price_vnd"],
    )

    return AffiliateConvertResponse(
        platform=conv["platform"],
        resolved_url=conv["resolved_url"],
        thumbnail_url=thumb_url,
        title=conv["title"],
        shop_name=conv["shop_name"],
        selling_price_vnd=conv["selling_price_vnd"],
        original_price_vnd=conv["original_price_vnd"],
        voucher_discount_vnd=conv["voucher_discount_vnd"],
        effective_price_vnd=conv["effective_price_vnd"],
        affiliate_url=conv["affiliate_url"],
        short_link=conv["short_link"],
        click_code=conv["click_code"],
        tracked_go_path=conv["tracked_go_path"],
        tracking_mode=conv["tracking_mode"],
        experiment_group=conv.get("experiment_group", "organic"),
        campaign_approved=conv["campaign_approved"],
        warning_vi=conv["warning_vi"],
        matched_vouchers=[MatchedVoucherHint(**h) for h in conv["matched_vouchers"]],
        post_template_telegram=tg_post,
        post_template_facebook=fb_post,
        post_html_telegram=post_html,
        card_image_data_url=png_bytes_to_data_url(deal_png),
        inline_buttons=inline_btns,
    )


@router.post("/api/v1/affiliate/broadcast-preview", response_model=BroadcastPreviewResponse)
async def preview_affiliate_broadcast(
    payload: BroadcastPreviewRequest,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    _: Annotated[None, Depends(require_ingest_token)],
) -> BroadcastPreviewResponse:
    settings = get_settings()
    pub_id, best_camps = await _load_aff_context(session)
    exp_group = (payload.experiment_group or "exp_audit_card").strip()[:64] or "exp_audit_card"
    plat_filter = None if payload.platform == "ALL" else payload.platform
    vouchers = await select_diverse_vouchers_for_roundup(
        session, platform=plat_filter, limit=min(payload.voucher_limit, 6), max_per_shop=1
    )

    genuine_deals: list[dict] = []
    if payload.deal_limit > 0:
        stmt = (
            _watchlist_select_stmt()
            .where(TrackedSku.watch_active.is_(True))
            .order_by(TrackedSku.id.desc())
            .limit(48)
        )
        rows = (await session.execute(stmt)).all()
        scored_candidates: list[tuple[int, int, float, dict]] = []
        for r in rows:
            if plat_filter and r.platform != plat_filter:
                continue
            summary = await _row_to_watchlist_summary(session, r)
            plat_str = summary.platform.value
            is_approved_plat = plat_str in best_camps or (
                plat_str == "shopee" and settings.shopee_direct_configured
            )
            is_genuine = summary.verdict.value in ("GENUINE_DEEP_DEAL", "GENUINE_MODEST_DEAL")
            is_tech_audit_fallback = (
                exp_group == "exp_opp04_tech_cpa"
                and is_approved_plat
                and (summary.effective_public_price_vnd or 0) > 0
                and summary.verdict.value in ("NO_REAL_DISCOUNT", "INSUFFICIENT_HISTORY")
            )
            if not is_genuine and not is_tech_audit_fallback:
                continue
            scored_candidates.append(
                (
                    1 if is_approved_plat else 0,
                    2 if is_genuine else 1,
                    -(summary.delta_vs_old_pct or 0.0),
                    {
                        "platform": plat_str,
                        "title": summary.title,
                        "effective_price_vnd": summary.effective_public_price_vnd,
                        "delta_pct": summary.delta_vs_old_pct,
                        "buy_link": summary.url,
                        "url": summary.url,
                    },
                )
            )
        scored_candidates.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
        genuine_deals = [item[3] for item in scored_candidates[: payload.deal_limit]]

    _home_urls = {
        "shopee": "https://shopee.vn",
        "tiki": "https://tiki.vn",
        "lazada": "https://www.lazada.vn",
        "tiktok_shop": "https://shop.tiktok.com",
        "cellphones": "https://cellphones.com.vn",
        "fptshop": "https://fptshop.com.vn",
        "tgdd": "https://www.thegioididong.com",
    }
    bcast_specs: list[dict] = []
    for idx, deal in enumerate(genuine_deals):
        spec = _build_tracked_click_spec(
            key=f"deal:{idx}",
            target_url=deal["url"],
            platform=deal["platform"],
            pub_id=pub_id,
            best_camps=best_camps,
            source_channel="broadcast",
            medium="broadcast",
            experiment_group=exp_group,
            title=deal["title"],
            utm_campaign=exp_group,
            utm_content=exp_group,
        )
        if spec is not None:
            bcast_specs.append(spec)
    if exp_group != "exp_voucher_plain":
        for p, u in _home_urls.items():
            spec = _build_tracked_click_spec(
                key=f"home:{p}",
                target_url=u,
                platform=p,
                pub_id=pub_id,
                best_camps=best_camps,
                source_channel="broadcast_voucher",
                medium="broadcast_voucher",
                experiment_group=exp_group,
                title=f"Kho mã {p.upper()}",
                utm_campaign=exp_group,
                utm_content=exp_group,
            )
            if spec is not None:
                bcast_specs.append(spec)
    tracked_bcast = await _batch_tracked_affiliate_urls(
        session,
        bcast_specs,
        public_base_url=settings.public_base_url,
        absolute_required=True,
    )
    for idx, deal in enumerate(genuine_deals):
        deal["buy_link"] = tracked_bcast.get(f"deal:{idx}") or deal["url"]

    if exp_group == "exp_voucher_plain":
        plain_text = format_voucher_roundup_post(vouchers, genuine_deals, heading=payload.heading)
        return BroadcastPreviewResponse(
            message_text=plain_text,
            html_caption="",
            card_image_data_url="",
            inline_buttons=[],
            experiment_group=exp_group,
            voucher_count=len(vouchers),
            deal_count=len(genuine_deals),
        )

    fallback_links = {
        p: (tracked_bcast.get(f"home:{p}") or u)
        for p, u in _home_urls.items()
    }
    default_head = (
        "RADAR KÈO CÔNG NGHỆ KHÔNG TRẦN & ƯU ĐÃI THANH TOÁN"
        if exp_group == "exp_opp04_tech_cpa" and not payload.heading.strip()
        else payload.heading
    )
    html_caption, buttons = format_voucher_roundup_html(
        vouchers,
        genuine_deals,
        heading=default_head,
        fallback_links=fallback_links,
    )
    if exp_group == "exp_opp04_tech_cpa":
        opp05_offers = await ensure_approved_opp05_offers(session, settings.accesstrade_pub_id)
        base = settings.public_base_url.strip().rstrip("/")
        if opp05_offers and len(buttons) < 4:
            off = opp05_offers[0]
            btn_href = (
                f"{base}{off['tracked_go_path']}"
                if base.startswith(("http://", "https://"))
                else off["affiliate_url"]
            )
            if str(btn_href).startswith(("http://", "https://")):
                buttons.append([{"text": f"💳 {off['title_vi'][:38]}", "url": btn_href}])

    card_png = render_voucher_roundup_card(
        vouchers,
        heading=default_head,
        platform=payload.platform,
        deals_count=len(genuine_deals),
    )
    return BroadcastPreviewResponse(
        message_text=html_caption,
        html_caption=html_caption,
        card_image_data_url=png_bytes_to_data_url(card_png),
        inline_buttons=buttons,
        experiment_group=exp_group,
        voucher_count=len(vouchers),
        deal_count=len(genuine_deals),
    )


@router.post("/api/v1/affiliate/broadcast-send", response_model=BroadcastSendResponse)
async def send_affiliate_broadcast(
    payload: BroadcastSendRequest,
    _: Annotated[None, Depends(require_ingest_token)],
) -> BroadcastSendResponse:
    settings = get_settings()
    if not settings.telegram_bot_token.strip() or not settings.telegram_chat_id.strip():
        return BroadcastSendResponse(
            status="unconfigured",
            sent=False,
            detail="Chưa cấu hình TELEGRAM_BOT_TOKEN và TELEGRAM_CHAT_ID trong .env; bạn hãy copy nội dung bên trên để đăng thủ công.",
        )

    reply_markup = {"inline_keyboard": payload.inline_buttons} if payload.inline_buttons else None
    if payload.card_image_data_url:
        prefix = "data:image/png;base64,"
        if not payload.card_image_data_url.startswith(prefix):
            raise HTTPException(status_code=400, detail="Định dạng card_image_data_url không hợp lệ (cần PNG base64).")
        raw_b64 = payload.card_image_data_url[len(prefix) :]
        try:
            photo_bytes = base64.b64decode(raw_b64, validate=True)
        except binascii.Error as exc:
            raise HTTPException(status_code=400, detail="Dữ liệu ảnh PNG base64 bị lỗi.") from exc
        if not photo_bytes or len(photo_bytes) > 3_000_000:
            raise HTTPException(status_code=400, detail="Kích thước ảnh PNG không hợp lệ.")
        ok, err_detail = await send_telegram_photo_detailed(
            settings.telegram_bot_token,
            settings.telegram_chat_id,
            photo_bytes,
            payload.message_text,
            parse_mode=payload.parse_mode or "HTML",
            reply_markup=reply_markup,
        )
    else:
        ok, err_detail = await send_telegram_message_detailed(
            settings.telegram_bot_token,
            settings.telegram_chat_id,
            payload.message_text,
            parse_mode=payload.parse_mode,
            reply_markup=reply_markup,
        )
    if not ok:
        # Return HTTP 200 with sent=False so Cloudflare Tunnel does not replace origin 502 with an HTML error page.
        return BroadcastSendResponse(
            status="error",
            sent=False,
            detail=f"Gửi Telegram thất bại: {err_detail}",
        )
    return BroadcastSendResponse(
        status="ok",
        sent=True,
        detail=(
            "Đã gửi bản tin kèm ảnh lên Telegram Channel."
            if payload.card_image_data_url
            else "Đã gửi bản tin văn bản lên Telegram Channel."
        ),
    )


@router.get("/api/v1/affiliate/orders", response_model=AffiliateOrdersResponse)
async def get_affiliate_orders(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    _: Annotated[None, Depends(require_ingest_token)],
    days: int = 14,
) -> AffiliateOrdersResponse:
    settings = get_settings()
    api_key = settings.accesstrade_api_key.strip()
    if not api_key:
        raise HTTPException(
            status_code=400,
            detail="ACCESSTRADE_API_KEY chưa được cấu hình trong .env.",
        )
    try:
        report = await fetch_accesstrade_orders(api_key, days=days)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Lỗi lấy đơn hàng ACCESSTRADE: {exc}") from exc

    click_stats = await get_affiliate_click_stats(session, recent_limit=50)
    campaigns = await load_approved_campaigns(session)
    total_clicks = int(click_stats["total_clicks"] or 0)
    approved_comm = int(report["approved_commission_vnd"])
    pending_comm = int(report["pending_commission_vnd"])
    total_orders = int(report["total_orders"])
    approved_orders = int(report["approved_orders"])
    rejected_orders = int(report["rejected_orders"])
    decided = approved_orders + rejected_orders

    approved_epc = round(approved_comm / total_clicks, 1) if total_clicks > 0 else 0.0
    projected_epc = round((approved_comm + pending_comm) / total_clicks, 1) if total_clicks > 0 else 0.0
    effective_cvr_pct = round((total_orders / total_clicks) * 100.0, 2) if total_clicks > 0 else 0.0
    approval_rate_pct = round((approved_orders / decided) * 100.0, 1) if decided > 0 else (
        100.0 if total_orders > 0 else 0.0
    )
    has_major = any(c.platform in ("shopee", "tiktok_shop", "lazada") for c in campaigns)
    gate_eval = evaluate_viability_gates(
        total_clicks=total_clicks,
        approved_epc_vnd=approved_epc,
        effective_cvr_pct=effective_cvr_pct,
        approval_rate_pct=approval_rate_pct,
        has_major_platform_approved=has_major,
    )

    clicks_by_exp = {row["experiment_group"]: row for row in click_stats["by_experiment"]}
    orders_by_exp = report.get("by_experiment_orders") or {}
    all_groups = list(dict.fromkeys([*clicks_by_exp.keys(), *orders_by_exp.keys()]))
    exp_items: list[ExperimentEpcItem] = []
    for grp in all_groups:
        c_row = clicks_by_exp.get(grp, {})
        o_row = orders_by_exp.get(grp, {})
        grp_clicks = int(c_row.get("click_count", 0))
        grp_orders = int(o_row.get("total_orders", 0))
        grp_app = int(o_row.get("approved_orders", 0))
        grp_rej = int(o_row.get("rejected_orders", 0))
        grp_app_comm = int(o_row.get("approved_commission_vnd", 0))
        grp_pend_comm = int(o_row.get("pending_commission_vnd", 0))
        grp_decided = grp_app + grp_rej
        exp_items.append(
            ExperimentEpcItem(
                experiment_group=grp,
                links_count=int(c_row.get("links_count", 0)),
                clicks=grp_clicks,
                total_orders=grp_orders,
                approved_orders=grp_app,
                pending_orders=int(o_row.get("pending_orders", 0)),
                rejected_orders=grp_rej,
                approved_commission_vnd=grp_app_comm,
                pending_commission_vnd=grp_pend_comm,
                approved_epc_vnd=round(grp_app_comm / grp_clicks, 1) if grp_clicks > 0 else 0.0,
                projected_epc_vnd=(
                    round((grp_app_comm + grp_pend_comm) / grp_clicks, 1) if grp_clicks > 0 else 0.0
                ),
                effective_cvr_pct=round((grp_orders / grp_clicks) * 100.0, 2) if grp_clicks > 0 else 0.0,
                approval_rate_pct=(
                    round((grp_app / grp_decided) * 100.0, 1)
                    if grp_decided > 0
                    else (100.0 if grp_orders > 0 else 0.0)
                ),
            )
        )

    return AffiliateOrdersResponse(
        days=report["days"],
        total_orders=total_orders,
        approved_orders=approved_orders,
        pending_orders=report["pending_orders"],
        rejected_orders=rejected_orders,
        total_gmv_vnd=report["total_gmv_vnd"],
        approved_commission_vnd=approved_comm,
        pending_commission_vnd=pending_comm,
        by_source=report["by_source"],
        epc_summary=EpcSummary(
            total_clicks=total_clicks,
            approved_epc_vnd=approved_epc,
            projected_epc_vnd=projected_epc,
            effective_cvr_pct=effective_cvr_pct,
            approval_rate_pct=approval_rate_pct,
            gate_verdict=gate_eval["verdict"],
            gate_rationale_vi=gate_eval["rationale_vi"],
        ),
        by_experiment=exp_items,
        recent_orders=[AffiliateOrderItem(**row) for row in report["recent_orders"]],
    )


def _parse_vnd_param(raw: str | int | None, default: int) -> int:
    if isinstance(raw, int):
        return max(0, raw)
    digits = re.sub(r"[^\d]", "", str(raw or ""))
    if not digits:
        return max(0, default)
    try:
        return max(0, int(digits))
    except ValueError:
        return max(0, default)


@router.get("/cong-cu", response_class=HTMLResponse, include_in_schema=False)
async def public_ssr_tools_hub(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    orig: str = "22990000",
    sell: str = "18990000",
    old: str = "19990000",
    shop_v: str = "0",
    plat_v: str = "500000",
    cond_v: str = "500000",
    rate: float = 2.5,
) -> HTMLResponse:
    settings = get_settings()
    base_url = resolve_public_base_url(request, settings.public_base_url)
    pub_id, best_camps = await _load_aff_context(session)

    rows = (
        await session.execute(
            _watchlist_select_stmt()
            .where(TrackedSku.watch_active.is_(True))
            .order_by(TrackedSku.id.desc())
            .limit(80)
        )
    ).all()
    summaries = await _build_watchlist_summaries_batch(session, list(rows))

    scored_tech: list[tuple[int, int, int, dict]] = []
    for item in summaries:
        title_low = (item.title or "").lower()
        url_low = (item.url or "").lower()
        if "iphone 18" in title_low or "demo-" in url_low:
            continue
        if item.category != "tech_appliance" and item.platform.value not in (
            "cellphones",
            "fptshop",
            "tgdd",
        ):
            continue
        if not item.effective_public_price_vnd:
            continue
        plat_str = item.platform.value
        is_approved = plat_str in best_camps or (
            plat_str == "shopee" and settings.shopee_direct_configured
        )
        verdict_rank = (
            2
            if item.verdict.value in ("GENUINE_DEEP_DEAL", "GENUINE_MODEST_DEAL")
            else (0 if item.verdict.value in ("FAKE_DISCOUNT_PUMP_AND_DROP", "OVERPRICED_VS_HISTORY") else 1)
        )
        scored_tech.append(
            (
                1 if is_approved else 0,
                verdict_rank,
                int(item.effective_public_price_vnd or 0),
                {
                    "sku_id": item.sku_id,
                    "platform": plat_str,
                    "title": item.title,
                    "shop_name": item.shop_name,
                    "effective_price_vnd": item.effective_public_price_vnd,
                    "old_normal_price_vnd": item.old_normal_price_vnd,
                    "delta_pct": item.delta_vs_old_pct,
                    "verdict": item.verdict.value,
                    "campaign_approved": is_approved,
                    "buy_url": item.url,
                    "url": item.url,
                },
            )
        )

    scored_tech.sort(key=lambda t: (t[0], t[1], t[2]), reverse=True)
    top_tech_deals = [t[3] for t in scored_tech[:18]]
    tech_specs = [
        spec
        for idx, d in enumerate(top_tech_deals)
        if (
            spec := _build_tracked_click_spec(
                key=f"tech:{idx}",
                target_url=d["url"],
                platform=d["platform"],
                pub_id=pub_id,
                best_camps=best_camps,
                source_channel="ssr_tools",
                medium="ssr_tools",
                experiment_group="exp_opp04_tech_cpa",
                title=d["title"],
                utm_campaign="exp_opp04_tech_cpa",
                utm_content="exp_opp04_tech_cpa",
            )
        )
        is not None
    ]
    tracked_tech = await _batch_tracked_affiliate_urls(
        session,
        tech_specs,
        public_base_url=settings.public_base_url,
        absolute_required=False,
    )
    for idx, d in enumerate(top_tech_deals):
        d["buy_url"] = tracked_tech.get(f"tech:{idx}") or d["url"]

    opp05_offers = await ensure_approved_opp05_offers(session, settings.accesstrade_pub_id)
    html_doc = render_public_tools_hub_html(
        base_url=base_url,
        tech_deals=top_tech_deals,
        opp05_offers=opp05_offers,
        telegram_channel=settings.telegram_chat_id or "@affconsole",
        calc_params={
            "orig": _parse_vnd_param(orig, 22_990_000),
            "sell": _parse_vnd_param(sell, 18_990_000),
            "old": _parse_vnd_param(old, 19_990_000),
            "shop_v": _parse_vnd_param(shop_v, 0),
            "plat_v": _parse_vnd_param(plat_v, 500_000),
            "cond_v": _parse_vnd_param(cond_v, 500_000),
            "rate": rate,
        },
    )
    return HTMLResponse(
        content=html_doc,
        headers={
            "Cache-Control": "public, max-age=60, s-maxage=300, stale-while-revalidate=600",
            "Vary": "Accept-Encoding",
        },
    )


@router.get("/deal/{sku_id}", response_class=HTMLResponse, include_in_schema=False)
async def public_ssr_deal_detail(
    sku_id: int,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> HTMLResponse:
    settings = get_settings()
    base_url = resolve_public_base_url(request, settings.public_base_url)
    detail_resp = await get_sku_analysis(sku_id, session)
    sku_detail = detail_resp.model_dump(mode="json")

    pub_id, best_camps = await _load_aff_context(session)
    cross_quotes = sku_detail.get("cross_shop_quotes") or []
    cross_specs = [
        spec
        for idx, q in enumerate(cross_quotes)
        if (
            spec := _build_tracked_click_spec(
                key=f"cross:{idx}",
                target_url=str(q.get("url") or ""),
                platform=str(q.get("platform") or ""),
                pub_id=pub_id,
                best_camps=best_camps,
                source_channel="ssr_deal_cross",
                medium="ssr_deal_cross",
                experiment_group="exp_opp04_tech_cpa",
                title=str(q.get("title") or (sku_detail.get("sku_info") or {}).get("title") or ""),
                utm_campaign="exp_opp04_tech_cpa",
                utm_content="exp_opp04_tech_cpa",
            )
        )
        is not None
    ]
    tracked_cross = await _batch_tracked_affiliate_urls(
        session,
        cross_specs,
        public_base_url=settings.public_base_url,
        absolute_required=False,
    )
    for idx, q in enumerate(cross_quotes):
        q["buy_url"] = tracked_cross.get(f"cross:{idx}") or q.get("url") or "#"

    opp05_offers = await ensure_approved_opp05_offers(session, settings.accesstrade_pub_id)
    html_doc = render_public_deal_detail_html(
        base_url=base_url,
        sku_detail=sku_detail,
        opp05_offers=opp05_offers,
        telegram_channel=settings.telegram_chat_id or "@affconsole",
    )
    return HTMLResponse(
        content=html_doc,
        headers={
            "Cache-Control": "public, max-age=60, s-maxage=300, stale-while-revalidate=600",
            "Vary": "Accept-Encoding",
        },
    )


@router.get("/chinh-sach", response_class=HTMLResponse, include_in_schema=False)
async def public_ssr_policy_page(request: Request) -> HTMLResponse:
    settings = get_settings()
    base_url = resolve_public_base_url(request, settings.public_base_url)
    return HTMLResponse(
        content=render_public_policy_html(
            base_url=base_url,
            telegram_channel=settings.telegram_chat_id or "@affconsole",
        ),
        headers={
            "Cache-Control": "public, max-age=3600, s-maxage=86400",
            "Vary": "Accept-Encoding",
        },
    )


@router.get("/robots.txt", response_class=PlainTextResponse, include_in_schema=False)
async def public_robots_txt(request: Request) -> PlainTextResponse:
    settings = get_settings()
    base_url = resolve_public_base_url(request, settings.public_base_url)
    body = (
        "User-agent: *\n"
        "Allow: /\n"
        "Allow: /cong-cu\n"
        "Allow: /deal/\n"
        "Allow: /chinh-sach\n"
        "Disallow: /api/\n"
        "Disallow: /ops\n"
        f"Sitemap: {base_url}/sitemap.xml\n"
    )
    return PlainTextResponse(
        content=body,
        headers={"Cache-Control": "public, max-age=300, s-maxage=3600"},
    )


@router.get("/sitemap.xml", include_in_schema=False)
async def public_sitemap_xml(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    import html as html_mod

    settings = get_settings()
    base_url = resolve_public_base_url(request, settings.public_base_url)
    safe_base = html_mod.escape(base_url, quote=True)
    sku_ids = list(
        (
            await session.scalars(
                select(TrackedSku.id)
                .where(TrackedSku.watch_active.is_(True))
                .order_by(TrackedSku.id.asc())
                .limit(500)
            )
        ).all()
    )
    urls = [f"{safe_base}/cong-cu", f"{safe_base}/chinh-sach", *(f"{safe_base}/deal/{sid}" for sid in sku_ids)]
    xml_body = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"  <url><loc>{u}</loc></url>\n" for u in urls)
        + "</urlset>\n"
    )
    return Response(
        content=xml_body,
        media_type="application/xml",
        headers={"Cache-Control": "public, max-age=300, s-maxage=3600"},
    )
