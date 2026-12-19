"""Worker entry point: intake sources, calendar rules, drafter and reader in one loop.

python -m secretary_worker.main
"""

from __future__ import annotations

import logging
import signal
import time
from collections.abc import Callable
from pathlib import Path

from app import rules
from app.audit import AuditLog
from app.dao.factory import build_store
from app.files import LocalFileStore
from app.modules import load_modules

from secretary_worker.chat import Chatter
from secretary_worker.config import WorkerSettings
from secretary_worker.drafter import Drafter
from secretary_worker.model import SecretaryModel
from secretary_worker.pipeline import Reader

RULES_SECONDS = 6 * 3600  # a new period's deadline appears within hours of its turn
HEARTBEAT = Path("/tmp/worker-heartbeat")  # noqa: S108 (container-local)
log = logging.getLogger("secretary.worker")


def build_model(settings: WorkerSettings) -> SecretaryModel:
    if settings.model == "fake":
        from secretary_worker.fake import FakeModel

        return FakeModel()
    import anthropic

    from secretary_worker.claude import ClaudeModel

    key = settings.anthropic_key()
    client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
    return ClaudeModel(client, model=settings.claude_model, effort=settings.claude_effort)


class Every:
    """Runs a job at most once per interval, and keeps the loop alive if it fails."""

    def __init__(self, seconds: float, job: Callable[[], object], name: str) -> None:
        self.seconds, self.job, self.name = seconds, job, name
        # None, not 0: monotonic time starts near zero at boot, so "0" would
        # hold back the first run on a freshly started machine or container.
        self.last: float | None = None

    def __call__(self) -> None:
        if self.last is not None and time.monotonic() - self.last < self.seconds:
            return
        self.last = time.monotonic()
        try:
            self.job()
        except Exception:
            log.exception("%s failed", self.name)


class Worker:
    def __init__(self, settings: WorkerSettings, heartbeat: Path = HEARTBEAT) -> None:
        self.settings = settings
        self.heartbeat = heartbeat
        self.running = True
        self.db = build_store(settings)
        files = LocalFileStore(settings.originals_dir)
        audit = AuditLog(settings.audit_dir)
        self.reader = Reader(
            self.db,
            files,
            build_model(settings),
            load_modules(settings.modules_dir),  # cached: the same tuple as self.modules
            audit,
            max_attempts=settings.max_attempts,
            monthly_budget_usd=settings.monthly_budget_usd,
            timezone=settings.timezone,
        )
        self.drafter = Drafter(
            self.db,
            files,
            self.reader.model,
            audit,
            monthly_budget_usd=settings.monthly_budget_usd,
            timezone=settings.timezone,
        )
        self.chatter = Chatter(
            self.db,
            self.reader.model,
            audit,
            monthly_budget_usd=settings.monthly_budget_usd,
            timezone=settings.timezone,
        )
        self.modules = load_modules(settings.modules_dir)
        self.audit = audit
        self.jobs: list[Every] = [Every(RULES_SECONDS, self.apply_rules, "calendar rules")]
        if settings.watch_dir:
            from secretary_worker.folder import FolderSource

            folder = FolderSource(self.db, files, settings.watch_dir, audit)
            self.jobs.append(Every(settings.watch_seconds, folder.poll, "watched folder"))
        if settings.gmail_token_file:
            from secretary_worker.gmail import GmailSource

            gmail = GmailSource.from_settings(self.db, files, audit, settings)
            self.jobs.append(Every(settings.gmail_seconds, gmail.poll, "gmail"))

    def apply_rules(self) -> None:
        """Make the recurring deadlines that come due within the horizon."""
        with self.db.uow() as u:
            made = rules.apply(u, self.modules, self.settings.today())
            u.commit()
        for d in made:
            self.audit.write("worker", "deadline.from_rule", d.id, rule=d.rule_key)

    def stop(self, *_: object) -> None:
        self.running = False

    def beat(self) -> None:
        self.heartbeat.write_text(str(time.time()))

    def tick(self) -> None:
        self.beat()
        for job in self.jobs:
            job()
        # Work through what is due: chat first and drafts next (Michael is
        # waiting for those), then the Inbox; then wait for the next tick.
        steps = (
            ("chat", self.chatter.answer_next),
            ("drafter", self.drafter.write_next),
            ("reader", self.reader.read_next),
        )
        for name, step in steps:
            while self.running:
                self.beat()  # a long batch must not look like a hung worker
                try:
                    if step() is None:
                        break
                except Exception:
                    log.exception("%s failed", name)
                    break

    def run(self) -> None:
        signal.signal(signal.SIGTERM, self.stop)
        signal.signal(signal.SIGINT, self.stop)
        self.reader.recover()
        log.info("worker started (model %s)", self.reader.model.name)
        while self.running:
            self.tick()
            time.sleep(self.settings.poll_seconds)
        close = getattr(self.db, "close", None)
        if close:
            close()
        log.info("worker stopped")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    Worker(WorkerSettings()).run()
