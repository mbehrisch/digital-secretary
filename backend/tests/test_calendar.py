"""Deadlines, the private ICS feed and the Today overview."""

from datetime import date, timedelta

import pytest

from app.calendar import _fold, ics
from app.domain.models import Deadline, Draft, Thread
from tests.apiclient import logged_in_client


@pytest.fixture
def client(tmp_path):
    c, _ = logged_in_client(tmp_path)
    yield c
    c.__exit__(None, None, None)


def today(client) -> date:
    return client.app.state.settings.today()


def test_deadline_crud_and_range(client):
    t = client.post("/api/threads", json={"title": "Payroll 2026", "module": "taxes"}).json()
    d0 = today(client)
    r = client.post(
        "/api/deadlines", json={"title": "File return", "due": str(d0), "thread_id": t["id"]}
    )
    assert r.status_code == 201
    dl = r.json()
    rows = client.get(f"/api/deadlines?start={d0}&end={d0}").json()
    assert [(x["deadline"]["title"], x["thread_title"]) for x in rows] == [
        ("File return", "Payroll 2026")
    ]
    done = client.patch(f"/api/deadlines/{dl['id']}", json={"status": "done"}).json()
    assert done["status"] == "done"
    assert client.get(f"/api/deadlines?start={d0}&end={d0}&status=open").json() == []
    assert client.get(f"/api/deadlines?start={d0}&end={d0 - timedelta(days=1)}").status_code == 422
    missing = {"title": "x", "due": str(d0), "thread_id": "nope"}
    assert client.post("/api/deadlines", json=missing).status_code == 404


def test_feed_needs_its_token_and_lists_open_deadlines(client):
    d0 = today(client)
    client.post("/api/deadlines", json={"title": "Pay VPB; really, now", "due": str(d0)})
    url = client.post("/api/calendar/feed").json()["url"]
    path = url[url.index("/api/") :]

    client.cookies.clear()  # calendar apps have no session
    r = client.get(path, headers={"Origin": ""})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/calendar")
    body = r.text
    assert "SUMMARY:Pay VPB\\; really\\, now" in body
    assert f"DTSTART;VALUE=DATE:{d0:%Y%m%d}" in body
    assert body.count("BEGIN:VEVENT") == 1
    assert client.get("/api/calendar/wrong-token.ics").status_code == 404


def test_rotating_the_feed_revokes_the_old_url(client):
    first = client.post("/api/calendar/feed").json()["url"]
    second = client.post("/api/calendar/feed").json()["url"]
    assert first != second
    assert client.get(first[first.index("/api/") :]).status_code == 404
    assert client.get(second[second.index("/api/") :]).status_code == 200


def test_today(client):
    d0 = today(client)
    with client.app.state.db.uow() as u:
        th = u.threads.create(Thread(title="VPB 2025", module="taxes"))
        u.deadlines.create(Deadline(title="Late", due=d0 - timedelta(days=2), thread_id=th.id))
        u.deadlines.create(Deadline(title="Soon", due=d0 + timedelta(days=3), thread_id=th.id))
        u.deadlines.create(Deadline(title="Later", due=d0 + timedelta(days=40)))
        u.drafts.create(Draft(thread_id=th.id, subject="Bezwaar", body="..."))
        u.commit()
    body = client.get("/api/today").json()
    assert [x["deadline"]["title"] for x in body["overdue"]] == ["Late"]
    assert [x["deadline"]["title"] for x in body["due_soon"]] == ["Soon"]
    assert body["due_soon"][0]["thread_title"] == "VPB 2025"
    assert [d["draft"]["subject"] for d in body["approvals"]] == ["Bezwaar"]
    assert body["approvals"][0]["thread_title"] and body["to_export"] == []
    assert body["inbox"] == {"to_check": 0, "being_read": 0, "failed": 0}
    assert body["monthly_budget_usd"] == 50.0


def test_ics_lines_are_folded_without_breaking_characters():
    line = "SUMMARY:" + "é" * 60
    folded = _fold(line)
    assert all(len(part.encode()) <= 75 for part in folded.split("\r\n"))
    assert folded.replace("\r\n ", "") == line
    out = ics([Deadline(title="x", due=date(2027, 1, 31))], {}, "https://s", "s")
    assert "DTEND;VALUE=DATE:20270201" in out and out.endswith("END:VCALENDAR\r\n")


def test_feed_tokens_stay_out_of_access_logs():
    import logging

    from app.main import _HideFeedTokens

    rec = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        "",
        0,
        '%s - "%s %s"',
        ("1.2.3.4", "GET", "/api/calendar/abcDEF_123.ics"),
        None,
    )
    _HideFeedTokens().filter(rec)
    assert "abcDEF" not in rec.getMessage() and "/api/calendar/***.ics" in rec.getMessage()


def test_today_shows_the_last_backup(client):
    assert client.get("/api/today").json()["last_backup"] is None
    status = client.app.state.settings.audit_dir / "backup-status.json"
    status.parent.mkdir(parents=True, exist_ok=True)
    status.write_text('{"date": "2026-12-19", "done_at": "2026-12-19T02:31:00Z"}\n')
    assert client.get("/api/today").json()["last_backup"] == "2026-12-19"
    status.write_text("garbage")
    assert client.get("/api/today").json()["last_backup"] is None
