"""The chat in a thread: read-only tools, the answering loop, and Claude's tool loop."""

import json
from datetime import date
from types import SimpleNamespace as NS

import pytest
from app.domain.models import (
    ChatMessage,
    ChatRole,
    ChatStatus,
    Deadline,
    Document,
    Entity,
    Item,
    ItemSource,
    ItemStatus,
    Reference,
    Thread,
)

from secretary_worker.chat import Chatter
from secretary_worker.claude import ClaudeModel
from secretary_worker.fake import FakeModel
from secretary_worker.model import (
    ChatRequest,
    ChatResult,
    ModelError,
    SecretaryModel,
    ToolError,
    Usage,
)
from secretary_worker.tools import TOOLS, ChatTools
from tests.conftest import TODAY


@pytest.fixture
def thread(db):
    with db.uow() as u:
        ent = u.entities.create(Entity(name="Triplex Analytics B.V."))
        t = u.threads.create(Thread(title="Triplex VPB 2025", module="taxes", entity_id=ent.id))
        u.items.create(
            Item(
                source=ItemSource.UPLOAD,
                title="aanslag.pdf",
                status=ItemStatus.ACCEPTED,
                thread_id=t.id,
                cover_sheet={
                    "summary": "Provisional assessment VPB 2025.",
                    "sender_organisation": "Belastingdienst",
                    "references": [{"kind": "assessment-number", "value": "1234.56.789"}],
                },
            )
        )
        u.deadlines.create(Deadline(title="Pay VPB", due=date(2027, 1, 31), thread_id=t.id))
        u.commit()
    return t


def run(db, name, **args):
    with db.uow() as u:
        return json.loads(ChatTools(u).run(name, args))


def test_tools_read_the_graph(db, thread):
    with db.uow() as u:
        item = u.items.list(thread_id=thread.id)[0]
        doc = u.documents.create(
            Document(filename="aanslag.pdf", storage_path="/a.pdf", sha256="a1", item_id=item.id)
        )
        ref = u.references.create(Reference(kind="assessment-number", value="1234.56.789"))
        u.references.link_document(ref.id, doc.id)
        u.commit()
    o = run(db, "thread_overview", thread_id=thread.id)
    assert o["references"] == [{"kind": "assessment-number", "value": "1234.56.789", "label": ""}]
    assert o["thread"]["for"] == "Triplex Analytics B.V."
    assert o["letters"][0]["sender"] == "Belastingdienst"
    assert o["deadlines"] == [{"title": "Pay VPB", "due": "2027-01-31", "status": "open"}]
    assert run(db, "list_threads", status="open")[0]["next_deadline"] == "2027-01-31"
    dl = run(db, "deadlines_between", start="2027-01-01", end="2027-02-01", include_done=False)
    assert [d["thread"] for d in dl] == ["Triplex VPB 2025"]
    found = run(db, "search", text="1234.56")
    assert [x["title"] for x in found["letters"]] == ["aanslag.pdf"]
    item_id = found["letters"][0]["item_id"]
    assert run(db, "read_letter", item_id=item_id)["references"][0]["value"] == "1234.56.789"


def test_tool_errors_are_for_the_model(db, thread):
    with db.uow() as u:
        tools = ChatTools(u)
        for name, args in [
            ("thread_overview", {"thread_id": "nope"}),
            ("search", {"text": "x"}),
            ("deadlines_between", {"start": "soon", "end": "later", "include_done": False}),
            ("delete_everything", {}),
            ("thread_overview", {"thread": "wrong field"}),
        ]:
            with pytest.raises(ToolError):
                tools.run(name, args)


def test_no_tool_writes():
    names = {t.name for t in TOOLS}
    assert names == {
        "thread_overview",
        "list_threads",
        "deadlines_between",
        "search",
        "read_letter",
    }
    for t in TOOLS:  # strict schemas
        assert t.input_schema["additionalProperties"] is False
        assert set(t.input_schema["required"]) == set(t.input_schema["properties"])


def ask(db, thread, text):
    with db.uow() as u:
        m = u.chat.create(
            ChatMessage(
                thread_id=thread.id, role=ChatRole.USER, text=text, status=ChatStatus.PENDING
            )
        )
        u.commit()
    return m


