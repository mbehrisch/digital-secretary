from datetime import UTC, datetime

from app.audit import AuditLog


def test_append_only_jsonl(tmp_path):
    log = AuditLog(tmp_path)
    log.write("michael", "thread.create", "t1", title="Triplex taxes 2026")
    log.write("worker", "item.classify", "i1")
    month = datetime.now(UTC).strftime("%Y-%m")
    rows = log.read(month)
    assert [r["action"] for r in rows] == ["thread.create", "item.classify"]
    assert rows[0]["detail"] == {"title": "Triplex taxes 2026"}
    assert log.read("1999-01") == []
