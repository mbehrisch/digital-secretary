"""Signed, expiring cookies. The session cookie carries the user id and the
user's session_version, so bumping that version logs the user out everywhere."""

from __future__ import annotations

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

SESSION_COOKIE = "secretary_session"
CHALLENGE_COOKIE = "secretary_challenge"
CHALLENGE_TTL_S = 300


class Signer:
    def __init__(self, secret: str) -> None:
        self._s = URLSafeTimedSerializer(secret, salt="secretary")

    def dump(self, purpose: str, data: dict) -> str:
        return self._s.dumps({"p": purpose, **data})

    def load(self, purpose: str, value: str | None, max_age_s: int) -> dict | None:
        if not value:
            return None
        try:
            data = self._s.loads(value, max_age=max_age_s)
        except (BadSignature, SignatureExpired):
            return None
        return data if data.get("p") == purpose else None
