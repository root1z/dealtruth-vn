"""Integration tests for additive data platform schema, Gold snapshots, and Alembic migration."""

import importlib.util
import inspect as py_inspect
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select

from dealtruth.db.repository import (
    upsert_canonical_product,
    upsert_listing_and_sku,
    upsert_sku_deal_snapshot,
)
from dealtruth.db.schema import SkuDealSnapshot, TrackedListing
from dealtruth.db.session import create_db_engine, create_session_factory, init_db
from dealtruth.engine.models import (
    BaselineStats,
    ConfidenceLevel,
    CrossShopSummary,
    DealAnalysisResult,
    DealVerdict,
    PriceBreakdown,
    TrapCode,
    TrapSignal,
)


def _create_legacy_sqlite_db(db_path: Path) -> None:
    con = sqlite3.connect(db_path)
    con.executescript(
        """
        CREATE TABLE canonical_products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            slug VARCHAR(128) NOT NULL UNIQUE,
            name VARCHAR(255) NOT NULL,
            brand VARCHAR(100) NOT NULL,
            model_code VARCHAR(100) NOT NULL,
            category VARCHAR(32) NOT NULL DEFAULT 'tech_appliance',
            standard_unit VARCHAR(64) NOT NULL DEFAULT 'sản phẩm',
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE tracked_listings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            canonical_product_id INTEGER REFERENCES canonical_products(id) ON DELETE SET NULL,
            platform VARCHAR(32) NOT NULL,
            platform_item_id VARCHAR(128) NOT NULL,
            shop_id VARCHAR(128) NOT NULL DEFAULT '',
            shop_name VARCHAR(255) NOT NULL DEFAULT '',
            is_official_mall BOOLEAN NOT NULL DEFAULT 0,
            title VARCHAR(512) NOT NULL DEFAULT '',
            url VARCHAR(1024) NOT NULL,
            thumbnail_url VARCHAR(1024) NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '',
            specs_json JSON NOT NULL DEFAULT '[]',
            poll_mode VARCHAR(32) NOT NULL DEFAULT 'extension_only',
            last_polled_at DATETIME,
            last_error_code VARCHAR(64),
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT uq_listing_platform_item UNIQUE (platform, platform_item_id)
        );
        CREATE TABLE tracked_skus (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            listing_id INTEGER NOT NULL REFERENCES tracked_listings(id) ON DELETE CASCADE,
            platform_sku_id VARCHAR(128) NOT NULL,
            sku_name VARCHAR(255) NOT NULL DEFAULT 'Mặc định',
            attributes_json JSON NOT NULL DEFAULT '{}',
            pack_quantity FLOAT NOT NULL DEFAULT 1.0,
            unit_label VARCHAR(64) NOT NULL DEFAULT 'sản phẩm',
            is_bait_candidate BOOLEAN NOT NULL DEFAULT 0,
            target_price_vnd INTEGER,
            alert_min_discount_pct FLOAT NOT NULL DEFAULT 8.0,
            watch_active BOOLEAN NOT NULL DEFAULT 1,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT uq_sku_listing_platform UNIQUE (listing_id, platform_sku_id)
        );
        CREATE TABLE price_intervals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sku_id INTEGER NOT NULL REFERENCES tracked_skus(id) ON DELETE CASCADE,
            valid_from DATETIME NOT NULL,
            valid_to DATETIME NOT NULL,
            last_confirmed_at DATETIME NOT NULL,
            original_price_vnd INTEGER NOT NULL,
            selling_price_vnd INTEGER NOT NULL,
            effective_public_price_vnd INTEGER NOT NULL,
            conditional_promo_price_vnd INTEGER NOT NULL,
            unit_effective_price_vnd INTEGER NOT NULL,
            shop_voucher_vnd INTEGER NOT NULL DEFAULT 0,
            platform_public_voucher_vnd INTEGER NOT NULL DEFAULT 0,
            est_shipping_vnd INTEGER NOT NULL DEFAULT 0,
            freeship_voucher_vnd INTEGER NOT NULL DEFAULT 0,
            public_vouchers_json JSON NOT NULL DEFAULT '[]',
            conditional_offers_json JSON NOT NULL DEFAULT '[]',
            pack_quantity FLOAT NOT NULL DEFAULT 1.0,
            unit_label VARCHAR(64) NOT NULL DEFAULT 'sản phẩm',
            gift_signature VARCHAR(32) NOT NULL DEFAULT 'none',
            gift_summary VARCHAR(512) NOT NULL DEFAULT '',
            stock_status VARCHAR(32) NOT NULL DEFAULT 'in_stock',
            source_type VARCHAR(32) NOT NULL DEFAULT 'extension_capture',
            source_confidence FLOAT NOT NULL DEFAULT 1.0,
            CONSTRAINT uq_price_interval_sku_start UNIQUE (sku_id, valid_from)
        );
        CREATE TABLE ingest_dead_letters (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source VARCHAR(64) NOT NULL,
            platform VARCHAR(32) NOT NULL DEFAULT 'unknown',
            error_reason VARCHAR(512) NOT NULL,
            raw_payload TEXT NOT NULL,
            received_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE alert_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sku_id INTEGER NOT NULL REFERENCES tracked_skus(id) ON DELETE CASCADE,
            alert_kind VARCHAR(32) NOT NULL,
            verdict VARCHAR(64) NOT NULL,
            effective_price_vnd INTEGER NOT NULL,
            old_normal_vnd INTEGER,
            message_text TEXT NOT NULL,
            sent_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE voucher_offers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            external_id VARCHAR(160) NOT NULL UNIQUE,
            source VARCHAR(32) NOT NULL DEFAULT 'accesstrade',
            platform VARCHAR(32) NOT NULL,
            scope VARCHAR(32) NOT NULL DEFAULT 'shop_public',
            shop_name VARCHAR(255) NOT NULL DEFAULT '',
            shop_name_norm VARCHAR(255) NOT NULL DEFAULT '',
            coupon_code VARCHAR(64) NOT NULL DEFAULT '',
            title VARCHAR(512) NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '',
            discount_type VARCHAR(24) NOT NULL DEFAULT 'fixed_vnd',
            discount_value FLOAT NOT NULL DEFAULT 0.0,
            max_discount_vnd INTEGER,
            min_spend_vnd INTEGER NOT NULL DEFAULT 0,
            category_hint VARCHAR(32) NOT NULL DEFAULT 'all',
            link VARCHAR(1024) NOT NULL DEFAULT '',
            aff_link VARCHAR(1024) NOT NULL DEFAULT '',
            start_time VARCHAR(32) NOT NULL DEFAULT '',
            end_time VARCHAR(32) NOT NULL DEFAULT '',
            active BOOLEAN NOT NULL DEFAULT 1,
            synced_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE affiliate_campaigns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            campaign_id VARCHAR(64) NOT NULL UNIQUE,
            merchant VARCHAR(128) NOT NULL DEFAULT '',
            platform VARCHAR(32) NOT NULL DEFAULT 'other',
            name VARCHAR(255) NOT NULL DEFAULT '',
            domain VARCHAR(255) NOT NULL DEFAULT '',
            approval VARCHAR(32) NOT NULL DEFAULT 'successful',
            synced_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE affiliate_clicks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            click_code VARCHAR(24) NOT NULL UNIQUE,
            platform VARCHAR(32) NOT NULL,
            source_channel VARCHAR(32) NOT NULL DEFAULT 'web',
            experiment_group VARCHAR(64) NOT NULL DEFAULT 'organic',
            is_golden_hour BOOLEAN NOT NULL DEFAULT 0,
            title VARCHAR(512) NOT NULL DEFAULT '',
            target_url VARCHAR(1024) NOT NULL,
            affiliate_url VARCHAR(1536) NOT NULL,
            short_link VARCHAR(512) NOT NULL DEFAULT '',
            tracking_mode VARCHAR(48) NOT NULL DEFAULT 'direct_unmonetized',
            voucher_code VARCHAR(64) NOT NULL DEFAULT '',
            utm_campaign VARCHAR(128) NOT NULL DEFAULT '',
            click_count INTEGER NOT NULL DEFAULT 0,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            last_clicked_at DATETIME
        );
        """
    )
    con.commit()
    con.close()


