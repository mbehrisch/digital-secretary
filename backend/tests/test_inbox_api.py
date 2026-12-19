"""Upload, Inbox decisions and originals, through the HTTP API."""

import pytest

from app.domain.models import Entity, ItemStatus
from tests.apiclient import logged_in_client

PDF = b"%PDF-1.4\n% made-up letter: Belastingdienst, aanslag VPB 2025\n%%EOF\n"


@pytest.fixture
def client(tmp_path):
    c, _ = logged_in_client(tmp_path)
    yield c
    c.__exit__(None, None, None)


def upload(client, *files, **form):
    return client.post(
        "/api/items",
        files=[("files", (name, data, "application/octet-stream")) for name, data in files],
        data=form,
    )


def test_upload_creates_items_and_skips_duplicates(client, tmp_path):
    r = upload(client, ("aanslag.pdf", PDF), ("notes.txt", b"call the bank"))
    assert r.status_code == 201, r.text
    body = r.json()
    assert [v["item"]["title"] for v in body["items"]] == ["aanslag.pdf", "notes.txt"]
    doc = body["items"][0]["documents"][0]
    assert doc["mime_type"] == "application/pdf"
    assert doc["storage_path"].startswith("Originals/") and doc["storage_path"].endswith(".pdf")
    assert (tmp_path / "originals" / doc["storage_path"]).read_bytes() == PDF

    again = upload(client, ("copy-of-aanslag.pdf", PDF), ("evil.exe", b"MZ\x90\x00\x03\x00\xff"))
    assert again.json()["items"] == []
    assert again.json()["duplicates"] == ["copy-of-aanslag.pdf"]
    assert again.json()["refused"][0].startswith("evil.exe")

    listed = client.get("/api/items?status=new").json()
    assert {v["item"]["title"] for v in listed} == {"aanslag.pdf", "notes.txt"}


def test_original_is_served_with_safe_headers(client):
    doc = upload(client, ("brief.txt", b"<script>alert(1)</script>")).json()["items"][0]
    r = client.get(f"/api/documents/{doc['documents'][0]['id']}/original")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/plain")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-security-policy"].startswith("sandbox")
    assert r.content == b"<script>alert(1)</script>"


def test_original_with_a_non_ascii_name():
    from app.api.deps import content_disposition

    value = content_disposition("inline", 'Łódź "brief".pdf')
    assert value.startswith('inline; filename="__d_ _brief_.pdf"; ')
    assert value.endswith("filename*=UTF-8''%C5%81%C3%B3d%C5%BA%20%22brief%22.pdf")


def test_accept_into_new_thread_creates_graph_facts(client):
    app = client.app
    with app.state.db.uow() as u:
        ent = u.entities.create(Entity(name="Triplex Analytics B.V."))
        u.commit()
    view = upload(client, ("aanslag.pdf", PDF)).json()["items"][0]
    item_id, doc_id = view["item"]["id"], view["documents"][0]["id"]

    r = client.post(
        f"/api/items/{item_id}/accept",
        json={
            "new_thread_title": "Triplex taxes 2026",
            "module": "taxes",
            "entity_id": ent.id,
            "deadlines": [{"title": "Pay VPB", "due": "2027-01-31", "kind": "payment"}],
            "references": [
                {"kind": "assessment-number", "value": "1234.56.789.V.65.01", "label": "VPB"}
            ],
            "sender_organisation": "Belastingdienst",
        },
    )
    assert r.status_code == 200, r.text
    item = r.json()["item"]
    assert item["status"] == "accepted" and item["thread_id"]

    detail = client.get(f"/api/threads/{item['thread_id']}").json()
    assert detail["thread"]["module"] == "taxes"
    assert detail["thread"]["entity_id"] == ent.id
    assert [d["title"] for d in detail["deadlines"]] == ["Pay VPB"]
    assert detail["deadlines"][0]["source_document_id"] == doc_id
    assert [d["id"] for d in detail["documents"]] == [doc_id]
    assert [c["name"] for c in detail["contacts"]] == ["Belastingdienst"]
    assert [(r["kind"], r["value"]) for r in detail["references"]] == [
        ("assessment-number", "1234.56.789.V.65.01")
    ]
    with app.state.db.uow() as u:
        ref = u.references.find("assessment-number", "1234.56.789.V.65.01")
        assert [d.id for d in u.references.documents(ref.id)] == [doc_id]

    assert client.post(f"/api/items/{item_id}/reject").status_code == 409
    summary = client.get("/api/threads").json()
    assert summary[0]["open_deadlines"] == 1 and summary[0]["next_due"] == "2027-01-31"


