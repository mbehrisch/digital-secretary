"""A logged-in TestClient: an owner account and a valid session cookie."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.auth.session import SESSION_COOKIE
from app.config import Settings
from app.domain.models import Role, User
from app.main import create_app

ORIGIN = "http://testserver"


def logged_in_client(tmp_path: Path, **settings: object) -> tuple[TestClient, User]:
    app = create_app(
        Settings(
            store="memory",
            audit_dir=tmp_path / "audit",
            originals_dir=tmp_path / "originals",
            session_secret="x" * 40,
            cookie_secure=False,
            dev_origin=ORIGIN,
            **settings,
        )
    )
    client = TestClient(app, headers={"Origin": ORIGIN})
    client.__enter__()
    with app.state.db.uow() as u:
        user = u.users.create(User(email="m@example.nl", name="Michael", role=Role.OWNER))
        u.commit()
    token = app.state.signer.dump("session", {"uid": user.id, "v": user.session_version})
    client.cookies.set(SESSION_COOKIE, token)
    return client, user
