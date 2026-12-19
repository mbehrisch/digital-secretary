from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_health(tmp_path):
    app = create_app(
        Settings(store="memory", audit_dir=tmp_path, session_secret="x" * 40, cookie_secure=False)
    )
    with TestClient(app) as client:
        assert client.get("/api/health").json()["status"] == "ok"
        assert client.get("/api/threads").status_code == 401


def test_docs_hidden_in_prod(tmp_path):
    app = create_app(
        Settings(env="prod", store="memory", audit_dir=tmp_path, session_secret="x" * 40)
    )
    with TestClient(app) as client:
        assert client.get("/api/docs").status_code == 404


def test_unexpected_errors_get_a_reference_not_a_trace(tmp_path):
    from fastapi.testclient import TestClient

    from app.api.deps import uow
    from tests.apiclient import ORIGIN, logged_in_client

    c, _ = logged_in_client(tmp_path)

    def boom():
        raise RuntimeError("secret detail from a letter")

    c.app.dependency_overrides[uow] = boom
    quiet = TestClient(c.app, headers={"Origin": ORIGIN}, raise_server_exceptions=False)
    quiet.cookies = c.cookies
    r = quiet.get("/api/threads")
    assert r.status_code == 500
    assert r.json()["detail"].startswith("Something went wrong (error ")
    assert "secret detail" not in r.text
    c.app.dependency_overrides.clear()
    c.__exit__(None, None, None)