def test_accept_validation(client):
    item_id = upload(client, ("a.pdf", PDF)).json()["items"][0]["item"]["id"]
    both = {"thread_id": "x", "new_thread_title": "y"}
    assert client.post(f"/api/items/{item_id}/accept", json=both).status_code == 422
    bad_module = {"new_thread_title": "y", "module": "astrology"}
    assert client.post(f"/api/items/{item_id}/accept", json=bad_module).status_code == 409
    missing = {"thread_id": "nope"}
    assert client.post(f"/api/items/{item_id}/accept", json=missing).status_code == 404
    foreign_doc = {
        "new_thread_title": "y",
        "deadlines": [{"title": "t", "due": "2027-01-01", "document_id": "other"}],
    }
    assert client.post(f"/api/items/{item_id}/accept", json=foreign_doc).status_code == 409
    with client.app.state.db.uow() as u:
        assert u.threads.list() == []  # nothing half-done after a refusal


def test_reject_and_retry(client):
    item_id = upload(client, ("a.pdf", PDF)).json()["items"][0]["item"]["id"]
    assert client.post(f"/api/items/{item_id}/reject").json()["item"]["status"] == "rejected"
    assert client.post(f"/api/items/{item_id}/retry").json()["item"]["status"] == "new"
    assert client.post(f"/api/items/{item_id}/retry").status_code == 409
    assert client.post("/api/items/missing/reject").status_code == 404


def test_file_under_sets_the_proposed_thread(client):
    t = client.post("/api/threads", json={"title": "Payroll 2026", "module": "taxes"}).json()
    view = upload(client, ("a.pdf", PDF), file_under=t["id"]).json()["items"][0]
    assert view["item"]["proposed_thread_id"] == t["id"]
    assert upload(client, ("b.pdf", PDF + b" "), file_under="nope").status_code == 404


def test_writes_need_same_origin_and_login(client):
    r = client.post(
        "/api/threads",
        json={"title": "x", "module": "taxes"},
        headers={"Origin": "https://evil.example"},
    )
    assert r.status_code == 403
    client.cookies.clear()
    assert client.get("/api/items").status_code == 401


def test_modules_and_audit(client, tmp_path):
    ids = [m["id"] for m in client.get("/api/modules").json()]
    assert ids[0] == "general" and {"taxes", "company-admin"} <= set(ids)
    upload(client, ("a.pdf", PDF))
    log = "".join(p.read_text() for p in (tmp_path / "audit").glob("*.jsonl"))
    assert '"item.upload"' in log
    assert ItemStatus.NEW.value == "new"


def _proposed(client, name, **cover):
    """An uploaded item as the reader leaves it, with a made-up cover sheet."""
    view = upload(client, (name, PDF + name.encode())).json()["items"][0]
    sheet = {
        "title": "VPB 2025 provisional assessment",
        "doc_type": "taxes.assessment",
        "doc_date": "2026-12-12",
        "sender_organisation": "Belastingdienst",
        "sender_name": None,
        "deadlines": [{"title": "Pay", "due": "2027-01-31", "kind": "payment"}],
        "references": [{"kind": "assessment-number", "value": "1234.56.789", "label": ""}],
        **cover,
    }
    with client.app.state.db.uow() as u:
        item = u.items.get(view["item"]["id"])
        u.items.update(
            item.model_copy(
                update={
                    "status": ItemStatus.PROPOSED,
                    "cover_sheet": sheet,
                    "proposed_module": "taxes",
                    "proposed_thread_title": "Triplex VPB 2025",
                }
            )
        )
        u.commit()
    return view["item"]["id"]


