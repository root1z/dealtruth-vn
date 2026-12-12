"""Integration tests for shortlink URL resolution, watchlist matching, live lookup, and SSRF safety."""

import asyncio
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from dealtruth.adapters import accesstrade as at_mod
from dealtruth.adapters import affiliate as aff_mod
from dealtruth.adapters import shopee_graphql as shopee_gql
from dealtruth.adapters.base import AdapterFetchResult, AdapterSkuPayload, FetchStatus
from dealtruth.api import routes
from dealtruth.api.app import create_app
from dealtruth.config import get_settings
from dealtruth.db.schema import AffiliateCampaign
from dealtruth.engine.models import Platform, PriceObservation, SourceType


def _make_client(tmp_path) -> TestClient:
    db_file = tmp_path / "test_url_resolution.db"
    app = create_app(
        database_url=f"sqlite+aiosqlite:///{db_file}",
        ext_ingest_token="secret-test-token",
    )
    return TestClient(app)


def test_resolve_url_expands_shopee_shortlink_id_only_and_returns_vault_vouchers(
    tmp_path, monkeypatch
) -> None:
    resolved_target = (
        "https://shopee.vn/product/277366270/12920723865"
        "?d_id=1157d&uls_trackid=57bg7kap01i6&utm_content=2rHgdAuqWrzPz9nr8LP8W7ddJVRy"
    )

    async def fake_resolve_commerce_url(raw_url: str, client=None) -> str:
        clean = raw_url.strip()
        if clean in ("https://vn.shp.ee/ZVrFCekW", "vn.shp.ee/ZVrFCekW"):
            return resolved_target
        return clean

    async def fake_datafeed_none(*args, **kwargs):
        return None

    monkeypatch.setattr(aff_mod, "resolve_commerce_url", fake_resolve_commerce_url)
    monkeypatch.setattr(routes, "resolve_commerce_url", fake_resolve_commerce_url, raising=False)
    monkeypatch.setattr(
        at_mod, "fetch_accesstrade_shopee_datafeed_item", fake_datafeed_none, raising=False
    )
    monkeypatch.setattr(
        routes, "fetch_accesstrade_shopee_datafeed_item", fake_datafeed_none, raising=False
    )

    headers = {"Authorization": "Bearer secret-test-token"}
    with _make_client(tmp_path) as client:
        imp = client.post(
            "/api/v1/vouchers/import-text",
            headers=headers,
            json={
                "raw_text": "Shopee giảm 50K đơn từ 300K Mã SHP50K",
                "default_platform": "shopee",
                "default_scope": "platform_public",
                "default_category": "all",
            },
        )
        assert imp.status_code == 200

        async def _approve_shopee() -> None:
            async with client.app.state.session_factory() as s:
                s.add(
                    AffiliateCampaign(
                        campaign_id="url-res-shopee",
                        merchant="shopee",
                        platform="shopee",
                        name="Shopee",
                        domain="https://shopee.vn",
                        approval="successful",
                    )
                )
                await s.commit()

        asyncio.run(_approve_shopee())

        for raw_in in ("https://vn.shp.ee/ZVrFCekW", "vn.shp.ee/ZVrFCekW"):
            resp = client.post("/api/v1/discover/resolve-url", json={"url": raw_in})
            assert resp.status_code == 200
            data = resp.json()
            assert data["platform"] == "shopee"
            assert data["shop_id"] == "277366270"
            assert data["item_id"] == "12920723865"
            assert data["platform_item_id"] == "277366270.12920723865"
            assert data["clean_url"] == "https://shopee.vn/product/277366270/12920723865"
            assert data["resolution_status"] == "resolved_id_only"
            assert data["title"] == ""
            assert data["suggested_query"] == ""
            assert len(data["matched_vouchers"]) >= 1
            assert any(v["code"] == "SHP50K" for v in data["matched_vouchers"])


