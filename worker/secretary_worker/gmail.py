"""Gmail intake, read-only. Messages carrying a label under "secretary/" (set by
Gmail filters on the +tag addresses, e.g. you+taxes@ -> secretary/taxes) become
items: the whole message as an .eml original plus each attachment.

The OAuth scope is gmail.readonly, so nothing in the mailbox changes; imported
messages are recognised by their Gmail id instead of a label.

One-time consent, on a laptop with a browser:

    python -m secretary_worker.gmail authorize --client-secret client_secret.json \\
        --out gmail_token.json

then copy gmail_token.json to deploy/secrets/ on the server.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import http.server
import json
import logging
import os
import secrets
import time
import urllib.parse
from pathlib import Path

import httpx
from app.audit import AuditLog
from app.domain.models import ItemSource
from app.files import FileStore, UnsupportedFile, safe_name, sniff_mime
from app.intake import Part, ingest

from secretary_worker import emails

log = logging.getLogger("secretary.gmail")

SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 (a URL)
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
API = "https://gmail.googleapis.com/gmail/v1/users/me"


class GmailClient:
    def __init__(self, token: dict, http: httpx.Client | None = None) -> None:
        self.token = token
        self.http = http or httpx.Client(timeout=30)
        self._access: str | None = None
        self._expires = 0.0

    def _auth(self) -> dict[str, str]:
        if not self._access or time.time() > self._expires - 60:
            r = self.http.post(
                TOKEN_URL,
                data={
                    "client_id": self.token["client_id"],
                    "client_secret": self.token["client_secret"],
                    "refresh_token": self.token["refresh_token"],
                    "grant_type": "refresh_token",
                },
            )
            r.raise_for_status()
            body = r.json()
            self._access = body["access_token"]
            self._expires = time.time() + float(body.get("expires_in", 3600))
        return {"Authorization": f"Bearer {self._access}"}

    def _get(self, path: str, **params: object) -> dict:
        r = self.http.get(f"{API}/{path}", params=params, headers=self._auth())
        r.raise_for_status()
        return r.json()

    def labels(self) -> list[dict]:
        return self._get("labels").get("labels", [])

    def message_ids(self, label_id: str, query: str) -> list[str]:
        ids: list[str] = []
        page: str | None = None
        while True:
            params: dict[str, object] = {"labelIds": label_id, "q": query, "maxResults": 100}
            if page:
                params["pageToken"] = page
            body = self._get("messages", **params)
            ids += [m["id"] for m in body.get("messages", [])]
            page = body.get("nextPageToken")
            if not page:
                return ids

    def raw(self, message_id: str) -> bytes:
        body = self._get(f"messages/{message_id}", format="raw")
        return base64.urlsafe_b64decode(body["raw"] + "=" * (-len(body["raw"]) % 4))


class GmailSource:
    def __init__(
        self,
        db,
        files: FileStore,
        audit: AuditLog,
        client: GmailClient,
        prefix: str = "secretary/",
        since_days: int = 30,
    ) -> None:
        self.db, self.files, self.audit, self.client = db, files, audit, client
        self.prefix = prefix
        self.since_days = since_days
        # Messages that gave no item (too large, nothing importable): not fetched
        # again while the worker runs. The next start tries them once more.
        self._skipped: set[str] = set()

    @classmethod
    def from_settings(cls, db, files: FileStore, audit: AuditLog, settings) -> GmailSource:
        token = json.loads(Path(settings.gmail_token_file).read_text())
        return cls(db, files, audit, GmailClient(token), settings.gmail_label_prefix)

    def poll(self) -> int:
        created = 0
        for label in self.client.labels():
            name = label.get("name", "")
            if not name.startswith(self.prefix):
                continue
            module_hint = name[len(self.prefix) :].split("/")[0].strip().lower() or None
            for mid in self.client.message_ids(label["id"], f"newer_than:{self.since_days}d"):
                if mid in self._skipped:
                    continue
                with self.db.uow() as u:
                    if u.items.find_external(ItemSource.GMAIL.value, mid):
                        continue
                if self._import(mid, module_hint):
                    created += 1
                else:
                    self._skipped.add(mid)
        return created

    def _import(self, message_id: str, module_hint: str | None) -> bool:
        raw = self.client.raw(message_id)
        subject = emails.subject(raw) or "(no subject)"
        parts = [Part(safe_name(subject, "message/rfc822"), raw)]
        for att in emails.attachments(raw):
            try:
                sniff_mime(att.data, att.filename)
            except UnsupportedFile:
                continue  # stays inside the .eml original
            parts.append(Part(att.filename, att.data))
        with self.db.uow() as u:
            got = ingest(
                u,
                self.files,
                ItemSource.GMAIL,
                title=subject,
                parts=parts,
                external_id=message_id,
                sender=emails.sender(raw)[:200],
                module_hint=module_hint,
            )
            u.commit()
        if got.item:
            self.audit.write("worker", "item.gmail", got.item.id, label=module_hint)
            return True
        log.warning("message %s not imported: %s", message_id, "; ".join(got.refused))
        return False


# -- one-time consent ---------------------------------------------------------


def authorize(client_secret: Path, out: Path) -> None:
    """Installed-app OAuth with a loopback redirect and PKCE."""
    cfg = json.loads(client_secret.read_text())
    cfg = cfg.get("installed") or cfg.get("web") or cfg
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=")
    state = secrets.token_urlsafe(16)
    got: dict[str, str] = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 (http.server API)
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
            if q.get("state") == state and "code" in q:
                got["code"] = q["code"]
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"Done. You can close this tab.")

        def log_message(self, *args: object) -> None:
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    redirect = f"http://127.0.0.1:{server.server_port}"
    url = (
        AUTH_URL
        + "?"
        + urllib.parse.urlencode(
            {
                "client_id": cfg["client_id"],
                "redirect_uri": redirect,
                "response_type": "code",
                "scope": SCOPE,
                "access_type": "offline",
                "prompt": "consent",
                "state": state,
                "code_challenge": challenge.decode(),
                "code_challenge_method": "S256",
            }
        )
    )
    print(f"Open this link, sign in and allow read-only access:\n\n  {url}\n")
    while "code" not in got:
        server.handle_request()
    r = httpx.post(
        TOKEN_URL,
        data={
            "client_id": cfg["client_id"],
            "client_secret": cfg["client_secret"],
            "code": got["code"],
            "code_verifier": verifier,
            "redirect_uri": redirect,
            "grant_type": "authorization_code",
        },
        timeout=30,
    )
    r.raise_for_status()
    token = {
        "client_id": cfg["client_id"],
        "client_secret": cfg["client_secret"],
        "refresh_token": r.json()["refresh_token"],
    }
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(token, f)
    print(f"Saved {out}. Copy it to deploy/secrets/gmail_token.json on the server.")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="secretary_worker.gmail")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("authorize", help="one-time consent; writes the token file")
    a.add_argument("--client-secret", type=Path, required=True)
    a.add_argument("--out", type=Path, default=Path("gmail_token.json"))
    args = p.parse_args(argv)
    authorize(args.client_secret, args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
