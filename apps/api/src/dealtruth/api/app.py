"""FastAPI application factory with lifespan DB initialization and CORS."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from dealtruth.api.platform_routes import platform_router
from dealtruth.api.routes import router
from dealtruth.config import get_settings
from dealtruth.db.session import create_db_engine, create_session_factory, init_db


def create_app(
    database_url: str | None = None,
    ext_ingest_token: str | None = None,
) -> FastAPI:
    """Create configured FastAPI app instance."""
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    settings = get_settings()
    db_url = database_url or settings.database_url
    token = (ext_ingest_token if ext_ingest_token is not None else settings.ext_ingest_token).strip()
    settings.validate_production_security(effective_token=token)

    engine = create_db_engine(db_url)
    session_factory = create_session_factory(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.engine = engine
        app.state.session_factory = session_factory
        app.state.ext_ingest_token = token
        await init_db(engine)
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(
        title="DealTruth VN API",
        version="0.1.0",
        description="API phân tích giảm giá thật/ảo ngày đôi & đồng bộ Watchlist Hybrid",
        lifespan=lifespan,
    )
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.ext_ingest_token = token

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_origin_regex=r"^chrome-extension://.*$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(GZipMiddleware, minimum_size=500)
    app.include_router(router)
    app.include_router(platform_router)
    return app
