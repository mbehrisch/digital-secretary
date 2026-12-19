"""The reader pipeline against the in-memory store, with scripted models."""

from datetime import timedelta

import pytest
from app.domain.cover_sheet import (
    CoverSheet,
    DeadlineKind,
    ExtractedDeadline,
    ExtractedReference,
)
from app.domain.models import (
    Document,
    Entity,
    Item,
    ItemSource,
    ItemStatus,
    Reference,
    Thread,
    ThreadStatus,
)
from app.intake import Part, ingest

from secretary_worker.fake import FakeModel
from secretary_worker.model import ModelError, ReadResult, SecretaryModel, Usage
from secretary_worker.pipeline import Reader
from tests.conftest import TODAY

PDF = b"%PDF-1.4\n% made-up letter\n%%EOF\n"


class Scripted(SecretaryModel):
    """Returns the given cover sheet, or raises the given error."""

    name = "scripted"

    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []

    def read(self, request):
        self.requests.append(request)
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return ReadResult(a, Usage("claude-opus-5-5", "read.v1", 5000, 800, cost_usd=0.036))

    def draft(self, request):
        raise NotImplementedError


def sheet(**kw) -> CoverSheet:
    base = dict(
        title="VPB 2025 provisional assessment",
        module="taxes",
        doc_type="taxes.assessment",
        entity="Triplex Analytics B.V.",
        sender_name=None,
        sender_organisation="Belastingdienst",
        doc_date="2026-12-12",
        language="nl",
        summary="Provisional assessment.",
        action_needed="Pay by 31 January.",
        references=[],
        amounts=[],
        deadlines=[
            ExtractedDeadline(
                title="Pay", due="2027-01-31", kind=DeadlineKind.PAYMENT, source_quote="..."
            )
        ],
        thread_id=None,
        new_thread_title="Triplex VPB 2025",
        confidence=0.95,
        warnings=[],
    )
    base.update(kw)
    return CoverSheet(**base)


def add_item(db, files, name="aanslag.pdf", data=PDF, **kw) -> Item:
    with db.uow() as u:
        got = ingest(u, files, ItemSource.UPLOAD, name, [Part(name, data)], **kw)
        u.commit()
    return got.item


def reader(db, files, audit, modules, model, **kw) -> Reader:
    return Reader(db, files, model, modules, audit, clock=lambda: TODAY, **kw)


@pytest.fixture
def triplex(db):
    with db.uow() as u:
        ent = u.entities.create(Entity(name="Triplex Analytics B.V."))
        u.commit()
    return ent


def test_reads_an_item_into_a_proposal(db, files, audit, modules, triplex):
    item = add_item(db, files)
    model = Scripted(sheet())
    out = reader(db, files, audit, modules, model).read_next()

    assert out.status is ItemStatus.PROPOSED
    assert out.title == "VPB 2025 provisional assessment"
    assert out.proposed_module == "taxes"
    assert out.proposed_thread_id is None
    assert out.proposed_thread_title == "Triplex VPB 2025"
    assert out.proposed_entity_id == triplex.id
    assert out.cover_sheet["deadlines"][0]["due"] == "2027-01-31"
    assert out.cover_sheet["reader"]["model"] == "claude-opus-5-5"
    assert out.cover_sheet["reader"]["prompt_version"] == "read.v1"

    req = model.requests[0]
    assert req.attachments[0].data == PDF and req.attachments[0].mime_type == "application/pdf"
    assert req.entities == ["Triplex Analytics B.V."]
    assert req.today == TODAY.date()
    with db.uow() as u:
        runs = u.model_runs.list(item_id=item.id)
        assert [(r.model, r.cost_usd, r.ok) for r in runs] == [("claude-opus-5-5", 0.036, True)]
    assert reader(db, files, audit, modules, model).read_next() is None  # nothing left


def test_answer_is_held_to_what_was_offered(db, files, audit, modules):
    with db.uow() as u:
        closed = u.threads.create(Thread(title="Old", module="taxes", status=ThreadStatus.CLOSED))
        u.commit()
    add_item(db, files)
    bad = sheet(
        module="astrology",
        doc_type="astrology.horoscope",
        thread_id=closed.id,  # closed threads are not offered
        entity="Some Other B.V.",
        deadlines=[
            ExtractedDeadline(title="x", due="31-01-2027", kind=DeadlineKind.OTHER, source_quote="")
        ],
    )
    model = Scripted(bad)
    out = reader(db, files, audit, modules, model).read_next()
    cs = out.cover_sheet
    assert (cs["module"], cs["doc_type"]) == ("general", "general.letter")
    assert out.proposed_thread_id is None and out.proposed_thread_title == "Triplex VPB 2025"
    assert out.proposed_entity_id is None and cs["deadlines"] == []
    assert len(cs["reader"]["notes"]) == 5
    assert model.requests[0].threads == []


def test_known_thread_and_file_under(db, files, audit, modules):
    with db.uow() as u:
        a = u.threads.create(Thread(title="Triplex VPB 2025", module="taxes"))
        b = u.threads.create(Thread(title="Payroll 2026", module="taxes"))
        u.commit()
    add_item(db, files)
    add_item(db, files, "loon.pdf", PDF + b"2", file_under=b.id)
    model = Scripted(sheet(thread_id=a.id, new_thread_title=None), sheet(thread_id=a.id))
    r = reader(db, files, audit, modules, model)
    first, second = r.read_next(), r.read_next()
    assert first.proposed_thread_id == a.id and first.proposed_thread_title is None
    assert second.proposed_thread_id == b.id  # Michael's choice wins over the model's


