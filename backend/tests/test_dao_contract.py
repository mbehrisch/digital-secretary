"""Contract every DAO implementation must pass. The `db` fixture runs each test
against the in-memory store and, when NEO4J_TEST_URI is set, against Neo4j."""

from datetime import date

import pytest

from app.dao.base import NotFound
from app.domain.models import (
    Contact,
    Deadline,
    DeadlineStatus,
    Document,
    Draft,
    Entity,
    Fact,
    Item,
    ItemSource,
    ItemStatus,
    Reference,
    Thread,
    ThreadStatus,
)


def _seed(db):
    with db.uow() as uow:
        ent = uow.entities.create(Entity(name="Triplex Analytics B.V."))
        th = uow.threads.create(
            Thread(title="Triplex taxes 2026", module="taxes", entity_id=ent.id)
        )
        item = uow.items.create(
            Item(
                source=ItemSource.UPLOAD,
                title="Aanslag VPB",
                thread_id=th.id,
                cover_sheet={"sender": "Belastingdienst", "amounts": [1200.5]},
            )
        )
        doc = uow.documents.create(
            Document(
                filename="aanslag.pdf",
                storage_path="/secretary/2026/aanslag.pdf",
                sha256="abc123",
                item_id=item.id,
                doc_date=date(2026, 11, 20),
            )
        )
        uow.commit()
    return ent, th, item, doc


def test_create_get_roundtrip(db):
    ent, th, item, doc = _seed(db)
    with db.uow() as uow:
        got = uow.documents.get(doc.id)
        assert uow.items.get(item.id).cover_sheet == {
            "sender": "Belastingdienst",
            "amounts": [1200.5],
        }
        assert got.doc_date == date(2026, 11, 20)
        assert got.item_id == item.id
        assert got.created_at == doc.created_at
        t = uow.threads.get(th.id)
        assert t.entity_id == ent.id
        assert t.status is ThreadStatus.OPEN


def test_get_missing_raises(db):
    with db.uow() as uow, pytest.raises(NotFound):
        uow.threads.get("nope")


def test_create_with_missing_relationship_target_raises(db):
    with db.uow() as uow, pytest.raises(NotFound):
        uow.items.create(Item(source=ItemSource.GMAIL, title="x", thread_id="missing"))


def test_duplicate_id_rejected(db):
    _, th, _, _ = _seed(db)
    with db.uow() as uow, pytest.raises(ValueError):
        uow.threads.create(Thread(id=th.id, title="again", module="taxes"))


def test_rollback_without_commit(db):
    with db.uow() as uow:
        uow.threads.create(Thread(title="never saved", module="taxes"))
    with db.uow() as uow:
        assert uow.threads.list() == []


def test_update_changes_fields_and_relationships(db):
    _, th, item, _ = _seed(db)
    with db.uow() as uow:
        other = uow.threads.create(Thread(title="Payroll 2026", module="taxes"))
        moved = item.model_copy(update={"thread_id": other.id, "status": ItemStatus.ACCEPTED})
        saved = uow.items.update(moved)
        assert saved.updated_at >= item.updated_at
        uow.commit()
    with db.uow() as uow:
        got = uow.items.get(item.id)
        assert got.thread_id == other.id
        assert got.status is ItemStatus.ACCEPTED
        assert uow.items.list(thread_id=th.id) == []


def test_update_can_clear_relationship(db):
    _, _, item, _ = _seed(db)
    with db.uow() as uow:
        uow.items.update(item.model_copy(update={"thread_id": None}))
        uow.commit()
    with db.uow() as uow:
        assert uow.items.get(item.id).thread_id is None
        assert [i.id for i in uow.items.list(thread_id=None)] == [item.id]


def test_update_missing_raises(db):
    with db.uow() as uow, pytest.raises(NotFound):
        uow.threads.update(Thread(title="ghost", module="taxes"))


def test_list_filters(db):
    _seed(db)
    with db.uow() as uow:
        uow.threads.create(Thread(title="Closed one", module="taxes", status=ThreadStatus.CLOSED))
        uow.threads.create(Thread(title="Invoice 12", module="invoicing"))
        uow.commit()
    with db.uow() as uow:
        assert [t.title for t in uow.threads.list(module="taxes")] == [
            "Triplex taxes 2026",
            "Closed one",
        ]
        assert [t.title for t in uow.threads.list(status=ThreadStatus.CLOSED)] == ["Closed one"]
        assert len(uow.threads.list()) == 3


def test_delete_detaches(db):
    _, th, item, _ = _seed(db)
    with db.uow() as uow:
        uow.threads.delete(th.id)
        uow.commit()
    with db.uow() as uow:
        with pytest.raises(NotFound):
            uow.threads.get(th.id)
        assert uow.items.get(item.id).thread_id is None
        with pytest.raises(NotFound):
            uow.threads.delete(th.id)


