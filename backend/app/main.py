from __future__ import annotations

from collections.abc import Callable
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException

from app import __version__
from app.audit import AuditLog
from app.config import Settings, get_settings
from app.dao.base import NotFound, UnitOfWork
from app.domain.models import Thread


def build_store(settings: Settings):
    if settings.store == "neo4j":
        from app.dao.neo4j.store import Neo4jDatabase

        db = Neo4jDatabase(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_secret())
        db.ensure_schema()
        return db
    from app.dao.memory.store import MemoryDatabase

    return MemoryDatabase()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.db = build_store(settings)
        app.state.audit = AuditLog(settings.audit_dir)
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

    def uow_factory() -> Callable[[], UnitOfWork]:
        return app.state.db.uow

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__, "store": settings.store}

    # Read-only until login lands in M1; the stack is only reachable over the VPN.
    @app.get("/api/threads", response_model=list[Thread])
    def list_threads(module: str | None = None, uow=Depends(uow_factory)) -> list[Thread]:
        with uow() as u:
            return u.threads.list(module=module) if module else u.threads.list()

    @app.get("/api/threads/{thread_id}", response_model=Thread)
    def get_thread(thread_id: str, uow=Depends(uow_factory)) -> Thread:
        with uow() as u:
            try:
                return u.threads.get(thread_id)
            except NotFound:
                raise HTTPException(404, "thread not found") from None

    return app


app = create_app()
