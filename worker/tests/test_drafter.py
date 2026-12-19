"""The drafter against the in-memory store: requested drafts become text to check."""

from datetime import date

import pytest
from app import drafts
from app.domain.models import (
    Deadline,
    DraftStatus,
    Entity,
    Fact,
    ItemSource,
    ModelRun,
    Thread,
)
from app.intake import Part, ingest

from secretary_worker.drafter import Drafter
from secretary_worker.model import DraftResult, ModelError, SecretaryModel, Usage
from tests.conftest import TODAY

PDF = b"%PDF-1.4\n% made-up letter\n%%EOF\n"


class Scripted(SecretaryModel):
    name = "scripted"

    def __init__(self, *answers, on_call=None):
        self.answers = list(answers)
        self.requests = []
        self.on_call = on_call

    def read(self, request):
        raise NotImplementedError

    def draft(self, request):
        self.requests.append(request)
        if self.on_call:
            self.on_call()
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a


def usage(cost=0.05):
    return Usage("claude-opus-5-5", "draft.v1", 6000, 900, cost_usd=cost)


def result(**kw):
    base = dict(
        subject="Uitstel aangifte VPB 2025",
        body="Geachte heer, mevrouw,\n\nGraag vraag ik uitstel aan.\n\nMet vriendelijke groet,",
        recipient="Belastingdienst",
        notes=[],
        usage=usage(),
    )
    base.update(kw)
    return DraftResult(**base)


@pytest.fixture
def thread(db, files):
    with db.uow() as u:
        ent = u.entities.create(Entity(name="Triplex Analytics B.V."))
        t = u.threads.create(Thread(title="Triplex VPB 2025", module="taxes", entity_id=ent.id))
        got = ingest(u, files, ItemSource.UPLOAD, "aanslag.pdf", [Part("aanslag.pdf", PDF)])
        u.items.update(
            got.item.model_copy(
                update={"thread_id": t.id, "cover_sheet": {"summary": "Provisional assessment."}}
            )
        )
        u.deadlines.create(Deadline(title="Pay VPB", due=date(2027, 1, 31), thread_id=t.id))
        u.facts.create(Fact(statement="Fiscal year ends 31 December.", thread_id=t.id))
        u.commit()
    return t


def ask(db, thread, instructions="Ask for a delay", recipient=""):
    with db.uow() as u:
        d = drafts.request(u, thread.id, instructions, recipient)
        u.commit()
    return d


def drafter(db, files, audit, model, **kw):
    return Drafter(db, files, model, audit, clock=lambda: TODAY, **kw)


def test_writes_a_requested_draft(db, files, audit, thread):
    d = ask(db, thread)
    model = Scripted(result(notes=["Check the reference number."]))
    out = drafter(db, files, audit, model).write_next()

    assert out.id == d.id
    assert out.status is DraftStatus.DRAFT
    assert out.subject == "Uitstel aangifte VPB 2025"
    assert out.recipient == "Belastingdienst"
    assert out.model == "claude-opus-5-5" and out.prompt_version == "draft.v1"
    assert out.notes == "- Check the reference number." and out.error is None

    req = model.requests[0]
    assert req.instructions == "Ask for a delay"
    assert req.entity == "Triplex Analytics B.V."
    assert req.attachments[0].data == PDF
    assert "Provisional assessment." in req.letters[0]
    assert req.deadlines == ["2027-01-31: Pay VPB"]
    assert req.facts == ["Fiscal year ends 31 December."]
    assert req.today == TODAY.date()
    with db.uow() as u:
        runs = u.model_runs.list(thread_id=thread.id)
        assert [(r.purpose, r.ok) for r in runs] == [("draft", True)]
    assert drafter(db, files, audit, model).write_next() is None  # nothing left


def test_recipient_given_by_michael_wins(db, files, audit, thread):
    ask(db, thread, recipient="Inspecteur, Team VPB")
    out = drafter(db, files, audit, Scripted(result())).write_next()
    assert out.recipient == "Inspecteur, Team VPB"


def test_model_error_leaves_an_empty_draft_with_the_error(db, files, audit, thread):
    ask(db, thread)
    err = ModelError("refused", usage=usage(0.01), retryable=False)
    out = drafter(db, files, audit, Scripted(err)).write_next()
    assert out.status is DraftStatus.DRAFT
    assert out.body == "" and out.error == "refused"
    with db.uow() as u:
        runs = u.model_runs.list(thread_id=thread.id)
        assert [(r.ok, r.cost_usd) for r in runs] == [(False, 0.01)]


def test_discarded_while_writing_stays_discarded(db, files, audit, thread):
    d = ask(db, thread)

    def discard():
        with db.uow() as u:
            drafts.discard(u, d.id)
            u.commit()

    out = drafter(db, files, audit, Scripted(result(), on_call=discard)).write_next()
    assert out.status is DraftStatus.DISCARDED
    assert out.body == ""
    with db.uow() as u:
        assert len(u.model_runs.list(thread_id=thread.id)) == 1  # the cost still counts


def test_budget_pauses_drafting(db, files, audit, thread):
    ask(db, thread)
    with db.uow() as u:
        u.model_runs.create(
            ModelRun(purpose="read", model="claude-opus-5-5", prompt_version="read.v1", cost_usd=10)
        )
        u.commit()
    model = Scripted(result())
    assert drafter(db, files, audit, model, monthly_budget_usd=10).write_next() is None
    assert model.requests == []


def test_redraft_sees_the_current_text(db, files, audit, thread):
    d = ask(db, thread)
    model = Scripted(result(), result(subject="Uitstel VPB 2025, tweede versie"))
    drafter(db, files, audit, model).write_next()
    with db.uow() as u:
        drafts.edit(u, d.id, {"body": "Edited by Michael"})
        drafts.redraft(u, d.id, "Shorter please")
        u.commit()
    out = drafter(db, files, audit, model).write_next()
    req = model.requests[1]
    assert "Edited by Michael" in req.current_draft
    assert req.instructions.endswith("Changes asked: Shorter please")
    assert out.subject == "Uitstel VPB 2025, tweede versie"


def test_broken_thread_fails_the_draft_once(db, files, audit, thread):
    d = ask(db, thread)
    with db.uow() as u:
        u.threads.delete(thread.id)
        u.commit()
    model = Scripted(result())
    out = drafter(db, files, audit, model).write_next()
    assert out.id == d.id and out.status is DraftStatus.DRAFT
    assert out.error.startswith("could not gather the thread")
    assert model.requests == []
    assert drafter(db, files, audit, model).write_next() is None