def test_documents_by_hash_and_thread(db):
    _, th, _, doc = _seed(db)
    with db.uow() as uow:
        assert uow.documents.find_by_sha256("abc123").id == doc.id
        assert uow.documents.find_by_sha256("zzz") is None
        assert [d.id for d in uow.documents.for_thread(th.id)] == [doc.id]


def test_references_link_documents(db):
    _, _, _, doc = _seed(db)
    with db.uow() as uow:
        ref = uow.references.create(Reference(kind="rsin", value="123456789", label="Triplex"))
        uow.references.link_document(ref.id, doc.id)
        uow.references.link_document(ref.id, doc.id)  # idempotent
        with pytest.raises(NotFound):
            uow.references.link_document(ref.id, "missing")
        uow.commit()
    with db.uow() as uow:
        assert uow.references.find("rsin", "123456789").id == ref.id
        assert uow.references.find("rsin", "000") is None
        assert [d.id for d in uow.references.documents(ref.id)] == [doc.id]


def test_references_for_thread(db):
    _, th, item, doc = _seed(db)
    with db.uow() as uow:
        other = uow.items.create(Item(source=ItemSource.UPLOAD, title="Loose letter"))
        loose = uow.documents.create(
            Document(filename="x.pdf", storage_path="/x.pdf", sha256="x1", item_id=other.id)
        )
        second = uow.documents.create(
            Document(filename="b.pdf", storage_path="/b.pdf", sha256="b1", item_id=item.id)
        )
        rsin = uow.references.create(Reference(kind="rsin", value="123456789"))
        aanslag = uow.references.create(Reference(kind="aanslag", value="1234.56.789.V.65"))
        uow.references.create(Reference(kind="case", value="unlinked"))
        uow.references.link_document(rsin.id, doc.id)
        uow.references.link_document(rsin.id, second.id)  # two documents, listed once
        uow.references.link_document(aanslag.id, second.id)
        stray = uow.references.create(Reference(kind="case", value="elsewhere"))
        uow.references.link_document(stray.id, loose.id)
        uow.commit()
    with db.uow() as uow:
        assert [r.id for r in uow.references.for_thread(th.id)] == [rsin.id, aanslag.id]
        assert uow.references.for_thread("missing") == []


def test_deadlines_due_between(db):
    _, th, _, doc = _seed(db)
    with db.uow() as uow:
        uow.deadlines.create(
            Deadline(
                title="Pay VPB", due=date(2026, 12, 31), thread_id=th.id, source_document_id=doc.id
            )
        )
        uow.deadlines.create(Deadline(title="Object", due=date(2026, 12, 15), thread_id=th.id))
        uow.deadlines.create(
            Deadline(title="Old", due=date(2026, 12, 1), status=DeadlineStatus.DONE)
        )
        uow.deadlines.create(Deadline(title="Next year", due=date(2027, 2, 1)))
        uow.commit()
    with db.uow() as uow:
        dec = uow.deadlines.due_between(date(2026, 12, 1), date(2026, 12, 31))
        assert [d.title for d in dec] == ["Object", "Pay VPB"]
        assert dec[1].source_document_id == doc.id
        everything = uow.deadlines.due_between(date(2026, 12, 1), date(2026, 12, 31), status=None)
        assert [d.title for d in everything] == ["Old", "Object", "Pay VPB"]


def test_thread_contacts(db):
    _, th, _, _ = _seed(db)
    with db.uow() as uow:
        c = uow.contacts.create(Contact(name="Inspecteur", organisation="Belastingdienst"))
        uow.threads.add_contact(th.id, c.id)
        uow.commit()
    with db.uow() as uow:
        assert [x.name for x in uow.threads.contacts(th.id)] == ["Inspecteur"]


def test_drafts_and_facts_hang_on_threads(db):
    _, th, _, doc = _seed(db)
    with db.uow() as uow:
        uow.drafts.create(Draft(thread_id=th.id, subject="Bezwaar", body="Geachte..."))
        uow.facts.create(
            Fact(
                statement="VPB 2025 assessed at 1200.50", thread_id=th.id, source_document_id=doc.id
            )
        )
        uow.commit()
    with db.uow() as uow:
        assert [d.subject for d in uow.drafts.list(thread_id=th.id)] == ["Bezwaar"]
        fact = uow.facts.list(thread_id=th.id)[0]
        assert fact.source_document_id == doc.id


def test_users_with_passkeys(db):
    from app.domain.models import Passkey, Role, User

    with db.uow() as uow:
        u = uow.users.create(
            User(
                email="michael@example.nl",
                name="Michael",
                role=Role.OWNER,
                passkeys=[Passkey(credential_id="abc", public_key="pk", label="laptop")],
            )
        )
        uow.users.create(User(email="other@example.nl", name="Other", enrol_token_hash="h1"))
        uow.commit()
    with db.uow() as uow:
        got = uow.users.find_by_email(" Michael@Example.nl ")
        assert got.id == u.id and got.role is Role.OWNER
        assert got.passkeys[0].label == "laptop"
        assert got.passkeys[0].created_at == u.passkeys[0].created_at
        assert uow.users.find_by_credential("abc").id == u.id
        assert uow.users.find_by_credential("zzz") is None
        assert uow.users.find_by_enrol_token_hash("h1").email == "other@example.nl"


