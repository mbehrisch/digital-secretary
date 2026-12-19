"""The chat in a thread: Michael asks, Claude looks things up and answers.

The tools run in their own short unit of work per call, so a long answer never
holds a transaction open, and they only read (see tools.py).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

from app.audit import AuditLog
from app.domain.models import ChatMessage, ChatRole, ChatStatus, now

from secretary_worker.model import ChatRequest, ModelError, SecretaryModel
from secretary_worker.pipeline import month_spend, record_run
from secretary_worker.tools import TOOLS, ChatTools

log = logging.getLogger("secretary.chat")

HISTORY = 20  # earlier turns sent along with a question


class Chatter:
    def __init__(
        self,
        db,
        model: SecretaryModel,
        audit: AuditLog,
        *,
        monthly_budget_usd: float | None = None,
        clock: Callable[[], datetime] = now,
        timezone: str = "Europe/Amsterdam",
    ) -> None:
        self.db, self.model, self.audit = db, model, audit
        self.monthly_budget_usd = monthly_budget_usd
        self.clock = clock
        self.tz = ZoneInfo(timezone)

    def run_tool(self, name: str, args: dict) -> str:
        with self.db.uow() as u:
            return ChatTools(u).run(name, args)

    def answer_next(self) -> ChatMessage | None:
        today = self.clock().astimezone(self.tz).date()
        if self.monthly_budget_usd is not None and (
            month_spend(self.db, today) >= self.monthly_budget_usd
        ):
            return None
        with self.db.uow() as u:
            waiting = sorted(u.chat.list(status=ChatStatus.PENDING), key=lambda m: m.created_at)
            if not waiting:
                return None
            question = waiting[0]
            thread = u.threads.get(question.thread_id)
            earlier = sorted(u.chat.list(thread_id=thread.id), key=lambda m: m.created_at)
        # Answered questions and their answers, then this question. Failed or
        # still-waiting questions are left out.
        history = [
            (m.role.value, m.text)
            for m in earlier
            if m.created_at < question.created_at
            and (m.role is ChatRole.ASSISTANT or m.status is ChatStatus.ANSWERED)
        ][-(HISTORY - 1) :] + [("user", question.text)]
        while history and history[0][0] != "user":  # a conversation starts with Michael
            history.pop(0)
        request = ChatRequest(thread.id, thread.title, history, TOOLS, today)
        try:
            result = self.model.chat(request, self.run_tool)
        except ModelError as e:
            log.warning("chat %s: %s", question.id, e)
            with self.db.uow() as u:
                failed = u.chat.update(
                    u.chat.get(question.id).model_copy(
                        update={"status": ChatStatus.FAILED, "error": str(e)[:500]}
                    )
                )
                record_run(u, "chat", e.usage, str(e)[:500], thread_id=thread.id)
                u.commit()
            return failed
        with self.db.uow() as u:
            u.chat.update(
                u.chat.get(question.id).model_copy(update={"status": ChatStatus.ANSWERED})
            )
            answer = u.chat.create(
                ChatMessage(
                    thread_id=thread.id,
                    role=ChatRole.ASSISTANT,
                    text=result.text,
                    model=result.usage.model,
                )
            )
            record_run(u, "chat", result.usage, None, thread_id=thread.id)
            u.commit()
        self.audit.write(
            "worker", "chat.answer", answer.id, thread=thread.id, lookups=result.tool_calls
        )
        return answer
