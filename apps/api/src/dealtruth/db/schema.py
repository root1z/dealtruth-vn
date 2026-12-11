"""SQLAlchemy 2.0 ORM schema compatible with PostgreSQL 16 and SQLite."""

from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Double,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    desc,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

JSONType = JSON().with_variant(JSONB(), "postgresql")
BigIntPK = BigInteger().with_variant(Integer(), "sqlite")


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Declarative base for all ORM tables."""


class CanonicalProduct(Base):
    __tablename__ = "canonical_products"
    __table_args__ = (
        Index("ix_canonical_brand_cat", "brand", "category"),
        Index(
            "ix_canonical_norm_name_trgm",
            "normalized_name",
            postgresql_using="gin",
            postgresql_ops={"normalized_name": "gin_trgm_ops"},
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    brand: Mapped[str] = mapped_column(String(100), nullable=False)
    model_code: Mapped[str] = mapped_column(String(100), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="tech_appliance")
    standard_unit: Mapped[str] = mapped_column(String(64), nullable=False, default="sản phẩm")
    variant_key: Mapped[str] = mapped_column(String(128), nullable=False, default="", server_default="")
    normalized_name: Mapped[str] = mapped_column(String(255), nullable=False, default="", server_default="")
    attributes_json: Mapped[dict] = mapped_column(
        JSONType, nullable=False, default=dict, server_default=text("'{}'")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    listings: Mapped[list["TrackedListing"]] = relationship(back_populates="canonical_product")


class TrackedListing(Base):
    __tablename__ = "tracked_listings"
    __table_args__ = (
        UniqueConstraint("platform", "platform_item_id", name="uq_listing_platform_item"),
        Index("ix_listing_poll_mode", "poll_mode"),
        Index("ix_listing_canonical_id", "canonical_product_id"),
        Index("ix_listing_frontier_due", "poll_mode", "crawl_tier", "next_poll_at"),
        Index("ix_listing_domain_host", "domain_host"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    canonical_product_id: Mapped[int | None] = mapped_column(
        ForeignKey("canonical_products.id", ondelete="SET NULL"), nullable=True
    )
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    platform_item_id: Mapped[str] = mapped_column(String(128), nullable=False)
    shop_id: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    shop_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    is_official_mall: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    url: Mapped[str] = mapped_column(String(1024), nullable=False)
    thumbnail_url: Mapped[str] = mapped_column(String(1024), nullable=False, default="")
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    specs_json: Mapped[list] = mapped_column(JSONType, nullable=False, default=list)
    poll_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="extension_only")
    last_polled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    domain_host: Mapped[str] = mapped_column(String(128), nullable=False, default="", server_default="")
    crawl_tier: Mapped[str] = mapped_column(String(16), nullable=False, default="warm", server_default="warm")
    next_poll_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    extension_claimed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_trust_score: Mapped[float] = mapped_column(Double, nullable=False, default=1.0, server_default="1.0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    canonical_product: Mapped["CanonicalProduct | None"] = relationship(back_populates="listings")
    skus: Mapped[list["TrackedSku"]] = relationship(back_populates="listing", cascade="all, delete-orphan")


class TrackedSku(Base):
    __tablename__ = "tracked_skus"
    __table_args__ = (UniqueConstraint("listing_id", "platform_sku_id", name="uq_sku_listing_platform"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    listing_id: Mapped[int] = mapped_column(
        ForeignKey("tracked_listings.id", ondelete="CASCADE"), nullable=False
    )
    platform_sku_id: Mapped[str] = mapped_column(String(128), nullable=False)
    sku_name: Mapped[str] = mapped_column(String(255), nullable=False, default="Mặc định")
    attributes_json: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    pack_quantity: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    unit_label: Mapped[str] = mapped_column(String(64), nullable=False, default="sản phẩm")
    is_bait_candidate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    target_price_vnd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    alert_min_discount_pct: Mapped[float] = mapped_column(Float, nullable=False, default=8.0)
    watch_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    listing: Mapped["TrackedListing"] = relationship(back_populates="skus")
    price_intervals: Mapped[list["PriceInterval"]] = relationship(
        back_populates="sku", cascade="all, delete-orphan"
    )
    alert_events: Mapped[list["AlertEvent"]] = relationship(
        back_populates="sku", cascade="all, delete-orphan"
    )


class PriceInterval(Base):
    __tablename__ = "price_intervals"
    __table_args__ = (
        UniqueConstraint("sku_id", "valid_from", name="uq_price_interval_sku_start"),
        Index("ix_price_interval_sku_valid", "sku_id", "valid_from", "valid_to"),
        Index("ix_price_interval_valid_to", desc("valid_to")),
        Index("ix_price_interval_sku_last_conf", "sku_id", desc("last_confirmed_at")),
        Index("ix_price_interval_valid_from_brin", "valid_from", postgresql_using="brin"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sku_id: Mapped[int] = mapped_column(
        ForeignKey("tracked_skus.id", ondelete="CASCADE"), nullable=False
    )
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    valid_to: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    original_price_vnd: Mapped[int] = mapped_column(Integer, nullable=False)
    selling_price_vnd: Mapped[int] = mapped_column(Integer, nullable=False)
    effective_public_price_vnd: Mapped[int] = mapped_column(Integer, nullable=False)
    conditional_promo_price_vnd: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_effective_price_vnd: Mapped[int] = mapped_column(Integer, nullable=False)

    shop_voucher_vnd: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    platform_public_voucher_vnd: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    est_shipping_vnd: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    freeship_voucher_vnd: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    public_vouchers_json: Mapped[list] = mapped_column(JSONType, nullable=False, default=list)
    conditional_offers_json: Mapped[list] = mapped_column(JSONType, nullable=False, default=list)

    pack_quantity: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    unit_label: Mapped[str] = mapped_column(String(64), nullable=False, default="sản phẩm")
    gift_signature: Mapped[str] = mapped_column(String(32), nullable=False, default="none")
    gift_summary: Mapped[str] = mapped_column(String(512), nullable=False, default="")

    stock_status: Mapped[str] = mapped_column(String(32), nullable=False, default="in_stock")
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="extension_capture")
    source_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)

    sku: Mapped["TrackedSku"] = relationship(back_populates="price_intervals")


class IngestDeadLetter(Base):
    __tablename__ = "ingest_dead_letters"
    __table_args__ = (Index("ix_dlq_platform_received", "platform", desc("received_at")),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    platform: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    error_reason: Mapped[str] = mapped_column(String(512), nullable=False)
    raw_payload: Mapped[str] = mapped_column(Text, nullable=False)
    error_code: Mapped[str] = mapped_column(String(64), nullable=False, default="UNKNOWN", server_default="UNKNOWN")
    schema_version: Mapped[str] = mapped_column(String(16), nullable=False, default="1.0", server_default="1.0")
    job_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    replay_status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", server_default="pending")
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class AlertEvent(Base):
    __tablename__ = "alert_events"
    __table_args__ = (Index("ix_alert_sku_sent", "sku_id", "alert_kind", "sent_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sku_id: Mapped[int] = mapped_column(
        ForeignKey("tracked_skus.id", ondelete="CASCADE"), nullable=False
    )
    alert_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    verdict: Mapped[str] = mapped_column(String(64), nullable=False)
    effective_price_vnd: Mapped[int] = mapped_column(Integer, nullable=False)
    old_normal_vnd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    message_text: Mapped[str] = mapped_column(Text, nullable=False)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    sku: Mapped["TrackedSku"] = relationship(back_populates="alert_events")


class VoucherOffer(Base):
    __tablename__ = "voucher_offers"
    __table_args__ = (
        Index("ix_voucher_platform_active", "platform", "active"),
        Index("ix_voucher_shop_norm", "shop_name_norm"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    external_id: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="accesstrade")
    platform: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    scope: Mapped[str] = mapped_column(String(32), nullable=False, default="shop_public")
    shop_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    shop_name_norm: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    coupon_code: Mapped[str] = mapped_column(String(64), nullable=False, default="", index=True)
    title: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    discount_type: Mapped[str] = mapped_column(String(24), nullable=False, default="fixed_vnd")
    discount_value: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    max_discount_vnd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    min_spend_vnd: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    category_hint: Mapped[str] = mapped_column(String(32), nullable=False, default="all")
    link: Mapped[str] = mapped_column(String(1024), nullable=False, default="")
    aff_link: Mapped[str] = mapped_column(String(1024), nullable=False, default="")
    start_time: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    end_time: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class AffiliateCampaign(Base):
    __tablename__ = "affiliate_campaigns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    campaign_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    merchant: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    platform: Mapped[str] = mapped_column(String(32), nullable=False, index=True, default="other")
    name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    domain: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    approval: Mapped[str] = mapped_column(String(32), nullable=False, default="successful")
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class AffiliateClick(Base):
    __tablename__ = "affiliate_clicks"
    __table_args__ = (Index("ix_aff_click_exp_group", "experiment_group"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    click_code: Mapped[str] = mapped_column(String(24), unique=True, index=True, nullable=False)
    platform: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    source_channel: Mapped[str] = mapped_column(String(32), nullable=False, default="web")
    experiment_group: Mapped[str] = mapped_column(String(64), nullable=False, default="organic")
    is_golden_hour: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    target_url: Mapped[str] = mapped_column(String(1024), nullable=False)
    affiliate_url: Mapped[str] = mapped_column(String(1536), nullable=False)
    short_link: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    tracking_mode: Mapped[str] = mapped_column(String(48), nullable=False, default="direct_unmonetized")
    voucher_code: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    utm_campaign: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    click_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    last_clicked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CrawlJob(Base):
    __tablename__ = "crawl_jobs"
    __table_args__ = (
        Index(
            "uq_crawl_jobs_active_dedupe",
            "dedupe_key",
            unique=True,
            postgresql_where=text("status IN ('queued', 'leased')"),
            sqlite_where=text("status IN ('queued', 'leased')"),
        ),
        Index("ix_crawl_jobs_claim", "status", "domain_host", "priority", "scheduled_at"),
        Index("ix_crawl_jobs_lease", "status", "leased_until"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    job_type: Mapped[str] = mapped_column(String(32), nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(160), nullable=False)
    listing_id: Mapped[int | None] = mapped_column(
        ForeignKey("tracked_listings.id", ondelete="SET NULL"), nullable=True
    )
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    domain_host: Mapped[str] = mapped_column(String(128), nullable=False)
    target_url: Mapped[str] = mapped_column(String(1024), nullable=False)
    crawl_tier: Mapped[str] = mapped_column(String(16), nullable=False, default="warm", server_default="warm")
    priority: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=50, server_default="50")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="queued", server_default="queued")
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    leased_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    leased_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    attempt_count: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0, server_default="0")
    max_attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=3, server_default="3")
    last_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    payload_json: Mapped[dict] = mapped_column(
        JSONType, nullable=False, default=dict, server_default=text("'{}'")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class CrawlRun(Base):
    __tablename__ = "crawl_runs"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    worker_id: Mapped[str] = mapped_column(String(64), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    jobs_claimed: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    jobs_ok: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    jobs_waf: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    jobs_error: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    snapshots_archived: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")


class DomainCircuitState(Base):
    __tablename__ = "domain_circuit_states"

    domain_host: Mapped[str] = mapped_column(String(128), primary_key=True)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="closed", server_default="closed")
    consecutive_waf: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    window_requests: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    window_waf: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    trip_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_probe_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class ParserHealthMetric(Base):
    __tablename__ = "parser_health_metrics"
    __table_args__ = (
        UniqueConstraint(
            "window_start", "platform", "extractor_version", name="uq_parser_health_window_plat_ver"
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    extractor_version: Mapped[str] = mapped_column(String(32), nullable=False)
    requests_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    ok_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    waf_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    http_error_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    parse_error_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    zero_price_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    missing_title_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    missing_orig_price_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    missing_thumb_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    missing_specs_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    latency_sum_ms: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    latency_max_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class EntityMatchCandidate(Base):
    __tablename__ = "entity_match_candidates"
    __table_args__ = (
        UniqueConstraint(
            "listing_id", "candidate_canonical_id", name="uq_entity_match_listing_canonical"
        ),
        Index("ix_em_status_score", "status", desc("match_score")),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    listing_id: Mapped[int] = mapped_column(
        ForeignKey("tracked_listings.id", ondelete="CASCADE"), nullable=False
    )
    candidate_canonical_id: Mapped[int] = mapped_column(
        ForeignKey("canonical_products.id", ondelete="CASCADE"), nullable=False
    )
    match_score: Mapped[float] = mapped_column(Double, nullable=False)
    veto_reason: Mapped[str | None] = mapped_column(String(128), nullable=True)
    feature_breakdown_json: Mapped[dict] = mapped_column(
        JSONType, nullable=False, default=dict, server_default=text("'{}'")
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="pending_review", server_default="pending_review"
    )
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class SkuDealSnapshot(Base):
    __tablename__ = "sku_deal_snapshots"
    __table_args__ = (Index("ix_gold_verdict_delta", "verdict", "delta_vs_old_pct"),)

    sku_id: Mapped[int] = mapped_column(
        ForeignKey("tracked_skus.id", ondelete="CASCADE"), primary_key=True
    )
    verdict: Mapped[str] = mapped_column(String(64), nullable=False)
    confidence: Mapped[str] = mapped_column(String(16), nullable=False)
    effective_public_price_vnd: Mapped[int] = mapped_column(Integer, nullable=False)
    selling_price_vnd: Mapped[int] = mapped_column(Integer, nullable=False)
    original_price_vnd: Mapped[int] = mapped_column(Integer, nullable=False)
    conditional_promo_price_vnd: Mapped[int] = mapped_column(Integer, nullable=False)
    old_normal_price_vnd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    min_30d_price_vnd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    min_90d_price_vnd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    delta_vs_old_vnd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    delta_vs_old_pct: Mapped[float | None] = mapped_column(Double, nullable=True)
    traps_json: Mapped[list] = mapped_column(
        JSONType, nullable=False, default=list, server_default=text("'[]'")
    )
    summary_vi: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    clean_observed_days: Mapped[float] = mapped_column(Double, nullable=False, default=0.0, server_default="0.0")
    peer_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    peer_min_price_vnd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    peer_min_shop: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
