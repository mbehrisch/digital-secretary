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
