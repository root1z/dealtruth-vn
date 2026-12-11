"""Integration tests for entity resolution workflow and protected Platform Ops API."""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from dealtruth.api.app import create_app
from dealtruth.db.repository import (
    record_observation_interval,
    upsert_listing_and_sku,
    upsert_sku_deal_snapshot,
)
from dealtruth.db.schema import (
    CanonicalProduct,
    CrawlJob,
    DomainCircuitState,
    EntityMatchCandidate,
    ParserHealthMetric,
    SkuDealSnapshot,
    TrackedListing,
)
from dealtruth.engine.detector import evaluate_sku_deal
from dealtruth.engine.models import PriceObservation, SourceType
from dealtruth.platform.entity_resolution import resolve_listing_canonical


async def test_platform_ops_endpoints_require_bearer_and_apply_sticky_match_decision(tmp_path) -> None:
    db_file = tmp_path / "ops_api.db"
    token = "tok-platform-ops"
    app = create_app(database_url=f"sqlite+aiosqlite:///{db_file}", ext_ingest_token=token)
    now = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)

    with TestClient(app) as client:
        # 1) Unauthenticated calls must return 401
        for method, path in (
            ("GET", "/api/v1/platform/health"),
            ("GET", "/api/v1/platform/entity-matches"),
            ("POST", "/api/v1/platform/entity-matches/1/decision"),
            ("POST", "/api/v1/platform/circuits/thegioididong.com/reset"),
        ):
            unauth = client.request(method, path)
            assert unauth.status_code == 401

        wrong = client.get(
            "/api/v1/platform/health", headers={"Authorization": "Bearer wrong-token"}
        )
        assert wrong.status_code == 401

        headers = {"Authorization": f"Bearer {token}"}

        # Seed queue jobs, open circuit, parser metrics, canonicals, listings, and match candidates
        async with client.app.state.session_factory() as s:
            canon_xm5 = CanonicalProduct(
                slug="sony-wh-1000xm5",
                name="Tai nghe Sony WH-1000XM5",
                brand="Sony",
                model_code="WH-1000XM5",
                category="tech_appliance",
                standard_unit="chiếc",
                variant_key="base",
                normalized_name="sony wh-1000xm5",
            )
            canon_ip16 = CanonicalProduct(
                slug="apple-iphone-16-128gb",
                name="iPhone 16 128GB",
                brand="Apple",
                model_code="IPHONE-16",
                category="tech_appliance",
                standard_unit="chiếc",
                variant_key="base|128gb",
                normalized_name="iphone 16 128gb",
            )
            s.add_all([canon_xm5, canon_ip16])
            await s.flush()

            lid_approve, _ = await upsert_listing_and_sku(
                s,
                platform="fptshop",
                platform_item_id="fpt-xm5",
                url="https://fptshop.com.vn/phu-kien/tai-nghe-sony-wh-1000xm5",
                title="Tai nghe Sony WH-1000XM5 Màu Đen Bạc",
                poll_mode="worker_24x7",
            )
            lid_reject, _ = await upsert_listing_and_sku(
                s,
                platform="cellphones",
                platform_item_id="cps-ip16-mystery",
                url="https://cellphones.com.vn/iphone-16.html",
                title="iPhone 16 Chính hãng VN/A",
                poll_mode="worker_24x7",
            )

            cand_approve = EntityMatchCandidate(
                listing_id=lid_approve,
                candidate_canonical_id=canon_xm5.id,
                match_score=0.81,
                veto_reason=None,
                feature_breakdown_json={"model_code_sim": 1.0},
                status="pending_review",
            )
            cand_reject = EntityMatchCandidate(
                listing_id=lid_reject,
                candidate_canonical_id=canon_ip16.id,
                match_score=0.79,
                veto_reason=None,
                feature_breakdown_json={"model_code_sim": 1.0},
                status="pending_review",
            )
            s.add_all([cand_approve, cand_reject])

            s.add(
                CrawlJob(
                    job_type="sku_refresh",
                    dedupe_key="ops:health:1",
                    listing_id=lid_approve,
                    platform="fptshop",
                    domain_host="fptshop.com.vn",
                    target_url="https://fptshop.com.vn/phu-kien/tai-nghe-sony-wh-1000xm5",
                    crawl_tier="hot",
                    priority=10,
                    status="queued",
                    scheduled_at=now,
                )
            )
            s.add(
                DomainCircuitState(
                    domain_host="thegioididong.com",
                    platform="tgdd",
                    state="open",
                    consecutive_waf=3,
                    window_requests=5,
                    window_waf=3,
                    trip_count=1,
                    opened_at=now,
                    cooldown_until=now + timedelta(minutes=15),
                )
            )
            s.add(
                ParserHealthMetric(
                    window_start=now.replace(minute=0, second=0, microsecond=0),
                    platform="fptshop",
                    extractor_version="v1",
                    requests_total=10,
                    ok_count=9,
                    waf_count=0,
                    http_error_count=0,
                    parse_error_count=1,
                    zero_price_count=0,
                    latency_sum_ms=1200,
                    latency_max_ms=250,
                )
            )
            await s.commit()
            cand_approve_id = cand_approve.id
            cand_reject_id = cand_reject.id
            canon_xm5_id = canon_xm5.id

        # 2) Health endpoint returns queue, circuits, parser health
        health_resp = client.get("/api/v1/platform/health", headers=headers)
        assert health_resp.status_code == 200
        health_data = health_resp.json()
        assert health_data["queue"]["queued"] == 1
        assert any(
            c["domain_host"] == "thegioididong.com" and c["state"] == "open"
            for c in health_data["circuits"]
        )
        assert any(
            m["platform"] == "fptshop" and m["requests_total"] == 10
            for m in health_data["parser_health_24h"]
        )

        # 3) Entity matches endpoint returns pending_review sorted descending by match_score
        matches_resp = client.get("/api/v1/platform/entity-matches", headers=headers)
        assert matches_resp.status_code == 200
        items = matches_resp.json()
        assert [it["id"] for it in items] == [cand_approve_id, cand_reject_id]
        assert items[0]["match_score"] > items[1]["match_score"]

        # 4a) Approve first candidate -> links canonical_product_id and records reviewed_by
        app_resp = client.post(
            f"/api/v1/platform/entity-matches/{cand_approve_id}/decision",
            headers=headers,
            json={"decision": "approved", "reviewed_by": "ops-lead"},
        )
        assert app_resp.status_code == 200
        assert app_resp.json()["status"] == "approved"
        assert app_resp.json()["canonical_product_id"] == canon_xm5_id

        async with client.app.state.session_factory() as s:
            listing_app = await s.get(TrackedListing, lid_approve)
            cand_app_row = await s.get(EntityMatchCandidate, cand_approve_id)
            assert listing_app is not None and listing_app.canonical_product_id == canon_xm5_id
            assert cand_app_row is not None
            assert cand_app_row.status == "approved"
            assert cand_app_row.reviewed_by == "ops-lead"

        # 4b) Reject second candidate -> sticky even when title later becomes exact match and resolver reruns
        rej_resp = client.post(
            f"/api/v1/platform/entity-matches/{cand_reject_id}/decision",
            headers=headers,
            json={"decision": "rejected", "reviewed_by": "ops-lead"},
        )
        assert rej_resp.status_code == 200
        assert rej_resp.json()["status"] == "rejected"

        async with client.app.state.session_factory() as s:
            listing_rej = await s.get(TrackedListing, lid_reject)
            assert listing_rej is not None
            # Even if title would otherwise auto-match, human rejection must remain sticky
            listing_rej.title = "iPhone 16 128GB Chính hãng VN/A"
            await s.commit()

            await resolve_listing_canonical(s, lid_reject)
            await s.commit()

            refreshed_listing = await s.get(TrackedListing, lid_reject)
            refreshed_cand = await s.get(EntityMatchCandidate, cand_reject_id)
            assert refreshed_listing is not None and refreshed_listing.canonical_product_id is None
            assert refreshed_cand is not None
            assert refreshed_cand.status == "rejected"
            assert refreshed_cand.reviewed_by == "ops-lead"

        # 4c) Circuit reset transitions open -> half_open
        reset_resp = client.post(
            "/api/v1/platform/circuits/thegioididong.com/reset",
            headers=headers,
        )
        assert reset_resp.status_code == 200
        assert reset_resp.json()["state"] == "half_open"

        async with client.app.state.session_factory() as s:
            cb_row = await s.get(DomainCircuitState, "thegioididong.com")
            assert cb_row is not None and cb_row.state == "half_open"

        missing_reset = client.post(
            "/api/v1/platform/circuits/unknown-domain.example/reset",
            headers=headers,
        )
        assert missing_reset.status_code == 404


