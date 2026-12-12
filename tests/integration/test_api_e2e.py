"""End-to-end integration tests for FastAPI app, Auth, Backfill, Watchlist, and Research Lab."""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from dealtruth.api.app import create_app


def _make_client(tmp_path) -> TestClient:
    db_file = tmp_path / "test_e2e.db"
    app = create_app(
        database_url=f"sqlite+aiosqlite:///{db_file}",
        ext_ingest_token="secret-test-token",
    )
    return TestClient(app)


def test_ingest_auth_idempotency_backfill_and_analysis(tmp_path):
    with _make_client(tmp_path) as client:
        # 1. Health check & auth verify endpoint
        h = client.get("/health")
        assert h.status_code == 200
        assert h.json()["status"] == "ok"
        assert client.get("/api/v1/auth/verify").status_code == 401
        assert client.get("/api/v1/auth/verify", headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert client.get("/api/v1/auth/verify", headers={"Authorization": "Bearer secret-test-token"}).json() == {
            "status": "ok",
            "authenticated": True,
        }

        # 2. Unauthorized ingest rejected
        unauth = client.post(
            "/api/v1/ingest/snapshot",
            json={
                "platform": "shopee",
                "platform_item_id": "item-1",
                "title": "Test Item",
                "url": "https://shopee.vn/item-1",
                "original_price_vnd": 600000,
                "selling_price_vnd": 420000,
            },
        )
        assert unauth.status_code == 401

        headers = {"Authorization": "Bearer secret-test-token"}
        now = datetime(2026, 12, 12, 0, 10, tzinfo=UTC)

        # 3. Valid ingest -> initially INSUFFICIENT_HISTORY
        r1 = client.post(
            "/api/v1/ingest/snapshot",
            headers=headers,
            json={
                "platform": "shopee",
                "platform_item_id": "item-1",
                "platform_sku_id": "sku-a",
                "sku_name": "Đen",
                "title": "Tai nghe Sony Test",
                "url": "https://shopee.vn/item-1",
                "shop_name": "Sony Official",
                "is_official_mall": True,
                "canonical_slug": "sony-test-1",
                "original_price_vnd": 650000,
                "selling_price_vnd": 420000,
                "observed_at": now.isoformat(),
            },
        )
        assert r1.status_code == 200
        data1 = r1.json()
        assert data1["analysis"]["verdict"] == "INSUFFICIENT_HISTORY"
        sku_id = data1["sku_id"]

        # 4. Backfill 35 days of normal price (500k) for Cold-Start resolution
        bf_records = [
            {
                "timestamp": (now - timedelta(days=d)).isoformat(),
                "selling_price_vnd": 500000,
                "original_price_vnd": 650000,
            }
            for d in range(35, 0, -1)
        ]
        bf_resp = client.post(
            "/api/v1/backfill/import",
            headers=headers,
            json={"sku_id": sku_id, "records": bf_records},
        )
        assert bf_resp.status_code == 200
        assert bf_resp.json()["imported_count"] == 35

        # 5. Deep-dive analysis now classifies as GENUINE_DEEP_DEAL (-80k / -16%)
        deep = client.get(f"/api/v1/skus/{sku_id}/analysis")
        assert deep.status_code == 200
        deep_json = deep.json()
        assert deep_json["analysis"]["verdict"] == "GENUINE_DEEP_DEAL"
        assert deep_json["analysis"]["delta_vs_old_vnd"] == -80000
        assert len(deep_json["series"]) >= 2

        # 6. Watchlist & Extension pending queue
        wl = client.get("/api/v1/watchlist")
        assert wl.status_code == 200
        assert len(wl.json()) == 1
        assert wl.json()[0]["verdict"] == "GENUINE_DEEP_DEAL"

        pending = client.get("/api/v1/extension/pending", headers=headers)
        assert pending.status_code == 200
        assert len(pending.json()) == 1

        # 7. Dead-letter logging preserves platform & reason metadata
        dl = client.post(
            "/api/v1/ingest/dead-letter",
            headers=headers,
            content='{"platform": "shopee", "error_reason": "DOM selector miss"}',
        )
        assert dl.status_code == 200

        # 8. Research benchmark & demo seeder endpoints work (seed-demo & research/digest require auth)
        bench = client.get("/api/v1/research/benchmark", headers=headers)
        assert bench.status_code == 200
        assert bench.json()["macro_f1"] >= 0.90

        assert client.post("/api/v1/research/seed-demo").status_code == 401
        demo = client.post("/api/v1/research/seed-demo", headers=headers)
        assert demo.status_code == 200
        digest = client.get("/api/v1/alerts/digest-preview", headers=headers)
        assert digest.status_code == 200
        assert "BẢN TIN TRƯỚC GIỜ VÀNG 0H" in digest.json()["digest_text"]


def test_watchlist_auth_zero_obs_analysis_and_backfill_csv_errors(tmp_path):
    with _make_client(tmp_path) as client:
        headers = {"Authorization": "Bearer secret-test-token"}

        # POST /api/v1/watchlist requires Bearer token
        unauth_wl = client.post(
            "/api/v1/watchlist",
            json={
                "platform": "tiki",
                "platform_item_id": "276118815",
                "title": "AirPods 4",
                "url": "https://tiki.vn/p276118815.html",
            },
        )
        assert unauth_wl.status_code == 401

        created = client.post(
            "/api/v1/watchlist",
            headers=headers,
            json={
                "platform": "tiki",
                "platform_item_id": "276118815",
                "title": "AirPods 4",
                "url": "https://tiki.vn/p276118815.html",
                "target_price_vnd": 3_500_000,
            },
        )
        assert created.status_code == 200
        sku_id = created.json()["sku_id"]

        # 0-observation SKU analysis returns HTTP 200 with analysis=None (enabling UI backfill)
        empty_deep = client.get(f"/api/v1/skus/{sku_id}/analysis")
        assert empty_deep.status_code == 200
        assert empty_deep.json()["analysis"] is None
        assert empty_deep.json()["series"] == []

        # Backfill CSV with malformed rows -> clean 400 + dead-letter (never 500)
        bad_bf = client.post(
            "/api/v1/backfill/import",
            headers=headers,
            json={"sku_id": sku_id, "csv_text": "date,price\nnot-a-date,abc\n"},
        )
        assert bad_bf.status_code == 400

        # Valid BOM + Unix epoch CSV succeeds and upgrades analysis from None
        ok_bf = client.post(
            "/api/v1/backfill/import",
            headers=headers,
            json={
                "sku_id": sku_id,
                "csv_text": "\ufeffdate,price,original_price_vnd\n1762000000,4.290.000,4.790.000\n",
                "expand_step_series": True,
            },
        )
        assert ok_bf.status_code == 200
        assert ok_bf.json()["imported_count"] > 10

        populated_deep = client.get(f"/api/v1/skus/{sku_id}/analysis")
        assert populated_deep.status_code == 200
        assert populated_deep.json()["analysis"] is not None


def test_discover_from_url_poll_delete_and_seed_live(tmp_path, monkeypatch):
    from dealtruth.adapters.base import AdapterFetchResult, AdapterSkuPayload, FetchStatus
    from dealtruth.adapters.discovery import DiscoveredProduct
    from dealtruth.engine.models import Platform, PriceObservation, SourceType

    async def fake_search_tiki(query: str, limit: int = 12, category: str = "tech_appliance", client=None):
        return [
            DiscoveredProduct(
                platform=Platform.TIKI,
                platform_item_id="276117054",
                title=f"Kem chống nắng La Roche-Posay ({query})",
                url="https://tiki.vn/lrp-p276117054.html?spid=276117055",
                shop_name="Tiki Trading",
                is_official_mall=True,
                selling_price_vnd=415_000,
                original_price_vnd=560_000,
                discount_rate_pct=26,
                rating_average=4.9,
                quantity_sold=210,
                thumbnail_url="",
                category=category,
            )
        ]

    poll_counter = {"count": 0}

    async def fake_fetch_platform(platform, item_id, url, tiki_client=None, retail_client=None):
        poll_counter["count"] += 1
        price = 415_000 if poll_counter["count"] == 1 else 395_000
        ts = datetime(2026, 12, 6, 10 + poll_counter["count"], 0, tzinfo=UTC)
        return AdapterFetchResult(
            status=FetchStatus.OK,
            skus=[
                AdapterSkuPayload(
                    platform=platform,
                    platform_item_id=item_id,
                    platform_sku_id="276117055" if platform == Platform.TIKI else "default",
                    sku_name="50ml" if platform == Platform.TIKI else "Tiêu chuẩn",
                    title=f"Live Product {platform.value}:{item_id}",
                    shop_id="1",
                    shop_name="Tiki Trading" if platform == Platform.TIKI else platform.value.upper(),
                    is_official_mall=True,
                    url=url,
                    observation=PriceObservation(
                        valid_from=ts,
                        original_price_vnd=560_000,
                        selling_price_vnd=price,
                        source_type=SourceType.WORKER_API if platform == Platform.TIKI else SourceType.WORKER_HTML,
                    ),
                )
            ],
        )

    monkeypatch.setattr("dealtruth.api.routes.search_tiki_catalog", fake_search_tiki)
    monkeypatch.setattr("dealtruth.api.routes._fetch_platform_product", fake_fetch_platform)

    with _make_client(tmp_path) as client:
        headers = {"Authorization": "Bearer secret-test-token"}

        # 1. Public discovery search works without Bearer auth
        s1 = client.get("/api/v1/discover/search", params={"q": "laroche", "category": "cosmetics_fmcg"})
        assert s1.status_code == 200
        assert len(s1.json()) == 1
        assert s1.json()[0]["already_tracked"] is False

        # 2. from-url requires auth and rejects SSRF host
        assert client.post("/api/v1/watchlist/from-url", json={"url": "https://tiki.vn/lrp-p276117054.html"}).status_code == 401
        bad_url = client.post(
            "/api/v1/watchlist/from-url",
            headers=headers,
            json={"url": "http://127.0.0.1:8000/internal"},
        )
        assert bad_url.status_code == 400

        # 3. Valid from-url fetches live observation & keeps cosmetics_fmcg category
        added = client.post(
            "/api/v1/watchlist/from-url",
            headers=headers,
            json={
                "url": "https://tiki.vn/lrp-p276117054.html?spid=276117055",
                "category": "cosmetics_fmcg",
            },
        )
        assert added.status_code == 200
        body = added.json()
        assert body["fetch_status"] == "ok"
        assert body["item"]["category"] == "cosmetics_fmcg"
        assert body["item"]["selling_price_vnd"] == 415_000
        sku_id = body["item"]["sku_id"]

        # 4. Search now reports already_tracked=True
        s2 = client.get("/api/v1/discover/search", params={"q": "laroche", "category": "cosmetics_fmcg"})
        assert s2.status_code == 200
        assert s2.json()[0]["already_tracked"] is True

        # 5. Manual poll updates live observation price
        polled = client.post(f"/api/v1/skus/{sku_id}/poll", headers=headers)
        assert polled.status_code == 200
        assert polled.json()["selling_price_vnd"] == 395_000

        # 6. Delete removes SKU from active watchlist and resets already_tracked
        deleted = client.delete(f"/api/v1/skus/{sku_id}", headers=headers)
        assert deleted.status_code == 200
        assert client.get("/api/v1/watchlist").json() == []
        s3 = client.get("/api/v1/discover/search", params={"q": "laroche"})
        assert s3.json()[0]["already_tracked"] is False

        # 7. Seed-demo followed by seed-live clears demo rows & populates real cross-retailer SKUs
        assert client.post("/api/v1/research/seed-demo", headers=headers).status_code == 200
        assert len(client.get("/api/v1/watchlist").json()) == 4

        seeded_live = client.post("/api/v1/discover/seed-live", headers=headers, json={"clear_demo": True})
        assert seeded_live.status_code == 200
        live_json = seeded_live.json()
        assert live_json["demo_removed"] == 4
        assert live_json["skus_saved"] >= 8
        wl_after = client.get("/api/v1/watchlist").json()
        assert all("demo-" not in item["url"] for item in wl_after)


def test_multi_platform_live_compare_and_cross_track(tmp_path, monkeypatch):
    from dealtruth.adapters.discovery import DiscoveredProduct
    from dealtruth.engine.models import Platform

    async def fake_tiki_compare(
        query: str, limit: int = 12, category: str = "tech_appliance", client=None, enrich_top: int = 0
    ):
        return [
            DiscoveredProduct(
                platform=Platform.TIKI,
                platform_item_id="278672479",
                title="Thùng 48 hộp sữa tươi TH True Milk có đường 180ml",
                url="https://tiki.vn/th-true-milk-p278672479.html",
                shop_name="Tiki Trading",
                is_official_mall=True,
                selling_price_vnd=628_000,
                original_price_vnd=722_000,
                discount_rate_pct=13,
                rating_average=4.9,
                quantity_sold=350,
                thumbnail_url="",
                category=category,
                promo_badges=("Tiki Official", "Giao siêu tốc 2h"),
                pack_quantity=48.0,
                unit_label="hộp (180ml)",
            )
        ]

    async def fake_lazada_compare(query: str, limit: int = 12, category: str = "tech_appliance", client=None):
        return [
            DiscoveredProduct(
                platform=Platform.LAZADA,
                platform_item_id="i1663170016",
                title="Thùng 48 hộp sữa tươi tiệt trùng TH True Milk 180ml",
                url="https://www.lazada.vn/products/pdp-i1663170016.html",
                shop_name="TH true mart",
                is_official_mall=True,
                selling_price_vnd=625_000,
                original_price_vnd=634_000,
                discount_rate_pct=1,
                rating_average=4.9,
                quantity_sold=1200,
                thumbnail_url="",
                category=category,
                promo_badges=("LazMall", "Freeship"),
                has_freeship=True,
                pack_quantity=48.0,
                unit_label="hộp (180ml)",
            )
        ]

    monkeypatch.setattr("dealtruth.api.routes.search_tiki_catalog", fake_tiki_compare)
    monkeypatch.setattr("dealtruth.api.routes.search_lazada_catalog", fake_lazada_compare)

    with _make_client(tmp_path) as client:
        headers = {"Authorization": "Bearer secret-test-token"}

        # 1. Public multi-platform live compare infers cosmetics_fmcg, merges results, reports Shopee status honestly
        resp = client.get(
            "/api/v1/compare/live",
            params={"q": "sữa TH true milk", "platforms": "tiki,lazada,shopee", "limit_per_platform": 5},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["inferred_category"] == "cosmetics_fmcg"
        assert body["total_items"] == 2
        assert body["cheapest_item"]["platform"] == "lazada"
        assert body["cheapest_item"]["unit_price_vnd"] == round(625_000 / 48)
        summaries = {s["platform"]: s for s in body["platform_summaries"]}
        assert summaries["tiki"]["status"] == "ok"
        assert summaries["lazada"]["freeship_count"] == 1
        assert summaries["shopee"]["status"] == "extension_required"

        # 2. compare/track enforces auth & SSRF URL validation, and groups multiple platforms into cross_shop_quotes
        assert client.post("/api/v1/compare/track", json={"items": [body["items"][0]]}).status_code == 401
        bad_track = client.post(
            "/api/v1/compare/track",
            headers=headers,
            json={
                "items": [{**body["items"][0], "url": "http://127.0.0.1:8000/bad"}],
                "category": "cosmetics_fmcg",
            },
        )
        assert bad_track.status_code == 400

        ok_track = client.post(
            "/api/v1/compare/track",
            headers=headers,
            json={
                "items": body["items"],
                "group_slug": "sua-th-true-milk-48x180ml",
                "group_name": "Sữa TH True Milk 48 hộp 180ml",
                "category": "cosmetics_fmcg",
            },
        )
        assert ok_track.status_code == 200
        tracked_data = ok_track.json()
        assert tracked_data["saved_count"] == 2
        assert len(tracked_data["sku_ids"]) == 2

        deep = client.get(f"/api/v1/skus/{tracked_data['sku_ids'][0]}/analysis")
        assert deep.status_code == 200
        assert len(deep.json()["cross_shop_quotes"]) == 1


def test_voucher_vault_sync_paste_and_compare_matching(tmp_path, monkeypatch) -> None:
    from dealtruth.adapters.accesstrade import parse_accesstrade_offers
    from dealtruth.adapters.discovery import DiscoveredProduct
    from dealtruth.api import routes
    from dealtruth.engine.models import Platform

    fake_raw_offers = [
        {
            "id": "at-tiki-jbl-50k",
            "merchant": "tikivn",
            "name": "[Long Hưng Official Store] Giảm 50K đơn từ 500K cho loa JBL",
            "content": "Áp dụng tại Long Hưng Official Store trên Tiki. Đơn tối thiểu 500k.",
            "coupons": [{"coupon_code": "LONGHUNG50K", "coupon_desc": "Giảm 50K đơn từ 500K"}],
            "link": "https://tiki.vn/cua-hang/long-hung-official-store",
            "aff_link": "https://go.isclix.com/deep_link/tiki-longhung",
            "start_time": "2026-01-01",
            "end_time": "2027-12-31",
        },
        {
            "id": "at-shopee-all-15pct",
            "merchant": "shopee",
            "name": "[Shopee] Voucher toàn sàn giảm 15% tối đa 80K đơn từ 300K",
            "content": "Mã toàn sàn Shopee cho đơn từ 300k, tối đa 80k.",
            "coupons": [{"coupon_code": "SPALL80K", "coupon_desc": "Giảm 15% tối đa 80K đơn từ 300K"}],
            "link": "https://shopee.vn",
            "aff_link": "https://go.isclix.com/deep_link/shopee-all",
            "start_time": "2026-01-01",
            "end_time": "2027-12-31",
        },
    ]

    async def fake_fetch_accesstrade_vouchers(api_key: str, **kwargs):
        return parse_accesstrade_offers(fake_raw_offers), []

    async def fake_search_tiki_catalog(
        query: str, limit: int = 12, category: str = "tech_appliance", client=None, enrich_top: int = 0
    ):
        return [
            DiscoveredProduct(
                platform=Platform.TIKI,
                platform_item_id="276117999",
                title="Loa Bluetooth JBL Charge 5 Chính Hãng",
                url="https://tiki.vn/loa-jbl-charge-5-p276117999.html",
                shop_name="Long Hưng Official Store",
                is_official_mall=True,
                selling_price_vnd=600_000,
                original_price_vnd=750_000,
                discount_rate_pct=20,
                rating_average=4.9,
                quantity_sold=540,
                thumbnail_url="https://salt.tikicdn.com/jbl.jpg",
                category=category,
                promo_badges=("Tiki Official",),
            )
        ]

    real_get_settings = routes.get_settings

    def fake_get_settings():
        return real_get_settings().model_copy(update={"accesstrade_api_key": "dummy-at-key"})

    monkeypatch.setattr(routes, "get_settings", fake_get_settings)
    monkeypatch.setattr(routes, "fetch_accesstrade_vouchers", fake_fetch_accesstrade_vouchers)
    monkeypatch.setattr(routes, "search_tiki_catalog", fake_search_tiki_catalog)

    headers = {"Authorization": "Bearer secret-test-token"}

    with _make_client(tmp_path) as client:
        unauth_sync = client.post("/api/v1/vouchers/sync-accesstrade", json={})
        assert unauth_sync.status_code == 401

        unauth_paste = client.post(
            "/api/v1/vouchers/import-text",
            json={"raw_text": "Shopee mã SHOPEE30K giảm 30K đơn từ 200K"},
        )
        assert unauth_paste.status_code == 401

        sync_resp = client.post(
            "/api/v1/vouchers/sync-accesstrade",
            headers=headers,
            json={"merchants": ["tikivn", "shopee"], "max_pages_per_merchant": 1},
        )
        assert sync_resp.status_code == 200
        sync_body = sync_resp.json()
        assert sync_body["fetched"] == 2
        assert sync_body["inserted"] == 2
        assert sync_body["errors"] == []

        paste_resp = client.post(
            "/api/v1/vouchers/import-text",
            headers=headers,
            json={
                "raw_text": "Mã LIVE50K giảm 50K đơn từ 250K áp dụng toàn sàn",
                "default_platform": "shopee",
                "default_scope": "platform_public",
                "default_category": "all",
            },
        )
        assert paste_resp.status_code == 200
        paste_body = paste_resp.json()
        assert paste_body["parsed_count"] >= 1
        assert paste_body["inserted"] >= 1

        import asyncio

        from dealtruth.db.schema import AffiliateCampaign

        async def _approve_voucher_platforms() -> None:
            async with client.app.state.session_factory() as s:
                s.add_all(
                    [
                        AffiliateCampaign(
                            campaign_id="e2e-tiki",
                            merchant="tikivn",
                            platform="tiki",
                            name="Tiki",
                            domain="https://tiki.vn",
                            approval="successful",
                        ),
                        AffiliateCampaign(
                            campaign_id="e2e-shopee",
                            merchant="shopee",
                            platform="shopee",
                            name="Shopee",
                            domain="https://shopee.vn",
                            approval="successful",
                        ),
                    ]
                )
                await s.commit()

        asyncio.run(_approve_voucher_platforms())

        vault_resp = client.get("/api/v1/vouchers")
        assert vault_resp.status_code == 200
        vault = vault_resp.json()
        assert vault["accesstrade_configured"] is True
        assert vault["total_active"] >= 3
        assert vault["by_platform"].get("tiki", 0) >= 1
        assert vault["by_platform"].get("shopee", 0) >= 2

        live_resp = client.get("/api/v1/compare/live?q=jbl&platforms=tiki,shopee")
        assert live_resp.status_code == 200
        live = live_resp.json()

        summaries_by_platform = {s["platform"]: s for s in live["platform_summaries"]}
        assert summaries_by_platform["tiki"]["vault_voucher_count"] >= 1
        assert summaries_by_platform["shopee"]["vault_voucher_count"] >= 2

        tiki_items = [item for item in live["items"] if item["platform"] == "tiki"]
        assert len(tiki_items) == 1
        tiki_item = tiki_items[0]
        assert tiki_item["voucher_discount_vnd"] == 50_000
        assert tiki_item["effective_price_vnd"] == 550_000
        assert any(v["code"] == "LONGHUNG50K" for v in tiki_item["matched_vouchers"])

        target_id = vault["items"][0]["id"]
        del_resp = client.delete(f"/api/v1/vouchers/{target_id}", headers=headers)
        assert del_resp.status_code == 200
        assert del_resp.json() == {"status": "removed", "voucher_id": target_id}

        vault_after = client.get("/api/v1/vouchers").json()
        assert vault_after["total_active"] == vault["total_active"] - 1


def test_affiliate_hub_convert_redirect_campaigns_orders_and_bot(tmp_path, monkeypatch) -> None:
    from dealtruth.adapters import affiliate as aff_mod
    from dealtruth.adapters.base import AdapterFetchResult, FetchStatus
    from dealtruth.adapters.discovery import DiscoveredProduct
    from dealtruth.api import routes
    from dealtruth.engine.models import Platform

    async def fake_fetch_approved_campaigns(api_key: str, client=None):
        return [
            {
                "campaign_id": "6259155740535091857",
                "merchant": "cellphones_cps",
                "platform": "cellphones",
                "name": "CellphoneS",
                "domain": "https://cellphones.com.vn/danh-sach-khuyen-mai",
                "approval": "successful",
            },
            {
                "campaign_id": "6648523843406889655",
                "merchant": "tiktok_cps",
                "platform": "tiktok_shop",
                "name": "TIKTOK SHOP CPS",
                "domain": "https://www.tiktok.com/",
                "approval": "successful",
            },
            {
                "campaign_id": "7073874095910363548",
                "merchant": "shopeepay_cpr",
                "platform": "other",
                "name": "[ShopeePay] Shopee Pay CPR",
                "domain": "https://motaikhoanspp.caiapp.online",
                "approval": "successful",
            },
        ]

    async def fake_create_accesstrade_product_link(api_key: str, campaign_id: str, target_url: str, **kwargs):
        return (
            f"https://go.isclix.com/deep_link/5072843838151560533/{campaign_id}?url={target_url}",
            "https://shorten.asia/test123",
        )

    async def fake_fetch_retail_product(platform, item_id: str, url: str = "", client=None):
        return AdapterFetchResult(status=FetchStatus.ERROR, error_message="offline test")

    async def fake_fetch_tiki_product(platform_item_id: str, url: str = "", client=None):
        from dealtruth.adapters.base import AdapterSkuPayload
        from dealtruth.engine.models import PriceObservation, SourceType

        return AdapterFetchResult(
            status=FetchStatus.OK,
            skus=[
                AdapterSkuPayload(
                    platform=Platform.TIKI,
                    platform_item_id=platform_item_id,
                    platform_sku_id="275761144",
                    title="Loa Bluetooth JBL Go 4",
                    shop_name="Long Hưng Official Store",
                    is_official_mall=True,
                    url=url or f"https://tiki.vn/p{platform_item_id}.html",
                    observation=PriceObservation(
                        valid_from=datetime.now(UTC),
                        original_price_vnd=1_290_000,
                        selling_price_vnd=1_160_000,
                        source_type=SourceType.WORKER_API,
                    ),
                )
            ],
        )

    async def fake_fetch_accesstrade_orders(api_key: str, days: int = 14, client=None):
        return {
            "days": days,
            "total_orders": 2,
            "approved_orders": 1,
            "pending_orders": 1,
            "rejected_orders": 0,
            "total_gmv_vnd": 2_500_000,
            "approved_commission_vnd": 75_000,
            "pending_commission_vnd": 40_000,
            "by_source": {"dealtruth": 2},
            "by_experiment_orders": {
                "exp_audit_card": {
                    "total_orders": 1,
                    "approved_orders": 1,
                    "pending_orders": 0,
                    "rejected_orders": 0,
                    "approved_commission_vnd": 75_000,
                    "pending_commission_vnd": 0,
                    "gmv_vnd": 1_500_000,
                },
                "untagged": {
                    "total_orders": 1,
                    "approved_orders": 0,
                    "pending_orders": 1,
                    "rejected_orders": 0,
                    "approved_commission_vnd": 0,
                    "pending_commission_vnd": 40_000,
                    "gmv_vnd": 1_000_000,
                },
            },
            "recent_orders": [
                {
                    "order_id": "ORD-1",
                    "merchant": "cellphones_cps",
                    "status": "approved",
                    "billing_vnd": 1_500_000,
                    "pub_commission_vnd": 75_000,
                    "utm_source": "dealtruth",
                    "utm_campaign": "exp_audit_card",
                    "utm_content": "exp_audit_card",
                    "sales_time": "2026-12-06T12:00:00Z",
                }
            ],
        }

    async def fake_search_tiki_compare(
        query: str, limit: int = 12, category: str = "tech_appliance", client=None, enrich_top: int = 0
    ):
        return [
            DiscoveredProduct(
                platform=Platform.TIKI,
                platform_item_id="274775148",
                title="Loa Bluetooth JBL Go 4",
                url="https://tiki.vn/loa-bluetooth-jbl-go-4-p274775148.html",
                shop_name="Long Hưng Official Store",
                is_official_mall=True,
                selling_price_vnd=1_160_000,
                original_price_vnd=1_290_000,
                discount_rate_pct=10,
                rating_average=4.9,
                quantity_sold=200,
                thumbnail_url="",
                category=category,
            )
        ]

    real_get_settings = routes.get_settings

    def fake_get_settings():
        return real_get_settings().model_copy(
            update={
                "accesstrade_api_key": "dummy-at-key",
                "accesstrade_pub_id": "5072843838151560533",
                "telegram_bot_token": "",
                "telegram_chat_id": "",
            }
        )

    monkeypatch.setattr(routes, "get_settings", fake_get_settings)
    monkeypatch.setattr(routes, "fetch_approved_campaigns", fake_fetch_approved_campaigns)
    monkeypatch.setattr(routes, "fetch_tiki_product", fake_fetch_tiki_product)
    monkeypatch.setattr(routes, "fetch_retail_product", fake_fetch_retail_product)
    monkeypatch.setattr(routes, "fetch_accesstrade_orders", fake_fetch_accesstrade_orders)
    monkeypatch.setattr(routes, "search_tiki_catalog", fake_search_tiki_compare)
    monkeypatch.setattr(aff_mod, "create_accesstrade_product_link", fake_create_accesstrade_product_link)

    headers = {"Authorization": "Bearer secret-test-token"}

    with _make_client(tmp_path) as client:
        # 1. Auth enforcement
        assert client.post("/api/v1/affiliate/sync-campaigns").status_code == 401
        assert client.post("/api/v1/affiliate/convert", json={"url": "https://tiki.vn/a-p1.html"}).status_code == 401
        assert client.post("/api/v1/affiliate/broadcast-preview", json={}).status_code == 401
        assert client.post("/api/v1/affiliate/broadcast-send", json={"message_text": "hello dealtruth test"}).status_code == 401
        assert client.get("/api/v1/affiliate/orders").status_code == 401

        # 2. Sync approved campaigns & inspect readiness
        sync_res = client.post("/api/v1/affiliate/sync-campaigns", headers=headers)
        assert sync_res.status_code == 200
        assert sync_res.json()["total_approved"] == 3

        summary = client.get("/api/v1/affiliate/summary", headers=headers).json()
        assert summary["pub_id_configured"] is True
        readiness_map = {r["platform"]: r for r in summary["platform_readiness"]}
        assert readiness_map["cellphones"]["approved"] is True
        assert readiness_map["tiktok_shop"]["approved"] is True
        assert readiness_map["shopee"]["approved"] is False

        # Seed a Shopee voucher so link conversion surfaces it
        assert client.post(
            "/api/v1/vouchers/import-text",
            headers=headers,
            json={
                "raw_text": "Shopee giảm 50K đơn từ 300K Mã SP50KHOT",
                "default_platform": "shopee",
                "default_scope": "platform_public",
                "default_category": "all",
            },
        ).status_code == 200

        # 3. Convert CellphoneS URL with explicit experiment_group -> approved shortlink + /go/{click_code}
        conv_cps = client.post(
            "/api/v1/affiliate/convert",
            headers=headers,
            json={
                "url": "https://cellphones.com.vn/tai-nghe-khong-day-apple-airpods-4.html",
                "price_vnd": 3_190_000,
                "source_channel": "telegram_channel",
                "experiment_group": "exp_audit_card",
            },
        )
        assert conv_cps.status_code == 200
        cps_body = conv_cps.json()
        assert cps_body["platform"] == "cellphones"
        assert cps_body["campaign_approved"] is True
        assert cps_body["experiment_group"] == "exp_audit_card"
        assert cps_body["short_link"] == "https://shorten.asia/test123"
        assert cps_body["tracking_mode"] == "accesstrade_approved_shortlink"
        assert "https://shorten.asia/test123" in cps_body["post_template_telegram"]

        # 4. Redirect /go/{click_code} increments click_count on GET, not HEAD, & rejects unknown
        routes.click_deduplicator.reset()
        assert client.get("/go/nonexistent99", follow_redirects=False).status_code == 404
        assert len(routes.click_deduplicator._seen) == 0
        head_redir = client.head(cps_body["tracked_go_path"], follow_redirects=False)
        assert head_redir.status_code == 302
        assert head_redir.headers["location"] == "https://shorten.asia/test123"
        redir = client.get(cps_body["tracked_go_path"], follow_redirects=False)
        assert redir.status_code == 302
        assert redir.headers["location"] == "https://shorten.asia/test123"

        summary_after = client.get("/api/v1/affiliate/summary", headers=headers).json()
        assert summary_after["total_clicks"] == 1
        assert summary_after["clicks_by_platform"].get("cellphones") == 1
        assert summary_after["clicks_by_channel"].get("telegram_channel") == 1
        exp_audit_stat = next(
            (e for e in summary_after["clicks_by_experiment"] if e["experiment_group"] == "exp_audit_card"),
            None,
        )
        assert exp_audit_stat is not None
        assert exp_audit_stat["click_count"] == 1

        # Bot preview UA and repeat same-IP GET still 302 without incrementing click_count
        bot_redir = client.get(
            cps_body["tracked_go_path"],
            headers={"User-Agent": "TelegramBot (like TwitterBot)", "CF-Connecting-IP": "198.51.100.1"},
            follow_redirects=False,
        )
        assert bot_redir.status_code == 302
        assert bot_redir.headers["location"] == "https://shorten.asia/test123"
        dup_redir = client.get(cps_body["tracked_go_path"], follow_redirects=False)
        assert dup_redir.status_code == 302
        assert client.get("/api/v1/affiliate/summary", headers=headers).json()["total_clicks"] == 1

        # Verify Tiki URL auto-fetches price via exact fetch_tiki_product signature
        assert client.post(
            "/api/v1/vouchers/import-text",
            headers=headers,
            json={
                "raw_text": "[Long Hưng Official Store] giảm 100K đơn từ 999K Mã TIKI100K",
                "default_platform": "tiki",
                "default_scope": "shop_public",
                "default_category": "all",
            },
        ).status_code == 200
        conv_tiki = client.post(
            "/api/v1/affiliate/convert",
            headers=headers,
            json={"url": "https://tiki.vn/loa-bluetooth-jbl-go-4-p275761136.html?spid=275761144"},
        )
        assert conv_tiki.status_code == 200
        tk_body = conv_tiki.json()
        assert tk_body["selling_price_vnd"] == 1_160_000
        assert tk_body["voucher_discount_vnd"] == 100_000
        assert tk_body["effective_price_vnd"] == 1_060_000
        assert any(v["code"] == "TIKI100K" for v in tk_body["matched_vouchers"])
        assert tk_body["card_image_data_url"].startswith("data:image/png;base64,")
        assert "<code>TIKI100K</code>" in tk_body["post_html_telegram"]
        assert len(tk_body["inline_buttons"]) >= 1

        # 5. Convert Shopee URL -> deeplink fallback + matched Shopee voucher
        conv_sp = client.post(
            "/api/v1/affiliate/convert",
            headers=headers,
            json={"url": "https://shopee.vn/Loa-JBL-Go-4-i.88201679.25912345678"},
        )
        assert conv_sp.status_code == 200
        sp_body = conv_sp.json()
        assert sp_body["platform"] == "shopee"
        assert sp_body["campaign_approved"] is False
        assert sp_body["affiliate_url"].startswith("https://go.isclix.com/deep_link/5072843838151560533?")
        assert any(v["code"] == "SP50KHOT" for v in sp_body["matched_vouchers"])
        assert "SP50KHOT" in sp_body["post_template_facebook"]
        assert sp_body["card_image_data_url"].startswith("data:image/png;base64,")

        # 6. Watchlist & Live Compare decorate affiliate_url automatically
        wl_add = client.post(
            "/api/v1/watchlist",
            headers=headers,
            json={
                "platform": "cellphones",
                "platform_item_id": "airpods-4",
                "title": "Apple AirPods 4",
                "url": "https://cellphones.com.vn/tai-nghe-khong-day-apple-airpods-4.html",
            },
        )
        assert wl_add.status_code == 200
        wl_list = client.get("/api/v1/watchlist").json()
        assert wl_list[0]["affiliate_url"].startswith("/go/")
        wl_redir = client.head(wl_list[0]["affiliate_url"], follow_redirects=False)
        assert wl_redir.status_code == 302
        assert wl_redir.headers["location"].startswith(
            "https://go.isclix.com/deep_link/5072843838151560533/6259155740535091857?"
        )

        cmp_res = client.get("/api/v1/compare/live?q=jbl&platforms=tiki").json()
        assert cmp_res["items"][0]["affiliate_url"].startswith("/go/")
        cmp_redir = client.head(cmp_res["items"][0]["affiliate_url"], follow_redirects=False)
        assert cmp_redir.status_code == 302
        assert cmp_redir.headers["location"].startswith(
            "https://go.isclix.com/deep_link/5072843838151560533?"
        )

        # 6b. Authenticated Affiliate Viability Study & Live Audit (while shopee/tiki still unapproved)
        viab_res = client.get("/api/v1/research/affiliate-viability", headers=headers)
        assert viab_res.status_code == 200
        viab = viab_res.json()
        assert len(viab["economics"]["niches"]) == 4
        assert len(viab["competitors"]) == 5
        assert len(viab["hypotheses"]) == 6
        assert viab["live_audit"]["total_clicks"] == 1
        assert "shopee" in viab["live_audit"]["missing_major_platforms"]
        assert viab["live_audit"]["has_major_marketplace_approved"] is False

        # Seed multiple same-shop vouchers to verify shop diversity selection in broadcast-preview
        assert client.post(
            "/api/v1/vouchers/import-text",
            headers=headers,
            json={
                "raw_text": (
                    "[Kemei Official] Shopee giảm 175K đơn từ 2tr Mã KM175\n"
                    "[Kemei Official] Shopee giảm 125K đơn từ 1.5tr Mã KM125\n"
                    "[Kemei Official] Shopee giảm 75K đơn từ 1tr Mã KM75"
                ),
                "default_platform": "shopee",
                "default_scope": "shop_public",
                "default_category": "all",
            },
        ).status_code == 200

        # Unapproved Shopee/Tiki vouchers stay hidden from broadcast-preview until approved
        gated_prev = client.post(
            "/api/v1/affiliate/broadcast-preview",
            headers=headers,
            json={"voucher_limit": 3},
        )
        assert gated_prev.status_code == 200
        assert "SP50KHOT" not in gated_prev.json()["html_caption"]

        # Approve Shopee + Tiki campaigns -> broadcast-preview unlocks and preserves shop diversity
        import asyncio

        from dealtruth.db.schema import AffiliateCampaign

        async def _approve_shopee_tiki() -> None:
            async with client.app.state.session_factory() as s:
                s.add_all(
                    [
                        AffiliateCampaign(
                            campaign_id="hub-tiki-approved",
                            merchant="tikivn",
                            platform="tiki",
                            name="Tiki",
                            domain="https://tiki.vn",
                            approval="successful",
                        ),
                        AffiliateCampaign(
                            campaign_id="hub-shopee-approved",
                            merchant="shopee",
                            platform="shopee",
                            name="Shopee",
                            domain="https://shopee.vn",
                            approval="successful",
                        ),
                    ]
                )
                await s.commit()

        asyncio.run(_approve_shopee_tiki())

        # 7. Broadcast preview (PNG + HTML + buttons + shop diversity), unconfigured send, and orders report
        prev_res = client.post(
            "/api/v1/affiliate/broadcast-preview",
            headers=headers,
            json={"voucher_limit": 3},
        )
        assert prev_res.status_code == 200
        prev_body = prev_res.json()
        assert prev_body["card_image_data_url"].startswith("data:image/png;base64,")
        assert "<code>SP50KHOT</code>" in prev_body["html_caption"]
        assert "<code>KM175</code>" in prev_body["html_caption"]
        # With 3 diverse slots (SP50KHOT platform_public + TIKI100K + KM175), secondary KM125 should not crowd slot
        assert "KM125" not in prev_body["html_caption"]
        assert len(prev_body["inline_buttons"]) >= 1

        send_res = client.post(
            "/api/v1/affiliate/broadcast-send",
            headers=headers,
            json={
                "message_text": prev_body["html_caption"],
                "parse_mode": "HTML",
                "card_image_data_url": prev_body["card_image_data_url"],
                "inline_buttons": prev_body["inline_buttons"],
            },
        )
        assert send_res.status_code == 200
        assert send_res.json()["sent"] is False
        assert send_res.json()["status"] == "unconfigured"

        # Configure Telegram and verify failure returns HTTP 200 (never 502) with sanitized detail
        def fake_get_settings_tg():
            return real_get_settings().model_copy(
                update={
                    "accesstrade_api_key": "dummy-at-key",
                    "accesstrade_pub_id": "5072843838151560533",
                    "telegram_bot_token": "123456:fake-tg-token",
                    "telegram_chat_id": "@affconsole",
                }
            )

        async def fake_send_photo_fail(*args, **kwargs):
            return False, "Forbidden: bot is not a member of the channel chat"

        monkeypatch.setattr(routes, "get_settings", fake_get_settings_tg)
        monkeypatch.setattr(routes, "send_telegram_photo_detailed", fake_send_photo_fail)

        fail_send = client.post(
            "/api/v1/affiliate/broadcast-send",
            headers=headers,
            json={
                "message_text": prev_body["html_caption"],
                "parse_mode": "HTML",
                "card_image_data_url": prev_body["card_image_data_url"],
                "inline_buttons": prev_body["inline_buttons"],
            },
        )
        assert fail_send.status_code == 200
        assert fail_send.json()["status"] == "error"
        assert fail_send.json()["sent"] is False
        assert "Forbidden: bot is not a member of the channel chat" in fail_send.json()["detail"]

        async def fake_send_photo_ok(*args, **kwargs):
            return True, ""

        monkeypatch.setattr(routes, "send_telegram_photo_detailed", fake_send_photo_ok)
        ok_send = client.post(
            "/api/v1/affiliate/broadcast-send",
            headers=headers,
            json={
                "message_text": prev_body["html_caption"],
                "parse_mode": "HTML",
                "card_image_data_url": prev_body["card_image_data_url"],
                "inline_buttons": prev_body["inline_buttons"],
            },
        )
        assert ok_send.status_code == 200
        assert ok_send.json()["status"] == "ok"
        assert ok_send.json()["sent"] is True

        plain_prev = client.post(
            "/api/v1/affiliate/broadcast-preview",
            headers=headers,
            json={"voucher_limit": 3, "experiment_group": "exp_voucher_plain"},
        )
        assert plain_prev.status_code == 200
        plain_body = plain_prev.json()
        assert plain_body["experiment_group"] == "exp_voucher_plain"
        assert plain_body["card_image_data_url"] == ""
        assert plain_body["inline_buttons"] == []
        assert "SP50KHOT" in plain_body["message_text"]

        ord_res = client.get("/api/v1/affiliate/orders?days=14", headers=headers)
        assert ord_res.status_code == 200
        ord_body = ord_res.json()
        assert ord_body["approved_commission_vnd"] == 75_000
        assert ord_body["epc_summary"]["total_clicks"] >= 1
        assert ord_body["epc_summary"]["approved_epc_vnd"] == 75_000.0
        assert ord_body["epc_summary"]["gate_verdict"] == "COLLECTING_DATA"
        audit_epc = next(
            (e for e in ord_body["by_experiment"] if e["experiment_group"] == "exp_audit_card"),
            None,
        )
        assert audit_epc is not None
        assert audit_epc["approved_orders"] == 1
        assert audit_epc["approved_epc_vnd"] == 75_000.0

        # Distinct external IP with real browser UA increments click_count to 2
        real_redir = client.get(
            cps_body["tracked_go_path"],
            headers={"User-Agent": "Mozilla/5.0 Mobile", "CF-Connecting-IP": "198.51.100.2"},
            follow_redirects=False,
        )
        assert real_redir.status_code == 302
        assert real_redir.headers["location"] == "https://shorten.asia/test123"
        assert client.get("/api/v1/affiliate/summary", headers=headers).json()["total_clicks"] == 2


def test_opp04_opp05_ssr_pages_seeder_and_bot_commands(tmp_path, monkeypatch) -> None:
    from dealtruth.adapters.base import AdapterFetchResult, AdapterSkuPayload, FetchStatus
    from dealtruth.api import routes
    from dealtruth.engine.models import Platform, PriceObservation, SourceType
    from dealtruth.notifier.telegram import handle_telegram_bot_rich

    async def fake_fetch_approved_campaigns(api_key: str, client=None):
        return [
            {
                "campaign_id": "6259155740535091857",
                "merchant": "cellphones_cps",
                "platform": "cellphones",
                "name": "CellphoneS",
                "domain": "https://cellphones.com.vn/danh-sach-khuyen-mai",
                "approval": "successful",
            },
            {
                "campaign_id": "7073874095910363548",
                "merchant": "shopeepay_cpr",
                "platform": "other",
                "name": "[ShopeePay] Shopee Pay CPR",
                "domain": "https://motaikhoanspp.caiapp.online",
                "approval": "successful",
            },
            {
                "campaign_id": "5325601808419035241",
                "merchant": "mbbank_cpa_android",
                "platform": "other",
                "name": "MB Bank Android",
                "domain": "https://mobile.mbbank.com.vn/referral/index.html",
                "approval": "successful",
            },
        ]

    async def fake_fetch_platform(platform, item_id, url, tiki_client=None, retail_client=None):
        shop_name = {
            Platform.CELLPHONES: "CellphoneS",
            Platform.FPTSHOP: "FPT Shop",
            Platform.TGDD: "Thế Giới Di Động",
        }.get(platform, "CellphoneS")
        sell_vnd = 18_990_000 if platform == Platform.CELLPHONES else 19_990_000
        return AdapterFetchResult(
            status=FetchStatus.OK,
            skus=[
                AdapterSkuPayload(
                    platform=platform,
                    platform_item_id=item_id,
                    platform_sku_id="default",
                    sku_name="Chính hãng VN/A",
                    title=f"{shop_name} Tech {item_id}",
                    shop_id=platform.value,
                    shop_name=shop_name,
                    is_official_mall=True,
                    url=url,
                    observation=PriceObservation(
                        valid_from=datetime(2026, 12, 8, 1, 0, tzinfo=UTC),
                        original_price_vnd=21_990_000,
                        selling_price_vnd=sell_vnd,
                        source_type=SourceType.WORKER_HTML,
                    ),
                )
            ],
        )

    real_get_settings = routes.get_settings

    def fake_get_settings():
        return real_get_settings().model_copy(
            update={
                "accesstrade_api_key": "dummy-at-key",
                "accesstrade_pub_id": "5072843838151560533",
                "public_base_url": "https://dealtruth.example.vn",
                "telegram_chat_id": "@affconsole",
            }
        )

    monkeypatch.setattr(routes, "get_settings", fake_get_settings)
    monkeypatch.setattr(routes, "fetch_approved_campaigns", fake_fetch_approved_campaigns)
    monkeypatch.setattr(routes, "_fetch_platform_product", fake_fetch_platform)

    headers = {"Authorization": "Bearer secret-test-token"}

    with _make_client(tmp_path) as client:
        assert client.post("/api/v1/affiliate/sync-campaigns", headers=headers).status_code == 200
        assert client.post("/api/v1/affiliate/seed-opp04-tech").status_code == 401

        seed_res = client.post(
            "/api/v1/affiliate/seed-opp04-tech?include_peers=false",
            headers=headers,
        )
        assert seed_res.status_code == 200
        seed_body = seed_res.json()
        assert seed_body["attempted"] == 8
        assert seed_body["saved"] == 8
        assert seed_body["opp05_links_ready"] == 2

        summary = client.get("/api/v1/affiliate/summary", headers=headers).json()
        assert summary["fixed_domain_configured"] is True
        assert len(summary["opp05_offers"]) == 2
        opp05_go = summary["opp05_offers"][0]["tracked_go_path"]
        redir = client.get(opp05_go, follow_redirects=False)
        assert redir.status_code == 302
        assert "go.isclix.com/deep_link/5072843838151560533/" in redir.headers["location"]

        calc_res = client.get("/api/v1/affiliate/opp05-calculate?price_vnd=18990000&months=6")
        assert calc_res.status_code == 200
        assert len(calc_res.json()["options"]) == 3
        assert len(calc_res.json()["offers"]) == 2

        # Public SSR pages & SEO endpoints
        tools_html = client.get("/cong-cu?sell=18990000&old=19990000")
        assert tools_html.status_code == 200
        assert "text/html" in tools_html.headers["content-type"]
        assert "Cache-Control" in tools_html.headers
        assert "Affiliate Disclosure" in tools_html.text
        assert "CellphoneS Tech" in tools_html.text
        assert "Ví ShopeePay" in tools_html.text
        assert "Góc KOC/Publisher" not in tools_html.text

        # Formatted Vietnamese dot numbers are also parsed safely without 422
        tools_fmt = client.get("/cong-cu?sell=18.990.000&old=19.990.000")
        assert tools_fmt.status_code == 200
        assert "18.490.000 ₫" in tools_fmt.text

        wl = client.get("/api/v1/watchlist").json()
        first_sku_id = wl[0]["sku_id"]
        wl_page = client.get("/api/v1/watchlist?limit=2&offset=0")
        assert wl_page.status_code == 200
        assert len(wl_page.json()) == 2
        assert "Cache-Control" in wl_page.headers

        deal_html = client.get(f"/deal/{first_sku_id}")
        assert deal_html.status_code == 200
        assert "Cache-Control" in deal_html.headers
        assert 'application/ld+json' in deal_html.text
        assert "CellphoneS Tech" in deal_html.text
        # Day-0 SKUs must not falsely claim zero pump-and-drop traps before 7 days
        assert "Không phát hiện bẫy bơm giá ảo" not in deal_html.text

        policy_html = client.get("/chinh-sach")
        assert policy_html.status_code == 200
        assert "Cache-Control" in policy_html.headers
        assert "2345/QĐ-NHNN" in policy_html.text

        robots = client.get("/robots.txt")
        assert robots.status_code == 200
        assert "Sitemap: https://dealtruth.example.vn/sitemap.xml" in robots.text
        assert "Disallow: /ops" in robots.text

        sitemap = client.get("/sitemap.xml")
        assert sitemap.status_code == 200
        assert f"https://dealtruth.example.vn/deal/{first_sku_id}" in sitemap.text

        # Broadcast preview with exp_opp04_tech_cpa picks audited CellphoneS deals & appends OPP_05 button
        bcast = client.post(
            "/api/v1/affiliate/broadcast-preview",
            headers=headers,
            json={"platform": "cellphones", "deal_limit": 2, "experiment_group": "exp_opp04_tech_cpa"},
        )
        assert bcast.status_code == 200
        bcast_body = bcast.json()
        assert bcast_body["deal_count"] == 2
        flat_btns = [btn for row in bcast_body["inline_buttons"] for btn in row]
        assert any("/go/" in btn["url"] for btn in flat_btns)

        # Telegram Bot /tragop and /congnghe commands
        import asyncio

        async def _check_bot():
            async with client.app.state.session_factory() as session:
                txt1, _, pm1, mk1 = await handle_telegram_bot_rich("/tragop 18tr9", session, fake_get_settings())
                assert pm1 == "HTML"
                assert "18.900.000đ" in txt1
                assert mk1 is not None and len(mk1["inline_keyboard"]) >= 2

                txt2, _, pm2, mk2 = await handle_telegram_bot_rich("/congnghe", session, fake_get_settings())
                assert pm2 == "HTML"
                assert "CELLPHONES" in txt2
                assert mk2 is not None and len(mk2["inline_keyboard"]) >= 1

        asyncio.run(_check_bot())

        from dealtruth.opp04_05 import OPP04_PEER_RETAIL_CATALOG, OPP04_VERIFIED_TECH_CATALOG

        peer_seed_res = client.post("/api/v1/affiliate/seed-opp04-tech", headers=headers)
        assert peer_seed_res.status_code == 200
        peer_seed_body = peer_seed_res.json()
        expected_with_peers = len(OPP04_VERIFIED_TECH_CATALOG) + len(OPP04_PEER_RETAIL_CATALOG)
        assert peer_seed_body["attempted"] == expected_with_peers
        assert peer_seed_body["saved"] == expected_with_peers
        wl_after = client.get("/api/v1/watchlist").json()
        cps_after = [it for it in wl_after if it["platform"] == "cellphones"]
        assert len(cps_after) == 8
        assert sum(1 for it in cps_after if it["peer_count"] >= 1) >= 7



def test_affiliate_convert_and_bot_route_through_go_when_public_base_url_set(tmp_path, monkeypatch) -> None:
    import asyncio

    from dealtruth.adapters import affiliate as aff_mod
    from dealtruth.adapters.base import AdapterFetchResult, FetchStatus
    from dealtruth.api import routes
    from dealtruth.config import get_settings
    from dealtruth.notifier.telegram import handle_telegram_bot_rich, handle_telegram_bot_text

    async def fake_fetch_approved_campaigns(api_key: str, client=None):
        return [
            {
                "campaign_id": "6259155740535091857",
                "merchant": "cellphones_cps",
                "platform": "cellphones",
                "name": "CellphoneS",
                "domain": "https://cellphones.com.vn/",
                "approval": "successful",
            }
        ]

    async def fake_create_accesstrade_product_link(api_key: str, campaign_id: str, target_url: str, **kwargs):
        return (
            f"https://go.isclix.com/deep_link/5072843838151560533/{campaign_id}?url={target_url}",
            "https://shorten.asia/test-go",
        )

    async def fake_fetch_retail_product(platform, item_id: str, url: str = "", client=None):
        return AdapterFetchResult(status=FetchStatus.ERROR, error_message="offline test")

    monkeypatch.setattr(routes, "fetch_approved_campaigns", fake_fetch_approved_campaigns)
    monkeypatch.setattr(routes, "fetch_retail_product", fake_fetch_retail_product)
    monkeypatch.setattr(aff_mod, "create_accesstrade_product_link", fake_create_accesstrade_product_link)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://dealtruth.example.com")
    monkeypatch.setenv("ACCESSTRADE_API_KEY", "dummy-at-key")
    monkeypatch.setenv("ACCESSTRADE_PUB_ID", "5072843838151560533")
    get_settings.cache_clear()
    routes.click_deduplicator.reset()

    try:
        headers = {"Authorization": "Bearer secret-test-token"}
        with _make_client(tmp_path) as client:
            assert client.post("/api/v1/affiliate/sync-campaigns", headers=headers).status_code == 200

            conv = client.post(
                "/api/v1/affiliate/convert",
                headers=headers,
                json={
                    "url": "https://cellphones.com.vn/tai-nghe-khong-day-apple-airpods-4.html",
                    "price_vnd": 3_190_000,
                    "source_channel": "telegram_channel",
                    "experiment_group": "smoke_step0",
                },
            )
            assert conv.status_code == 200
            body = conv.json()
            expected_go = f"https://dealtruth.example.com{body['tracked_go_path']}"
            assert expected_go in body["post_template_telegram"]
            assert body["short_link"] == "https://shorten.asia/test-go"

            redir = client.get(body["tracked_go_path"], follow_redirects=False)
            assert redir.status_code == 302
            assert redir.headers["location"] == body["short_link"]

            async def _check_bot_paste():
                async with client.app.state.session_factory() as session:
                    txt = await handle_telegram_bot_text(
                        "https://cellphones.com.vn/loa-bluetooth-jbl-go-4.html",
                        session,
                        get_settings(),
                    )
                    assert "https://dealtruth.example.com/go/" in txt
                    rich_txt, _, _, rich_mk = await handle_telegram_bot_rich(
                        "https://cellphones.com.vn/loa-bluetooth-jbl-go-4.html",
                        session,
                        get_settings(),
                    )
                    assert rich_mk is not None
                    urls = [btn["url"] for row in rich_mk["inline_keyboard"] for btn in row]
                    assert any(u.startswith("https://dealtruth.example.com/go/") for u in urls)
                    assert "https://shorten.asia/test-go" not in urls
                    return rich_txt

            assert "CELLPHONES" in asyncio.run(_check_bot_paste())
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