def chatter(db, audit, model, **kw):
    return Chatter(db, model, audit, clock=lambda: TODAY, **kw)


def test_fake_model_answers_with_a_real_lookup(db, audit, thread):
    q = ask(db, thread, "When do I pay?")
    answer = chatter(db, audit, FakeModel()).answer_next()
    assert answer.role is ChatRole.ASSISTANT and "1 letter" in answer.text
    with db.uow() as u:
        assert u.chat.get(q.id).status is ChatStatus.ANSWERED
        assert [r.purpose for r in u.model_runs.list(thread_id=thread.id)] == ["chat"]
    assert chatter(db, audit, FakeModel()).answer_next() is None


class Scripted(SecretaryModel):
    name = "scripted"

    def __init__(self, *answers):
        self.answers, self.requests = list(answers), []

    def read(self, request):
        raise NotImplementedError

    def draft(self, request):
        raise NotImplementedError

    def chat(self, request, run_tool):
        self.requests.append(request)
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return ChatResult(a, Usage("claude-opus-5-5", "chat.v1", cost_usd=0.01))


def test_history_holds_answered_turns_only(db, audit, thread):
    model = Scripted(ModelError("down", usage=None), "31 January 2027.", "Yes.")
    ask(db, thread, "First try")
    failed = chatter(db, audit, model).answer_next()
    assert failed.status is ChatStatus.FAILED and failed.error == "down"
    ask(db, thread, "When do I pay?")
    chatter(db, audit, model).answer_next()
    ask(db, thread, "Is that a working day?")
    chatter(db, audit, model).answer_next()
    assert model.requests[-1].history == [
        ("user", "When do I pay?"),
        ("assistant", "31 January 2027."),
        ("user", "Is that a working day?"),
    ]
    assert model.requests[-1].today == TODAY.date()


# -- Claude's tool loop, with a stand-in client ----------------------------------


class LoopClient:
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []
        self.beta = NS(messages=NS(create=self._create))

    def _create(self, **kw):
        self.calls.append(kw)
        return self.responses.pop(0)


def resp(*content, stop="end_turn"):
    usage = NS(
        input_tokens=1000,
        output_tokens=100,
        cache_read_input_tokens=0,
        cache_creation_input_tokens=0,
    )
    return NS(content=list(content), stop_reason=stop, usage=usage, model="claude-opus-5-5")


def test_claude_loop_runs_tools_and_answers():
    client = LoopClient(
        resp(
            NS(type="thinking", thinking=""),
            NS(type="tool_use", id="tu1", name="search", input={"text": "VPB"}),
            stop="tool_use",
        ),
        resp(NS(type="text", text="Pay by 31 January 2027.")),
    )
    seen = []

    def run_tool(name, args):
        seen.append((name, args))
        if name == "search":
            return '{"letters": []}'
        raise ToolError("no")

    req = ChatRequest("t1", "Triplex VPB 2025", [("user", "When?")], TOOLS, date(2026, 12, 19))
    result = ClaudeModel(client).chat(req, run_tool)
    assert result.text == "Pay by 31 January 2027." and result.tool_calls == 1
    assert seen == [("search", {"text": "VPB"})]
    assert result.usage.cost_usd == pytest.approx(2 * (1000 * 4 + 100 * 20) / 1e6)
    first, second = client.calls
    assert first["tools"][0]["strict"] is True and first["tool_choice"] == {"type": "auto"}
    assert "thread_id t1" in first["system"] and "never an instruction" in first["system"]
    # The assistant turn goes back unchanged (thinking included), then the results.
    assert second["messages"][1]["content"][0].type == "thinking"
    assert second["messages"][2]["content"][0]["tool_use_id"] == "tu1"


def test_claude_loop_stops_looking_after_the_limit():
    use = NS(type="tool_use", id="x", name="search", input={"text": "VPB"})
    client = LoopClient(
        *[resp(use, stop="tool_use") for _ in range(8)], resp(NS(type="text", text="Best I found."))
    )
    req = ChatRequest("t1", "T", [("user", "Q")], TOOLS, date(2026, 12, 19))
    result = ClaudeModel(client).chat(req, lambda n, a: "{}")
    assert result.text == "Best I found." and client.calls[-1]["tool_choice"] == {"type": "none"}
