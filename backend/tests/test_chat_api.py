"""The chat in a thread, through the HTTP API. Answers come from the worker."""

import pytest

from tests.apiclient import logged_in_client


@pytest.fixture
def client(tmp_path):
    c, _ = logged_in_client(tmp_path)
    yield c
    c.__exit__(None, None, None)


def test_chat_question_waits_for_the_worker(client):
    t = client.post("/api/threads", json={"title": "VPB", "module": "taxes"}).json()
    r = client.post(f"/api/threads/{t['id']}/chat", json={"text": "  When do I pay?  "})
    assert r.status_code == 201
    assert r.json()["status"] == "pending" and r.json()["text"] == "When do I pay?"
    msgs = client.get(f"/api/threads/{t['id']}/chat").json()
    assert [m["role"] for m in msgs] == ["user"]
    assert client.post("/api/threads/nope/chat", json={"text": "x"}).status_code == 404