def test_shared_reference_proposes_the_existing_thread(db, files, audit, modules):
    with db.uow() as u:
        vpb = u.threads.create(Thread(title="Triplex VPB 2025", module="taxes"))
        done = u.threads.create(
            Thread(title="Old matter", module="taxes", status=ThreadStatus.CLOSED)
        )
        for thread, number in ((vpb, "1234.56.789.V.65"), (done, "9999.00.000")):
            item = u.items.create(
                Item(
                    source=ItemSource.UPLOAD,
                    title="earlier",
                    status=ItemStatus.ACCEPTED,
                    thread_id=thread.id,
                )
            )
            doc = u.documents.create(
                Document(
                    filename="a.pdf", storage_path=f"/{number}", sha256=number, item_id=item.id
                )
            )
            ref = u.references.create(Reference(kind="assessment-number", value=number))
            u.references.link_document(ref.id, doc.id)
        u.commit()
    add_item(db, files)
    add_item(db, files, "old.pdf", PDF + b"old")
    ref = ExtractedReference(kind="assessment-number", value=" 1234.56.789.V.65 ", label="")
    stale = ExtractedReference(kind="assessment-number", value="9999.00.000", label="")
    model = Scripted(sheet(references=[ref]), sheet(references=[stale]))
    r = reader(db, files, audit, modules, model)
    first, second = r.read_next(), r.read_next()
    assert first.proposed_thread_id == vpb.id and first.proposed_thread_title is None
    assert any("1234.56.789.V.65" in n for n in first.cover_sheet["reader"]["notes"])
    # A closed thread is not proposed; the model's new thread stands.
    assert second.proposed_thread_id is None
    assert second.proposed_thread_title == "Triplex VPB 2025"


def test_retry_with_backoff_then_fail(db, files, audit, modules):
    item = add_item(db, files)
    cost = Usage("claude-opus-5-5", "read.v1", 10, 0, cost_usd=0.01)
    model = Scripted(ModelError("overloaded"), ModelError("cut off", cost), ModelError("again"))
    clock = [TODAY]
    r = Reader(db, files, model, modules, audit, clock=lambda: clock[0], max_attempts=3)

    out = r.read_next()
    assert out.status is ItemStatus.NEW and out.next_attempt_at == TODAY + timedelta(minutes=1)
    assert r.read_next() is None  # not due yet
    clock[0] += timedelta(minutes=2)
    out = r.read_next()
    assert out.status is ItemStatus.NEW and out.attempts == 2
    clock[0] += timedelta(minutes=11)
    out = r.read_next()
    assert out.status is ItemStatus.FAILED and out.error == "again"
    with db.uow() as u:
        assert [x.cost_usd for x in u.model_runs.list(item_id=item.id)] == [0.01]


def test_refusal_fails_at_once(db, files, audit, modules):
    add_item(db, files)
    model = Scripted(ModelError("declined", retryable=False))
    assert reader(db, files, audit, modules, model).read_next().status is ItemStatus.FAILED


def test_missing_original_fails(db, files, audit, modules, tmp_path):
    item = add_item(db, files)
    with db.uow() as u:
        doc = u.documents.list(item_id=item.id)[0]
    (tmp_path / "nextcloud" / doc.storage_path).unlink()
    out = reader(db, files, audit, modules, Scripted()).read_next()
    assert out.status is ItemStatus.FAILED and "original missing" in out.error


def test_budget_pauses_reading(db, files, audit, modules):
    add_item(db, files)
    add_item(db, files, "b.pdf", PDF + b"b")
    model = FakeModel(cost_usd=0.6)
    r = reader(db, files, audit, modules, model, monthly_budget_usd=1.0)
    assert r.read_next().status is ItemStatus.PROPOSED
    assert r.read_next().status is ItemStatus.PROPOSED  # 0.6 < 1.0 before this one
    add_item(db, files, "c.pdf", PDF + b"c")
    assert r.read_next() is None and r.month_spend() == pytest.approx(1.2)


def test_recover_and_decision_during_read(db, files, audit, modules):
    item = add_item(db, files)
    with db.uow() as u:
        u.items.update(u.items.get(item.id).model_copy(update={"status": ItemStatus.PROCESSING}))
        u.commit()
    r = reader(db, files, audit, modules, Scripted(sheet()))
    assert r.recover() == 1

    class RejectWhileReading(Scripted):
        def read(self, request):
            with db.uow() as u:
                u.items.update(
                    u.items.get(item.id).model_copy(update={"status": ItemStatus.REJECTED})
                )
                u.commit()
            return super().read(request)

    r.model = RejectWhileReading(sheet())
    assert r.read_next().status is ItemStatus.REJECTED


def test_uploaded_email_brings_its_attachments(db, files, audit, modules):
    from email.message import EmailMessage

    msg = EmailMessage()
    msg["From"] = "Belastingdienst <noreply@example.nl>"
    msg["Subject"] = "Uw aanslag"
    msg.set_content("Zie bijlage.")
    msg.add_attachment(PDF, maintype="application", subtype="pdf", filename="aanslag.pdf")
    msg.add_attachment(
        b"MZ\x00\x01", maintype="application", subtype="octet-stream", filename="x.exe"
    )
    add_item(db, files, "mail.eml", msg.as_bytes())
    model = Scripted(sheet())
    reader(db, files, audit, modules, model).read_next()
    kinds = [(a.filename, a.mime_type) for a in model.requests[0].attachments]
    assert kinds == [("mail.eml", "message/rfc822"), ("aanslag.pdf", "application/pdf")]