def _make_analysis(
    effective_price: int,
    *,
    clean_days: float = 24.5,
    verdict: DealVerdict = DealVerdict.GENUINE_DEEP_DEAL,
    traps: list[TrapSignal] | None = None,
) -> DealAnalysisResult:
    return DealAnalysisResult(
        verdict=verdict,
        confidence=ConfidenceLevel.HIGH,
        current_breakdown=PriceBreakdown(
            original_price_vnd=1_500_000,
            selling_price_vnd=effective_price + 50_000,
            effective_public_price_vnd=effective_price,
            conditional_promo_price_vnd=effective_price - 20_000,
            unit_effective_price_vnd=effective_price,
            shop_voucher_vnd=50_000,
        ),
        baseline=BaselineStats(
            old_normal_price_vnd=1_200_000,
            old_normal_unit_price_vnd=1_200_000,
            old_normal_selling_price_vnd=1_250_000,
            old_normal_net_voucher_vnd=50_000,
            mode_price_vnd=1_200_000,
            median_price_vnd=1_200_000,
            mode_dominant=True,
            mode_share=0.8,
            min_30d_price_vnd=effective_price,
            min_90d_price_vnd=effective_price,
            min_90d_unit_price_vnd=effective_price,
            clean_observed_days=clean_days,
            total_observed_days=clean_days,
            backfill_share=0.0,
            window_mode="full_90d",
        ),
        delta_vs_old_vnd=effective_price - 1_200_000,
        delta_vs_old_pct=round((effective_price - 1_200_000) / 1_200_000 * 100.0, 2),
        traps=traps or [],
        cross_shop=CrossShopSummary(peer_count=2, min_peer_price_vnd=1_100_000, min_peer_shop="Tiki"),
        summary_vi="Giảm thật so với nền cũ.",
    )