def test_accepting_records_what_was_corrected(client):
    as_read = {
        "new_thread_title": "VPB 2025 (renamed)",
        "module": "taxes",
        "doc_type": "taxes.assessment",
        "doc_date": "2026-12-12",
        "sender_organisation": " belastingdienst ",
        "deadlines": [{"title": "Pay VPB, reworded", "due": "2027-01-31"}],
        "references": [{"kind": "assessment-number", "value": "1234.56.789"}],
    }
    right = _proposed(client, "a.pdf")
    r = client.post(f"/api/items/{right}/accept", json=as_read)
    assert r.json()["item"]["corrections"] == []

    wrong = _proposed(client, "b.pdf")
    changed = {**as_read, "doc_type": "taxes.reminder", "deadlines": []}
    r = client.post(f"/api/items/{wrong}/accept", json=changed)
    assert r.json()["item"]["corrections"] == ["doc_type", "deadlines"]

    client.post(f"/api/items/{_proposed(client, 'c.pdf')}/reject")
    stats = client.get("/api/stats/reading?days=7").json()
    assert stats["received"] == 3 and stats["accepted"] == 2
    assert stats["accepted_unchanged"] == 1 and stats["rejected"] == 1
    assert stats["corrections"] == {"doc_type": 1, "deadlines": 1}


def test_accept_into_a_new_thread_from_a_template(client):
    item_id = _proposed(client, "bezwaar.pdf")
    r = client.post(
        f"/api/items/{item_id}/accept",
        json={
            "new_thread_title": "Objection VPB 2025",
            "module": "taxes",
            "template": "taxes.objection",
        },
    )
    assert r.status_code == 200, r.text
    t = client.get(f"/api/threads/{r.json()['item']['thread_id']}").json()["thread"]
    assert t["template"] == "taxes.objection" and len(t["checklist"]) == 5
    other = _proposed(client, "other.pdf")
    bad = client.post(
        f"/api/items/{other}/accept",
        json={"new_thread_title": "X", "module": "general", "template": "taxes.objection"},
    )
    assert bad.status_code in (409, 422)


def test_move_a_filed_letter_to_another_thread(client):
    view = upload(client, ("aanslag-move.pdf", PDF + b"move")).json()["items"][0]
    item_id = view["item"]["id"]
    assert client.post(f"/api/items/{item_id}/move", json={"thread_id": "x"}).status_code == 409
    r = client.post(
        f"/api/items/{item_id}/accept",
        json={
            "new_thread_title": "Wrong thread",
            "deadlines": [{"title": "Pay VPB", "due": "2027-01-31", "kind": "payment"}],
        },
    )
    old = r.json()["item"]["thread_id"]
    right = client.post("/api/threads", json={"title": "Right thread", "module": "taxes"}).json()
    assert client.post(f"/api/items/{item_id}/move", json={"thread_id": "nope"}).status_code == 404

    moved = client.post(f"/api/items/{item_id}/move", json={"thread_id": right["id"]})
    assert moved.status_code == 200, moved.text
    assert moved.json()["item"]["thread_id"] == right["id"]
    assert "thread" in moved.json()["item"]["corrections"]
    detail = client.get(f"/api/threads/{right['id']}").json()
    assert [d["title"] for d in detail["deadlines"]] == ["Pay VPB"]
    assert [i["id"] for i in detail["items"]] == [item_id]
    assert client.get(f"/api/threads/{old}").json()["deadlines"] == []


def test_thread_dossier_zip(client):
    import io
    import zipfile

    view = upload(client, ("Łódź aanslag.pdf", PDF + b"dossier")).json()["items"][0]
    item_id = view["item"]["id"]
    r = client.post(
        f"/api/items/{item_id}/accept",
        json={
            "new_thread_title": "VPB 2025 / Triplex",
            "deadlines": [{"title": "Pay VPB", "due": "2027-01-31", "kind": "payment"}],
            "references": [{"kind": "assessment-number", "value": "1234.56.789"}],
        },
    )
    thread_id = r.json()["item"]["thread_id"]
    z = client.get(f"/api/threads/{thread_id}/dossier")
    assert z.status_code == 200 and z.headers["content-type"] == "application/zip"
    assert 'filename="VPB 2025 _ Triplex.zip"' in z.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(z.content)) as f:
        names = f.namelist()
        overview = f.read("overview.md").decode()
        assert f.read(next(n for n in names if n.startswith("letters/"))) == PDF + b"dossier"
    assert "letters/01-Łódź aanslag.pdf" in names
    assert "- assessment-number: 1234.56.789" in overview
    assert "- 2027-01-31 Pay VPB (open)" in overview
    assert client.get("/api/threads/nope/dossier").status_code == 404
