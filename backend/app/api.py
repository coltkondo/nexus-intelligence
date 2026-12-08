import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Request, Response
from pydantic import BaseModel
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.aviation.api import router as airport_router
from app.config import Settings
from app.db import expected_schema_heads, make_engine
from app.earthquakes import router as earthquake_router
from app.release import ReleaseInfo, load_release_info
from app.skyline import router as skyline_router
from app.storm.api import router as storm_router
from app.storm.integration import router as integration_router

logger = logging.getLogger(__name__)


class Status(BaseModel):
    status: Literal["ok", "ready", "unavailable"]


def database_ready(engine: Engine) -> bool:
    with engine.begin() as connection:
        connection.execute(text("SET LOCAL statement_timeout = '2s'"))
        connection.execute(text("SELECT public.postgis_lib_version()")).scalar_one()
        revisions = connection.execute(
            text("SELECT version_num FROM nexus.alembic_version")
        )
        return frozenset(revisions.scalars()) == expected_schema_heads()


def create_app() -> FastAPI:
    settings = Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.engine = make_engine(settings)
        try:
            yield
        finally:
            app.state.engine.dispose()

    app = FastAPI(
        title="NEXUS Intelligence",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.include_router(earthquake_router)
    app.include_router(skyline_router)
    app.include_router(airport_router)
    app.include_router(storm_router)
    app.include_router(integration_router)

    @app.get("/api/health", response_model=Status)
    def health(response: Response) -> Status:
        response.headers["Cache-Control"] = "no-store"
        return Status(status="ok")

    @app.get("/api/release", response_model=ReleaseInfo)
    def release(response: Response) -> ReleaseInfo:
        """Expose version and build identity without secrets or host details."""
        response.headers["Cache-Control"] = "no-store"
        return load_release_info()

    @app.get("/api/ready", response_model=Status, responses={503: {"model": Status}})
    def ready(request: Request, response: Response) -> Status:
        response.headers["Cache-Control"] = "no-store"
        try:
            if database_ready(request.app.state.engine):
                return Status(status="ready")
            logger.warning("Database schema revision differs from the application")
        except SQLAlchemyError as error:
            logger.warning("Database readiness check failed (%s)", type(error).__name__)
        response.status_code = 503
        return Status(status="unavailable")

    return app