async def test_resolve_listing_canonical_routes_borderline_to_pending_review(tmp_path) -> None:
    db_file = tmp_path / "resolve_borderline.db"
    app = create_app(database_url=f"sqlite+aiosqlite:///{db_file}", ext_ingest_token="tok-res")
    now = datetime(2026, 12, 11, 13, 0, tzinfo=UTC)

    with TestClient(app) as client:
        async with client.app.state.session_factory() as s:
            canon = CanonicalProduct(
                slug="sony-wh-1000xm5",
                name="Tai nghe Sony WH-1000XM5",
                brand="Sony",
                model_code="WH-1000XM5",
                category="tech_appliance",
                standard_unit="chiếc",
                variant_key="base",
                normalized_name="sony wh-1000xm5",
                attributes_json={"reference_price_vnd": 5_990_000},
            )
            s.add(canon)
            await s.flush()

            lid_border, sku_border = await upsert_listing_and_sku(
                s,
                platform="tiki",
                platform_item_id="tiki-xm5-color",
                url="https://tiki.vn/tai-nghe-sony-wh-1000xm5-den-p999.html",
                title="Tai nghe Sony WH-1000XM5 Màu Đen Bạc",
                poll_mode="worker_24x7",
            )
            await record_observation_interval(
                s,
                sku_border,
                PriceObservation(
                    valid_from=now,
                    original_price_vnd=7_990_000,
                    selling_price_vnd=6_190_000,
                    source_type=SourceType.WORKER_API,
                ),
            )

            lid_exact, sku_exact = await upsert_listing_and_sku(
                s,
                platform="fptshop",
                platform_item_id="fpt-xm5-exact",
                url="https://fptshop.com.vn/phu-kien/tai-nghe-bluetooth-sony-wh-1000xm5",
                title="Tai nghe Bluetooth choàng đầu Sony WH-1000XM5",
                poll_mode="worker_24x7",
            )
            await record_observation_interval(
                s,
                sku_exact,
                PriceObservation(
                    valid_from=now,
                    original_price_vnd=7_990_000,
                    selling_price_vnd=6_490_000,
                    source_type=SourceType.WORKER_HTML,
                ),
            )
            await s.commit()

            border_res = await resolve_listing_canonical(s, lid_border)
            # Re-running resolver on pending_review must be idempotent without duplicate rows
            border_res_rerun = await resolve_listing_canonical(s, lid_border)
            exact_res = await resolve_listing_canonical(s, lid_exact)
            await s.commit()

            assert border_res is not None and border_res_rerun is not None
            assert border_res_rerun.decision == "pending_review"
            assert border_res.veto_reason is None
            assert 0.72 <= border_res.match_score < 0.90
            assert border_res.decision == "pending_review"

            border_listing = await s.get(TrackedListing, lid_border)
            assert border_listing is not None and border_listing.canonical_product_id is None

            cand_rows = (
                await s.scalars(
                    select(EntityMatchCandidate).where(
                        EntityMatchCandidate.listing_id == lid_border,
                        EntityMatchCandidate.candidate_canonical_id == canon.id,
                    )
                )
            ).all()
            assert len(cand_rows) == 1
            cand_row = cand_rows[0]
            assert cand_row.status == "pending_review"
            assert 0.72 <= cand_row.match_score < 0.90

            assert exact_res is not None
            assert exact_res.decision == "auto_approved"
            assert exact_res.match_score >= 0.90
            exact_listing = await s.get(TrackedListing, lid_exact)
            assert exact_listing is not None and exact_listing.canonical_product_id == canon.id


