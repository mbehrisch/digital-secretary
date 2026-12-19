"""The search box, through the HTTP API, and the shared search function."""

from datetime import timedelta

import pytest

from app.dao.memory.store import MemoryDatabase
from app.domain.models import Document, Item, ItemSource, ItemStatus, Reference, Thread, now
from app.search import SearchTooShort, search
from tests.apiclient import logged_in_client


@pytest.fixture
def client(tmp_path):
    c, _ = logged_in_client(tmp_path)
    yield c
    c.__exit__(None, None, None)


def _letters(db):
    with db.uow() as u:
        t = u.threads.create(Thread(title="Triplex VPB 2025", module="taxes"))
        u.items.create(
            Item(
                source=ItemSource.UPLOAD,
                title="aanslag.pdf",
                status=ItemStatus.ACCEPTED,
                thread_id=t.id,
                received_at=now() - timedelta(days=3),
                cover_sheet={
                    "summary": "Provisional assessment VPB 2025.",
                    "sender_organisation": "Belastingdienst",
                    "references": [{"kind": "assessment-number", "value": "1234.56.789.V.65"}],
                },
            )
        )
        u.items.create(
            Item(
                source=ItemSource.UPLOAD,
                title="reminder.pdf",
                status=ItemStatus.PROPOSED,
                cover_sheet={"summary": "Reminder:   VPB  2025 is due."},
            )
        )
        u.items.create(
            Item(source=ItemSource.UPLOAD, title="vpb spam.pdf", status=ItemStatus.REJECTED)
        )
        corrected = u.items.create(
            Item(source=ItemSource.UPLOAD, title="brief.pdf", status=ItemStatus.ACCEPTED)
        )
        doc = u.documents.create(
            Document(filename="brief.pdf", storage_path="/b.pdf", sha256="b", item_id=corrected.id)
        )
        ref = u.references.create(Reference(kind="case", value="AWB 27/0042", label="appeal"))
        u.references.link_document(ref.id, doc.id)
        u.commit()
    return t


def test_search_finds_letters_and_threads():
    db = MemoryDatabase()
    t = _letters(db)
    with db.uow() as u:
        by_ref = search(u, "1234.56.789")
        assert [i.title for i in by_ref.letters] == ["aanslag.pdf"] and by_ref.threads == []
        # Case and runs of spaces do not matter; rejected letters are left out;
        # the newest letter comes first.
        both = search(u, "vpb 2025")
        assert [i.title for i in both.letters] == ["reminder.pdf", "aanslag.pdf"]
        assert [x.id for x in both.threads] == [t.id]
        assert search(u, "belastingdienst").letters[0].title == "aanslag.pdf"
        # A reference Michael accepted finds its letter, by value or label.
        assert [i.title for i in search(u, "awb 27").letters] == ["brief.pdf"]
        assert [i.title for i in search(u, "appeal").letters] == ["brief.pdf"]
        assert search(u, "vpb", limit=1).more is True
        with pytest.raises(SearchTooShort):
            search(u, " v ")


def test_search_api(client):
    t = _letters(client.app.state.db)
    r = client.get("/api/search", params={"q": "1234.56"})
    assert r.status_code == 200, r.text
    hit = r.json()["letters"][0]
    assert hit["title"] == "aanslag.pdf"
    assert hit["sender"] == "Belastingdienst"
    assert hit["thread_id"] == t.id and hit["thread_title"] == "Triplex VPB 2025"
    assert client.get("/api/search", params={"q": "x"}).status_code == 422