async def test_additive_schema_and_gold_snapshot_upsert(tmp_path) -> None:
    db_path = tmp_path / "legacy_upgrade.db"
    _create_legacy_sqlite_db(db_path)

    engine = create_db_engine(f"sqlite+aiosqlite:///{db_path}")
    await init_db(engine)
    # Must be idempotent when invoked repeatedly
    await init_db(engine)

    async with engine.connect() as conn:
        def _inspect_schema(sync_conn):
            insp = inspect(sync_conn)
            tables = set(insp.get_table_names())
            canonical_cols = {c["name"] for c in insp.get_columns("canonical_products")}
            listing_cols = {c["name"] for c in insp.get_columns("tracked_listings")}
            dlq_cols = {c["name"] for c in insp.get_columns("ingest_dead_letters")}
            pi_indexes = {idx["name"] for idx in insp.get_indexes("price_intervals")}
            return tables, canonical_cols, listing_cols, dlq_cols, pi_indexes

        tables, canonical_cols, listing_cols, dlq_cols, pi_indexes = await conn.run_sync(_inspect_schema)

    assert {
        "crawl_jobs",
        "crawl_runs",
        "domain_circuit_states",
        "parser_health_metrics",
        "entity_match_candidates",
        "sku_deal_snapshots",
    }.issubset(tables)
    assert {"variant_key", "normalized_name", "attributes_json"}.issubset(canonical_cols)
    assert {
        "domain_host",
        "crawl_tier",
        "next_poll_at",
        "consecutive_failures",
        "extension_claimed_until",
        "source_trust_score",
    }.issubset(listing_cols)
    assert {"error_code", "schema_version", "job_id", "replay_status"}.issubset(dlq_cols)
    assert {"ix_price_interval_valid_to", "ix_price_interval_sku_last_conf"}.issubset(pi_indexes)

    sf = create_session_factory(engine)
    obs_ts1 = datetime(2026, 12, 11, 8, 0, tzinfo=UTC)
    obs_ts2 = datetime(2026, 12, 11, 10, 0, tzinfo=UTC)

    async with sf() as session:
        cid = await upsert_canonical_product(
            session,
            slug="sony-wh-1000xm5",
            name="Sony WH-1000XM5",
            brand="Sony",
            model_code="WH-1000XM5",
        )
        lid, sku_id = await upsert_listing_and_sku(
            session,
            platform="tgdd",
            platform_item_id="xm5-1",
            url="https://www.thegioididong.com/tai-nghe/sony-wh-1000xm5",
            title="Sony WH-1000XM5",
            canonical_product_id=cid,
        )
        domain_host = await session.scalar(select(TrackedListing.domain_host).where(TrackedListing.id == lid))
        assert domain_host == "thegioididong.com"

        await upsert_sku_deal_snapshot(
            session,
            sku_id,
            _make_analysis(
                950_000,
                clean_days=24.5,
                traps=[
                    TrapSignal(
                        code=TrapCode.T1_MSRP_INFLATION,
                        severity="warning",
                        message="Giá niêm yết cao ảo.",
                    )
                ],
            ),
            obs_ts1,
        )
        await upsert_sku_deal_snapshot(
            session,
            sku_id,
            _make_analysis(890_000, clean_days=25.25),
            obs_ts2,
        )
        await session.commit()

        rows = (
            await session.execute(
                select(
                    SkuDealSnapshot.sku_id,
                    SkuDealSnapshot.effective_public_price_vnd,
                    SkuDealSnapshot.clean_observed_days,
                    SkuDealSnapshot.traps_json,
                ).where(SkuDealSnapshot.sku_id == sku_id)
            )
        ).all()
        assert len(rows) == 1
        assert rows[0].effective_public_price_vnd == 890_000
        assert isinstance(rows[0].clean_observed_days, float)
        assert rows[0].clean_observed_days == 25.25
        assert rows[0].traps_json == []

    await engine.dispose()


