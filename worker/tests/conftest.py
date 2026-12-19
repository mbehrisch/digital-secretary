from datetime import UTC, datetime
from pathlib import Path

import pytest
from app.audit import AuditLog
from app.dao.memory.store import MemoryDatabase
from app.files import LocalFileStore
from app.modules import load_modules

MODULES_DIR = Path(__file__).resolve().parents[2] / "modules"
TODAY = datetime(2026, 12, 19, 9, 0, tzinfo=UTC)


@pytest.fixture
def db():
    return MemoryDatabase()


@pytest.fixture
def files(tmp_path):
    return LocalFileStore(tmp_path / "nextcloud")


@pytest.fixture
def audit(tmp_path):
    return AuditLog(tmp_path / "audit")


@pytest.fixture
def modules():
    return load_modules(MODULES_DIR)
