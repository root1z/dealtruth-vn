"""Database layer for PostgreSQL 16 (production) and SQLite (tests)."""

from dealtruth.db.schema import (
    AlertEvent,
    Base,
    CanonicalProduct,
    IngestDeadLetter,
    PriceInterval,
    TrackedListing,
    TrackedSku,
)
from dealtruth.db.session import create_db_engine, create_session_factory, init_db

__all__ = [
    "AlertEvent",
    "Base",
    "CanonicalProduct",
    "IngestDeadLetter",
    "PriceInterval",
    "TrackedListing",
    "TrackedSku",
    "create_db_engine",
    "create_session_factory",
    "init_db",
]
