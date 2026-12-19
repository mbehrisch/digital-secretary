"""Login logic, free of HTTP: passkeys (WebAuthn) as the main factor, TOTP as
the fallback, one-time enrolment links created from the command line."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections import defaultdict
from datetime import timedelta

import pyotp
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from app.dao.base import UnitOfWork
from app.domain.models import Passkey, Role, User, now

ENROL_TTL = timedelta(hours=24)
RP_NAME = "Digital secretary"


class AuthError(Exception):
    """Login failed. The message is safe to show; it never says which part failed."""


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_enrol_token(user: User) -> tuple[User, str]:
    token = secrets.token_urlsafe(32)
    return (
        user.model_copy(
            update={"enrol_token_hash": hash_token(token), "enrol_expires_at": now() + ENROL_TTL}
        ),
        token,
    )


def create_user(
    uow: UnitOfWork, email: str, name: str, role: Role = Role.MEMBER
) -> tuple[User, str, str]:
    """Returns the user, a one-time enrolment token and the TOTP provisioning URI."""
    email = email.strip().lower()
    if uow.users.find_by_email(email):
        raise ValueError(f"user {email} exists")
    user = User(email=email, name=name, role=role, totp_secret=pyotp.random_base32())
    user, token = new_enrol_token(user)
    uow.users.create(user)
    uri = pyotp.TOTP(user.totp_secret).provisioning_uri(name=email, issuer_name=RP_NAME)
    return user, token, uri


def totp_step(secret: str, code: str, last_step: int | None) -> int | None:
    """The time step the code belongs to (now, or one step either side for
    clock drift), or None. Steps at or before last_step are spent."""
    totp = pyotp.TOTP(secret)
    code = code.strip()
    if len(code) != totp.digits or not code.isdigit():
        return None
    current = totp.timecode(now())
    for step in (current - 1, current, current + 1):
        if last_step is not None and step <= last_step:
            continue
        if hmac.compare_digest(totp.generate_otp(step), code):
            return step
    return None


class RateLimiter:
    """Locks a key (email or "passkey") after too many failures in a window."""

    def __init__(self, max_failures: int = 5, window_s: int = 900) -> None:
        self.max_failures = max_failures
        self.window_s = window_s
        self._fails: dict[str, list[float]] = defaultdict(list)

    def check(self, key: str) -> None:
        cutoff = time.monotonic() - self.window_s
        self._fails[key] = [t for t in self._fails[key] if t > cutoff]
        if len(self._fails[key]) >= self.max_failures:
            raise AuthError("Too many attempts. Try again in 15 minutes.")

    def fail(self, key: str) -> None:
        self._fails[key].append(time.monotonic())

    def reset(self, key: str) -> None:
        self._fails.pop(key, None)


class AuthService:
    def __init__(self, rp_id: str, origin: str, limiter: RateLimiter | None = None) -> None:
        self.rp_id = rp_id
        self.origin = origin
        self.limiter = limiter or RateLimiter()

    # --- enrolment: add a passkey with a one-time token ----------------------

    def _user_for_token(self, uow: UnitOfWork, token: str) -> User:
        user = uow.users.find_by_enrol_token_hash(hash_token(token))
        if not user or user.disabled or not user.enrol_expires_at or user.enrol_expires_at < now():
            raise AuthError("This link is not valid any more. Ask the owner for a new one.")
        return user

    def registration_options(self, uow: UnitOfWork, token: str) -> tuple[str, bytes]:
        """Returns (options JSON for the browser, challenge to keep until verify)."""
        user = self._user_for_token(uow, token)
        opts = generate_registration_options(
            rp_id=self.rp_id,
            rp_name=RP_NAME,
            user_name=user.email,
            user_id=user.id.encode(),
            user_display_name=user.name,
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.REQUIRED,
                user_verification=UserVerificationRequirement.REQUIRED,
            ),
            exclude_credentials=[
                PublicKeyCredentialDescriptor(id=base64url_to_bytes(p.credential_id))
                for p in user.passkeys
            ],
        )
        return options_to_json(opts), opts.challenge

    def register(
        self, uow: UnitOfWork, token: str, credential: dict, challenge: bytes, label: str = ""
    ) -> User:
        user = self._user_for_token(uow, token)
        try:
            v = verify_registration_response(
                credential=credential,
                expected_challenge=challenge,
                expected_rp_id=self.rp_id,
                expected_origin=self.origin,
                require_user_verification=True,
            )
        except Exception as e:  # library raises several types
            raise AuthError("The passkey could not be registered.") from e
        key = Passkey(
            credential_id=bytes_to_base64url(v.credential_id),
            public_key=bytes_to_base64url(v.credential_public_key),
            sign_count=v.sign_count,
            label=label,
        )
        user = user.model_copy(
            update={
                "passkeys": [*user.passkeys, key],
                "enrol_token_hash": None,
                "enrol_expires_at": None,
            }
        )
        return uow.users.update(user)

    # --- login with a passkey -------------------------------------------------

    def authentication_options(self) -> tuple[str, bytes]:
        opts = generate_authentication_options(
            rp_id=self.rp_id, user_verification=UserVerificationRequirement.REQUIRED
        )
        return options_to_json(opts), opts.challenge

    def authenticate(self, uow: UnitOfWork, credential: dict, challenge: bytes) -> User:
        self.limiter.check("passkey")
        cred_id = credential.get("id", "")
        user = uow.users.find_by_credential(cred_id)
        key = next((p for p in user.passkeys if p.credential_id == cred_id), None) if user else None
        if not user or not key or user.disabled:
            self.limiter.fail("passkey")
            raise AuthError("Login failed.")
        try:
            v = verify_authentication_response(
                credential=credential,
                expected_challenge=challenge,
                expected_rp_id=self.rp_id,
                expected_origin=self.origin,
                credential_public_key=base64url_to_bytes(key.public_key),
                credential_current_sign_count=key.sign_count,
                require_user_verification=True,
            )
        except Exception as e:
            self.limiter.fail("passkey")
            raise AuthError("Login failed.") from e
        updated = key.model_copy(update={"sign_count": v.new_sign_count, "last_used_at": now()})
        user = user.model_copy(
            update={"passkeys": [updated if p is key else p for p in user.passkeys]}
        )
        self.limiter.reset("passkey")
        return uow.users.update(user)

    # --- fallback: email + TOTP code -----------------------------------------

    def authenticate_totp(self, uow: UnitOfWork, email: str, code: str) -> User:
        """Checks the code and spends it: a code that worked once (or an older
        one) is refused afterwards, so a code seen over a shoulder or in a log
        cannot be used again in its 90-second window. The caller commits."""
        key = f"totp:{email.strip().lower()}"
        self.limiter.check(key)
        user = uow.users.find_by_email(email)
        step = None
        if user and not user.disabled and user.totp_secret:
            step = totp_step(user.totp_secret, code, user.totp_last_step)
        if step is None:
            self.limiter.fail(key)
            raise AuthError("Login failed.")
        self.limiter.reset(key)
        return uow.users.update(user.model_copy(update={"totp_last_step": step}))
