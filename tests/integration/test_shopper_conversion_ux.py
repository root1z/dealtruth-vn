from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from dealtruth.api.app import create_app


def test_voucher_vault_ranks_official_high_value_and_balances_platforms_without_shortfall(
    tmp_path,
) -> None:
    db_file = tmp_path / "ux_vouchers.db"
    app = create_app(database_url=f"sqlite+aiosqlite:///{db_file}")

    with TestClient(app) as client:
        from dealtruth.db.schema import AffiliateCampaign, VoucherOffer

        async def _seed() -> None:
            future = (datetime.now(UTC) + timedelta(days=10)).date().isoformat()
            now_utc = datetime.now(UTC)
            async with client.app.state.session_factory() as s:
                s.add_all(
                    [
                        AffiliateCampaign(
                            campaign_id="camp-shopee-ux",
                            merchant="shopee",
                            platform="shopee",
                            name="Shopee",
                            domain="https://shopee.vn",
                            approval="successful",
                        ),
                        AffiliateCampaign(
                            campaign_id="camp-tiki-ux",
                            merchant="tikivn",
                            platform="tiki",
                            name="Tiki",
                            domain="https://tiki.vn",
                            approval="successful",
                        ),
                    ]
                )
                rows = [
                    VoucherOffer(
                        external_id="shp-micro-newest",
                        source="accesstrade",
                        platform="shopee",
                        scope="shop_public",
                        shop_name="Shop Tạp Hóa A",
                        shop_name_norm="shop tap hoa a",
                        coupon_code="MICRO5K",
                        title="[Shop Tạp Hóa A] Giảm 5.000đ",
                        discount_type="fixed_vnd",
                        discount_value=5_000.0,
                        max_discount_vnd=5_000,
                        min_spend_vnd=99_000,
                        category_hint="all",
                        link="https://shopee.vn",
                        aff_link="",
                        end_time=future,
                        active=True,
                        synced_at=now_utc,
                    ),
                    VoucherOffer(
                        external_id="shp-uncapped-2pct",
                        source="accesstrade",
                        platform="shopee",
                        scope="shop_public",
                        shop_name="Shop Thời Trang B",
                        shop_name_norm="shop thoi trang b",
                        coupon_code="PCT2NO",
                        title="Giảm 2% tối thiểu 150k",
                        discount_type="percent",
                        discount_value=2.0,
                        max_discount_vnd=None,
                        min_spend_vnd=150_000,
                        category_hint="all",
                        link="https://shopee.vn",
                        aff_link="",
                        end_time=future,
                        active=True,
                        synced_at=now_utc - timedelta(minutes=1),
                    ),
                    VoucherOffer(
                        external_id="shp-official-500k",
                        source="accesstrade",
                        platform="shopee",
                        scope="shop_public",
                        shop_name="Kangaroo Official Store",
                        shop_name_norm="kangaroo official store",
                        coupon_code="KANG500K",
                        title="[Kangaroo Official Store] Giảm 10% tối đa 500k",
                        discount_type="percent",
                        discount_value=10.0,
                        max_discount_vnd=500_000,
                        min_spend_vnd=2_000_000,
                        category_hint="tech_appliance",
                        link="https://shopee.vn",
                        aff_link="https://go.isclix.com/deep_link/5072843838151560533?url=https%3A%2F%2Fshopee.vn",
                        end_time=future,
                        active=True,
                        synced_at=now_utc - timedelta(hours=2),
                    ),
                    VoucherOffer(
                        external_id="shp-mall-150k",
                        source="accesstrade",
                        platform="shopee",
                        scope="shop_public",
                        shop_name="Sony Mall Vietnam",
                        shop_name_norm="sony mall vietnam",
                        coupon_code="SONY150K",
                        title="[Sony Mall Vietnam] Giảm 150.000đ",
                        discount_type="fixed_vnd",
                        discount_value=150_000.0,
                        max_discount_vnd=150_000,
                        min_spend_vnd=1_000_000,
                        category_hint="tech_appliance",
                        link="https://shopee.vn",
                        aff_link="https://go.isclix.com/deep_link/5072843838151560533?url=https%3A%2F%2Fshopee.vn",
                        end_time=future,
                        active=True,
                        synced_at=now_utc - timedelta(hours=3),
                    ),
                    VoucherOffer(
                        external_id="tiki-100k",
                        source="accesstrade",
                        platform="tiki",
                        scope="shop_public",
                        shop_name="Tiki Trading",
                        shop_name_norm="tiki trading",
                        coupon_code="TIKI100K",
                        title="[Tiki Trading] Giảm 100.000đ đồ công nghệ",
                        discount_type="fixed_vnd",
                        discount_value=100_000.0,
                        max_discount_vnd=100_000,
                        min_spend_vnd=800_000,
                        category_hint="tech_appliance",
                        link="https://tiki.vn",
                        aff_link="",
                        end_time=future,
                        active=True,
                        synced_at=now_utc - timedelta(days=1),
                    ),
                    VoucherOffer(
                        external_id="tiki-30k",
                        source="accesstrade",
                        platform="tiki",
                        scope="platform_public",
                        shop_name="Tiki",
                        shop_name_norm="tiki",
                        coupon_code="TIKI30K",
                        title="Tiki giảm 30.000đ mọi đơn",
                        discount_type="fixed_vnd",
                        discount_value=30_000.0,
                        max_discount_vnd=30_000,
                        min_spend_vnd=200_000,
                        category_hint="all",
                        link="https://tiki.vn",
                        aff_link="",
                        end_time=future,
                        active=True,
                        synced_at=now_utc - timedelta(days=1),
                    ),
                ]
                for idx in range(1, 7):
                    rows.append(
                        VoucherOffer(
                            external_id=f"shp-extra-{idx}",
                            source="accesstrade",
                            platform="shopee",
                            scope="shop_public",
                            shop_name=f"Brand Official {idx}",
                            shop_name_norm=f"brand official {idx}",
                            coupon_code=f"SHPEX{idx}",
                            title=f"[Brand Official {idx}] Giảm {20_000 + idx * 5_000}đ",
                            discount_type="fixed_vnd",
                            discount_value=float(20_000 + idx * 5_000),
                            max_discount_vnd=20_000 + idx * 5_000,
                            min_spend_vnd=200_000,
                            category_hint="all",
                            link="https://shopee.vn",
                            aff_link="",
                            end_time=future,
                            active=True,
                            synced_at=now_utc - timedelta(hours=1, minutes=idx),
                        )
                    )
                s.add_all(rows)
                await s.commit()

        import asyncio

        asyncio.run(_seed())

        # Request ALL with limit=5 when Tiki has 2 rows and Shopee has 10 -> must return all 5 slots & put Official/Tiki ahead of MICRO5K & PCT2NO
        resp = client.get("/api/v1/vouchers?platform=ALL&limit=5")
        assert resp.status_code == 200
        codes = [it["coupon_code"] for it in resp.json()["items"]]
        assert len(codes) == 5
        assert "TIKI30K" in codes and "TIKI100K" in codes
        assert "KANG500K" in codes and "SONY150K" in codes
        assert codes.index("KANG500K") < codes.index("MICRO5K") if "MICRO5K" in codes else True
        assert "PCT2NO" not in codes  # ranked lowest because 2% uncapped < 15k tier

        # Request ALL with limit=6 (per_plat=3, 2 Tiki + 3 initial Shopee = 5 < 6 -> must backfill 4th Shopee slot)
        resp6 = client.get("/api/v1/vouchers?platform=ALL&limit=6")
        assert resp6.status_code == 200
        items6 = resp6.json()["items"]
        assert len(items6) == 6
        assert sum(1 for it in items6 if it["platform"] == "tiki") == 2
        assert sum(1 for it in items6 if it["platform"] == "shopee") == 4


