"""Database engine and async/sync session helpers."""

from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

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


def create_db_engine(database_url: str) -> AsyncEngine:
    async_url = normalize_async_url(database_url)
    kwargs: dict = {"pool_pre_ping": True}
    if async_url.startswith("sqlite+aiosqlite"):
        kwargs = {"connect_args": {"check_same_thread": False}}
    return create_async_engine(async_url, **kwargs)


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


async def init_db(engine: AsyncEngine) -> None:
    """Create schema tables if they do not exist (tests / local dev)."""
    async with engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            await conn.execute(text("SELECT pg_advisory_xact_lock(742839104)"))
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_ensure_affiliate_click_columns)
