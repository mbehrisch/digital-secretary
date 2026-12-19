"""Where originals live. The graph only keeps a path and a hash; the file itself
sits in a Nextcloud folder, which Nextcloud's own backup covers.

On the server, the folder is a Nextcloud "Local" external storage mounted into
the backend and worker containers, so Nextcloud sees new files without a scan.
A WebDAV store can replace LocalFileStore later without touching any caller.
"""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path, PurePosixPath

# Formats the model can read and the app will keep. Anything else is refused at
# the door, which also keeps executable or active content (HTML, SVG, Office
# macros) out of the archive and away from the browser.
SNIFF: list[tuple[bytes, str]] = [
    (b"%PDF-", "application/pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
]
TEXT_TYPES = {"text/plain", "message/rfc822"}
EXTENSIONS = {
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "text/plain": ".txt",
    "message/rfc822": ".eml",
}
MAX_BYTES = 20 * 1024 * 1024  # base64 for the model must stay under its 32 MB request limit


class UnsupportedFile(ValueError):
    pass


def sniff_mime(data: bytes, filename: str) -> str:
    """The type from the bytes, not from what the sender claims."""
    for magic, mime in SNIFF:
        if data.startswith(magic):
            return mime
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if filename.lower().endswith(".eml") and b"\x00" not in data[:65536]:
        return "message/rfc822"  # 8-bit mail in any charset; the parser decodes it
    if _is_text(data):
        return "text/plain"
    raise UnsupportedFile(f"{filename}: only PDF, images, plain text and .eml files")


def _is_text(data: bytes) -> bool:
    try:
        data[:65536].decode("utf-8")
    except UnicodeDecodeError:
        return False
    return b"\x00" not in data[:65536]


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


_UNSAFE = re.compile(r"[^A-Za-z0-9._ -]+")


def safe_name(filename: str, mime: str) -> str:
    """A plain file name: no directories, no odd characters, the right extension."""
    stem = PurePosixPath(filename.replace("\\", "/")).name
    stem = _UNSAFE.sub("_", stem).strip(" .") or "document"
    ext = EXTENSIONS.get(mime, "")
    base, _, old_ext = stem.rpartition(".")
    if base and ("." + old_ext.lower()) in EXTENSIONS.values():
        stem = base
    return (stem[:80] or "document") + ext


class FileStore(ABC):
    @abstractmethod
    def put(self, data: bytes, filename: str, mime: str, received: datetime) -> str:
        """Store an original; returns its path relative to the store root."""

    @abstractmethod
    def read(self, path: str) -> bytes: ...


class LocalFileStore(FileStore):
    """Originals/YYYY/MM/<first 8 of the hash>-<name>. Written atomically, never
    overwritten: the hash prefix makes names unique per content.

    Files are group-readable and -writable: the containers run with Nextcloud's
    group (compose group_add), so Nextcloud can show, move and back them up."""

    FILE_MODE = 0o664
    DIR_MODE = 0o2775  # setgid: new folders keep the Nextcloud group

    def __init__(self, root: Path) -> None:
        self.root = root

    def _resolve(self, path: str) -> Path:
        full = (self.root / path).resolve()
        if not full.is_relative_to(self.root.resolve()):
            raise ValueError("path outside the store")
        return full

    def put(self, data: bytes, filename: str, mime: str, received: datetime) -> str:
        rel = (
            f"Originals/{received:%Y}/{received:%m}/{sha256(data)[:8]}-{safe_name(filename, mime)}"
        )
        target = self._resolve(rel)
        if target.exists():
            return rel
        target.parent.mkdir(parents=True, exist_ok=True, mode=self.DIR_MODE)
        fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".incoming-")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.chmod(tmp, self.FILE_MODE)
            os.replace(tmp, target)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
        return rel

    def read(self, path: str) -> bytes:
        return self._resolve(path).read_bytes()
