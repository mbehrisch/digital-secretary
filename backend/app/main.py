from __future__ import annotations

import logging
import re
import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app import __version__
from app.api import calendar, drafts, inbox, search, threads
from app.audit import AuditLog
from app.auth.routes import router as auth_router
from app.auth.service import AuthService
from app.auth.session import Signer
from app.config import Settings, get_settings
from app.dao.base import NotFound
from app.dao.factory import build_store
from app.files import LocalFileStore

log = logging.getLogger("secretary.api")


class _HideFeedTokens(logging.Filter):
    """The calendar feed URL is its own password: keep it out of access logs."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(
                re.sub(r"/api/calendar/[^/?\s]+\.ics", "/api/calendar/***.ics", a)
                if isinstance(a, str)
                else a
                for a in record.args
            )
        return True


logging.getLogger("uvicorn.access").addFilter(_HideFeedTokens())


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

    @app.exception_handler(NotFound)
    async def not_found(request: Request, exc: NotFound) -> JSONResponse:
        return JSONResponse({"detail": f"not found: {exc}"}, status_code=404)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> JSONResponse:
        # The screen gets a short code to quote; the details stay in the server
        # log, so no stack trace or document text leaves the backend.
        ref = secrets.token_hex(4)
        log.exception("error %s on %s %s", ref, request.method, request.url.path)
        return JSONResponse(
            {"detail": f"Something went wrong (error {ref}). It is in the server log."},
            status_code=500,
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
    app.include_router(search.router)

    return app


app = create_app()
