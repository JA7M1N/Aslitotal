"""FastAPI application factory."""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.errors import install_error_handlers
from app.logging_filters import install_log_scrubbing
from app.routers import catalog, consents, health, ingest, location, matching


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level)
    install_log_scrubbing()
    app = FastAPI(title="AsliTotal API", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    install_error_handlers(app)
    app.include_router(health.router, prefix="/v1")
    app.include_router(location.router, prefix="/v1")
    app.include_router(catalog.router, prefix="/v1")
    app.include_router(consents.router, prefix="/v1")
    app.include_router(ingest.router, prefix="/v1")
    app.include_router(matching.router, prefix="/v1")
    return app


app = create_app()
