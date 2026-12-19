from secretary_worker.config import WorkerSettings
from secretary_worker.main import Every, Worker


def test_worker_tick_reads_and_beats(tmp_path, monkeypatch):
    settings = WorkerSettings(
        store="memory",
        model="fake",
        audit_dir=tmp_path / "audit",
        originals_dir=tmp_path / "nc",
        watch_dir=tmp_path / "nc" / "Inbox",
    )
    w = Worker(settings, heartbeat=tmp_path / "beat")
    (tmp_path / "nc" / "Inbox").mkdir(parents=True)
    pdf = tmp_path / "nc" / "Inbox" / "scan.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
    import os

    os.utime(pdf, (0, 0))
    w.tick()
    assert (tmp_path / "beat").exists()
    with w.db.uow() as u:
        assert [i.status.value for i in u.items.list()] == ["proposed"]


def test_every_survives_a_failing_job():
    runs = []

    def job():
        runs.append(1)
        raise RuntimeError("boom")

    e = Every(0, job, "test")
    e()
    e()
    assert len(runs) == 2
