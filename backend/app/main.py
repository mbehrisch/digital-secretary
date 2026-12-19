from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import __version__
from app.api import calendar, drafts, inbox, threads
from app.audit import AuditLog
from app.auth.routes import router as auth_router
from app.auth.service import AuthService
from app.auth.session import Signer
from app.config import Settings, get_settings
from app.dao.factory import build_store
from app.files import LocalFileStore


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.db = build_store(settings)
        app.state.audit = AuditLog(settings.audit_dir)
        app.state.settings = settings
        app.state.signer = Signer(settings.session_key())
        app.state.auth = AuthService(rp_id=settings.host, origin=settings.origin)
        app.state.files = LocalFileStore(settings.originals_dir)
        yield
        close = getattr(app.state.db, "close", None)
        if close:
            close()

    app = FastAPI(
        title="Digital secretary",
        version=__version__,
        lifespan=lifespan,
        docs_url="/api/docs" if settings.env == "dev" else None,
        openapi_url="/api/openapi.json" if settings.env == "dev" else None,
    )

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__, "store": settings.store}

    app.include_router(auth_router)
    app.include_router(inbox.router)
    app.include_router(threads.router)
    app.include_router(calendar.router)
    app.include_router(calendar.feed)
    app.include_router(drafts.router)

    return app


app = create_app()