def test_resolve_url_matches_existing_watchlist_sku_from_shortlink(tmp_path, monkeypatch) -> None:
    resolved_target = "https://shopee.vn/product/277366270/12920723865?d_id=1157d&uls_trackid=abc"

    async def fake_resolve_commerce_url(raw_url: str, client=None) -> str:
        if "vn.shp.ee/ZVrFCekW" in raw_url:
            return resolved_target
        return raw_url

    monkeypatch.setattr(aff_mod, "resolve_commerce_url", fake_resolve_commerce_url)
    monkeypatch.setattr(routes, "resolve_commerce_url", fake_resolve_commerce_url, raising=False)

    headers = {"Authorization": "Bearer secret-test-token"}
    with _make_client(tmp_path) as client:
        seed = client.post(
            "/api/v1/ingest/snapshot",
            headers=headers,
            json={
                "platform": "shopee",
                "platform_item_id": "277366270.12920723865",
                "platform_sku_id": "sku-xm5-black",
                "title": "Tai nghe Sony WH-1000XM5",
                "url": "https://shopee.vn/product/277366270/12920723865",
                "shop_name": "Sony Official",
                "is_official_mall": True,
                "original_price_vnd": 7_990_000,
                "selling_price_vnd": 5_490_000,
                "observed_at": datetime.now(UTC).isoformat(),
            },
        )
        assert seed.status_code == 200
        seeded_sku_id = seed.json()["sku_id"]

        resp = client.post(
            "/api/v1/discover/resolve-url",
            json={"url": "https://vn.shp.ee/ZVrFCekW"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["resolution_status"] == "matched_watchlist"
        assert data["matched_sku_id"] == seeded_sku_id
        assert data["title"] == "Tai nghe Sony WH-1000XM5"
        assert data["shop_name"] == "Sony Official"
        assert data["selling_price_vnd"] == 5_490_000
        assert data["suggested_query"] == "Tai nghe Sony WH-1000XM5"


def test_resolve_url_fetches_live_worker_product_and_official_shopee_graphql(
    tmp_path, monkeypatch
) -> None:
    async def fake_resolve_commerce_url(raw_url: str, client=None) -> str:
        clean = raw_url.strip()
        if clean == "https://ti.ki/shortxm5":
            return "https://tiki.vn/tai-nghe-sony-wh-1000xm5-p991122.html?utm_source=zalo"
        if clean == "https://vn.shp.ee/ZVrFCekW":
            return "https://shopee.vn/product/277366270/12920723865?uls_trackid=57bg"
        return clean

    async def fake_fetch_platform_product(plat: Platform, item_id: str, url: str) -> AdapterFetchResult:
        assert plat == Platform.TIKI
        assert item_id == "991122"
        return AdapterFetchResult(
            status=FetchStatus.OK,
            skus=[
                AdapterSkuPayload(
                    platform=Platform.TIKI,
                    platform_item_id="991122",
                    platform_sku_id="991122",
                    title="Tai nghe Sony WH-1000XM5",
                    shop_name="Tiki Trading",
                    is_official_mall=True,
                    url="https://tiki.vn/tai-nghe-sony-wh-1000xm5-p991122.html",
                    thumbnail_url="https://salt.tikicdn.com/xm5.jpg",
                    observation=PriceObservation(
                        valid_from=datetime.now(UTC),
                        original_price_vnd=7_990_000,
                        selling_price_vnd=5_790_000,
                        source_type=SourceType.WORKER_API,
                    ),
                )
            ],
        )

    async def fake_shopee_gql_offer(app_id: str, secret: str, platform_item_id: str, client=None):
        assert app_id == "shp-app-id"
        assert secret == "shp-app-secret"
        assert platform_item_id == "277366270.12920723865"
        return {
            "item_id": "12920723865",
            "shop_id": "277366270",
            "product_name": "Bàn phím cơ không dây Keychron K2",
            "shop_name": "Keychron Official",
            "price_min_vnd": 1_890_000,
            "image_url": "https://cf.shopee.vn/file/k2.jpg",
            "product_link": "https://shopee.vn/product/277366270/12920723865",
            "offer_link": "https://s.shopee.vn/affk2",
        }

    monkeypatch.setattr(aff_mod, "resolve_commerce_url", fake_resolve_commerce_url)
    monkeypatch.setattr(routes, "resolve_commerce_url", fake_resolve_commerce_url, raising=False)
    monkeypatch.setattr(routes, "_fetch_platform_product", fake_fetch_platform_product)
    monkeypatch.setattr(
        shopee_gql, "fetch_shopee_offer_by_item", fake_shopee_gql_offer, raising=False
    )
    monkeypatch.setattr(
        routes, "fetch_shopee_offer_by_item", fake_shopee_gql_offer, raising=False
    )

    with _make_client(tmp_path) as client:
        # Part A: Tiki shortlink expands & fetches live price
        res_tiki = client.post(
            "/api/v1/discover/resolve-url",
            json={"url": "https://ti.ki/shortxm5"},
        )
        assert res_tiki.status_code == 200
        d_tiki = res_tiki.json()
        assert d_tiki["resolution_status"] == "fetched_live"
        assert d_tiki["platform"] == "tiki"
        assert d_tiki["title"] == "Tai nghe Sony WH-1000XM5"
        assert d_tiki["selling_price_vnd"] == 5_790_000
        assert d_tiki["suggested_query"] == "Tai nghe Sony WH-1000XM5"

        # Part B: Shopee shortlink resolves via official Shopee Affiliate GraphQL when configured
        monkeypatch.setenv("SHOPEE_AFF_APP_ID", "shp-app-id")
        monkeypatch.setenv("SHOPEE_AFF_SECRET", "shp-app-secret")
        get_settings.cache_clear()
        try:
            res_shp_api = client.post(
                "/api/v1/discover/resolve-url",
                json={"url": "https://vn.shp.ee/ZVrFCekW"},
            )
            assert res_shp_api.status_code == 200
            d_shp = res_shp_api.json()
            assert d_shp["resolution_status"] == "fetched_live"
            assert d_shp["platform"] == "shopee"
            assert d_shp["title"] == "Bàn phím cơ không dây Keychron K2"
            assert d_shp["selling_price_vnd"] == 1_890_000
            assert d_shp["suggested_query"] == "Bàn phím cơ không dây Keychron K2"
        finally:
            get_settings.cache_clear()

        # Part C: Slugged Shopee URL without DB or API match falls back to resolved_slug_only
        monkeypatch.setenv("SHOPEE_AFF_APP_ID", "")
        monkeypatch.setenv("SHOPEE_AFF_SECRET", "")
        monkeypatch.setenv("ACCESSTRADE_API_KEY", "")
        get_settings.cache_clear()
        try:
            res_slug = client.post(
                "/api/v1/discover/resolve-url",
                json={"url": "https://shopee.vn/Chuot-Logitech-MX-Master-3S-i.111.222"},
            )
            assert res_slug.status_code == 200
            d_slug = res_slug.json()
            assert d_slug["resolution_status"] == "resolved_slug_only"
            assert d_slug["title"] == "Chuot Logitech MX Master 3S"
            assert d_slug["suggested_query"] == "Chuot Logitech MX Master 3S"
        finally:
            get_settings.cache_clear()


def test_resolve_url_blocks_ssrf_and_watchlist_from_url_expands_shortlink(
    tmp_path, monkeypatch
) -> None:
    async def fake_resolve_commerce_url(raw_url: str, client=None) -> str:
        clean = raw_url.strip()
        if clean == "https://vn.shp.ee/ZVrFCekW":
            return "https://shopee.vn/product/277366270/12920723865?uls_trackid=57bg"
        # Call real validator for SSRF / disallowed domain URLs
        return await real_resolve_commerce_url(raw_url, client=client)

    real_resolve_commerce_url = aff_mod.resolve_commerce_url
    monkeypatch.setattr(aff_mod, "resolve_commerce_url", fake_resolve_commerce_url)
    monkeypatch.setattr(routes, "resolve_commerce_url", fake_resolve_commerce_url, raising=False)

    headers = {"Authorization": "Bearer secret-test-token"}
    with _make_client(tmp_path) as client:
        r_loopback = client.post(
            "/api/v1/discover/resolve-url",
            json={"url": "http://127.0.0.1:8000/health"},
        )
        assert r_loopback.status_code == 400

        r_evil = client.post(
            "/api/v1/discover/resolve-url",
            json={"url": "https://evil.example.com/p1"},
        )
        assert r_evil.status_code == 400

        r_watchlist = client.post(
            "/api/v1/watchlist/from-url",
            headers=headers,
            json={"url": "https://vn.shp.ee/ZVrFCekW", "category": "tech_appliance"},
        )
        assert r_watchlist.status_code == 200
        item = r_watchlist.json()["item"]
        assert item["platform"] == "shopee"
        assert item["url"] == "https://shopee.vn/product/277366270/12920723865"
