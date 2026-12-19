from datetime import UTC, datetime

import pyotp
import pytest
from fastapi.testclient import TestClient

from app.auth.service import create_user, new_enrol_token, totp_step
from app.config import Settings
from app.domain.models import Role, Thread
from app.main import create_app
from tests.authenticator import SoftPasskey

ORIGIN = "https://secretary.test"


@pytest.fixture
def app(tmp_path):
    settings = Settings(
        store="memory",
        audit_dir=tmp_path,
        host="secretary.test",
        session_secret="x" * 40,
        cookie_secure=False,
    )
    return create_app(settings)


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


def _owner(app):
    with app.state.db.uow() as u:
        user, token, uri = create_user(u, "Michael@Example.nl", "Michael", Role.OWNER)
        u.commit()
    return user, token, uri


def _enrol(client, token, key):
    opts = client.post("/api/auth/enrol/options", json={"token": token}).json()
    return client.post(
        "/api/auth/enrol/verify",
        json={"token": token, "credential": key.create(opts), "label": "laptop"},
    )


def test_api_needs_login(client):
    assert client.get("/api/threads").status_code == 401
    assert client.get("/api/auth/me").status_code == 401


def test_passkey_enrol_then_login(app, client):
    _, token, _ = _owner(app)
    key = SoftPasskey("secretary.test", ORIGIN)
    r = _enrol(client, token, key)
    assert r.status_code == 200, r.text
    assert r.json()["passkeys"] == 1
    assert client.get("/api/auth/me").json()["email"] == "michael@example.nl"

    # the enrolment link works once only
    assert client.post("/api/auth/enrol/options", json={"token": token}).status_code == 401

    client.post("/api/auth/logout")
    client.cookies.clear()
    assert client.get("/api/threads").status_code == 401

    opts = client.post("/api/auth/login/options").json()
    r = client.post("/api/auth/login/verify", json={"credential": key.get(opts)})
    assert r.status_code == 200, r.text
    with app.state.db.uow() as u:
        u.threads.create(Thread(title="Triplex taxes 2026", module="taxes"))
        u.commit()
    titles = [t["thread"]["title"] for t in client.get("/api/threads").json()]
    assert titles == ["Triplex taxes 2026"]


def test_passkey_from_wrong_origin_is_refused(app, client):
    _, token, _ = _owner(app)
    key = SoftPasskey("secretary.test", "https://evil.example")
    assert _enrol(client, token, key).status_code == 401


def test_replayed_login_is_refused(app, client):
    _, token, _ = _owner(app)
    key = SoftPasskey("secretary.test", ORIGIN)
    _enrol(client, token, key)
    client.cookies.clear()
    opts = client.post("/api/auth/login/options").json()
    cred = key.get(opts)
    assert client.post("/api/auth/login/verify", json={"credential": cred}).status_code == 200
    # same signed response again, with a fresh challenge cookie
    client.post("/api/auth/login/options")
    assert client.post("/api/auth/login/verify", json={"credential": cred}).status_code == 401


def test_unknown_passkey_is_refused(client):
    opts = client.post("/api/auth/login/options").json()
    cred = SoftPasskey("secretary.test", ORIGIN).get(opts)
    assert client.post("/api/auth/login/verify", json={"credential": cred}).status_code == 401


def test_totp_fallback_and_lockout(app, client):
    _, _, uri = _owner(app)
    totp = pyotp.parse_uri(uri)
    code = totp.now()
    ok = client.post("/api/auth/login/totp", json={"email": "michael@example.nl", "code": code})
    assert ok.status_code == 200
    client.cookies.clear()
    # The same code again is spent, even inside its time window.
    again = client.post("/api/auth/login/totp", json={"email": "michael@example.nl", "code": code})
    assert again.status_code == 401
    for _ in range(4):
        bad = client.post(
            "/api/auth/login/totp", json={"email": "michael@example.nl", "code": "000000"}
        )
        assert bad.status_code == 401
    locked = client.post(
        "/api/auth/login/totp", json={"email": "michael@example.nl", "code": totp.now()}
    )
    assert locked.status_code == 401
    assert "Too many" in locked.json()["detail"]


def test_logout_everywhere_invalidates_old_cookies(app, client):
    _, _, uri = _owner(app)
    code = pyotp.parse_uri(uri).now()
    client.post("/api/auth/login/totp", json={"email": "michael@example.nl", "code": code})
    old = dict(client.cookies)
    assert client.post("/api/auth/logout-everywhere").status_code == 204
    client.cookies.update(old)
    assert client.get("/api/auth/me").status_code == 401


