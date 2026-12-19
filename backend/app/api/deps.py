"""Shared request dependencies for the API routers."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from urllib.parse import quote

from fastapi import Depends, HTTPException, Request

from app.audit import AuditLog
from app.auth.routes import check_origin, current_user
from app.dao.base import NotFound, UnitOfWork
from app.domain.models import User
from app.files import FileStore
from app.modules import Module, load_modules

# Every data route needs a session and, for writes, a same-origin request.
PROTECTED = [Depends(check_origin), Depends(current_user)]


def content_disposition(kind: str, filename: str) -> str:
    """A header value safe for any file name: an ASCII fallback, plus the real
    name in RFC 5987 form for browsers (Dutch letters have accents)."""
    fallback = "".join(
        c if c.isascii() and c.isprintable() and c not in '"\\' else "_" for c in filename
    )
    return f"{kind}; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename, safe='')}"


def uow(request: Request) -> Iterator[UnitOfWork]:
    with request.app.state.db.uow() as u:
        yield u


def audit(request: Request) -> AuditLog:
    return request.app.state.audit


def files(request: Request) -> FileStore:
    return request.app.state.files


def modules(request: Request) -> tuple[Module, ...]:
    return load_modules(request.app.state.settings.modules_dir)


def get_or_404(fetch: Callable[[str], object], id: str, what: str):
    try:
        return fetch(id)
    except NotFound:
        raise HTTPException(404, f"{what} not found") from None


__all__ = ["PROTECTED", "User", "audit", "current_user", "files", "get_or_404", "modules", "uow"]