def test_resolve_url_returns_shop_public_official_vouchers_and_consumer_clean_note(
    tmp_path, monkeypatch
) -> None:
    from dealtruth.api import routes

    db_file = tmp_path / "ux_resolve.db"
    app = create_app(database_url=f"sqlite+aiosqlite:///{db_file}")

    async def fake_resolve(url: str) -> str:
        if "vn.shp.ee" in url:
            return "https://shopee.vn/product/277366270/12920723865?utm_content=xyz"
        return "https://www.lazada.vn/products/i99887766.html"

    monkeypatch.setattr(routes, "resolve_commerce_url", fake_resolve)

    with TestClient(app) as client:
        from dealtruth.db.schema import AffiliateCampaign, VoucherOffer

        async def _seed_vouchers() -> None:
            future = (datetime.now(UTC) + timedelta(days=10)).date().isoformat()
            async with client.app.state.session_factory() as s:
                s.add_all(
                    [
                        AffiliateCampaign(
                            campaign_id="camp-shopee-resolve",
                            merchant="shopee",
                            platform="shopee",
                            name="Shopee",
                            domain="https://shopee.vn",
                            approval="successful",
                        ),
                        VoucherOffer(
                            external_id="shp-pub-off",
                            source="accesstrade",
                            platform="shopee",
                            scope="shop_public",
                            shop_name="Sony Official Store",
                            shop_name_norm="sony official store",
                            coupon_code="SONY200K",
                            title="[Sony Official Store] Giảm 200.000đ",
                            discount_type="fixed_vnd",
                            discount_value=200_000.0,
                            max_discount_vnd=200_000,
                            min_spend_vnd=1_500_000,
                            category_hint="tech_appliance",
                            link="https://shopee.vn",
                            aff_link="",
                            end_time=future,
                            active=True,
                        ),
                    ]
                )
                await s.commit()

        import asyncio

        asyncio.run(_seed_vouchers())

        shp_res = client.post("/api/v1/discover/resolve-url", json={"url": "https://vn.shp.ee/ZVrFCekW"})
        assert shp_res.status_code == 200
        body = shp_res.json()
        assert body["resolution_status"] == "resolved_id_only"
        assert any(v["code"] == "SONY200K" for v in body["matched_vouchers"])
        assert "bot ẩn danh" not in body["note_vi"].lower()
        assert "extension" not in body["note_vi"].lower()

        laz_res = client.post("/api/v1/discover/resolve-url", json={"url": "https://s.lazada.vn/s.xyz"})
        assert laz_res.status_code == 200
        laz_body = laz_res.json()
        assert laz_body["resolution_status"] == "resolved_id_only"
        assert laz_body["suggested_query"] == ""
        assert laz_body["matched_vouchers"] == []


