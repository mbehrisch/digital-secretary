"""Drafts: request, edit, approve, export. Nothing is ever sent."""

import email

import pytest

from app.domain.models import DraftStatus
from tests.apiclient import logged_in_client


@pytest.fixture
def client(tmp_path):
    c, _ = logged_in_client(tmp_path)
    yield c
    c.__exit__(None, None, None)


def written(client, thread_id: str) -> dict:
    """Ask for a draft and play the worker's part."""
    d = client.post(
        f"/api/threads/{thread_id}/drafts",
        json={"instructions": "Object to the assessment", "recipient": "Belastingdienst"},
    ).json()
    assert d["status"] == "requested"
    with client.app.state.db.uow() as u:
        got = u.drafts.get(d["id"])
        u.drafts.update(
            got.model_copy(
                update={"status": DraftStatus.DRAFT, "subject": "Bezwaar", "body": "Geachte heer,"}
            )
        )
        u.commit()
    return client.get(f"/api/drafts/{d['id']}").json()


@pytest.fixture
def thread(client):
    return client.post("/api/threads", json={"title": "VPB 2025", "module": "taxes"}).json()


def test_approve_then_export(client, thread):
    d = written(client, thread["id"])
    assert client.get(f"/api/drafts/{d['id']}/export").status_code == 409  # not approved
    approved = client.post(f"/api/drafts/{d['id']}/approve").json()
    assert approved["status"] == "approved" and approved["approved_by"]

    r = client.get(f"/api/drafts/{d['id']}/export?format=eml")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    msg = email.message_from_bytes(r.content)
    assert msg["Subject"] == "Bezwaar" and msg["X-Unsent"] == "1"
    assert msg["To"] is None  # "Belastingdienst" is not an address
    assert client.get(f"/api/drafts/{d['id']}").json()["status"] == "exported"
    assert client.get(f"/api/drafts/{d['id']}/export?format=txt").text.startswith("To: ")
    assert client.post(f"/api/drafts/{d['id']}/discard").status_code == 409
    assert client.patch(f"/api/drafts/{d['id']}", json={"body": "x"}).status_code == 409


def test_export_with_a_non_ascii_subject(client, thread):
    d = written(client, thread["id"])
    client.patch(f"/api/drafts/{d['id']}", json={"subject": "Bezwaar Łódź"})
    client.post(f"/api/drafts/{d['id']}/approve")
    r = client.get(f"/api/drafts/{d['id']}/export?format=txt")
    assert r.status_code == 200
    assert "filename*=UTF-8''Bezwaar%20%C5%81%C3%B3d%C5%BA.txt" in r.headers["content-disposition"]


def test_editing_withdraws_approval(client, thread):
    d = written(client, thread["id"])
    client.post(f"/api/drafts/{d['id']}/approve")
    edited = client.patch(f"/api/drafts/{d['id']}", json={"body": "Geachte mevrouw,"}).json()
    assert edited["status"] == "draft" and edited["approved_by"] is None
    assert client.get(f"/api/drafts/{d['id']}/export").status_code == 409


def test_redraft_and_discard(client, thread):
    d = written(client, thread["id"])
    again = client.post(f"/api/drafts/{d['id']}/redraft", json={"instructions": "Shorter"}).json()
    assert again["status"] == "requested"
    assert again["instructions"].endswith("Changes asked: Shorter")
    assert client.post(f"/api/drafts/{d['id']}/approve").status_code == 409
    assert client.post(f"/api/drafts/{d['id']}/discard").json()["status"] == "discarded"


def test_unknown_thread_and_format(client, thread):
    r = client.post("/api/threads/nope/drafts", json={"instructions": "x"})
    assert r.status_code == 404
    d = written(client, thread["id"])
    client.post(f"/api/drafts/{d['id']}/approve")
    assert client.get(f"/api/drafts/{d['id']}/export?format=pdf").status_code == 409
    assert [x["id"] for x in client.get("/api/drafts?status=approved").json()] == [d["id"]]


def test_export_survives_odd_headers():
    from app import drafts
    from app.dao.memory.store import MemoryDatabase
    from app.domain.models import Draft, DraftStatus, Thread

    db = MemoryDatabase()
    with db.uow() as u:
        t = u.threads.create(Thread(title="T", module="general"))
        d = u.drafts.create(
            Draft(
                thread_id=t.id,
                subject="Line one\nBcc: someone@example.nl",
                body="Text",
                recipient="not really @ an address <",
                status=DraftStatus.APPROVED,
            )
        )
        _, content, _, _ = drafts.export(u, d.id, "eml")
    head = content.split(b"\n\n", 1)[0]
    assert b"\nBcc:" not in head and b"Subject: Line one Bcc: someone@example.nl" in head
