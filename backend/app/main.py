"""ASGI application factory and settings-aware Uvicorn entry point."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException

from app.api.v1.router import api_router
from app.auth.passwords import Passwords
from app.auth.tokens import Tokens
from app.core.config import Settings
from app.core.exceptions import (
    ApiCORSMiddleware,
    UnexpectedErrorMiddleware,
    http_error,
    validation_error,
)
from app.core.logging import configure_logging, logger
from app.db.engine import Database
from app.middleware.request_context import RequestContextMiddleware
from app.services.camera_secrets import CameraSecrets
from app.services.evidence_storage import S3EvidenceStorage


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        with configure_logging(config.log_level):
            database = Database(config) if config.database_url is not None else None
            application.state.database = database
            application.state.passwords = Passwords(config)
            application.state.tokens = Tokens(config)
            application.state.camera_secrets = CameraSecrets(config.camera_encryption_key)
            application.state.evidence_storage = (
                S3EvidenceStorage(config) if config.evidence_storage_provider == "s3" else None
            )
            logger.info("startup environment=%s", config.environment)
            application.state.ready = True
            try:
                yield
            finally:
                application.state.ready = False
                application.state.database = None
                application.state.camera_secrets = None
                application.state.evidence_storage = None
                if database is not None:
                    await database.dispose()
                logger.info("shutdown")

    docs = config.environment == "development"
    application = FastAPI(
        title=config.app_name,
        version=config.app_version,
        lifespan=lifespan,
        openapi_url="/openapi.json" if docs else None,
        docs_url="/docs" if docs else None,
        redoc_url=None,
    )
    application.state.ready = False
    application.state.database = None
    application.state.evidence_storage = None
    application.state.config = config
    application.include_router(api_router(config.api_prefix))
    application.add_exception_handler(HTTPException, http_error)
    application.add_exception_handler(RequestValidationError, validation_error)

    # Last added runs first. IDs cover preflights and CORS also wraps failures.
    application.add_middleware(UnexpectedErrorMiddleware)
    application.add_middleware(
        ApiCORSMiddleware,
        allow_origins=config.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-Request-ID", "X-ORAF-CSRF", "Authorization"],
        expose_headers=["X-Request-ID"],
    )
    application.add_middleware(RequestContextMiddleware, debug=config.debug)
    return application


def main() -> None:
    settings = Settings()
    # Raw access logs can include sensitive query strings.
    uvicorn.run(
        create_app(settings),
        host=str(settings.host),
        port=settings.port,
        log_level=settings.log_level.lower(),
        access_log=False,
    )


if __name__ == "__main__":
    main()
