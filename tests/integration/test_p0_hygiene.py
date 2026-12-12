"""Integration tests for DealTruth VN Pre-Revenue P0 Hygiene (P0-1 through P0-8)."""

import asyncio
import re
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import func, select

from dealtruth.adapters import discovery as discovery_mod
from dealtruth.adapters.base import AdapterFetchResult, FetchStatus
from dealtruth.adapters.discovery import DiscoveredProduct
from dealtruth.api import routes
from dealtruth.api.app import create_app
from dealtruth.config import get_settings
from dealtruth.db.schema import (
    AffiliateCampaign,
    AffiliateClick,
    CanonicalProduct,
    PriceInterval,
    SkuDealSnapshot,
    TrackedListing,
    TrackedSku,
    VoucherOffer,
)
from dealtruth.engine.models import Platform, SourceType
from dealtruth.notifier.telegram import handle_telegram_bot_rich, handle_telegram_bot_text
from dealtruth.platform.contracts import CrawlSnapshotContract

_GO_REL_RE = re.compile(r"^/go/[0-9a-f]{12}$")
_GO_ABS_RE = re.compile(r"^https://dealtruth\.vn/go/[0-9a-f]{12}$")


def _make_client(tmp_path, db_name: str = "p0_hygiene.db") -> TestClient:
    db_file = tmp_path / db_name
    app = create_app(
        database_url=f"sqlite+aiosqlite:///{db_file}",
        ext_ingest_token="secret-test-token",
    )
    return TestClient(app)