async def test_resolve_listing_canonical_infers_fmcg_and_refreshes_gold_snapshots_on_link_unlink(
    tmp_path,
) -> None:
    db_file = tmp_path / "gold_peer_sync.db"
    token = "tok-gold-sync"
    app = create_app(database_url=f"sqlite+aiosqlite:///{db_file}", ext_ingest_token=token)
    now = datetime(2026, 12, 11, 14, 0, tzinfo=UTC)

    with TestClient(app) as client:
        headers = {"Authorization": f"Bearer {token}"}
        async with client.app.state.session_factory() as s:
            # 1) FMCG canonical with "Skin Perfecting" and brand "Paula's Choice" (no generic VN keyword)
            canon_pc = CanonicalProduct(
                slug="paulas-choice-bha-118ml",
                name="Paula's Choice Skin Perfecting 2% BHA 118ml",
                brand="Paula's Choice",
                model_code="BHA-118",
                category="cosmetics_fmcg",
                standard_unit="chai 118ml",
                variant_key="base|118ml",
                normalized_name="paula's choice skin perfecting 2% bha 118ml",
            )
            canon_xm5 = CanonicalProduct(
                slug="sony-wh-1000xm5",
                name="Tai nghe Sony WH-1000XM5",
                brand="Sony",
                model_code="WH-1000XM5",
                category="tech_appliance",
                standard_unit="chiếc",
                variant_key="base",
                normalized_name="sony wh-1000xm5",
                attributes_json={"reference_price_vnd": 5_990_000},
            )
            s.add_all([canon_pc, canon_xm5])
            await s.flush()

            lid_pc, _ = await upsert_listing_and_sku(
                s,
                platform="tiki",
                platform_item_id="tiki-pc-bha",
                url="https://tiki.vn/paulas-choice-skin-perfecting-2-bha-p777.html",
                title="Paula's Choice Skin Perfecting 2% BHA 118ml",
                poll_mode="worker_24x7",
            )

            # 2) Seed sibling listing already linked to Sony XM5 with an initial Gold snapshot (peer_count=0)
            lid_peer1, sku_peer1 = await upsert_listing_and_sku(
                s,
                platform="tiki",
                platform_item_id="tiki-xm5-seed",
                url="https://tiki.vn/sony-wh-1000xm5-p100.html",
                title="Tai nghe Sony WH-1000XM5 Chính hãng",
                shop_name="Tiki Trading",
                poll_mode="worker_24x7",
                canonical_product_id=canon_xm5.id,
            )
            obs_peer1 = PriceObservation(
                valid_from=now,
                original_price_vnd=7_990_000,
                selling_price_vnd=5_990_000,
                source_type=SourceType.WORKER_API,
            )
            await record_observation_interval(s, sku_peer1, obs_peer1)
            await upsert_sku_deal_snapshot(s, sku_peer1, evaluate_sku_deal(obs_peer1, [], now_ts=now), now)

            # Borderline listing -> pending_review
            lid_border, sku_border = await upsert_listing_and_sku(
                s,
                platform="cellphones",
                platform_item_id="cps-xm5-border",
                url="https://cellphones.com.vn/tai-nghe-sony-wh-1000xm5.html",
                title="Tai nghe Sony WH-1000XM5 Màu Đen Bạc",
                shop_name="CellphoneS",
                poll_mode="worker_24x7",
            )
            await record_observation_interval(
                s,
                sku_border,
                PriceObservation(
                    valid_from=now,
                    original_price_vnd=7_990_000,
                    selling_price_vnd=5_590_000,
                    source_type=SourceType.WORKER_HTML,
                ),
            )

            # Exact listing -> auto_approved
            lid_auto, sku_auto = await upsert_listing_and_sku(
                s,
                platform="fptshop",
                platform_item_id="fpt-xm5-auto",
                url="https://fptshop.com.vn/phu-kien/tai-nghe-sony-wh-1000xm5",
                title="Tai nghe Bluetooth choàng đầu Sony WH-1000XM5",
                shop_name="FPT Shop",
                poll_mode="worker_24x7",
            )
            await record_observation_interval(
                s,
                sku_auto,
                PriceObservation(
                    valid_from=now,
                    original_price_vnd=7_990_000,
                    selling_price_vnd=5_490_000,
                    source_type=SourceType.WORKER_HTML,
                ),
            )
            await s.commit()

            # Verify FMCG category inference + Skin Perfecting not treated as accessory -> auto_approved
            pc_res = await resolve_listing_canonical(s, lid_pc)
            assert pc_res is not None
            assert pc_res.veto_reason is None
            assert pc_res.decision == "auto_approved"
            pc_listing = await s.get(TrackedListing, lid_pc)
            assert pc_listing is not None and pc_listing.canonical_product_id == canon_pc.id

            # Verify borderline creates pending_review without touching peer1 Gold snapshot
            border_res = await resolve_listing_canonical(s, lid_border)
            assert border_res is not None and border_res.decision == "pending_review"
            await s.commit()

            cand_border = await s.scalar(
                select(EntityMatchCandidate.id).where(
                    EntityMatchCandidate.listing_id == lid_border,
                    EntityMatchCandidate.candidate_canonical_id == canon_xm5.id,
                )
            )
            assert cand_border is not None

        # HITL approve borderline listing -> BOTH peer1 and borderline Gold snapshots refresh
        app_resp = client.post(
            f"/api/v1/platform/entity-matches/{cand_border}/decision",
            headers=headers,
            json={"decision": "approved", "reviewed_by": "ops-gold"},
        )
        assert app_resp.status_code == 200

        async with client.app.state.session_factory() as s:
            snap_peer1 = await s.get(SkuDealSnapshot, sku_peer1)
            snap_border = await s.get(SkuDealSnapshot, sku_border)
            assert snap_peer1 is not None
            assert snap_peer1.peer_count == 1
            assert snap_peer1.peer_min_price_vnd == 5_590_000
            assert snap_peer1.peer_min_shop == "CellphoneS (cellphones)"
            assert snap_border is not None
            assert snap_border.peer_count == 1
            assert snap_border.peer_min_price_vnd == 5_990_000

        # HITL reject -> unlinks lid_border and reverts BOTH Gold snapshots back to peer_count=0
        rej_resp = client.post(
            f"/api/v1/platform/entity-matches/{cand_border}/decision",
            headers=headers,
            json={"decision": "rejected", "reviewed_by": "ops-gold"},
        )
        assert rej_resp.status_code == 200

        async with client.app.state.session_factory() as s:
            snap_peer1_after_rej = await s.get(SkuDealSnapshot, sku_peer1)
            snap_border_after_rej = await s.get(SkuDealSnapshot, sku_border)
            assert snap_peer1_after_rej is not None
            assert snap_peer1_after_rej.peer_count == 0
            assert snap_peer1_after_rej.peer_min_price_vnd is None
            assert snap_border_after_rej is not None
            assert snap_border_after_rej.peer_count == 0

            # Auto-approved via resolve_listing_canonical also refreshes sibling Gold snapshots
            auto_res = await resolve_listing_canonical(s, lid_auto)
            await s.commit()
            assert auto_res is not None and auto_res.decision == "auto_approved"

            snap_peer1_after_auto = await s.get(SkuDealSnapshot, sku_peer1)
            snap_auto = await s.get(SkuDealSnapshot, sku_auto)
            assert snap_peer1_after_auto is not None
            assert snap_peer1_after_auto.peer_count == 1
            assert snap_peer1_after_auto.peer_min_price_vnd == 5_490_000
            assert snap_peer1_after_auto.peer_min_shop == "FPT Shop (fptshop)"
            assert snap_auto is not None
            assert snap_auto.peer_count == 1
            assert snap_auto.peer_min_price_vnd == 5_990_000
