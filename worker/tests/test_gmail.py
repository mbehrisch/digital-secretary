import base64
import json
from email.message import EmailMessage

import httpx
from app.domain.models import ItemSource

from secretary_worker.gmail import GmailClient, GmailSource

PDF = b"%PDF-1.4\n% made-up attachment\n%%EOF\n"


def mail() -> bytes:
    msg = EmailMessage()
    msg["From"] = "Belastingdienst <noreply@example.nl>"
    msg["Subject"] = "Herinnering aangifte loonheffingen"
    msg.set_content("Zie bijlage.")
    msg.add_attachment(PDF, maintype="application", subtype="pdf", filename="brief.pdf")
    return msg.as_bytes()


def fake_google(calls):
    raw = base64.urlsafe_b64encode(mail()).decode().rstrip("=")

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.host == "oauth2.googleapis.com":
            assert b"refresh_token=r1" in request.content
            return httpx.Response(200, json={"access_token": "a1", "expires_in": 3600})
        assert request.headers["authorization"] == "Bearer a1"
        path = request.url.path
        if path.endswith("/labels"):
            return httpx.Response(
                200,
                json={
                    "labels": [{"id": "L1", "name": "secretary/taxes"}, {"id": "L2", "name": "x"}]
                },
            )
        if path.endswith("/messages"):
            assert request.url.params["labelIds"] == "L1"
            return httpx.Response(200, json={"messages": [{"id": "m1"}]})
        if path.endswith("/messages/m1"):
            return httpx.Response(200, json={"id": "m1", "raw": raw})
        return httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_imports_labelled_messages_once(db, files, audit):
    calls = []
    token = {"client_id": "c", "client_secret": "s", "refresh_token": "r1"}
    src = GmailSource(db, files, audit, GmailClient(token, fake_google(calls)))
    assert src.poll() == 1
    assert src.poll() == 0
    assert sum(p.endswith("/messages/m1") for p in calls) == 1  # not fetched again
    assert sum("token" in p for p in calls) == 1  # access token reused
    with db.uow() as u:
        item = u.items.find_external(ItemSource.GMAIL.value, "m1")
        docs = u.documents.list(item_id=item.id)
    assert item.title == "Herinnering aangifte loonheffingen"
    assert item.proposed_module == "taxes"
    assert item.sender.startswith("Belastingdienst")
    assert [d.mime_type for d in docs] == ["message/rfc822", "application/pdf"]
    assert json.loads(json.dumps(item.model_dump(mode="json")))  # serialisable


def test_unimportable_message_is_not_fetched_again(db, files, audit, monkeypatch):
    import secretary_worker.gmail as g

    calls = []
    token = {"client_id": "c", "client_secret": "s", "refresh_token": "r1"}
    src = GmailSource(db, files, audit, GmailClient(token, fake_google(calls)))

    class Nothing:
        item, refused = None, ["too large"]

    monkeypatch.setattr(g, "ingest", lambda *a, **k: Nothing)
    assert src.poll() == 0 and src.poll() == 0
    assert sum(p.endswith("/messages/m1") for p in calls) == 1