def test_items_found_by_external_id(db):
    with db.uow() as uow:
        uow.items.create(
            Item(source=ItemSource.GMAIL, title="Aanslag", external_id="msg-1", sender="x@y.nl")
        )
        uow.commit()
    with db.uow() as uow:
        assert uow.items.find_external("gmail", "msg-1").sender == "x@y.nl"
        assert uow.items.find_external("folder", "msg-1") is None
        assert uow.items.find_external("gmail", "msg-2") is None


def test_model_runs_usage_between(db):
    from datetime import UTC, datetime, timedelta

    from app.domain.models import ModelRun

    _, th, item, _ = _seed(db)
    t0 = datetime(2026, 12, 1, tzinfo=UTC)
    with db.uow() as uow:
        for i, day in enumerate([0, 5, 31]):
            uow.model_runs.create(
                ModelRun(
                    purpose="read",
                    model="claude-opus-5-5",
                    prompt_version="read.v1",
                    item_id=item.id,
                    input_tokens=1000 * (i + 1),
                    output_tokens=100,
                    cost_usd=0.01 * (i + 1),
                    created_at=t0 + timedelta(days=day),
                )
            )
        uow.commit()
    with db.uow() as uow:
        dec = uow.model_runs.usage_between(t0, datetime(2027, 1, 1, tzinfo=UTC))
        assert (dec.runs, dec.input_tokens, dec.output_tokens) == (2, 3000, 200)
        assert abs(dec.cost_usd - 0.03) < 1e-9
        empty = uow.model_runs.usage_between(t0 - timedelta(days=9), t0)
        assert (empty.runs, empty.cost_usd) == (0, 0.0)
        assert [r.item_id for r in uow.model_runs.list(item_id=item.id)] == [item.id] * 3


def test_unit_of_work_is_closed_after_commit(db):
    with db.uow() as uow:
        uow.threads.create(Thread(title="t", module="taxes"))
        uow.commit()
        with pytest.raises(Exception):  # noqa: B017 (each store raises its own type)
            uow.threads.list()


def test_rule_fields_and_checklists_roundtrip(db):
    from app.domain.models import ChecklistItem

    with db.uow() as u:
        ent = u.entities.create(Entity(name="GraphPolaris BV", calendar_rules=["taxes.vat-return"]))
        th = u.threads.create(
            Thread(
                title="Objection",
                module="taxes",
                checklist=[ChecklistItem(text="File it"), ChecklistItem(text="Grounds", done=True)],
            )
        )
        u.deadlines.create(Deadline(title="VAT", due=date(2027, 1, 31), rule_key="r|e|2026-Q4"))
        u.deadlines.create(Deadline(title="Other", due=date(2027, 1, 31)))
        u.commit()
    with db.uow() as u:
        assert u.entities.get(ent.id).calendar_rules == ["taxes.vat-return"]
        assert [(c.text, c.done) for c in u.threads.get(th.id).checklist] == [
            ("File it", False),
            ("Grounds", True),
        ]
        assert [d.title for d in u.deadlines.list(rule_key="r|e|2026-Q4")] == ["VAT"]
        assert u.deadlines.list(rule_key="r|e|2027-Q1") == []


def test_empty_and_unset_lists_stay_apart(db):
    with db.uow() as u:
        a = u.items.create(Item(source=ItemSource.UPLOAD, title="a", corrections=[]))
        b = u.items.create(Item(source=ItemSource.UPLOAD, title="b"))
        u.commit()
    with db.uow() as u:
        assert u.items.get(a.id).corrections == []  # read right
        assert u.items.get(b.id).corrections is None  # not decided


def test_chat_messages_hang_on_threads(db):
    from app.domain.models import ChatMessage, ChatRole, ChatStatus

    with db.uow() as u:
        th = u.threads.create(Thread(title="VPB 2025", module="taxes"))
        q = u.chat.create(
            ChatMessage(
                thread_id=th.id, role=ChatRole.USER, text="When?", status=ChatStatus.PENDING
            )
        )
        u.commit()
    with db.uow() as u:
        assert [m.id for m in u.chat.list(status=ChatStatus.PENDING)] == [q.id]
        got = u.chat.get(q.id)
        assert got.thread_id == th.id and got.role is ChatRole.USER
        u.chat.update(got.model_copy(update={"status": ChatStatus.ANSWERED}))
        u.chat.create(ChatMessage(thread_id=th.id, role=ChatRole.ASSISTANT, text="31 January."))
        u.commit()
    with db.uow() as u:
        assert len(u.chat.list(thread_id=th.id)) == 2
        assert u.chat.list(status=ChatStatus.PENDING) == []
