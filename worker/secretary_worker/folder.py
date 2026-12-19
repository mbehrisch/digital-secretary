"""The watched Nextcloud folder. Michael drops a scan into it (from the phone,
the scanner or the laptop); the worker moves it into the archive and it shows
up in the Inbox. Files that cannot be imported move to "Not imported" with a
note beside them, so nothing is ever deleted that is not safely archived."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from app.audit import AuditLog
from app.domain.models import ItemSource
from app.files import FileStore, sha256
from app.intake import Part, ingest

log = logging.getLogger("secretary.folder")

NOT_IMPORTED = "Not imported"


class FolderSource:
    def __init__(
        self, db, files: FileStore, directory: Path, audit: AuditLog, settle_seconds: float = 10
    ) -> None:
        self.db = db
        self.files = files
        self.dir = directory
        self.audit = audit
        self.settle_seconds = settle_seconds  # a file still being written is left alone

    def _candidates(self) -> list[Path]:
        if not self.dir.is_dir():
            return []
        cutoff = time.time() - self.settle_seconds
        out = []
        for p in sorted(self.dir.rglob("*")):
            rel = p.relative_to(self.dir)
            if any(part.startswith(".") for part in rel.parts) or rel.parts[0] == NOT_IMPORTED:
                continue  # hidden files, Nextcloud's part files, and our own reject folder
            if p.is_file() and not p.is_symlink() and p.stat().st_mtime < cutoff:
                out.append(p)
        return out

    def poll(self) -> int:
        """Import what is there. Returns the number of new items."""
        created = 0
        for path in self._candidates():
            rel = str(path.relative_to(self.dir))
            data = path.read_bytes()
            with self.db.uow() as u:
                got = ingest(
                    u,
                    self.files,
                    ItemSource.FOLDER,
                    title=path.name,
                    parts=[Part(path.name, data)],
                    external_id=rel,
                )
                u.commit()
            if got.item:
                created += 1
                self.audit.write("worker", "item.folder", got.item.id, path=rel)
                self._remove_if_archived(path, data, got.documents[0].storage_path)
            elif got.duplicates:
                self._set_aside(path, "already in the archive")
            else:
                self._set_aside(path, "; ".join(got.refused) or "not importable")
        return created

    def _remove_if_archived(self, path: Path, data: bytes, storage_path: str) -> None:
        if sha256(self.files.read(storage_path)) == sha256(data):
            path.unlink()
        else:  # should not happen; keep the file rather than lose it
            self._set_aside(path, "archive copy did not match")

    def _set_aside(self, path: Path, reason: str) -> None:
        target_dir = self.dir / NOT_IMPORTED
        target_dir.mkdir(exist_ok=True)
        target = target_dir / path.name
        n = 1
        while target.exists():
            target = target_dir / f"{path.stem} ({n}){path.suffix}"
            n += 1
        path.rename(target)
        target.with_name(target.name + ".txt").write_text(f"Not imported: {reason}\n")
        log.info("set aside %s: %s", path.name, reason)