def test_compare_live_includes_local_cellphones_tgdd_decorates_search_urls_and_hides_jargon(
    tmp_path, monkeypatch
) -> None:
    from dealtruth.api import routes

    db_file = tmp_path / "ux_compare.db"
    app = create_app(database_url=f"sqlite+aiosqlite:///{db_file}")

    async def empty_live(*args, **kwargs):
        return []

    async def failing_lazada(*args, **kwargs):
        raise RuntimeError("HTTP 403 WAF verification triggered")

    monkeypatch.setattr(routes, "search_tiki_catalog", empty_live)
    monkeypatch.setattr(routes, "search_fptshop_catalog", empty_live)
    monkeypatch.setattr(routes, "search_lazada_catalog", failing_lazada)

    with TestClient(app) as client:
        from dealtruth.db.schema import (
            AffiliateCampaign,
            CanonicalProduct,
            SkuDealSnapshot,
            TrackedListing,
            TrackedSku,
            VoucherOffer,
        )

        async def _seed_local_and_aff() -> None:
            now_utc = datetime.now(UTC)
            future = (now_utc + timedelta(days=10)).date().isoformat()
            async with client.app.state.session_factory() as s:
                s.add(
                    AffiliateCampaign(
                        campaign_id="camp-shopee-cmp",
                        merchant="shopee",
                        platform="shopee",
                        name="Shopee",
                        domain="https://shopee.vn",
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

                listing = TrackedListing(
                    canonical_product_id=canon.id,
                    platform="cellphones",
                    platform_item_id="cps-xm5",
                    url="https://cellphones.com.vn/tai-nghe-chup-tai-sony-wh-1000xm5.html",
                    title="Tai nghe Bluetooth chụp tai Sony WH-1000XM5",
                    shop_name="CellphoneS",
                    is_official_mall=True,
                )
                s.add(listing)
                await s.flush()

                sku = TrackedSku(
                    listing_id=listing.id,
                    platform_sku_id="cps-xm5-sku1",
                    sku_name="Đen",
                    watch_active=True,
                )
                s.add(sku)
                await s.flush()

                s.add(
                    SkuDealSnapshot(
                        sku_id=sku.id,
                        verdict="INSUFFICIENT_HISTORY",
                        confidence="LOW",
                        selling_price_vnd=5_990_000,
                        original_price_vnd=7_990_000,
                        effective_public_price_vnd=5_990_000,
                        conditional_promo_price_vnd=5_990_000,
                        last_observed_at=now_utc,
                    )
                )
                s.add(
                    VoucherOffer(
                        external_id="shp-bridge-sony",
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
                        aff_link="https://go.isclix.com/deep_link/5072843838151560533?url=https%3A%2F%2Fshopee.vn",
                        end_time=future,
                        active=True,
                    )
                )
                await s.commit()

        import asyncio

        asyncio.run(_seed_local_and_aff())

        resp = client.get(
            "/api/v1/compare/live",
            params={"q": "Sony WH 1000XM5", "platforms": "tiki,cellphones,tgdd,lazada,shopee"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["total_items"] == 1
        assert body["cheapest_item"]["platform"] == "cellphones"
        assert body["cheapest_item"]["effective_price_vnd"] == 5_990_000
        assert body["cheapest_item"]["already_tracked"] is True

        sums = {s["platform"]: s for s in body["platform_summaries"]}
        assert sums["cellphones"]["status"] == "ok"
        assert sums["cellphones"]["count"] == 1
        assert sums["tgdd"]["status"] == "empty"
        assert sums["tgdd"]["count"] == 0
        assert sums["tgdd"]["search_url"].startswith("/go/")
        assert sums["shopee"]["search_url"].startswith("/go/")
        assert sums["lazada"]["search_url"].startswith("/go/")
        tgdd_redir = client.get(sums["tgdd"]["search_url"], follow_redirects=False)
        assert tgdd_redir.status_code == 302
        assert "go.isclix.com" in tgdd_redir.headers["location"]
        for s in body["platform_summaries"]:
            low_note = s["note_vi"].lower()
            assert "bot ẩn danh" not in low_note
            assert "chrome extension" not in low_note
            assert "403 waf" not in low_note

        assert any(v["code"] == "SHP150K" for v in body["bridge_vouchers"])

        punct_resp = client.get(
            "/api/v1/compare/live",
            params={"q": "---", "platforms": "cellphones,tgdd"},
        )
        assert punct_resp.status_code == 200
        punct_body = punct_resp.json()
        assert punct_body["total_items"] == 0
        assert {s["platform"]: s["status"] for s in punct_body["platform_summaries"]} == {
            "cellphones": "empty",
            "tgdd": "empty",
        }