def test_alembic_migration_script_parses_with_additive_operations(tmp_path, monkeypatch) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    migration_path = repo_root / "apps/api/alembic/versions/0001_data_platform_v1.py"
    assert migration_path.exists(), f"Missing migration file: {migration_path}"

    spec = importlib.util.spec_from_file_location("m0001", migration_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    assert callable(getattr(mod, "upgrade", None))
    assert callable(getattr(mod, "downgrade", None))
    assert mod.revision == "0001_data_platform_v1"
    assert mod.down_revision is None

    upgrade_src = py_inspect.getsource(mod.upgrade)
    assert "drop_table" not in upgrade_src
    assert 'dialect.name == "postgresql"' in py_inspect.getsource(mod)

    db_path = tmp_path / "alembic_upgrade.db"
    _create_legacy_sqlite_db(db_path)

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
    from dealtruth.config import get_settings

    get_settings.cache_clear()
    try:
        alembic_cfg = Config(str(repo_root / "apps/api/alembic.ini"))
        command.upgrade(alembic_cfg, "head")
        con = sqlite3.connect(db_path)
        try:
            tables = {
                r[0]
                for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            indexes = {
                r[0]
                for r in con.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
            }
        finally:
            con.close()

        assert {
            "crawl_jobs",
            "crawl_runs",
            "domain_circuit_states",
            "parser_health_metrics",
            "entity_match_candidates",
            "sku_deal_snapshots",
        }.issubset(tables)
        assert "uq_crawl_jobs_active_dedupe" in indexes

        # Downgrade removes only additive v1 tables while preserving legacy tables
        command.downgrade(alembic_cfg, "base")
        con = sqlite3.connect(db_path)
        try:
            tables_after = {
                r[0]
                for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
        finally:
            con.close()
        assert {"canonical_products", "tracked_listings", "price_intervals"}.issubset(tables_after)
        assert "crawl_jobs" not in tables_after
    finally:
        get_settings.cache_clear()
