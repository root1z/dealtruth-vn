"""Additive data platform schema v1 (Silver/Gold tables, CrawlQueue, PG indexes).

Revision ID: 0001_data_platform_v1
Revises:
Create Date: 2026-12-11 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op
from sqlalchemy.dialects import postgresql

revision: str = "0001_data_platform_v1"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
BIGINT_PK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def _existing_tables() -> set[str]:
    if context.is_offline_mode():
        return {
            "canonical_products",
            "tracked_listings",
            "tracked_skus",
            "price_intervals",
            "ingest_dead_letters",
        }
    return set(sa.inspect(op.get_bind()).get_table_names())


def _existing_columns(table_name: str) -> set[str]:
    if context.is_offline_mode():
        return set()
    return {col["name"] for col in sa.inspect(op.get_bind()).get_columns(table_name)}


def _existing_indexes(table_name: str) -> set[str]:
    if context.is_offline_mode():
        return set()
    return {idx["name"] for idx in sa.inspect(op.get_bind()).get_indexes(table_name) if idx.get("name")}


def _create_baseline_tables_if_missing(existing_tables: set[str]) -> None:
    """Create legacy baseline tables only when migrating an empty database from scratch."""
    if "canonical_products" not in existing_tables:
        op.create_table(
            "canonical_products",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("slug", sa.String(128), nullable=False, unique=True),
            sa.Column("name", sa.String(255), nullable=False),
            sa.Column("brand", sa.String(100), nullable=False),
            sa.Column("model_code", sa.String(100), nullable=False),
            sa.Column("category", sa.String(32), nullable=False, server_default="tech_appliance"),
            sa.Column("standard_unit", sa.String(64), nullable=False, server_default="sản phẩm"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    if "tracked_listings" not in existing_tables:
        op.create_table(
            "tracked_listings",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column(
                "canonical_product_id",
                sa.Integer(),
                sa.ForeignKey("canonical_products.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("platform", sa.String(32), nullable=False),
            sa.Column("platform_item_id", sa.String(128), nullable=False),
            sa.Column("shop_id", sa.String(128), nullable=False, server_default=""),
            sa.Column("shop_name", sa.String(255), nullable=False, server_default=""),
            sa.Column("is_official_mall", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("title", sa.String(512), nullable=False, server_default=""),
            sa.Column("url", sa.String(1024), nullable=False),
            sa.Column("thumbnail_url", sa.String(1024), nullable=False, server_default=""),
            sa.Column("description", sa.Text(), nullable=False, server_default=""),
            sa.Column("specs_json", JSON_TYPE, nullable=False, server_default=sa.text("'[]'")),
            sa.Column("poll_mode", sa.String(32), nullable=False, server_default="extension_only"),
            sa.Column("last_polled_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_error_code", sa.String(64), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("platform", "platform_item_id", name="uq_listing_platform_item"),
        )
        op.create_index("ix_listing_poll_mode", "tracked_listings", ["poll_mode"])
    if "tracked_skus" not in existing_tables:
        op.create_table(
            "tracked_skus",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column(
                "listing_id",
                sa.Integer(),
                sa.ForeignKey("tracked_listings.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("platform_sku_id", sa.String(128), nullable=False),
            sa.Column("sku_name", sa.String(255), nullable=False, server_default="Mặc định"),
            sa.Column("attributes_json", JSON_TYPE, nullable=False, server_default=sa.text("'{}'")),
            sa.Column("pack_quantity", sa.Float(), nullable=False, server_default="1.0"),
            sa.Column("unit_label", sa.String(64), nullable=False, server_default="sản phẩm"),
            sa.Column("is_bait_candidate", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("target_price_vnd", sa.Integer(), nullable=True),
            sa.Column("alert_min_discount_pct", sa.Float(), nullable=False, server_default="8.0"),
            sa.Column("watch_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("listing_id", "platform_sku_id", name="uq_sku_listing_platform"),
        )
    if "price_intervals" not in existing_tables:
        op.create_table(
            "price_intervals",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column(
                "sku_id",
                sa.Integer(),
                sa.ForeignKey("tracked_skus.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
            sa.Column("valid_to", sa.DateTime(timezone=True), nullable=False),
            sa.Column("last_confirmed_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("original_price_vnd", sa.Integer(), nullable=False),
            sa.Column("selling_price_vnd", sa.Integer(), nullable=False),
            sa.Column("effective_public_price_vnd", sa.Integer(), nullable=False),
            sa.Column("conditional_promo_price_vnd", sa.Integer(), nullable=False),
            sa.Column("unit_effective_price_vnd", sa.Integer(), nullable=False),
            sa.Column("shop_voucher_vnd", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("platform_public_voucher_vnd", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("est_shipping_vnd", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("freeship_voucher_vnd", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("public_vouchers_json", JSON_TYPE, nullable=False, server_default=sa.text("'[]'")),
            sa.Column("conditional_offers_json", JSON_TYPE, nullable=False, server_default=sa.text("'[]'")),
            sa.Column("pack_quantity", sa.Float(), nullable=False, server_default="1.0"),
            sa.Column("unit_label", sa.String(64), nullable=False, server_default="sản phẩm"),
            sa.Column("gift_signature", sa.String(32), nullable=False, server_default="none"),
            sa.Column("gift_summary", sa.String(512), nullable=False, server_default=""),
            sa.Column("stock_status", sa.String(32), nullable=False, server_default="in_stock"),
            sa.Column("source_type", sa.String(32), nullable=False, server_default="extension_capture"),
            sa.Column("source_confidence", sa.Float(), nullable=False, server_default="1.0"),
            sa.UniqueConstraint("sku_id", "valid_from", name="uq_price_interval_sku_start"),
        )
        op.create_index("ix_price_interval_sku_valid", "price_intervals", ["sku_id", "valid_from", "valid_to"])
    if "ingest_dead_letters" not in existing_tables:
        op.create_table(
            "ingest_dead_letters",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("source", sa.String(64), nullable=False),
            sa.Column("platform", sa.String(32), nullable=False, server_default="unknown"),
            sa.Column("error_reason", sa.String(512), nullable=False),
            sa.Column("raw_payload", sa.Text(), nullable=False),
            sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        )
    if "alert_events" not in existing_tables:
        op.create_table(
            "alert_events",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column(
                "sku_id",
                sa.Integer(),
                sa.ForeignKey("tracked_skus.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("alert_kind", sa.String(32), nullable=False),
            sa.Column("verdict", sa.String(64), nullable=False),
            sa.Column("effective_price_vnd", sa.Integer(), nullable=False),
            sa.Column("old_normal_vnd", sa.Integer(), nullable=True),
            sa.Column("message_text", sa.Text(), nullable=False),
            sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_alert_sku_sent", "alert_events", ["sku_id", "alert_kind", "sent_at"])
    if "voucher_offers" not in existing_tables:
        op.create_table(
            "voucher_offers",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("external_id", sa.String(160), nullable=False, unique=True),
            sa.Column("source", sa.String(32), nullable=False, server_default="accesstrade"),
            sa.Column("platform", sa.String(32), nullable=False),
            sa.Column("scope", sa.String(32), nullable=False, server_default="shop_public"),
            sa.Column("shop_name", sa.String(255), nullable=False, server_default=""),
            sa.Column("shop_name_norm", sa.String(255), nullable=False, server_default=""),
            sa.Column("coupon_code", sa.String(64), nullable=False, server_default=""),
            sa.Column("title", sa.String(512), nullable=False, server_default=""),
            sa.Column("description", sa.Text(), nullable=False, server_default=""),
            sa.Column("discount_type", sa.String(24), nullable=False, server_default="fixed_vnd"),
            sa.Column("discount_value", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("max_discount_vnd", sa.Integer(), nullable=True),
            sa.Column("min_spend_vnd", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("category_hint", sa.String(32), nullable=False, server_default="all"),
            sa.Column("link", sa.String(1024), nullable=False, server_default=""),
            sa.Column("aff_link", sa.String(1024), nullable=False, server_default=""),
            sa.Column("start_time", sa.String(32), nullable=False, server_default=""),
            sa.Column("end_time", sa.String(32), nullable=False, server_default=""),
            sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_voucher_platform_active", "voucher_offers", ["platform", "active"])
        op.create_index("ix_voucher_shop_norm", "voucher_offers", ["shop_name_norm"])
        op.create_index("ix_voucher_offers_platform", "voucher_offers", ["platform"])
        op.create_index("ix_voucher_offers_coupon_code", "voucher_offers", ["coupon_code"])
    if "affiliate_campaigns" not in existing_tables:
        op.create_table(
            "affiliate_campaigns",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("campaign_id", sa.String(64), nullable=False, unique=True),
            sa.Column("merchant", sa.String(128), nullable=False, server_default=""),
            sa.Column("platform", sa.String(32), nullable=False, server_default="other"),
            sa.Column("name", sa.String(255), nullable=False, server_default=""),
            sa.Column("domain", sa.String(255), nullable=False, server_default=""),
            sa.Column("approval", sa.String(32), nullable=False, server_default="successful"),
            sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_affiliate_campaigns_platform", "affiliate_campaigns", ["platform"])
    if "affiliate_clicks" not in existing_tables:
        op.create_table(
            "affiliate_clicks",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("click_code", sa.String(24), nullable=False),
            sa.Column("platform", sa.String(32), nullable=False),
            sa.Column("source_channel", sa.String(32), nullable=False, server_default="web"),
            sa.Column("experiment_group", sa.String(64), nullable=False, server_default="organic"),
            sa.Column("is_golden_hour", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("title", sa.String(512), nullable=False, server_default=""),
            sa.Column("target_url", sa.String(1024), nullable=False),
            sa.Column("affiliate_url", sa.String(1536), nullable=False),
            sa.Column("short_link", sa.String(512), nullable=False, server_default=""),
            sa.Column("tracking_mode", sa.String(48), nullable=False, server_default="direct_unmonetized"),
            sa.Column("voucher_code", sa.String(64), nullable=False, server_default=""),
            sa.Column("utm_campaign", sa.String(128), nullable=False, server_default=""),
            sa.Column("click_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("last_clicked_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_aff_click_exp_group", "affiliate_clicks", ["experiment_group"])
        op.create_index("ix_affiliate_clicks_click_code", "affiliate_clicks", ["click_code"], unique=True)
        op.create_index("ix_affiliate_clicks_platform", "affiliate_clicks", ["platform"])


def upgrade() -> None:
    """Apply additive v1 data platform columns, indexes, and tables."""
    existing_tables = _existing_tables()
    if not context.is_offline_mode():
        _create_baseline_tables_if_missing(existing_tables)
        existing_tables = _existing_tables()

    if op.get_bind().dialect.name == "postgresql":
        op.execute(sa.text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))

    # 1. Additive columns and indexes on canonical_products
    canonical_cols = _existing_columns("canonical_products")
    if "variant_key" not in canonical_cols:
        op.add_column(
            "canonical_products",
            sa.Column("variant_key", sa.String(128), nullable=False, server_default=""),
        )
    if "normalized_name" not in canonical_cols:
        op.add_column(
            "canonical_products",
            sa.Column("normalized_name", sa.String(255), nullable=False, server_default=""),
        )
    if "attributes_json" not in canonical_cols:
        op.add_column(
            "canonical_products",
            sa.Column("attributes_json", JSON_TYPE, nullable=False, server_default=sa.text("'{}'")),
        )
    canonical_indexes = _existing_indexes("canonical_products")
    if "ix_canonical_brand_cat" not in canonical_indexes:
        op.create_index("ix_canonical_brand_cat", "canonical_products", ["brand", "category"])
    if (
        op.get_bind().dialect.name == "postgresql"
        and "ix_canonical_norm_name_trgm" not in canonical_indexes
    ):
        op.create_index(
            "ix_canonical_norm_name_trgm",
            "canonical_products",
            ["normalized_name"],
            postgresql_using="gin",
            postgresql_ops={"normalized_name": "gin_trgm_ops"},
        )

    # 2. Additive columns and indexes on tracked_listings
    listing_cols = _existing_columns("tracked_listings")
    if "domain_host" not in listing_cols:
        op.add_column(
            "tracked_listings",
            sa.Column("domain_host", sa.String(128), nullable=False, server_default=""),
        )
    if "crawl_tier" not in listing_cols:
        op.add_column(
            "tracked_listings",
            sa.Column("crawl_tier", sa.String(16), nullable=False, server_default="warm"),
        )
    if "next_poll_at" not in listing_cols:
        op.add_column("tracked_listings", sa.Column("next_poll_at", sa.DateTime(timezone=True), nullable=True))
    if "consecutive_failures" not in listing_cols:
        op.add_column(
            "tracked_listings",
            sa.Column("consecutive_failures", sa.Integer(), nullable=False, server_default="0"),
        )
    if "extension_claimed_until" not in listing_cols:
        op.add_column(
            "tracked_listings",
            sa.Column("extension_claimed_until", sa.DateTime(timezone=True), nullable=True),
        )
    if "source_trust_score" not in listing_cols:
        op.add_column(
            "tracked_listings",
            sa.Column("source_trust_score", sa.Double(), nullable=False, server_default="1.0"),
        )
    listing_indexes = _existing_indexes("tracked_listings")
    if "ix_listing_canonical_id" not in listing_indexes:
        op.create_index("ix_listing_canonical_id", "tracked_listings", ["canonical_product_id"])
    if "ix_listing_frontier_due" not in listing_indexes:
        op.create_index(
            "ix_listing_frontier_due",
            "tracked_listings",
            ["poll_mode", "crawl_tier", "next_poll_at"],
        )
    if "ix_listing_domain_host" not in listing_indexes:
        op.create_index("ix_listing_domain_host", "tracked_listings", ["domain_host"])

    # 3. Additive indexes on price_intervals
    pi_indexes = _existing_indexes("price_intervals")
    if "ix_price_interval_valid_to" not in pi_indexes:
        op.create_index("ix_price_interval_valid_to", "price_intervals", [sa.desc("valid_to")])
    if "ix_price_interval_sku_last_conf" not in pi_indexes:
        op.create_index(
            "ix_price_interval_sku_last_conf",
            "price_intervals",
            ["sku_id", sa.desc("last_confirmed_at")],
        )
    if (
        op.get_bind().dialect.name == "postgresql"
        and "ix_price_interval_valid_from_brin" not in pi_indexes
    ):
        op.create_index(
            "ix_price_interval_valid_from_brin",
            "price_intervals",
            ["valid_from"],
            postgresql_using="brin",
        )

    # 4. Additive columns and index on ingest_dead_letters
    dlq_cols = _existing_columns("ingest_dead_letters")
    if "error_code" not in dlq_cols:
        op.add_column(
            "ingest_dead_letters",
            sa.Column("error_code", sa.String(64), nullable=False, server_default="UNKNOWN"),
        )
    if "schema_version" not in dlq_cols:
        op.add_column(
            "ingest_dead_letters",
            sa.Column("schema_version", sa.String(16), nullable=False, server_default="1.0"),
        )
    if "job_id" not in dlq_cols:
        op.add_column("ingest_dead_letters", sa.Column("job_id", sa.BigInteger(), nullable=True))
    if "replay_status" not in dlq_cols:
        op.add_column(
            "ingest_dead_letters",
            sa.Column("replay_status", sa.String(24), nullable=False, server_default="pending"),
        )
    dlq_indexes = _existing_indexes("ingest_dead_letters")
    if "ix_dlq_platform_received" not in dlq_indexes:
        op.create_index(
            "ix_dlq_platform_received",
            "ingest_dead_letters",
            ["platform", sa.desc("received_at")],
        )

    # 5. Create 6 new tables
    if "crawl_jobs" not in existing_tables:
        op.create_table(
            "crawl_jobs",
            sa.Column("id", BIGINT_PK, primary_key=True, autoincrement=True),
            sa.Column("job_type", sa.String(32), nullable=False),
            sa.Column("dedupe_key", sa.String(160), nullable=False),
            sa.Column(
                "listing_id",
                sa.Integer(),
                sa.ForeignKey("tracked_listings.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("platform", sa.String(32), nullable=False),
            sa.Column("domain_host", sa.String(128), nullable=False),
            sa.Column("target_url", sa.String(1024), nullable=False),
            sa.Column("crawl_tier", sa.String(16), nullable=False, server_default="warm"),
            sa.Column("priority", sa.SmallInteger(), nullable=False, server_default="50"),
            sa.Column("status", sa.String(24), nullable=False, server_default="queued"),
            sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("leased_until", sa.DateTime(timezone=True), nullable=True),
            sa.Column("leased_by", sa.String(64), nullable=True),
            sa.Column("attempt_count", sa.SmallInteger(), nullable=False, server_default="0"),
            sa.Column("max_attempts", sa.SmallInteger(), nullable=False, server_default="3"),
            sa.Column("last_error_code", sa.String(64), nullable=True),
            sa.Column("payload_json", JSON_TYPE, nullable=False, server_default=sa.text("'{}'")),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_crawl_jobs_claim",
            "crawl_jobs",
            ["status", "domain_host", "priority", "scheduled_at"],
        )
        op.create_index("ix_crawl_jobs_lease", "crawl_jobs", ["status", "leased_until"])
        if op.get_bind().dialect.name == "postgresql":
            op.create_index(
                "uq_crawl_jobs_active_dedupe",
                "crawl_jobs",
                ["dedupe_key"],
                unique=True,
                postgresql_where=sa.text("status IN ('queued', 'leased')"),
            )
        else:
            op.create_index(
                "uq_crawl_jobs_active_dedupe",
                "crawl_jobs",
                ["dedupe_key"],
                unique=True,
                sqlite_where=sa.text("status IN ('queued', 'leased')"),
            )

    if "crawl_runs" not in existing_tables:
        op.create_table(
            "crawl_runs",
            sa.Column("id", BIGINT_PK, primary_key=True, autoincrement=True),
            sa.Column("worker_id", sa.String(64), nullable=False),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("jobs_claimed", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("jobs_ok", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("jobs_waf", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("jobs_error", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("snapshots_archived", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        )

    if "domain_circuit_states" not in existing_tables:
        op.create_table(
            "domain_circuit_states",
            sa.Column("domain_host", sa.String(128), primary_key=True),
            sa.Column("platform", sa.String(32), nullable=False),
            sa.Column("state", sa.String(16), nullable=False, server_default="closed"),
            sa.Column("consecutive_waf", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("window_requests", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("window_waf", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("trip_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("opened_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("cooldown_until", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_probe_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )

    if "parser_health_metrics" not in existing_tables:
        op.create_table(
            "parser_health_metrics",
            sa.Column("id", BIGINT_PK, primary_key=True, autoincrement=True),
            sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
            sa.Column("platform", sa.String(32), nullable=False),
            sa.Column("extractor_version", sa.String(32), nullable=False),
            sa.Column("requests_total", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("ok_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("waf_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("http_error_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("parse_error_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("zero_price_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("missing_title_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("missing_orig_price_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("missing_thumb_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("missing_specs_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("latency_sum_ms", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("latency_max_ms", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint(
                "window_start",
                "platform",
                "extractor_version",
                name="uq_parser_health_window_plat_ver",
            ),
        )

    if "entity_match_candidates" not in existing_tables:
        op.create_table(
            "entity_match_candidates",
            sa.Column("id", BIGINT_PK, primary_key=True, autoincrement=True),
            sa.Column(
                "listing_id",
                sa.Integer(),
                sa.ForeignKey("tracked_listings.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "candidate_canonical_id",
                sa.Integer(),
                sa.ForeignKey("canonical_products.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("match_score", sa.Double(), nullable=False),
            sa.Column("veto_reason", sa.String(128), nullable=True),
            sa.Column("feature_breakdown_json", JSON_TYPE, nullable=False, server_default=sa.text("'{}'")),
            sa.Column("status", sa.String(24), nullable=False, server_default="pending_review"),
            sa.Column("reviewed_by", sa.String(64), nullable=True),
            sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint(
                "listing_id",
                "candidate_canonical_id",
                name="uq_entity_match_listing_canonical",
            ),
        )
        op.create_index(
            "ix_em_status_score",
            "entity_match_candidates",
            ["status", sa.desc("match_score")],
        )

    if "sku_deal_snapshots" not in existing_tables:
        op.create_table(
            "sku_deal_snapshots",
            sa.Column(
                "sku_id",
                sa.Integer(),
                sa.ForeignKey("tracked_skus.id", ondelete="CASCADE"),
                primary_key=True,
            ),
            sa.Column("verdict", sa.String(64), nullable=False),
            sa.Column("confidence", sa.String(16), nullable=False),
            sa.Column("effective_public_price_vnd", sa.Integer(), nullable=False),
            sa.Column("selling_price_vnd", sa.Integer(), nullable=False),
            sa.Column("original_price_vnd", sa.Integer(), nullable=False),
            sa.Column("conditional_promo_price_vnd", sa.Integer(), nullable=False),
            sa.Column("old_normal_price_vnd", sa.Integer(), nullable=True),
            sa.Column("min_30d_price_vnd", sa.Integer(), nullable=True),
            sa.Column("min_90d_price_vnd", sa.Integer(), nullable=True),
            sa.Column("delta_vs_old_vnd", sa.Integer(), nullable=True),
            sa.Column("delta_vs_old_pct", sa.Double(), nullable=True),
            sa.Column("traps_json", JSON_TYPE, nullable=False, server_default=sa.text("'[]'")),
            sa.Column("summary_vi", sa.Text(), nullable=False, server_default=""),
            sa.Column("clean_observed_days", sa.Double(), nullable=False, server_default="0.0"),
            sa.Column("peer_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("peer_min_price_vnd", sa.Integer(), nullable=True),
            sa.Column("peer_min_shop", sa.String(255), nullable=True),
            sa.Column("last_observed_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_gold_verdict_delta",
            "sku_deal_snapshots",
            ["verdict", "delta_vs_old_pct"],
        )


def downgrade() -> None:
    """Revert additive v1 data platform tables, indexes, and columns."""
    op.drop_index("ix_gold_verdict_delta", table_name="sku_deal_snapshots")
    op.drop_table("sku_deal_snapshots")

    op.drop_index("ix_em_status_score", table_name="entity_match_candidates")
    op.drop_table("entity_match_candidates")

    op.drop_table("parser_health_metrics")
    op.drop_table("domain_circuit_states")
    op.drop_table("crawl_runs")

    op.drop_index("uq_crawl_jobs_active_dedupe", table_name="crawl_jobs")
    op.drop_index("ix_crawl_jobs_lease", table_name="crawl_jobs")
    op.drop_index("ix_crawl_jobs_claim", table_name="crawl_jobs")
    op.drop_table("crawl_jobs")

    op.drop_index("ix_dlq_platform_received", table_name="ingest_dead_letters")
    op.drop_column("ingest_dead_letters", "replay_status")
    op.drop_column("ingest_dead_letters", "job_id")
    op.drop_column("ingest_dead_letters", "schema_version")
    op.drop_column("ingest_dead_letters", "error_code")

    if op.get_bind().dialect.name == "postgresql":
        op.drop_index("ix_price_interval_valid_from_brin", table_name="price_intervals")
    op.drop_index("ix_price_interval_sku_last_conf", table_name="price_intervals")
    op.drop_index("ix_price_interval_valid_to", table_name="price_intervals")

    op.drop_index("ix_listing_domain_host", table_name="tracked_listings")
    op.drop_index("ix_listing_frontier_due", table_name="tracked_listings")
    op.drop_index("ix_listing_canonical_id", table_name="tracked_listings")
    op.drop_column("tracked_listings", "source_trust_score")
    op.drop_column("tracked_listings", "extension_claimed_until")
    op.drop_column("tracked_listings", "consecutive_failures")
    op.drop_column("tracked_listings", "next_poll_at")
    op.drop_column("tracked_listings", "crawl_tier")
    op.drop_column("tracked_listings", "domain_host")

    if op.get_bind().dialect.name == "postgresql":
        op.drop_index("ix_canonical_norm_name_trgm", table_name="canonical_products")
    op.drop_index("ix_canonical_brand_cat", table_name="canonical_products")
    op.drop_column("canonical_products", "attributes_json")
    op.drop_column("canonical_products", "normalized_name")
    op.drop_column("canonical_products", "variant_key")