def test_cross_site_post_is_refused(client):
    r = client.post("/api/auth/login/options", headers={"origin": "https://evil.example"})
    assert r.status_code == 403


def test_tampered_session_cookie_is_refused(client):
    client.cookies.set("secretary_session", "not-a-valid-token", path="/api")
    assert client.get("/api/auth/me").status_code == 401


def test_cli_entities(tmp_path, monkeypatch, capsys):
    from app import cli
    from app.dao.memory.store import MemoryDatabase

    db = MemoryDatabase()
    monkeypatch.setattr(cli, "build_store", lambda s: db)
    monkeypatch.setenv("SECRETARY_AUDIT_DIR", str(tmp_path))
    cli.get_settings.cache_clear()
    assert cli.main(["add-entity", "--name", "Triplex Analytics B.V."]) == 0
    assert cli.main(["add-entity", "--name", "triplex analytics b.v."]) == 1
    assert cli.main(["list-entities"]) == 0
    assert "Triplex Analytics B.V.\tcompany" in capsys.readouterr().out
    cli.get_settings.cache_clear()


def test_cli_reading_report(tmp_path, monkeypatch, capsys):
    from app import cli
    from app.dao.memory.store import MemoryDatabase
    from app.domain.models import Item, ItemSource, ItemStatus

    db = MemoryDatabase()
    with db.uow() as u:
        for n in range(20):
            u.items.create(
                Item(
                    source=ItemSource.UPLOAD,
                    title=f"letter {n}",
                    status=ItemStatus.ACCEPTED,
                    corrections=["deadlines"] if n < 2 else [],
                )
            )
        u.commit()
    monkeypatch.setattr(cli, "build_store", lambda s: db)
    monkeypatch.setenv("SECRETARY_AUDIT_DIR", str(tmp_path))
    cli.get_settings.cache_clear()
    assert cli.main(["reading-report"]) == 0
    out = capsys.readouterr().out
    assert "Read right (accepted without a correction): 18 of 20" in out
    assert "Corrected: deadlines 2x" in out
    assert "M2 gate (18 of 20 right): passed, 90% right" in out
    cli.get_settings.cache_clear()


def test_totp_steps_allow_drift_and_are_spent():
    secret = pyotp.random_base32()
    t = pyotp.TOTP(secret)
    current = t.timecode(datetime.now(UTC))
    assert totp_step(secret, t.generate_otp(current - 1), None) == current - 1
    assert totp_step(secret, f" {t.generate_otp(current + 1)} ", None) == current + 1
    assert totp_step(secret, t.generate_otp(current - 2), None) is None
    assert totp_step(secret, t.generate_otp(current), last_step=current) is None
    assert totp_step(secret, t.generate_otp(current), last_step=current - 1) == current
    assert totp_step(secret, "12345", None) is None and totp_step(secret, "abcdef", None) is None


def test_manage_passkeys(app, client):
    user, token, _ = _owner(app)
    laptop = SoftPasskey("secretary.test", ORIGIN)
    _enrol(client, token, laptop)
    with app.state.db.uow() as u:
        pending, token2 = new_enrol_token(u.users.get(user.id))
        u.users.update(pending)
        u.commit()
    phone = SoftPasskey("secretary.test", ORIGIN)
    assert _enrol(client, token2, phone).status_code == 200

    keys = client.get("/api/auth/passkeys").json()
    assert [k["label"] for k in keys] == ["laptop", "laptop"]
    first, second = keys[0]["id"], keys[1]["id"]
    renamed = client.patch(f"/api/auth/passkeys/{second}", json={"label": " phone "}).json()
    assert [k["label"] for k in renamed] == ["laptop", "phone"]

    assert client.delete(f"/api/auth/passkeys/{second}").status_code == 200
    only = client.delete(f"/api/auth/passkeys/{first}")
    assert only.status_code == 409  # the last passkey stays
    assert client.delete("/api/auth/passkeys/nope").status_code == 404
    assert client.patch("/api/auth/passkeys/nope", json={"label": "x"}).status_code == 404
    assert len(client.get("/api/auth/passkeys").json()) == 1
    # A removed passkey no longer logs in.
    client.cookies.clear()
    opts = client.post("/api/auth/login/options").json()
    gone = client.post("/api/auth/login/verify", json={"credential": phone.get(opts)})
    assert gone.status_code == 401
