"""Integration tests for DealTruth VN Pre-Revenue P0 Hygiene (P0-1 through P0-8)."""

import asyncio
import re
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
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
)
from dealtruth.engine.models import Platform
from dealtruth.notifier.telegram import handle_telegram_bot_text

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
