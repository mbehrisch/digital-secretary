"""Calendar rules from module manifests, and thread templates."""

from datetime import date
from pathlib import Path

import pytest

from app import rules
from app.dao.memory.store import MemoryDatabase
from app.domain.models import DeadlineStatus, Entity
from app.modules import CalendarRule, Due, Module, load_modules
from tests.apiclient import logged_in_client

MODULES = load_modules(Path(__file__).resolve().parents[2] / "modules")


def rule(repeat, months, day="last", kinds=("company",)):
    return CalendarRule(
        id="taxes.x",
        name="X",
        title="X {period} {entity}",
        repeat=repeat,
        due=Due(months_after_end=months, day=day),
        for_kinds=list(kinds),
    )


def test_monthly_due_last_day_of_next_month():
    occ = rules.occurrences(rule("monthly", 1), date(2027, 1, 15), horizon_days=80)
    assert [(o.period, o.label, o.due) for o in occ] == [
        ("2026-12", "December 2026", date(2027, 1, 31)),
        ("2027-01", "January 2027", date(2027, 2, 28)),
        ("2027-02", "February 2027", date(2027, 3, 31)),
    ]


def test_quarterly_and_yearly():
    q = rules.occurrences(rule("quarterly", 1), date(2026, 12, 19))
    assert [(o.period, o.due) for o in q] == [("2026-Q4", date(2027, 1, 31))]
    y = rules.occurrences(rule("yearly", 6, day=1), date(2026, 12, 19))
    assert [(o.period, o.due) for o in y] == [("2026", date(2027, 6, 1))]
    assert rules.occurrences(rule("yearly", 6, day=1), date(2027, 6, 1))[0].period == "2026"
    assert rules.occurrences(rule("yearly", 6, day=1), date(2027, 6, 2))[0].period == "2027"


def test_apply_is_idempotent_and_respects_cancellations():
    db = MemoryDatabase()
    with db.uow() as u:
        u.entities.create(
            Entity(name="Triplex Analytics B.V.", calendar_rules=["taxes.vat-return"])
        )
        u.entities.create(
            Entity(name="Michael", kind="person", calendar_rules=["taxes.vat-return"])
        )
        made = rules.apply(u, MODULES, date(2026, 12, 19))
        u.commit()
    assert [d.title for d in made] == ["VAT return Q4 2026 (Triplex Analytics B.V.)"]
    with db.uow() as u:
        u.deadlines.update(made[0].model_copy(update={"status": DeadlineStatus.CANCELLED}))
        assert rules.apply(u, MODULES, date(2026, 12, 19)) == []
        u.commit()


def test_manifest_ids_are_checked():
    with pytest.raises(ValueError, match="must start with"):
        Module(
            id="taxes",
            name="T",
            calendar_rules=[rule("monthly", 1).model_copy(update={"id": "vat"})],
        )
    with pytest.raises(ValueError, match="unknown doc types"):
        Module.model_validate(
            {
                "id": "taxes",
                "name": "T",
                "thread_templates": [{"id": "taxes.t", "name": "T", "doc_types": ["taxes.nope"]}],
            }
        )


@pytest.fixture
def client(tmp_path):
    c, _ = logged_in_client(tmp_path)
    yield c
    c.__exit__(None, None, None)


def test_switching_rules_on_makes_deadlines(client):
    with client.app.state.db.uow() as u:
        ent = u.entities.create(Entity(name="Triplex Analytics B.V."))
        u.commit()
    r = client.put(
        f"/api/entities/{ent.id}/rules", json={"calendar_rules": ["taxes.payroll-return"]}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["entity"]["calendar_rules"] == ["taxes.payroll-return"]
    assert body["deadlines_made"] and all("Payroll" in d["title"] for d in body["deadlines_made"])
    again = client.put(
        f"/api/entities/{ent.id}/rules", json={"calendar_rules": ["taxes.payroll-return"]}
    )
    assert again.json()["deadlines_made"] == []
    bad = client.put(
        f"/api/entities/{ent.id}/rules", json={"calendar_rules": ["taxes.income-tax-return"]}
    )
    assert bad.status_code == 422  # for persons only
    assert (
        client.put(f"/api/entities/{ent.id}/rules", json={"calendar_rules": ["x.y"]}).status_code
        == 422
    )


def test_thread_from_template_gets_its_checklist(client):
    t = client.post(
        "/api/threads",
        json={"title": "Bezwaar VPB", "module": "taxes", "template": "taxes.objection"},
    ).json()
    assert t["template"] == "taxes.objection"
    assert len(t["checklist"]) == 5 and not any(c["done"] for c in t["checklist"])
    items = t["checklist"]
    items[0]["done"] = True
    p = client.patch(f"/api/threads/{t['id']}", json={"checklist": items}).json()
    assert p["checklist"][0]["done"] is True
    added = client.patch(
        f"/api/threads/{t['id']}", json={"checklist": [*items, {"text": "  Call the  adviser "}]}
    ).json()
    assert added["checklist"][-1] == {"text": "Call the adviser", "done": False}
    empty = client.patch(f"/api/threads/{t['id']}", json={"checklist": [{"text": ""}]})
    assert empty.status_code == 422
    wrong = client.post(
        "/api/threads", json={"title": "X", "module": "general", "template": "taxes.objection"}
    )
    assert wrong.status_code == 422


def test_company_admin_annual_accounts_dates():
    by_id = {r.id: r for m in MODULES for r in m.calendar_rules}
    today = date(2026, 12, 19)

    def due(rule_id):
        return [(o.period, o.due) for o in rules.occurrences(by_id[rule_id], today)]

    assert due("company-admin.prepare-accounts") == [("2026", date(2027, 5, 31))]
    assert due("company-admin.adopt-accounts") == [("2026", date(2027, 7, 31))]
    # The 2025 accounts are still to be filed by the end of 2026.
    assert due("company-admin.file-accounts") == [("2025", date(2026, 12, 31))]
    assert by_id["company-admin.file-accounts"].for_kinds == ["company"]
