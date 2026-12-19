"""Admin commands, run on the server:

  docker compose exec backend python -m app.cli create-owner --email m@x.nl --name Michael
  docker compose exec backend python -m app.cli enrol-link --email m@x.nl
  docker compose exec backend python -m app.cli list-users
  docker compose exec backend python -m app.cli add-entity --name "Triplex Analytics B.V."
  docker compose exec backend python -m app.cli list-entities
  docker compose exec backend python -m app.cli reading-report --days 30

Accounts are only ever created here, never through the web app.
"""

from __future__ import annotations

import argparse
import sys
from datetime import timedelta

from app.audit import AuditLog
from app.auth.service import create_user, new_enrol_token
from app.config import get_settings
from app.dao.factory import build_store
from app.domain.models import Entity, Role, now
from app.stats import reading

GATE = (18, 20)  # M2: at least 18 of 20 real letters read right


def _reading_report(u, days: int) -> str:
    end = now()
    s = reading(u, end - timedelta(days=days), end)
    right, of = GATE
    lines = [
        f"Letters received in the last {days} days: {s.received}",
        f"  accepted {s.accepted}, rejected {s.rejected}, failed {s.failed}, waiting {s.waiting}",
        f"Read right (accepted without a correction): {s.accepted_unchanged} of {s.accepted}",
    ]
    if s.corrections:
        fixed = ", ".join(f"{k} {n}x" for k, n in s.corrections.items())
        lines.append(f"Corrected: {fixed}")
    lines.append(f"Cost of reading: ${s.cost_usd:.2f}")
    if s.accepted < of:
        lines.append(f"M2 gate: not yet, {of - s.accepted} more accepted letters needed")
    else:
        rate = s.accepted_unchanged / s.accepted
        verdict = "passed" if rate >= right / of else "not passed"
        lines.append(f"M2 gate ({right} of {of} right): {verdict}, {rate:.0%} right")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("create-owner", "create-member"):
        c = sub.add_parser(name)
        c.add_argument("--email", required=True)
        c.add_argument("--name", required=True)
    e = sub.add_parser("enrol-link", help="new one-time link to add a passkey")
    e.add_argument("--email", required=True)
    sub.add_parser("list-users")
    a = sub.add_parser("add-entity", help="a company or person the secretary works for")
    a.add_argument("--name", required=True)
    a.add_argument("--kind", choices=["company", "person"], default="company")
    sub.add_parser("list-entities")
    r = sub.add_parser("reading-report", help="how well Claude read the letters (the M2 gate)")
    r.add_argument("--days", type=int, default=30, help="letters received in the last N days")
    args = p.parse_args(argv)

    settings = get_settings()
    db = build_store(settings)
    audit = AuditLog(settings.audit_dir)
    link = f"{settings.origin}/enrol#"
    with db.uow() as u:
        if args.cmd in ("create-owner", "create-member"):
            role = Role.OWNER if args.cmd == "create-owner" else Role.MEMBER
            if role is Role.OWNER and any(x.role is Role.OWNER for x in u.users.list()):
                print("an owner exists already", file=sys.stderr)
                return 1
            user, token, totp_uri = create_user(u, args.email, args.name, role)
            u.commit()
            audit.write("cli", "user.create", user.id, role=role.value)
            print(f"Created {user.email} ({role.value}).")
            print(f"Passkey link, valid 24 hours, open it on the device:\n  {link}{token}")
            print("Fallback code: add this to an authenticator app (keep it offline):")
            print(f"  {totp_uri}")
        elif args.cmd == "enrol-link":
            user = u.users.find_by_email(args.email)
            if not user:
                print("no such user", file=sys.stderr)
                return 1
            user, token = new_enrol_token(user)
            u.users.update(user)
            u.commit()
            audit.write("cli", "user.enrol_link", user.id)
            print(f"Passkey link, valid 24 hours:\n  {link}{token}")
        elif args.cmd == "add-entity":
            name = args.name.strip()
            if any(e.name.lower() == name.lower() for e in u.entities.list()):
                print("that entity exists already", file=sys.stderr)
                return 1
            ent = u.entities.create(Entity(name=name, kind=args.kind))
            u.commit()
            audit.write("cli", "entity.create", ent.id, name=name)
            print(f"Added {ent.name} ({ent.kind}).")
        elif args.cmd == "reading-report":
            print(_reading_report(u, args.days))
        elif args.cmd == "list-entities":
            for e in u.entities.list():
                print(f"{e.name}\t{e.kind}")
        else:
            for x in u.users.list():
                print(f"{x.email}\t{x.role.value}\t{len(x.passkeys)} passkey(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