def test_p0_1_watchlist_and_sku_analysis_route_through_go_and_are_idempotent(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("ACCESSTRADE_PUB_ID", "5072843838151560533")
    monkeypatch.setenv("PUBLIC_BASE_URL", "")
    get_settings.cache_clear()
    routes.click_deduplicator.reset()

    try:
        with _make_client(tmp_path, "p0_1_wl.db") as client:
            async def _seed() -> int:
                now_utc = datetime.now(UTC)
                async with client.app.state.session_factory() as s:
                    s.add(
                        AffiliateCampaign(
                            campaign_id="6259155740535091857",
                            merchant="cellphones_cps",
                            platform="cellphones",
                            name="CellphoneS",
                            domain="https://cellphones.com.vn/",
                            approval="successful",
                        )
                    )
                    listing = TrackedListing(
                        platform="cellphones",
                        platform_item_id="cps-airpods-4",
                        url="https://cellphones.com.vn/tai-nghe-khong-day-apple-airpods-4.html",
                        title="Apple AirPods 4 Chính Hãng VN/A",
                        shop_name="CellphoneS",
                        is_official_mall=True,
                    )
                    s.add(listing)
                    await s.flush()

                    sku = TrackedSku(
                        listing_id=listing.id,
                        platform_sku_id="default",
                        sku_name="Trắng",
                        watch_active=True,
                    )
                    s.add(sku)
                    await s.flush()

                    s.add(
                        SkuDealSnapshot(
                            sku_id=sku.id,
                            verdict="GENUINE_DEEP_DEAL",
                            confidence="HIGH",
                            selling_price_vnd=3_190_000,
                            original_price_vnd=3_490_000,
                            effective_public_price_vnd=3_190_000,
                            conditional_promo_price_vnd=3_190_000,
                            old_normal_price_vnd=3_490_000,
                            delta_vs_old_vnd=-300_000,
                            delta_vs_old_pct=-8.6,
                            last_observed_at=now_utc,
                        )
                    )
                    await s.commit()
                    return sku.id

            sku_id = asyncio.run(_seed())

            async def _count_clicks() -> int:
                async with client.app.state.session_factory() as s:
                    return int(await s.scalar(select(func.count(AffiliateClick.id))) or 0)

            wl1 = client.get("/api/v1/watchlist")
            assert wl1.status_code == 200
            items1 = wl1.json()
            assert len(items1) == 1
            go_url = items1[0]["affiliate_url"]
            assert _GO_REL_RE.match(go_url), f"Expected /go/<12hex>, got {go_url!r}"
            assert "go.isclix.com" not in go_url
            count_after_first = asyncio.run(_count_clicks())
            assert count_after_first == 1

            wl2 = client.get("/api/v1/watchlist")
            assert wl2.status_code == 200
            assert wl2.json()[0]["affiliate_url"] == go_url
            assert asyncio.run(_count_clicks()) == count_after_first

            redir = client.get(go_url, follow_redirects=False)
            assert redir.status_code == 302
            assert "go.isclix.com/deep_link/5072843838151560533/" in redir.headers["location"]

            async def _get_click_count(code: str) -> int:
                async with client.app.state.session_factory() as s:
                    row = await s.scalar(
                        select(AffiliateClick).where(AffiliateClick.click_code == code)
                    )
                    assert row is not None
                    return row.click_count

            click_code = go_url.removeprefix("/go/")
            assert asyncio.run(_get_click_count(click_code)) == 1

            deep = client.get(f"/api/v1/skus/{sku_id}/analysis")
            assert deep.status_code == 200
            sku_aff = deep.json()["sku_info"]["affiliate_url"]
            assert _GO_REL_RE.match(sku_aff), f"Expected /go/<12hex>, got {sku_aff!r}"
    finally:
        get_settings.cache_clear()


def test_p0_1_compare_live_resolve_url_ssr_and_broadcast_route_through_go(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("ACCESSTRADE_PUB_ID", "5072843838151560533")
    monkeypatch.setenv("PUBLIC_BASE_URL", "")
    get_settings.cache_clear()
    routes.click_deduplicator.reset()

    async def empty_live(*args, **kwargs):
        return []

    async def offline_fetch(*args, **kwargs):
        return AdapterFetchResult(status=FetchStatus.ERROR, error_message="offline")

    monkeypatch.setattr(routes, "search_tiki_catalog", empty_live)
    monkeypatch.setattr(routes, "search_fptshop_catalog", empty_live)
    monkeypatch.setattr(routes, "search_lazada_catalog", empty_live)
    monkeypatch.setattr(routes, "_fetch_platform_product", offline_fetch)

    try:
        with _make_client(tmp_path, "p0_1_surfaces.db") as client:
            async def _seed() -> int:
                now_utc = datetime.now(UTC)
                async with client.app.state.session_factory() as s:
                    s.add(
                        AffiliateCampaign(
                            campaign_id="6259155740535091857",
                            merchant="cellphones_cps",
                            platform="cellphones",
                            name="CellphoneS",
                            domain="https://cellphones.com.vn/",
                            approval="successful",
                        )
                    )
                    canon = CanonicalProduct(
                        slug="sony-wh-1000xm5",
                        name="Sony WH-1000XM5",
                        brand="Sony",
                        model_code="WH-1000XM5",
                        category="tech_appliance",
                    )
                    s.add(canon)
                    await s.flush()

                    cps_listing = TrackedListing(
                        canonical_product_id=canon.id,
                        platform="cellphones",
                        platform_item_id="cps-xm5",
                        url="https://cellphones.com.vn/tai-nghe-sony-wh-1000xm5.html",
                        title="Tai nghe Sony WH-1000XM5",
                        shop_name="CellphoneS",
                        is_official_mall=True,
                    )
                    fpt_listing = TrackedListing(
                        canonical_product_id=canon.id,
                        platform="fptshop",
                        platform_item_id="fpt-xm5",
                        url="https://fptshop.com.vn/phu-kien/tai-nghe-sony-wh-1000xm5",
                        title="Tai nghe Sony WH-1000XM5",
                        shop_name="FPT Shop",
                        is_official_mall=True,
                    )
                    s.add_all([cps_listing, fpt_listing])
                    await s.flush()

                    cps_sku = TrackedSku(
                        listing_id=cps_listing.id,
                        platform_sku_id="default",
                        sku_name="Đen",
                        watch_active=True,
                    )
                    fpt_sku = TrackedSku(
                        listing_id=fpt_listing.id,
                        platform_sku_id="default",
                        sku_name="Đen",
                        watch_active=True,
                    )
                    s.add_all([cps_sku, fpt_sku])
                    await s.flush()

                    for sk, old_p, price in ((cps_sku, 6_990_000, 5_990_000), (fpt_sku, 6_990_000, 6_290_000)):
                        s.add(
                            PriceInterval(
                                sku_id=sk.id,
                                valid_from=now_utc - timedelta(days=12),
                                valid_to=now_utc - timedelta(days=2),
                                last_confirmed_at=now_utc - timedelta(days=2),
                                original_price_vnd=7_990_000,
                                selling_price_vnd=old_p,
                                effective_public_price_vnd=old_p,
                                conditional_promo_price_vnd=old_p,
                                unit_effective_price_vnd=old_p,
                            )
                        )
                        s.add(
                            PriceInterval(
                                sku_id=sk.id,
                                valid_from=now_utc - timedelta(hours=1),
                                valid_to=now_utc,
                                last_confirmed_at=now_utc,
                                original_price_vnd=7_990_000,
                                selling_price_vnd=price,
                                effective_public_price_vnd=price,
                                conditional_promo_price_vnd=price,
                                unit_effective_price_vnd=price,
                            )
                        )
                        s.add(
                            SkuDealSnapshot(
                                sku_id=sk.id,
                                verdict="GENUINE_DEEP_DEAL",
                                confidence="HIGH",
                                selling_price_vnd=price,
                                original_price_vnd=7_990_000,
                                effective_public_price_vnd=price,
                                conditional_promo_price_vnd=price,
                                old_normal_price_vnd=6_990_000,
                                delta_vs_old_vnd=price - 6_990_000,
                                delta_vs_old_pct=-14.3,
                                last_observed_at=now_utc,
                            )
                        )
                    await s.commit()
                    return cps_sku.id

            sku_id = asyncio.run(_seed())

            # 1) POST /api/v1/discover/resolve-url
            res_url = client.post(
                "/api/v1/discover/resolve-url",
                json={"url": "https://cellphones.com.vn/tai-nghe-sony-wh-1000xm5.html"},
            )
            assert res_url.status_code == 200
            resolve_aff = res_url.json()["affiliate_url"]
            assert _GO_REL_RE.match(resolve_aff), f"Expected /go/<12hex>, got {resolve_aff!r}"

            # 2) GET /api/v1/compare/live (items[*].affiliate_url & platform_summaries[*].search_url)
            cmp_res = client.get(
                "/api/v1/compare/live",
                params={"q": "Sony WH-1000XM5", "platforms": "cellphones,tiki,shopee"},
            )
            assert cmp_res.status_code == 200
            cmp_body = cmp_res.json()
            assert len(cmp_body["items"]) >= 1
            for it in cmp_body["items"]:
                assert _GO_REL_RE.match(it["affiliate_url"]), it["affiliate_url"]
            for s in cmp_body["platform_summaries"]:
                if s["search_url"]:
                    assert _GO_REL_RE.match(s["search_url"]), s["search_url"]

            # 3) GET /cong-cu (SSR HTML)
            tools_res = client.get("/cong-cu")
            assert tools_res.status_code == 200
            assert "go.isclix.com" not in tools_res.text
            assert re.search(r"href=['\"]/go/[0-9a-f]{12}['\"]", tools_res.text)

            # 4) GET /deal/{sku_id} (SSR HTML cross-shop + main CTA)
            deal_res = client.get(f"/deal/{sku_id}")
            assert deal_res.status_code == 200
            assert "go.isclix.com" not in deal_res.text
            deal_go_hrefs = re.findall(r"href=['\"](/go/[0-9a-f]{12})['\"]", deal_res.text)
            assert len(set(deal_go_hrefs)) >= 2, f"Expected main CTA + cross-shop /go/ links, got {deal_go_hrefs}"

            # 5) POST /api/v1/affiliate/broadcast-preview with PUBLIC_BASE_URL="https://dealtruth.vn"
            monkeypatch.setenv("PUBLIC_BASE_URL", "https://dealtruth.vn")
            get_settings.cache_clear()
            headers = {"Authorization": "Bearer secret-test-token"}
            bcast_res = client.post(
                "/api/v1/affiliate/broadcast-preview",
                headers=headers,
                json={"platform": "cellphones", "deal_limit": 2, "voucher_limit": 2},
            )
            assert bcast_res.status_code == 200
            bcast = bcast_res.json()
            assert "https://dealtruth.vn/go/" in bcast["html_caption"]
            assert "go.isclix.com" not in bcast["html_caption"]
            flat_btns = [btn for row in bcast["inline_buttons"] for btn in row]
            assert len(flat_btns) >= 1
            for btn in flat_btns:
                assert _GO_ABS_RE.match(btn["url"]), f"Expected https://dealtruth.vn/go/..., got {btn['url']!r}"
    finally:
        get_settings.cache_clear()


def test_p0_1_sku_analysis_cross_shop_quotes_route_through_go(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("ACCESSTRADE_PUB_ID", "5072843838151560533")
    monkeypatch.setenv("PUBLIC_BASE_URL", "")
    get_settings.cache_clear()
    routes.click_deduplicator.reset()

    try:
        with _make_client(tmp_path, "p0_1_cross_go.db") as client:
            async def _seed() -> int:
                now_utc = datetime.now(UTC)
                async with client.app.state.session_factory() as s:
                    s.add(
                        AffiliateCampaign(
                            campaign_id="6259155740535091857",
                            merchant="cellphones_cps",
                            platform="cellphones",
                            name="CellphoneS",
                            domain="https://cellphones.com.vn/",
                            approval="successful",
                        )
                    )
                    canon = CanonicalProduct(
                        slug="sony-wh-1000xm5",
                        name="Sony WH-1000XM5",
                        brand="Sony",
                        model_code="WH-1000XM5",
                        category="tech_appliance",
                    )
                    s.add(canon)
                    await s.flush()

                    cps_listing = TrackedListing(
                        canonical_product_id=canon.id,
                        platform="cellphones",
                        platform_item_id="cps-xm5",
                        url="https://cellphones.com.vn/tai-nghe-sony-wh-1000xm5.html",
                        title="Tai nghe Sony WH-1000XM5",
                        shop_name="CellphoneS",
                        is_official_mall=True,
                    )
                    fpt_listing = TrackedListing(
                        canonical_product_id=canon.id,
                        platform="fptshop",
                        platform_item_id="fpt-xm5",
                        url="https://fptshop.com.vn/phu-kien/tai-nghe-sony-wh-1000xm5",
                        title="Tai nghe Sony WH-1000XM5",
                        shop_name="FPT Shop",
                        is_official_mall=True,
                    )
                    s.add_all([cps_listing, fpt_listing])
                    await s.flush()

                    cps_sku = TrackedSku(
                        listing_id=cps_listing.id,
                        platform_sku_id="default",
                        sku_name="Đen",
                        watch_active=True,
                    )
                    fpt_sku = TrackedSku(
                        listing_id=fpt_listing.id,
                        platform_sku_id="default",
                        sku_name="Đen",
                        watch_active=True,
                    )
                    s.add_all([cps_sku, fpt_sku])
                    await s.flush()

                    for sk, price in ((cps_sku, 6_490_000), (fpt_sku, 5_990_000)):
                        s.add(
                            PriceInterval(
                                sku_id=sk.id,
                                valid_from=now_utc - timedelta(hours=1),
                                valid_to=now_utc,
                                last_confirmed_at=now_utc,
                                original_price_vnd=7_990_000,
                                selling_price_vnd=price,
                                effective_public_price_vnd=price,
                                conditional_promo_price_vnd=price,
                                unit_effective_price_vnd=price,
                            )
                        )
                    await s.commit()
                    return cps_sku.id

            sku_id = asyncio.run(_seed())

            resp1 = client.get(f"/api/v1/skus/{sku_id}/analysis")
            assert resp1.status_code == 200
            quotes = resp1.json()["cross_shop_quotes"]
            assert len(quotes) == 1
            cross_aff = quotes[0].get("affiliate_url", "")
            assert _GO_REL_RE.match(cross_aff), f"Expected /go/<12hex>, got {cross_aff!r}"
            assert "go.isclix.com" not in cross_aff

            # Deterministic on repeat GET
            resp2 = client.get(f"/api/v1/skus/{sku_id}/analysis")
            assert resp2.status_code == 200
            assert resp2.json()["cross_shop_quotes"][0]["affiliate_url"] == cross_aff

            # Following /go/{click_code} returns 302 to affiliate deeplink for FPTShop peer
            redir = client.get(cross_aff, follow_redirects=False)
            assert redir.status_code == 302
            assert "go.isclix.com/deep_link/5072843838151560533" in redir.headers["location"]
            assert "fptshop.com.vn" in redir.headers["location"]

            async def _fetch_cross_click() -> AffiliateClick | None:
                code = cross_aff.removeprefix("/go/")
                async with client.app.state.session_factory() as s:
                    return await s.scalar(
                        select(AffiliateClick).where(AffiliateClick.click_code == code)
                    )

            click_row = asyncio.run(_fetch_cross_click())
            assert click_row is not None
            assert click_row.source_channel == "deepdive_cross"
            assert click_row.experiment_group == "organic"
            assert click_row.click_count == 1
    finally:
        get_settings.cache_clear()


def test_p0_1_telegram_congnghe_and_tim_use_tracked_go_when_public_base_url_set(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("ACCESSTRADE_PUB_ID", "5072843838151560533")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://dealtruth.vn")
    get_settings.cache_clear()
    settings_with_public_url = get_settings()

    async def fake_tiki_search(query: str, limit: int = 3, category: str = "tech_appliance", enrich_top: int = 0):
        return [
            DiscoveredProduct(
                platform=Platform.TIKI,
                platform_item_id="274775148",
                title="Tai nghe Sony WH-1000XM5",
                url="https://tiki.vn/tai-nghe-sony-wh-1000xm5-p274775148.html",
                shop_name="Tiki Trading",
                is_official_mall=True,
                selling_price_vnd=5_890_000,
                original_price_vnd=7_990_000,
                discount_rate_pct=26,
                rating_average=4.9,
                quantity_sold=120,
                thumbnail_url="",
                category=category,
            )
        ]

    async def fake_lazada_empty(*args, **kwargs):
        return []

    monkeypatch.setattr(discovery_mod, "search_tiki_catalog", fake_tiki_search)
    monkeypatch.setattr(discovery_mod, "search_lazada_catalog", fake_lazada_empty)

    try:
        with _make_client(tmp_path, "p0_1_tg.db") as client:
            async def _seed_and_invoke() -> tuple[str, str, list[AffiliateClick]]:
                now_utc = datetime.now(UTC)
                async with client.app.state.session_factory() as session:
                    session.add(
                        AffiliateCampaign(
                            campaign_id="6259155740535091857",
                            merchant="cellphones_cps",
                            platform="cellphones",
                            name="CellphoneS",
                            domain="https://cellphones.com.vn/",
                            approval="successful",
                        )
                    )
                    listing = TrackedListing(
                        platform="cellphones",
                        platform_item_id="cps-airpods-4",
                        url="https://cellphones.com.vn/tai-nghe-khong-day-apple-airpods-4.html",
                        title="Apple AirPods 4",
                        shop_name="CellphoneS",
                        is_official_mall=True,
                    )
                    session.add(listing)
                    await session.flush()

                    sku = TrackedSku(
                        listing_id=listing.id,
                        platform_sku_id="default",
                        sku_name="Trắng",
                        watch_active=True,
                    )
                    session.add(sku)
                    await session.flush()

                    session.add(
                        PriceInterval(
                            sku_id=sku.id,
                            valid_from=now_utc - timedelta(days=5),
                            valid_to=now_utc,
                            last_confirmed_at=now_utc,
                            original_price_vnd=3_490_000,
                            selling_price_vnd=3_190_000,
                            effective_public_price_vnd=3_190_000,
                            conditional_promo_price_vnd=3_190_000,
                            unit_effective_price_vnd=3_190_000,
                        )
                    )
                    await session.commit()

                    reply_cn = await handle_telegram_bot_text(
                        "/congnghe", session, settings_with_public_url
                    )
                    reply_tim = await handle_telegram_bot_text(
                        "/tim sony", session, settings_with_public_url
                    )
                    clicks = list((await session.scalars(select(AffiliateClick))).all())
                    return reply_cn, reply_tim, clicks

            reply_cn, reply_tim, clicks = asyncio.run(_seed_and_invoke())
            assert "https://dealtruth.vn/go/" in reply_cn
            assert "go.isclix.com" not in reply_cn
            assert "https://dealtruth.vn/go/" in reply_tim
            assert "go.isclix.com" not in reply_tim

            all_clicks = [c for c in clicks if c.source_channel == "telegram_bot"]
            assert len(all_clicks) >= 2
            assert any(c.experiment_group == "exp_opp04_tech_cpa" for c in all_clicks)
            assert any(c.experiment_group == "exp_bot_tim" for c in all_clicks)
            assert all("go.isclix.com/deep_link/5072843838151560533" in c.affiliate_url for c in all_clicks)
    finally:
        get_settings.cache_clear()


def test_p0_1_resolve_url_shopee_graphql_and_datafeed_do_not_downgrade(
    tmp_path, monkeypatch
) -> None:
    from dealtruth.db.repository import batch_get_or_create_affiliate_clicks

    monkeypatch.setenv("ACCESSTRADE_PUB_ID", "5072843838151560533")
    monkeypatch.setenv("SHOPEE_AFF_APP_ID", "shp-app")
    monkeypatch.setenv("SHOPEE_AFF_SECRET", "shp-sec")
    monkeypatch.setenv("ACCESSTRADE_API_KEY", "")
    monkeypatch.setenv("PUBLIC_BASE_URL", "")
    get_settings.cache_clear()
    routes.click_deduplicator.reset()

    gql_enabled = True
    datafeed_enabled = True

    async def fake_resolve_commerce(url: str, client=None) -> str:
        return url

    async def fake_shopee_gql(app_id: str, secret: str, platform_item_id: str, client=None):
        if not gql_enabled:
            return None
        return {
            "item_id": "12920723865",
            "shop_id": "277366270",
            "product_name": "Bàn phím cơ Keychron K2",
            "shop_name": "Keychron Official",
            "price_min_vnd": 1_890_000,
            "image_url": "",
            "offer_link": "https://s.shopee.vn/affk2",
        }

    async def fake_at_datafeed(api_key: str, platform_item_id: str, client=None):
        if not datafeed_enabled:
            return None
        return {
            "title": "Chuột không dây Logitech MX",
            "thumbnail_url": "",
            "selling_price_vnd": 990_000,
            "original_price_vnd": 1_290_000,
            "aff_link": "https://go.isclix.com/deep_link/datafeed/222",
        }

    monkeypatch.setattr(routes, "resolve_commerce_url", fake_resolve_commerce)
    monkeypatch.setattr(routes, "fetch_shopee_offer_by_item", fake_shopee_gql)
    monkeypatch.setattr(routes, "fetch_accesstrade_shopee_datafeed_item", fake_at_datafeed)

    try:
        with _make_client(tmp_path, "p0_1_nondowngrade.db") as client:
            async def _fetch_row(code: str) -> AffiliateClick | None:
                async with client.app.state.session_factory() as s:
                    return await s.scalar(
                        select(AffiliateClick).where(AffiliateClick.click_code == code)
                    )

            # 1) Shopee GraphQL hit -> persists once (no eager double-write) with shopee_direct_xtra_graphql + short_link
            batch_calls = 0
            orig_batch = routes._batch_tracked_affiliate_urls

            async def _spy_batch(*args, **kwargs):
                nonlocal batch_calls
                batch_calls += 1
                return await orig_batch(*args, **kwargs)

            monkeypatch.setattr(routes, "_batch_tracked_affiliate_urls", _spy_batch)
            r1 = client.post(
                "/api/v1/discover/resolve-url",
                json={"url": "https://shopee.vn/product/277366270/12920723865"},
            )
            assert r1.status_code == 200
            assert batch_calls == 1
            monkeypatch.setattr(routes, "_batch_tracked_affiliate_urls", orig_batch)
            go1 = r1.json()["affiliate_url"]
            assert _GO_REL_RE.match(go1)
            code1 = go1.removeprefix("/go/")
            row1 = asyncio.run(_fetch_row(code1))
            assert row1 is not None
            assert row1.tracking_mode == "shopee_direct_xtra_graphql"
            assert row1.short_link == "https://s.shopee.vn/affk2"
            assert row1.affiliate_url == "https://s.shopee.vn/affk2"
            assert row1.title == "Bàn phím cơ Keychron K2"

            # 2) Repeat lookup when GraphQL temporarily returns None -> must NOT downgrade to accesstrade_deeplink
            gql_enabled = False
            r2 = client.post(
                "/api/v1/discover/resolve-url",
                json={"url": "https://shopee.vn/product/277366270/12920723865"},
            )
            assert r2.status_code == 200
            assert r2.json()["affiliate_url"] == go1
            row1_after = asyncio.run(_fetch_row(code1))
            assert row1_after is not None
            assert row1_after.tracking_mode == "shopee_direct_xtra_graphql"
            assert row1_after.short_link == "https://s.shopee.vn/affk2"
            assert row1_after.affiliate_url == "https://s.shopee.vn/affk2"
            redir1 = client.head(go1, follow_redirects=False)
            assert redir1.status_code == 302
            assert redir1.headers["location"] == "https://s.shopee.vn/affk2"

            # 3) AccessTrade datafeed hit -> persists accesstrade_datafeed; repeat failure must NOT downgrade
            monkeypatch.setenv("SHOPEE_AFF_APP_ID", "")
            monkeypatch.setenv("SHOPEE_AFF_SECRET", "")
            monkeypatch.setenv("ACCESSTRADE_API_KEY", "dummy-at-key")
            get_settings.cache_clear()

            r3 = client.post(
                "/api/v1/discover/resolve-url",
                json={"url": "https://shopee.vn/product/111/222"},
            )
            assert r3.status_code == 200
            go3 = r3.json()["affiliate_url"]
            assert _GO_REL_RE.match(go3)
            code3 = go3.removeprefix("/go/")
            row3 = asyncio.run(_fetch_row(code3))
            assert row3 is not None
            assert row3.tracking_mode == "accesstrade_datafeed"
            assert row3.affiliate_url == "https://go.isclix.com/deep_link/datafeed/222"

            datafeed_enabled = False
            r4 = client.post(
                "/api/v1/discover/resolve-url",
                json={"url": "https://shopee.vn/product/111/222"},
            )
            assert r4.status_code == 200
            assert r4.json()["affiliate_url"] == go3
            row3_after = asyncio.run(_fetch_row(code3))
            assert row3_after is not None
            assert row3_after.tracking_mode == "accesstrade_datafeed"
            assert row3_after.affiliate_url == "https://go.isclix.com/deep_link/datafeed/222"

            # 4) Verify full precedence ladder directly in repository upsert
            async def _check_rank() -> None:
                async with client.app.state.session_factory() as s:
                    target = "https://shopee.vn/product/333/444"
                    for mode, aff, short in [
                        ("direct_unmonetized", target, ""),
                        ("accesstrade_deeplink", "https://go.isclix.com/deep_link/pub?url=1", ""),
                        ("accesstrade_approved_deeplink", "https://go.isclix.com/deep_link/pub/cid?url=1", ""),
                        ("accesstrade_datafeed", "https://go.isclix.com/deep_link/df?url=1", ""),
                        ("accesstrade_approved_shortlink", "https://go.isclix.com/deep_link/pub/cid?url=2", "https://shorten.asia/ok"),
                        ("shopee_direct_xtra_graphql", "https://s.shopee.vn/xtra", "https://s.shopee.vn/xtra"),
                    ]:
                        res = await batch_get_or_create_affiliate_clicks(
                            s,
                            [
                                {
                                    "platform": "shopee",
                                    "source_channel": "url_lookup",
                                    "experiment_group": "organic",
                                    "target_url": target,
                                    "affiliate_url": aff,
                                    "short_link": short,
                                    "tracking_mode": mode,
                                }
                            ],
                        )
                        await s.commit()
                        row = next(iter(res.values()))
                        assert row.tracking_mode == mode

                    # Attempt lower-priority modes against shopee_direct_xtra_graphql -> must remain unchanged
                    res_low = await batch_get_or_create_affiliate_clicks(
                        s,
                        [
                            {
                                "platform": "shopee",
                                "source_channel": "url_lookup",
                                "experiment_group": "organic",
                                "target_url": target,
                                "affiliate_url": "https://go.isclix.com/deep_link/pub/cid?url=1",
                                "short_link": "",
                                "tracking_mode": "accesstrade_approved_shortlink",
                            }
                        ],
                    )
                    row_after = next(iter(res_low.values()))
                    assert row_after.tracking_mode == "shopee_direct_xtra_graphql"
                    assert row_after.affiliate_url == "https://s.shopee.vn/xtra"
                    assert row_after.short_link == "https://s.shopee.vn/xtra"

                    # Verify >64-char experiment_group normalizes consistently between spec builder & batch helper
                    from dealtruth.adapters.affiliate import (
                        batch_tracked_affiliate_urls,
                        build_tracked_click_spec,
                    )

                    long_exp = "exp_" + ("x" * 70)
                    long_spec = build_tracked_click_spec(
                        key="long",
                        target_url="https://shopee.vn/product/555/666",
                        platform="shopee",
                        pub_id="5072843838151560533",
                        best_camps={},
                        source_channel="telegram_bot",
                        experiment_group=long_exp,
                    )
                    assert long_spec is not None and len(long_spec["experiment_group"]) == 64
                    tracked_long = await batch_tracked_affiliate_urls(
                        s,
                        [long_spec],
                        public_base_url="https://dealtruth.vn",
                        absolute_required=True,
                    )
                    assert tracked_long["long"].startswith("https://dealtruth.vn/go/")

            asyncio.run(_check_rank())
    finally:
        get_settings.cache_clear()


def test_p0_2_unapproved_shopee_tiki_vouchers_hidden_across_all_4_public_surfaces(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("ACCESSTRADE_PUB_ID", "5072843838151560533")
    monkeypatch.setenv("SHOPEE_AFF_APP_ID", "")
    monkeypatch.setenv("SHOPEE_AFF_SECRET", "")
    monkeypatch.setenv("ACCESSTRADE_API_KEY", "")
    monkeypatch.setenv("PUBLIC_BASE_URL", "")
    get_settings.cache_clear()
    routes.click_deduplicator.reset()

    async def empty_live(*args, **kwargs):
        return []

    async def fake_tiki_search(
        query: str, limit: int = 3, category: str = "tech_appliance", enrich_top: int = 0
    ):
        return [
            DiscoveredProduct(
                platform=Platform.TIKI,
                platform_item_id="274775148",
                title="Tai nghe Sony WH-1000XM5",
                url="https://tiki.vn/tai-nghe-sony-wh-1000xm5-p274775148.html",
                shop_name="Tiki Trading",
                is_official_mall=True,
                selling_price_vnd=5_890_000,
                original_price_vnd=7_990_000,
                discount_rate_pct=26,
                rating_average=4.9,
                quantity_sold=120,
                thumbnail_url="",
                category=category,
            )
        ]

    async def fake_resolve(url: str, client=None) -> str:
        return url

    async def fake_none(*args, **kwargs):
        return None

    monkeypatch.setattr(routes, "search_tiki_catalog", empty_live)
    monkeypatch.setattr(routes, "search_fptshop_catalog", empty_live)
    monkeypatch.setattr(routes, "search_lazada_catalog", empty_live)
    monkeypatch.setattr(routes, "resolve_commerce_url", fake_resolve)
    monkeypatch.setattr(routes, "fetch_shopee_offer_by_item", fake_none)
    monkeypatch.setattr(routes, "fetch_accesstrade_shopee_datafeed_item", fake_none)
    monkeypatch.setattr(discovery_mod, "search_tiki_catalog", fake_tiki_search)
    monkeypatch.setattr(discovery_mod, "search_lazada_catalog", empty_live)

    headers = {"Authorization": "Bearer secret-test-token"}
    try:
        with _make_client(tmp_path, "p0_2_vouchers.db") as client:
            async def _seed_initial() -> None:
                future = (datetime.now(UTC) + timedelta(days=10)).date().isoformat()
                now_utc = datetime.now(UTC)
                async with client.app.state.session_factory() as s:
                    s.add(
                        AffiliateCampaign(
                            campaign_id="6259155740535091857",
                            merchant="cellphones_cps",
                            platform="cellphones",
                            name="CellphoneS",
                            domain="https://cellphones.com.vn/",
                            approval="successful",
                        )
                    )
                    s.add_all(
                        [
                            VoucherOffer(
                                external_id="p02-shp-150k",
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
                                synced_at=now_utc,
                            ),
                            VoucherOffer(
                                external_id="p02-tiki-100k",
                                source="accesstrade",
                                platform="tiki",
                                scope="shop_public",
                                shop_name="Tiki Trading",
                                shop_name_norm="tiki trading",
                                coupon_code="TIKI100K",
                                title="[Tiki Trading] Giảm 100.000đ",
                                discount_type="fixed_vnd",
                                discount_value=100_000.0,
                                max_discount_vnd=100_000,
                                min_spend_vnd=500_000,
                                category_hint="tech_appliance",
                                link="https://tiki.vn",
                                aff_link="",
                                end_time=future,
                                active=True,
                                synced_at=now_utc,
                            ),
                            VoucherOffer(
                                external_id="p02-cps-200k",
                                source="accesstrade",
                                platform="cellphones",
                                scope="platform_public",
                                shop_name="CellphoneS",
                                shop_name_norm="cellphones",
                                coupon_code="CPS200K",
                                title="[CellphoneS] Giảm 200.000đ",
                                discount_type="fixed_vnd",
                                discount_value=200_000.0,
                                max_discount_vnd=200_000,
                                min_spend_vnd=1_000_000,
                                category_hint="tech_appliance",
                                link="https://cellphones.com.vn",
                                aff_link="",
                                end_time=future,
                                active=True,
                                synced_at=now_utc,
                            ),
                        ]
                    )
                    await s.commit()

            asyncio.run(_seed_initial())

            # 1) Public GET /api/v1/vouchers hides unapproved Shopee/Tiki
            v_pub = client.get("/api/v1/vouchers")
            assert v_pub.status_code == 200
            v_pub_body = v_pub.json()
            assert v_pub_body["by_platform"] == {"cellphones": 1}
            assert v_pub_body["total_active"] == 1
            assert [it["platform"] for it in v_pub_body["items"]] == ["cellphones"]
            assert "shopee" not in v_pub_body["by_platform"]
            assert "tiki" not in v_pub_body["by_platform"]

            # 1b) include_unapproved=true requires valid Bearer token and returns all 3 platforms for /ops
            assert client.get("/api/v1/vouchers?include_unapproved=true").status_code == 401
            assert (
                client.get(
                    "/api/v1/vouchers?include_unapproved=true",
                    headers={"Authorization": "Bearer wrong-token"},
                ).status_code
                == 401
            )
            v_ops = client.get("/api/v1/vouchers?include_unapproved=true", headers=headers)
            assert v_ops.status_code == 200
            v_ops_body = v_ops.json()
            assert v_ops_body["total_active"] == 3
            assert set(v_ops_body["by_platform"].keys()) == {"cellphones", "shopee", "tiki"}

            # 2) GET /api/v1/compare/live suppresses bridge_vouchers & unapproved vault_voucher_count
            cmp_res = client.get("/api/v1/compare/live?q=Sony&platforms=cellphones,shopee,tiki")
            assert cmp_res.status_code == 200
            cmp_body = cmp_res.json()
            assert cmp_body["bridge_vouchers"] == []
            cmp_sums = {s["platform"]: s for s in cmp_body["platform_summaries"]}
            assert cmp_sums["shopee"]["vault_voucher_count"] == 0
            assert cmp_sums["tiki"]["vault_voucher_count"] == 0
            assert cmp_sums["cellphones"]["vault_voucher_count"] == 1

            # 3) POST /api/v1/discover/resolve-url hides unapproved Shopee vouchers
            res_url = client.post(
                "/api/v1/discover/resolve-url",
                json={"url": "https://shopee.vn/product/277366270/12920723865"},
            )
            assert res_url.status_code == 200
            assert res_url.json()["matched_vouchers"] == []

            # 4) POST /api/v1/affiliate/broadcast-preview hides unapproved Shopee/Tiki vouchers
            bcast = client.post(
                "/api/v1/affiliate/broadcast-preview",
                headers=headers,
                json={"platform": "ALL", "deal_limit": 0, "voucher_limit": 6},
            )
            assert bcast.status_code == 200
            bcast_html = bcast.json()["html_caption"]
            assert "CPS200K" in bcast_html
            assert "SHP150K" not in bcast_html
            assert "TIKI100K" not in bcast_html

            # 5) Telegram /ma & /tim respect approved platforms
            async def _check_tg() -> tuple[str, str, str, str]:
                settings = get_settings()
                async with client.app.state.session_factory() as s:
                    ma_shp = await handle_telegram_bot_text("/ma shopee", s, settings)
                    ma_all = await handle_telegram_bot_text("/ma", s, settings)
                    ma_rich_shp, _, _, _ = await handle_telegram_bot_rich("/ma shopee", s, settings)
                    tim_sony = await handle_telegram_bot_text("/tim sony", s, settings)
                    return ma_shp, ma_all, ma_rich_shp, tim_sony

            ma_shp, ma_all, ma_rich_shp, tim_sony = asyncio.run(_check_tg())
            assert "chưa mở chương trình đối tác chính thức" in ma_shp
            assert "SHP150K" not in ma_shp
            assert "chưa mở chương trình đối tác chính thức" in ma_rich_shp
            assert "SHP150K" not in ma_rich_shp
            assert "CPS200K" in ma_all
            assert "SHP150K" not in ma_all
            assert "TIKI100K" not in ma_all
            assert "TIKI100K" not in tim_sony

            # 6) Unlock via SHOPEE_AFF_APP_ID + SHOPEE_AFF_SECRET -> Shopee auto-reappears
            monkeypatch.setenv("SHOPEE_AFF_APP_ID", "shp-app")
            monkeypatch.setenv("SHOPEE_AFF_SECRET", "shp-sec")
            get_settings.cache_clear()
            v_direct = client.get("/api/v1/vouchers").json()
            assert v_direct["by_platform"].get("shopee") == 1
            assert "tiki" not in v_direct["by_platform"]
            cmp_direct = client.get("/api/v1/compare/live?q=Sony&platforms=cellphones,shopee,tiki").json()
            assert any(v["code"] == "SHP150K" for v in cmp_direct["bridge_vouchers"])

            # 7) Clear direct config and approve via AffiliateCampaign -> Shopee auto-reappears again
            monkeypatch.setenv("SHOPEE_AFF_APP_ID", "")
            monkeypatch.setenv("SHOPEE_AFF_SECRET", "")
            get_settings.cache_clear()

            async def _approve_shopee_campaign() -> None:
                async with client.app.state.session_factory() as s:
                    s.add(
                        AffiliateCampaign(
                            campaign_id="shopee-at-approved",
                            merchant="shopee",
                            platform="shopee",
                            name="Shopee",
                            domain="https://shopee.vn/",
                            approval="successful",
                        )
                    )
                    await s.commit()

            asyncio.run(_approve_shopee_campaign())

            v_after = client.get("/api/v1/vouchers").json()
            assert v_after["by_platform"].get("shopee") == 1
            assert any(it["coupon_code"] == "SHP150K" for it in v_after["items"])
            cmp_after = client.get("/api/v1/compare/live?q=Sony&platforms=cellphones,shopee,tiki").json()
            assert any(v["code"] == "SHP150K" for v in cmp_after["bridge_vouchers"])
            res_after = client.post(
                "/api/v1/discover/resolve-url",
                json={"url": "https://shopee.vn/product/277366270/12920723865"},
            ).json()
            assert any(v["code"] == "SHP150K" for v in res_after["matched_vouchers"])
    finally:
        get_settings.cache_clear()


def test_p0_2_telegram_pasted_url_gates_unapproved_vouchers(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("ACCESSTRADE_PUB_ID", "5072843838151560533")
    monkeypatch.setenv("ACCESSTRADE_API_KEY", "")
    monkeypatch.setenv("SHOPEE_AFF_APP_ID", "")
    monkeypatch.setenv("SHOPEE_AFF_SECRET", "")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://dealtruth.vn")
    get_settings.cache_clear()
    routes.click_deduplicator.reset()

    shopee_url = "https://shopee.vn/Loa-JBL-Go-4-i.88201679.25912345678"
    headers = {"Authorization": "Bearer secret-test-token"}

    try:
        with _make_client(tmp_path, "p0_2_tg_paste.db") as client:
            async def _seed_shopee_voucher() -> None:
                future = (datetime.now(UTC) + timedelta(days=10)).date().isoformat()
                now_utc = datetime.now(UTC)
                async with client.app.state.session_factory() as s:
                    s.add(
                        VoucherOffer(
                            external_id="p02-paste-shp-150k",
                            source="accesstrade",
                            platform="shopee",
                            scope="platform_public",
                            shop_name="Shopee",
                            shop_name_norm="shopee",
                            coupon_code="SHP150K",
                            title="Giảm 150.000đ toàn sàn",
                            discount_type="fixed_vnd",
                            discount_value=150_000.0,
                            max_discount_vnd=150_000,
                            min_spend_vnd=0,
                            category_hint="all",
                            link="https://shopee.vn",
                            aff_link="https://go.isclix.com/deep_link/5072843838151560533?url=https%3A%2F%2Fshopee.vn",
                            end_time=future,
                            active=True,
                            synced_at=now_utc,
                        )
                    )
                    await s.commit()

            asyncio.run(_seed_shopee_voucher())

            # 1) Unapproved Shopee pasted to public Telegram handlers must NOT leak SHP150K or "Lưu mã"
            async def _invoke_tg() -> tuple[str, str, dict | None]:
                settings = get_settings()
                async with client.app.state.session_factory() as s:
                    txt_reply = await handle_telegram_bot_text(
                        f"Xem giúp mình {shopee_url}", s, settings
                    )
                    rich_caption, _, _, rich_markup = await handle_telegram_bot_rich(
                        shopee_url, s, settings
                    )
                    return txt_reply, rich_caption, rich_markup

            txt_unapp, rich_unapp, markup_unapp = asyncio.run(_invoke_tg())
            assert "https://dealtruth.vn/go/" in txt_unapp
            assert "SHP150K" not in txt_unapp
            assert "Mã giảm giá gợi ý" not in txt_unapp
            assert "SHP150K" not in rich_unapp
            assert "Mã gợi ý" not in rich_unapp
            flat_unapp_btns = (
                [btn for row in markup_unapp.get("inline_keyboard", []) for btn in row]
                if markup_unapp
                else []
            )
            assert not any("Lưu mã" in btn.get("text", "") for btn in flat_unapp_btns)

            # Authenticated ops endpoint keeps unapproved voucher matching for internal preview
            ops_conv = client.post(
                "/api/v1/affiliate/convert",
                headers=headers,
                json={"url": shopee_url, "create_short_link": False},
            )
            assert ops_conv.status_code == 200
            assert any(v["code"] == "SHP150K" for v in ops_conv.json()["matched_vouchers"])

            # 2) Approving Shopee re-enables voucher codes and "Lưu mã" inline buttons in Telegram handlers
            async def _approve_shopee() -> None:
                async with client.app.state.session_factory() as s:
                    s.add(
                        AffiliateCampaign(
                            campaign_id="shopee-at-approved",
                            merchant="shopee",
                            platform="shopee",
                            name="Shopee",
                            domain="https://shopee.vn/",
                            approval="successful",
                        )
                    )
                    await s.commit()

            asyncio.run(_approve_shopee())

            txt_app, rich_app, markup_app = asyncio.run(_invoke_tg())
            assert "SHP150K" in txt_app
            assert "SHP150K" in rich_app
            flat_app_btns = (
                [btn for row in markup_app.get("inline_keyboard", []) for btn in row]
                if markup_app
                else []
            )
            assert any("Lưu mã" in btn.get("text", "") for btn in flat_app_btns)
    finally:
        get_settings.cache_clear()


def test_p0_4_has_major_marketplace_approved_excludes_tiktok_web_only(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("SHOPEE_AFF_APP_ID", "")
    monkeypatch.setenv("SHOPEE_AFF_SECRET", "")
    get_settings.cache_clear()
    headers = {"Authorization": "Bearer secret-test-token"}

    try:
        with _make_client(tmp_path, "p0_4_viability.db") as client:
            async def _seed_campaigns() -> None:
                async with client.app.state.session_factory() as s:
                    s.add_all(
                        [
                            AffiliateCampaign(
                                campaign_id="6259155740535091857",
                                merchant="cellphones_cps",
                                platform="cellphones",
                                name="CellphoneS",
                                domain="https://cellphones.com.vn/",
                                approval="successful",
                            ),
                            AffiliateCampaign(
                                campaign_id="6648523843406889655",
                                merchant="tiktok_cps",
                                platform="tiktok_shop",
                                name="TIKTOK SHOP CPS",
                                domain="https://www.tiktok.com/",
                                approval="successful",
                            ),
                        ]
                    )
                    await s.commit()

            asyncio.run(_seed_campaigns())

            resp1 = client.get("/api/v1/research/affiliate-viability", headers=headers)
            assert resp1.status_code == 200
            audit1 = resp1.json()["live_audit"]
            assert audit1["has_major_marketplace_approved"] is False
            assert audit1["cellphones_cps_approved"] is True
            assert audit1["tiktok_web_only_approved"] is True
            assert audit1["tiktok_native_cart_ready"] is False
            assert audit1["shopee_direct_approved"] is False

            async def _approve_shopee() -> None:
                async with client.app.state.session_factory() as s:
                    s.add(
                        AffiliateCampaign(
                            campaign_id="shopee-at-approved",
                            merchant="shopee",
                            platform="shopee",
                            name="Shopee",
                            domain="https://shopee.vn/",
                            approval="successful",
                        )
                    )
                    await s.commit()

            asyncio.run(_approve_shopee())

            resp2 = client.get("/api/v1/research/affiliate-viability", headers=headers)
            assert resp2.status_code == 200
            audit2 = resp2.json()["live_audit"]
            assert audit2["has_major_marketplace_approved"] is True
            assert audit2["shopee_direct_approved"] is True
    finally:
        get_settings.cache_clear()


def test_p0_2_golden_hour_broadcast_job_gates_unapproved_vouchers(
    tmp_path, monkeypatch
) -> None:
    from dealtruth.worker import scheduler as sched_mod

    monkeypatch.setenv("TELEGRAM_AUTO_BROADCAST", "true")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:fake-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "@dealtruth_test")
    monkeypatch.setenv("SHOPEE_AFF_APP_ID", "")
    monkeypatch.setenv("SHOPEE_AFF_SECRET", "")
    get_settings.cache_clear()

    sent_calls: list[dict] = []

    async def fake_send_telegram_photo(
        bot_token: str,
        chat_id: str,
        photo_bytes: bytes,
        caption: str = "",
        *,
        parse_mode: str | None = "HTML",
        reply_markup: dict | None = None,
        client=None,
    ) -> bool:
        sent_calls.append(
            {
                "bot_token": bot_token,
                "chat_id": chat_id,
                "photo_len": len(photo_bytes),
                "caption": caption,
                "reply_markup": reply_markup,
            }
        )
        return True

    monkeypatch.setattr(sched_mod, "send_telegram_photo", fake_send_telegram_photo)

    try:
        with _make_client(tmp_path, "p0_2_golden_hour.db") as client:
            sf = client.app.state.session_factory
            future = (datetime.now(UTC) + timedelta(days=10)).date().isoformat()
            now_utc = datetime.now(UTC)

            async def _seed_unapproved_only() -> None:
                async with sf() as s:
                    s.add_all(
                        [
                            VoucherOffer(
                                external_id="gh-shp-150k",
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
                                synced_at=now_utc,
                            ),
                            VoucherOffer(
                                external_id="gh-tiki-100k",
                                source="accesstrade",
                                platform="tiki",
                                scope="shop_public",
                                shop_name="Tiki Trading",
                                shop_name_norm="tiki trading",
                                coupon_code="TIKI100K",
                                title="[Tiki Trading] Giảm 100.000đ",
                                discount_type="fixed_vnd",
                                discount_value=100_000.0,
                                max_discount_vnd=100_000,
                                min_spend_vnd=500_000,
                                category_hint="tech_appliance",
                                link="https://tiki.vn",
                                aff_link="",
                                end_time=future,
                                active=True,
                                synced_at=now_utc,
                            ),
                        ]
                    )
                    await s.commit()

            asyncio.run(_seed_unapproved_only())
            asyncio.run(sched_mod._golden_hour_broadcast_job(sf))
            assert sent_calls == []

            async def _approve_cellphones_only() -> None:
                async with sf() as s:
                    s.add(
                        AffiliateCampaign(
                            campaign_id="6259155740535091857",
                            merchant="cellphones_cps",
                            platform="cellphones",
                            name="CellphoneS",
                            domain="https://cellphones.com.vn/",
                            approval="successful",
                        )
                    )
                    s.add(
                        VoucherOffer(
                            external_id="gh-cps-200k",
                            source="accesstrade",
                            platform="cellphones",
                            scope="platform_public",
                            shop_name="CellphoneS",
                            shop_name_norm="cellphones",
                            coupon_code="CPS200K",
                            title="[CellphoneS] Giảm 200.000đ",
                            discount_type="fixed_vnd",
                            discount_value=200_000.0,
                            max_discount_vnd=200_000,
                            min_spend_vnd=1_000_000,
                            category_hint="tech_appliance",
                            link="https://cellphones.com.vn",
                            aff_link="",
                            end_time=future,
                            active=True,
                            synced_at=now_utc,
                        )
                    )
                    await s.commit()

            asyncio.run(_approve_cellphones_only())
            asyncio.run(sched_mod._golden_hour_broadcast_job(sf))
            assert len(sent_calls) == 1
            caption = sent_calls[0]["caption"]
            assert "CPS200K" in caption
            assert "SHP150K" not in caption
            assert "TIKI100K" not in caption
    finally:
        get_settings.cache_clear()


def test_p0_3_ops_and_research_endpoints_require_bearer_token(tmp_path) -> None:
    protected_routes = (
        "/api/v1/affiliate/summary",
        "/api/v1/alerts/digest-preview",
        "/api/v1/research/benchmark",
        "/api/v1/research/affiliate-viability",
    )
    valid_headers = {"Authorization": "Bearer secret-test-token"}
    invalid_headers = {"Authorization": "Bearer wrong-token"}

    with _make_client(tmp_path, "p0_3_auth.db") as client:
        for path in protected_routes:
            assert client.get(path).status_code == 401, f"Expected 401 without auth for {path}"
            assert client.get(path, headers=invalid_headers).status_code == 401, (
                f"Expected 401 with bad token for {path}"
            )
            ok_resp = client.get(path, headers=valid_headers)
            assert ok_resp.status_code == 200, f"Expected 200 with valid token for {path}"
            if path == "/api/v1/research/benchmark":
                cc = ok_resp.headers.get("cache-control", "").lower()
                assert "private" in cc and "no-store" in cc
                assert "public" not in cc


def test_p0_5_seed_demo_blocked_in_production(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("ALLOW_DEMO_SEED", raising=False)
    get_settings.cache_clear()

    try:
        app = create_app(
            database_url=f"sqlite+aiosqlite:///{tmp_path / 'p0_5_prod.db'}",
            ext_ingest_token="prod-strong-secret-2026",
        )
        with TestClient(app) as client:
            resp = client.post(
                "/api/v1/research/seed-demo",
                headers={"Authorization": "Bearer prod-strong-secret-2026"},
            )
            assert resp.status_code == 403
            assert "75/2025/QH15" in resp.json()["detail"]
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


def test_p0_7_default_ingest_token_rejected_in_production_startup(
    tmp_path, monkeypatch
) -> None:
    try:
        monkeypatch.setenv("APP_ENV", "production")
        for bad_token, db_name in (
            ("dev-local-ingest-token", "p0_7_default.db"),
            ("short-tok", "p0_7_short.db"),
            ("", "p0_7_empty.db"),
        ):
            monkeypatch.setenv("EXT_INGEST_TOKEN", bad_token)
            get_settings.cache_clear()
            with pytest.raises(RuntimeError, match="EXT_INGEST_TOKEN"):
                create_app(database_url=f"sqlite+aiosqlite:///{tmp_path / db_name}")

        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("EXT_INGEST_TOKEN", "dev-local-ingest-token")
        get_settings.cache_clear()
        dev_app = create_app(database_url=f"sqlite+aiosqlite:///{tmp_path / 'p0_7_dev.db'}")
        assert dev_app is not None
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


def test_p0_7_contracts_reject_vietnam_pii_metadata_keys() -> None:
    now_utc = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
    base_kwargs = dict(
        schema_version="1.0",
        event_id="e" * 64,
        observed_at=now_utc,
        platform=Platform.TIKI,
        platform_item_id="276118815",
        platform_sku_id="276118816",
        title="Tai nghe Sony WH-1000XM5",
        url="https://tiki.vn/tai-nghe-sony-p276118815.html",
        selling_price_vnd=5_490_000,
        original_price_vnd=6_990_000,
        source_type=SourceType.EXTENSION_CAPTURE,
        source_confidence=0.85,
        extractor_version="extension_v1",
    )
    ok_contract = CrawlSnapshotContract(**base_kwargs, raw_metadata={"shop_id": "1"})
    assert ok_contract.raw_metadata == {"shop_id": "1"}

    for key in ("email", "phone", "cccd", "chat_id", "zalo_id", "bank_account"):
        with pytest.raises(ValidationError):
            CrawlSnapshotContract(**base_kwargs, raw_metadata={key: "sensitive"})
        with pytest.raises(ValidationError):
            CrawlSnapshotContract(
                **base_kwargs,
                raw_metadata={"nested": {key.upper(): "sensitive"}},
            )


def test_p0_7_policy_page_includes_2025_vn_law_disclosures(tmp_path) -> None:
    with _make_client(tmp_path, "p0_7_policy.db") as client:
        resp = client.get("/chinh-sach")
        assert resp.status_code == 200
        body = resp.text
        assert "122/2025/QH15" in body
        assert "91/2025/QH15" in body
        assert "75/2025/QH15" in body
        assert "Điều 20" in body
        assert "xuyên biên giới" in body.lower()
        assert "nội bộ" in body.lower() and "không phát hành công khai" in body.lower()


def test_p0_6_telegram_start_watch_deep_link_replies_with_sku_audit(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("ACCESSTRADE_PUB_ID", "5072843838151560533")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://dealtruth.vn")
    get_settings.cache_clear()
    settings_with_public_url = get_settings()

    try:
        with _make_client(tmp_path, "p0_6_watch_tg.db") as client:
            async def _seed_and_invoke() -> tuple[int, str, str, str, str, list[AffiliateClick]]:
                now_utc = datetime.now(UTC)
                async with client.app.state.session_factory() as session:
                    session.add(
                        AffiliateCampaign(
                            campaign_id="6259155740535091857",
                            merchant="cellphones_cps",
                            platform="cellphones",
                            name="CellphoneS",
                            domain="https://cellphones.com.vn/",
                            approval="successful",
                        )
                    )
                    listing = TrackedListing(
                        platform="cellphones",
                        platform_item_id="cps-airpods-4",
                        url="https://cellphones.com.vn/tai-nghe-khong-day-apple-airpods-4.html",
                        title="Apple AirPods 4 Chính Hãng VN/A",
                        shop_name="CellphoneS",
                        is_official_mall=True,
                    )
                    session.add(listing)
                    await session.flush()

                    sku = TrackedSku(
                        listing_id=listing.id,
                        platform_sku_id="default",
                        sku_name="Trắng",
                        watch_active=True,
                    )
                    session.add(sku)
                    await session.flush()

                    session.add(
                        PriceInterval(
                            sku_id=sku.id,
                            valid_from=now_utc - timedelta(days=12),
                            valid_to=now_utc - timedelta(days=2),
                            last_confirmed_at=now_utc - timedelta(days=2),
                            original_price_vnd=3_690_000,
                            selling_price_vnd=3_490_000,
                            effective_public_price_vnd=3_490_000,
                            conditional_promo_price_vnd=3_490_000,
                            unit_effective_price_vnd=3_490_000,
                        )
                    )
                    session.add(
                        PriceInterval(
                            sku_id=sku.id,
                            valid_from=now_utc - timedelta(hours=1),
                            valid_to=now_utc,
                            last_confirmed_at=now_utc,
                            original_price_vnd=3_690_000,
                            selling_price_vnd=3_290_000,
                            effective_public_price_vnd=3_190_000,
                            conditional_promo_price_vnd=3_090_000,
                            unit_effective_price_vnd=3_190_000,
                        )
                    )
                    await session.commit()

                    reply = await handle_telegram_bot_text(
                        f"/start watch_{sku.id}", session, settings_with_public_url
                    )
                    rich_reply, _, _, _ = await handle_telegram_bot_rich(
                        f"/start watch_{sku.id}", session, settings_with_public_url
                    )
                    missing_reply = await handle_telegram_bot_text(
                        "/start watch_999999", session, settings_with_public_url
                    )
                    plain_start = await handle_telegram_bot_text(
                        "/start", session, settings_with_public_url
                    )
                    clicks = list((await session.scalars(select(AffiliateClick))).all())
                    return sku.id, reply, rich_reply, missing_reply, plain_start, clicks

            sku_id, reply, rich_reply, missing_reply, plain_start, clicks = asyncio.run(
                _seed_and_invoke()
            )
            assert "Apple AirPods 4 Chính Hãng VN/A" in reply
            assert "3.690.000đ" in reply
            assert "3.290.000đ" in reply
            assert "3.190.000đ" in reply
            assert re.search(r"https://dealtruth\.vn/go/[0-9a-f]{12}", reply), reply
            assert "go.isclix.com" not in reply
            assert "@affconsole" in reply
            assert rich_reply == reply

            watch_clicks = [
                c
                for c in clicks
                if c.source_channel == "telegram_bot"
                and c.experiment_group == "exp_web_to_tg_watch"
            ]
            assert len(watch_clicks) == 1
            assert "go.isclix.com/deep_link/5072843838151560533/6259155740535091857" in watch_clicks[0].affiliate_url
            assert str(sku_id)

            assert "999999" in missing_reply
            assert "/congnghe" in missing_reply
            assert "/congnghe" in plain_start
    finally:
        get_settings.cache_clear()


def test_p0_5_and_p0_6_frontend_source_guards() -> None:
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[2]
    preview_app = (
        repo_root / "apps" / "web" / "src" / "preview" / "PreviewApp.tsx"
    ).read_text(encoding="utf-8")
    drawer = (
        repo_root / "apps" / "web" / "src" / "preview" / "PreviewDetailDrawer.tsx"
    ).read_text(encoding="utf-8")

    assert re.search(
        r"import\.meta\.env\.DEV\s*&&\s*initialParams\?\.get\([\"']sim[\"']\)\s*===\s*[\"']1[\"']",
        preview_app,
    ), "PreviewApp.tsx must gate ?sim=1 behind import.meta.env.DEV"
    for forbidden in (
        "dealtruth_watch_alerts",
        "loadSavedAlerts",
        "handleToggleAlert",
        "onToggleAlert",
        "/^https?:\\/\\//i.test(rawOutUrl)",
        "/^https?:\\/\\//i.test(s.search_url)",
    ):
        assert forbidden not in preview_app, f"Unexpected {forbidden!r} in PreviewApp.tsx"
    assert "href={p.affiliate_url || p.url}" in preview_app
    assert "href={it.affiliate_url || it.url}" in preview_app

    assert "t.me/affconsole_bot?start=watch_" in drawer
    assert "item.affiliate_url || item.url" in drawer
    assert "cheapestQuote.affiliate_url || cheapestQuote.url" in drawer
    assert "q.affiliate_url || q.url" in drawer
    assert "onToggleAlert" not in drawer
    assert "alertEnabled" not in drawer


def test_p0_8_opp04_peer_catalog_shares_canonical_slugs_without_breaking_primary_tuple(
    tmp_path, monkeypatch
) -> None:
    from dealtruth.adapters.base import AdapterFetchResult, AdapterSkuPayload, FetchStatus
    from dealtruth.adapters.discovery import parse_product_url
    from dealtruth.engine.models import PriceObservation
    from dealtruth.opp04_05 import (
        OPP04_PEER_RETAIL_CATALOG,
        OPP04_VERIFIED_TECH_CATALOG,
    )

    assert len(OPP04_VERIFIED_TECH_CATALOG) == 8
    assert 8 <= len(OPP04_PEER_RETAIL_CATALOG) <= 12

    primary_by_slug = {item["slug"]: item for item in OPP04_VERIFIED_TECH_CATALOG}
    peer_slugs: set[str] = set()
    peer_platforms: set[Platform] = set()

    for peer in OPP04_PEER_RETAIL_CATALOG:
        slug = peer["slug"]
        assert slug in primary_by_slug, f"Unknown canonical slug in peer catalog: {slug!r}"
        peer_slugs.add(slug)
        primary = primary_by_slug[slug]
        for field in ("brand", "model_code", "category", "standard_unit"):
            assert peer[field] == primary[field], f"{slug} field {field} mismatch"

        parsed = parse_product_url(peer["url"])
        assert parsed.platform in (Platform.FPTSHOP, Platform.TGDD)
        assert parsed.poll_mode == "worker_24x7"
        peer_platforms.add(parsed.platform)

    assert not any(
        p["slug"] == "apple-macbook-air-m3-13-2024" and "16gb" in p["url"].lower()
        for p in OPP04_PEER_RETAIL_CATALOG
    ), "MacBook Air M3 8GB/256GB must not pair with a 16GB/256GB peer listing"
    assert peer_slugs <= set(primary_by_slug.keys())
    assert len(peer_slugs) >= 7
    assert Platform.FPTSHOP in peer_platforms

    async def fake_fetch(platform: Platform, item_id: str, url: str, tiki_client=None, retail_client=None):
        is_peer = platform in (Platform.FPTSHOP, Platform.TGDD)
        sell_vnd = 6_490_000 if is_peer else 5_990_000
        shop_name = (
            "FPT Shop"
            if platform == Platform.FPTSHOP
            else ("Thế Giới Di Động" if platform == Platform.TGDD else "CellphoneS")
        )
        return AdapterFetchResult(
            status=FetchStatus.OK,
            skus=[
                AdapterSkuPayload(
                    platform=platform,
                    platform_item_id=item_id,
                    platform_sku_id="default",
                    sku_name="Chính hãng",
                    title=f"{shop_name} {item_id}",
                    shop_id=platform.value,
                    shop_name=shop_name,
                    is_official_mall=True,
                    url=url,
                    observation=PriceObservation(
                        valid_from=datetime(2026, 12, 12, 1, 0, tzinfo=UTC),
                        original_price_vnd=7_990_000,
                        selling_price_vnd=sell_vnd,
                        source_type=SourceType.WORKER_HTML,
                    ),
                )
            ],
        )

    monkeypatch.setattr(routes, "_fetch_platform_product", fake_fetch)
    headers = {"Authorization": "Bearer secret-test-token"}

    with _make_client(tmp_path, "p0_8_peers.db") as client:
        # include_peers=false preserves 8-item primary seeding
        only_primary = client.post(
            "/api/v1/affiliate/seed-opp04-tech?include_peers=false",
            headers=headers,
        )
        assert only_primary.status_code == 200
        assert only_primary.json()["attempted"] == 8
        assert only_primary.json()["saved"] == 8

        # Default include_peers=True seeds CellphoneS + FPTShop/TGDĐ peers under shared canonical_product_id
        with_peers = client.post("/api/v1/affiliate/seed-opp04-tech", headers=headers)
        assert with_peers.status_code == 200
        body = with_peers.json()
        expected_total = len(OPP04_VERIFIED_TECH_CATALOG) + len(OPP04_PEER_RETAIL_CATALOG)
        assert body["attempted"] == expected_total
        assert body["saved"] == expected_total

        wl = client.get("/api/v1/watchlist").json()
        cps_items = [it for it in wl if it["platform"] == "cellphones"]
        assert len(cps_items) == 8
        assert sum(1 for it in cps_items if it["peer_count"] >= 1) >= 7


def test_p0_8_phase_b_link_rewriter_swaps_all_13_links_and_rejects_temp_domains(
    tmp_path,
) -> None:
    import json
    from pathlib import Path

    from scripts.rewrite_phase_b_links import (
        build_link_map_from_export,
        rewrite_deal_pack_links,
    )
    from scripts.rewrite_phase_b_links import (
        main as rewriter_main,
    )

    sample_md = "Xem deal: https://shorten.asia/WfXaNUXn"
    sample_map = {"https://shorten.asia/WfXaNUXn": "/go/ZWtOMU9zj"}

    for bad_base in (
        "",
        "   ",
        "https://foo.trycloudflare.com",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "dealtruth.vn",
    ):
        with pytest.raises(ValueError):
            rewrite_deal_pack_links(sample_md, sample_map, bad_base)
        assert rewriter_main(["--base-url", bad_base, "--dry-run"]) == 2

    repo_root = Path(__file__).resolve().parents[2]
    pack_path = repo_root / "exports" / "phase_b" / "task6a_telegram_deal_pack.md"
    links_path = repo_root / "exports" / "phase_b" / "exp_tg_tech_d14_links.json"
    raw_md = pack_path.read_text(encoding="utf-8")
    export_data = json.loads(links_path.read_text(encoding="utf-8"))

    link_map = build_link_map_from_export(export_data)
    rendered, replaced = rewrite_deal_pack_links(raw_md, link_map, "https://dealtruth.vn/")
    assert replaced == 13
    assert re.findall(r"https?://(?:shorten\.asia|go\.isclix\.com)[^\s)>\"]+", rendered) == []
    assert "https://dealtruth.vn/go/ZWtOMU9zj" in rendered
    assert "https://dealtruth.vn/go/k2I3o5xZh" in rendered
    assert "https://dealtruth.vn/go/eScAWMWLw" in rendered
    assert "https://dealtruth.vn/go/SbkBNTtFp" in rendered
    assert "https://dealtruth.vn/go/E46ACokzt" in rendered
    assert "//go/" not in rendered.replace("https://dealtruth.vn/go/", "")

    rendered_again, replaced_again = rewrite_deal_pack_links(rendered, link_map, "https://dealtruth.vn")
    assert replaced_again == 0
    assert rendered_again == rendered

    out_file = tmp_path / "tracked_pack.md"
    assert (
        rewriter_main(
            [
                "--base-url",
                "https://dealtruth.vn",
                "--input",
                str(pack_path),
                "--links-json",
                str(links_path),
                "--output",
                str(out_file),
                "--dry-run",
            ]
        )
        == 0
    )
    assert not out_file.exists()

    assert (
        rewriter_main(
            [
                "--base-url",
                "https://dealtruth.vn",
                "--input",
                str(pack_path),
                "--links-json",
                str(links_path),
                "--output",
                str(out_file),
            ]
        )
        == 0
    )
    assert out_file.read_text(encoding="utf-8") == rendered
