"""Database engine and async/sync session helpers."""

from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from dealtruth.config import get_settings
from dealtruth.db.schema import Base


def normalize_async_url(database_url: str) -> str:
    """Convert sync SQLAlchemy URLs into async driver URLs when needed."""
    if database_url.startswith("postgresql+psycopg://"):
        return database_url
    if database_url.startswith("postgresql://"):
        return database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    if database_url.startswith("sqlite:///"):
        return database_url.replace("sqlite:///", "sqlite+aiosqlite:///", 1)
    return database_url


def create_db_engine(
    database_url: str,
    *,
    pool_recycle_sec: int | None = None,
    statement_timeout_ms: int | None = None,
) -> AsyncEngine:
    async_url = normalize_async_url(database_url)
    if async_url.startswith("sqlite"):
        return create_async_engine(async_url, connect_args={"check_same_thread": False})
    settings = get_settings()
    recycle = settings.db_pool_recycle_sec if pool_recycle_sec is None else pool_recycle_sec
    timeout_ms = settings.db_statement_timeout_ms if statement_timeout_ms is None else statement_timeout_ms
    return create_async_engine(
        async_url,
        pool_pre_ping=True,
        pool_recycle=recycle,
        connect_args={"options": f"-c statement_timeout={timeout_ms}"},
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(bind=engine, expire_on_commit=False, class_=AsyncSession)


def _ensure_affiliate_click_columns(sync_conn) -> None:
    """Idempotently add experiment tracking columns to existing affiliate_clicks tables."""
    insp = inspect(sync_conn)
    if "affiliate_clicks" not in insp.get_table_names():
        return
    cols = {col["name"] for col in insp.get_columns("affiliate_clicks")}
    bool_default = "0" if sync_conn.dialect.name == "sqlite" else "FALSE"
    if "experiment_group" not in cols:
        sync_conn.execute(
            text("ALTER TABLE affiliate_clicks ADD COLUMN experiment_group VARCHAR(64) NOT NULL DEFAULT 'organic'")
        )
    if "is_golden_hour" not in cols:
        sync_conn.execute(
            text(f"ALTER TABLE affiliate_clicks ADD COLUMN is_golden_hour BOOLEAN NOT NULL DEFAULT {bool_default}")
        )
    sync_conn.execute(
        text("CREATE INDEX IF NOT EXISTS ix_aff_click_exp_group ON affiliate_clicks (experiment_group)")
    )


def _ensure_tracked_listing_columns(sync_conn) -> None:
    """Idempotently add additive metadata columns to existing tracked_listings tables."""
    insp = inspect(sync_conn)
    if "tracked_listings" not in insp.get_table_names():
        return
    cols = {col["name"] for col in insp.get_columns("tracked_listings")}
    if "thumbnail_url" not in cols:
        sync_conn.execute(
            text("ALTER TABLE tracked_listings ADD COLUMN thumbnail_url VARCHAR(1024) NOT NULL DEFAULT ''")
        )
    if "description" not in cols:
        sync_conn.execute(
            text("ALTER TABLE tracked_listings ADD COLUMN description TEXT NOT NULL DEFAULT ''")
        )
    if "specs_json" not in cols:
        if sync_conn.dialect.name == "postgresql":
            sync_conn.execute(
                text("ALTER TABLE tracked_listings ADD COLUMN specs_json JSONB NOT NULL DEFAULT '[]'::jsonb")
            )
        else:
            sync_conn.execute(
                text("ALTER TABLE tracked_listings ADD COLUMN specs_json JSON NOT NULL DEFAULT '[]'")
            )


def _ensure_data_platform_columns(sync_conn) -> None:
    """Idempotently add additive data platform columns and indexes to existing tables."""
    insp = inspect(sync_conn)
    tables = set(insp.get_table_names())
    is_pg = sync_conn.dialect.name == "postgresql"
    ts_type = "TIMESTAMPTZ" if is_pg else "DATETIME"
    double_type = "DOUBLE PRECISION" if is_pg else "DOUBLE"

    if "canonical_products" in tables:
        cols = {col["name"] for col in insp.get_columns("canonical_products")}
        if "variant_key" not in cols:
            sync_conn.execute(
                text("ALTER TABLE canonical_products ADD COLUMN variant_key VARCHAR(128) NOT NULL DEFAULT ''")
            )
        if "normalized_name" not in cols:
            sync_conn.execute(
                text(
                    "ALTER TABLE canonical_products ADD COLUMN normalized_name VARCHAR(255) NOT NULL DEFAULT ''"
                )
            )
        if "attributes_json" not in cols:
            if is_pg:
                sync_conn.execute(
                    text(
                        "ALTER TABLE canonical_products ADD COLUMN attributes_json JSONB NOT NULL DEFAULT '{}'::jsonb"
                    )
                )
            else:
                sync_conn.execute(
                    text(
                        "ALTER TABLE canonical_products ADD COLUMN attributes_json JSON NOT NULL DEFAULT '{}'"
                    )
                )
        sync_conn.execute(
            text("CREATE INDEX IF NOT EXISTS ix_canonical_brand_cat ON canonical_products (brand, category)")
        )
        if is_pg:
            sync_conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
            sync_conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_canonical_norm_name_trgm ON canonical_products "
                    "USING gin (normalized_name gin_trgm_ops)"
                )
            )
        else:
            sync_conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_canonical_norm_name_trgm ON canonical_products (normalized_name)"
                )
            )

    if "tracked_listings" in tables:
        cols = {col["name"] for col in insp.get_columns("tracked_listings")}
        if "domain_host" not in cols:
            sync_conn.execute(
                text("ALTER TABLE tracked_listings ADD COLUMN domain_host VARCHAR(128) NOT NULL DEFAULT ''")
            )
        if "crawl_tier" not in cols:
            sync_conn.execute(
                text("ALTER TABLE tracked_listings ADD COLUMN crawl_tier VARCHAR(16) NOT NULL DEFAULT 'warm'")
            )
        if "next_poll_at" not in cols:
            sync_conn.execute(text(f"ALTER TABLE tracked_listings ADD COLUMN next_poll_at {ts_type}"))
        if "consecutive_failures" not in cols:
            sync_conn.execute(
                text("ALTER TABLE tracked_listings ADD COLUMN consecutive_failures INTEGER NOT NULL DEFAULT 0")
            )
        if "extension_claimed_until" not in cols:
            sync_conn.execute(
                text(f"ALTER TABLE tracked_listings ADD COLUMN extension_claimed_until {ts_type}")
            )
        if "source_trust_score" not in cols:
            sync_conn.execute(
                text(
                    f"ALTER TABLE tracked_listings ADD COLUMN source_trust_score {double_type} NOT NULL DEFAULT 1.0"
                )
            )
        sync_conn.execute(
            text("CREATE INDEX IF NOT EXISTS ix_listing_canonical_id ON tracked_listings (canonical_product_id)")
        )
        sync_conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_listing_frontier_due ON tracked_listings "
                "(poll_mode, crawl_tier, next_poll_at)"
            )
        )
        sync_conn.execute(
            text("CREATE INDEX IF NOT EXISTS ix_listing_domain_host ON tracked_listings (domain_host)")
        )

    if "price_intervals" in tables:
        sync_conn.execute(
            text("CREATE INDEX IF NOT EXISTS ix_price_interval_valid_to ON price_intervals (valid_to DESC)")
        )
        sync_conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_price_interval_sku_last_conf ON price_intervals "
                "(sku_id, last_confirmed_at DESC)"
            )
        )
        if is_pg:
            sync_conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_price_interval_valid_from_brin ON price_intervals "
                    "USING brin (valid_from)"
                )
            )

    if "ingest_dead_letters" in tables:
        cols = {col["name"] for col in insp.get_columns("ingest_dead_letters")}
        if "error_code" not in cols:
            sync_conn.execute(
                text(
                    "ALTER TABLE ingest_dead_letters ADD COLUMN error_code VARCHAR(64) NOT NULL DEFAULT 'UNKNOWN'"
                )
            )
        if "schema_version" not in cols:
            sync_conn.execute(
                text(
                    "ALTER TABLE ingest_dead_letters ADD COLUMN schema_version VARCHAR(16) NOT NULL DEFAULT '1.0'"
                )
            )
        if "job_id" not in cols:
            sync_conn.execute(text("ALTER TABLE ingest_dead_letters ADD COLUMN job_id BIGINT"))
        if "replay_status" not in cols:
            sync_conn.execute(
                text(
                    "ALTER TABLE ingest_dead_letters ADD COLUMN replay_status VARCHAR(24) NOT NULL DEFAULT 'pending'"
                )
            )
        sync_conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_dlq_platform_received ON ingest_dead_letters "
                "(platform, received_at DESC)"
            )
        )


async def init_db(engine: AsyncEngine) -> None:
    """Create schema tables if they do not exist (tests / local dev)."""
    async with engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            await conn.execute(text("SELECT pg_advisory_xact_lock(742839104)"))
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_ensure_affiliate_click_columns)
        await conn.run_sync(_ensure_tracked_listing_columns)
        await conn.run_sync(_ensure_data_platform_columns)
