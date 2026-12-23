"""FastAPI application factory."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.errors import install_error_handlers
from app.logging_filters import init_sentry, install_log_scrubbing
from app.ops import OpsMetricsMiddleware
from app.redis_client import get_redis
from app.routers import (
    admin,
    admin_affiliate,
    admin_b2b,
    admin_ops,
    affiliate,
    auth,
    b2b,
    carts,
    catalog,
    compare,
    consents,
    fees,
    health,
    ingest,
    launch,
    location,
    matching,
    me,
    privacy,
    public,
    savings,
    verifications,
    xray,
)

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    if get_settings().load_fee_rules_on_startup:
        from app.db.session import get_sessionmaker
        from app.fees.store import sync_configs_from_disk
        from app.redis_client import get_redis

        try:
            async with get_sessionmaker()() as session, session.begin():
                report = await sync_configs_from_disk(session, get_redis())
            log.info("fee configs: published %s, errors %s", report.published, report.errors)
        except Exception:  # the API must still start (e.g. before migrations)
            log.warning("fee config sync at startup failed", exc_info=True)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level)
    install_log_scrubbing()
    init_sentry(settings.sentry_dsn, settings.environment)
    app = FastAPI(title="AsliTotal API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    install_error_handlers(app)
    app.add_middleware(OpsMetricsMiddleware, redis_factory=get_redis)
    app.include_router(health.router, prefix="/v1")
    app.include_router(location.router, prefix="/v1")
    app.include_router(catalog.router, prefix="/v1")
    app.include_router(consents.router, prefix="/v1")
    app.include_router(ingest.router, prefix="/v1")
    app.include_router(matching.router, prefix="/v1")
    app.include_router(fees.router, prefix="/v1")
    app.include_router(auth.router, prefix="/v1")
    app.include_router(me.router, prefix="/v1")
    app.include_router(carts.router, prefix="/v1")
    app.include_router(compare.router, prefix="/v1")
    app.include_router(affiliate.router, prefix="/v1")
    app.include_router(xray.router, prefix="/v1")
    app.include_router(verifications.router, prefix="/v1")
    app.include_router(savings.router, prefix="/v1")
    app.include_router(admin.router, prefix="/v1")
    app.include_router(admin_affiliate.router, prefix="/v1")
    app.include_router(admin_b2b.router, prefix="/v1")
    app.include_router(admin_ops.router, prefix="/v1")
    app.include_router(launch.router, prefix="/v1")
    app.include_router(public.router, prefix="/v1")
    app.include_router(privacy.router, prefix="/v1")
    app.include_router(b2b.router)
    return app


app = create_app()
