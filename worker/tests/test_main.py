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


def test_worker_makes_deadlines_from_rules(tmp_path):
    from app.domain.models import Entity

    settings = WorkerSettings(
        store="memory", model="fake", audit_dir=tmp_path / "audit", originals_dir=tmp_path / "nc"
    )
    w = Worker(settings, heartbeat=tmp_path / "beat")
    with w.db.uow() as u:
        u.entities.create(
            Entity(name="Triplex Analytics B.V.", calendar_rules=["taxes.vat-return"])
        )
        u.commit()
    w.tick()
    w.apply_rules()  # again: nothing new
    with w.db.uow() as u:
        rows = u.deadlines.list()
    assert rows and len({d.rule_key for d in rows}) == len(rows)
    assert all(d.title.startswith("VAT return") for d in rows)


def test_every_runs_at_once_even_right_after_boot(monkeypatch):
    import secretary_worker.main as m

    monkeypatch.setattr(m.time, "monotonic", lambda: 5.0)  # five seconds after boot
    runs = []
    e = Every(3600, lambda: runs.append(1), "test")
    e()
    e()
    assert runs == [1]
