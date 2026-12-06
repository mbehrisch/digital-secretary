from fastapi.testclient import TestClient

from app.config import Settings
from app.domain.models import Thread
from app.main import create_app


def test_health_and_threads(tmp_path):
    app = create_app(Settings(store="memory", audit_dir=tmp_path))
    with TestClient(app) as client:
        assert client.get("/api/health").json()["status"] == "ok"
        with app.state.db.uow() as u:
            t = u.threads.create(Thread(title="Triplex taxes 2026", module="taxes"))
            u.commit()
        assert [x["title"] for x in client.get("/api/threads?module=taxes").json()] == [
            "Triplex taxes 2026"
        ]
        assert client.get(f"/api/threads/{t.id}").json()["id"] == t.id
        assert client.get("/api/threads/missing").status_code == 404


def test_docs_hidden_in_prod(tmp_path):
    app = create_app(Settings(env="prod", store="memory", audit_dir=tmp_path))
    with TestClient(app) as client:
        assert client.get("/api/docs").status_code == 404
