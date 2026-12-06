"""Append-only audit log: one JSON object per line, one file per month.
Copied to the Nextcloud backup folder each night together with the graph dump."""

from __future__ import annotations

import json
import os
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_lock = threading.Lock()


class AuditLog:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def write(self, actor: str, action: str, node: str | None = None, **detail: Any) -> dict:
        ts = datetime.now(UTC)
        entry = {"ts": ts.isoformat(), "actor": actor, "action": action, "node": node}
        if detail:
            entry["detail"] = detail
        line = json.dumps(entry, sort_keys=True, default=str) + "\n"
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / f"audit-{ts:%Y-%m}.jsonl"
        with _lock:
            fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o640)
            try:
                os.write(fd, line.encode())
                os.fsync(fd)
            finally:
                os.close(fd)
        return entry

    def read(self, month: str) -> list[dict]:
        path = self.directory / f"audit-{month}.jsonl"
        if not path.exists():
            return []
        return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
