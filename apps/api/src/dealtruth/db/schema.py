"""SQLAlchemy 2.0 ORM schema compatible with PostgreSQL 16 and SQLite."""

from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

JSONType = JSON().with_variant(JSONB(), "postgresql")


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Declarative base for all ORM tables."""


class CanonicalProduct(Base):
    __tablename__ = "canonical_products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    brand: Mapped[str] = mapped_column(String(100), nullable=False)
    model_code: Mapped[str] = mapped_column(String(100), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="tech_appliance")
    standard_unit: Mapped[str] = mapped_column(String(64), nullable=False, default="sản phẩm")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    listings: Mapped[list["TrackedListing"]] = relationship(back_populates="canonical_product")


class TrackedListing(Base):
    __tablename__ = "tracked_listings"
    __table_args__ = (
        UniqueConstraint("platform", "platform_item_id", name="uq_listing_platform_item"),
        Index("ix_listing_poll_mode", "poll_mode"),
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

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    platform: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    error_reason: Mapped[str] = mapped_column(String(512), nullable=False)
    raw_payload: Mapped[str] = mapped_column(Text, nullable=False)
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
