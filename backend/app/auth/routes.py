from __future__ import annotations

import base64
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.auth.service import AuthError, AuthService
from app.auth.session import CHALLENGE_COOKIE, CHALLENGE_TTL_S, SESSION_COOKIE, Signer
from app.dao.base import NotFound
from app.domain.models import Role, User


class EnrolRequest(BaseModel):
    token: str


class EnrolVerify(BaseModel):
    token: str
    credential: dict
    label: str = ""


class LoginVerify(BaseModel):
    credential: dict


class TotpLogin(BaseModel):
    email: str
    code: str


class Me(BaseModel):
    id: str
    email: str
    name: str
    role: Role
    passkeys: int


def _me(u: User) -> Me:
    return Me(id=u.id, email=u.email, name=u.name, role=u.role, passkeys=len(u.passkeys))


def _ctx(request: Request):
    return request.app.state


def check_origin(request: Request) -> None:
    """Second line against cross-site requests, next to SameSite=Strict cookies."""
    origin = request.headers.get("origin")
    if origin and origin != request.app.state.settings.origin:
        raise HTTPException(403, "bad origin")


def current_user(request: Request) -> User:
    st = request.app.state
    data = st.signer.load(
        "session", request.cookies.get(SESSION_COOKIE), st.settings.session_hours * 3600
    )
    if not data:
        raise HTTPException(401, "login required")
    with st.db.uow() as u:
        try:
            user = u.users.get(data["uid"])
        except NotFound:
            raise HTTPException(401, "login required") from None
    if user.disabled or user.session_version != data.get("v"):
        raise HTTPException(401, "login required")
    return user


def require_owner(user: User = Depends(current_user)) -> User:
    if user.role is not Role.OWNER:
        raise HTTPException(403, "owner only")
    return user


router = APIRouter(prefix="/api/auth", tags=["auth"], dependencies=[Depends(check_origin)])


def _set_cookie(resp: Response, request: Request, name: str, value: str, max_age: int) -> None:
    resp.set_cookie(
        name,
        value,
        max_age=max_age,
        httponly=True,
        secure=request.app.state.settings.cookie_secure,
        samesite="strict",
        path="/api",
    )


def _start_session(resp: Response, request: Request, user: User) -> None:
    st = request.app.state
    token = st.signer.dump("session", {"uid": user.id, "v": user.session_version})
    _set_cookie(resp, request, SESSION_COOKIE, token, st.settings.session_hours * 3600)
    resp.delete_cookie(CHALLENGE_COOKIE, path="/api")


def _keep_challenge(resp: Response, request: Request, kind: str, challenge: bytes) -> None:
    value = request.app.state.signer.dump(kind, {"c": base64.urlsafe_b64encode(challenge).decode()})
    _set_cookie(resp, request, CHALLENGE_COOKIE, value, CHALLENGE_TTL_S)


def _challenge(request: Request, kind: str) -> bytes:
    data = request.app.state.signer.load(
        kind, request.cookies.get(CHALLENGE_COOKIE), CHALLENGE_TTL_S
    )
    if not data:
        raise HTTPException(400, "challenge expired, start again")
    return base64.urlsafe_b64decode(data["c"])


def _service(request: Request) -> AuthService:
    return request.app.state.auth


def _fail(e: AuthError) -> HTTPException:
    return HTTPException(401, str(e))


@router.post("/enrol/options")
def enrol_options(body: EnrolRequest, request: Request, response: Response) -> Response:
    st = _ctx(request)
    with st.db.uow() as u:
        try:
            options, challenge = _service(request).registration_options(u, body.token)
        except AuthError as e:
            raise _fail(e) from None
    resp = Response(options, media_type="application/json")
    _keep_challenge(resp, request, "enrol", challenge)
    return resp


@router.post("/enrol/verify", response_model=Me)
def enrol_verify(body: EnrolVerify, request: Request, response: Response) -> Me:
    st = _ctx(request)
    challenge = _challenge(request, "enrol")
    with st.db.uow() as u:
        try:
            user = _service(request).register(u, body.token, body.credential, challenge, body.label)
        except AuthError as e:
            raise _fail(e) from None
        u.commit()
    st.audit.write(user.id, "auth.passkey_added", user.id, label=body.label)
    _start_session(response, request, user)
    return _me(user)


@router.post("/login/options")
def login_options(request: Request) -> Response:
    options, challenge = _service(request).authentication_options()
    resp = Response(options, media_type="application/json")
    _keep_challenge(resp, request, "login", challenge)
    return resp


@router.post("/login/verify", response_model=Me)
def login_verify(body: LoginVerify, request: Request, response: Response) -> Me:
    st = _ctx(request)
    challenge = _challenge(request, "login")
    with st.db.uow() as u:
        try:
            user = _service(request).authenticate(u, body.credential, challenge)
        except AuthError as e:
            st.audit.write("anonymous", "auth.login_failed", None, method="passkey")
            raise _fail(e) from None
        u.commit()
    st.audit.write(user.id, "auth.login", user.id, method="passkey")
    _start_session(response, request, user)
    return _me(user)


@router.post("/login/totp", response_model=Me)
def login_totp(body: TotpLogin, request: Request, response: Response) -> Me:
    st = _ctx(request)
    with st.db.uow() as u:
        try:
            user = _service(request).authenticate_totp(u, body.email, body.code)
            u.commit()
        except AuthError as e:
            st.audit.write("anonymous", "auth.login_failed", None, method="totp")
            raise _fail(e) from None
    st.audit.write(user.id, "auth.login", user.id, method="totp")
    _start_session(response, request, user)
    return _me(user)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/api")


@router.post("/logout-everywhere", status_code=204)
def logout_everywhere(
    request: Request, response: Response, user: User = Depends(current_user)
) -> None:
    st = _ctx(request)
    with st.db.uow() as u:
        u.users.update(user.model_copy(update={"session_version": user.session_version + 1}))
        u.commit()
    st.audit.write(user.id, "auth.logout_everywhere", user.id)
    response.delete_cookie(SESSION_COOKIE, path="/api")


class PasskeyView(BaseModel):
    id: str  # the credential id; public, it identifies the key to the browser
    label: str
    created_at: datetime
    last_used_at: datetime | None


def _passkeys(user: User) -> list[PasskeyView]:
    return [
        PasskeyView(
            id=k.credential_id, label=k.label, created_at=k.created_at, last_used_at=k.last_used_at
        )
        for k in user.passkeys
    ]


@router.get("/passkeys", response_model=list[PasskeyView])
def passkeys(user: User = Depends(current_user)) -> list[PasskeyView]:
    return _passkeys(user)


class PasskeyPatch(BaseModel):
    label: str = Field(max_length=60)


@router.patch("/passkeys/{credential_id}", response_model=list[PasskeyView])
def rename_passkey(
    credential_id: str, body: PasskeyPatch, request: Request, user: User = Depends(current_user)
) -> list[PasskeyView]:
    with _ctx(request).db.uow() as u:
        user = u.users.get(user.id)
        if credential_id not in {k.credential_id for k in user.passkeys}:
            raise HTTPException(404, "passkey not found")
        label = body.label.strip()
        keys = [
            k.model_copy(update={"label": label}) if k.credential_id == credential_id else k
            for k in user.passkeys
        ]
        user = u.users.update(user.model_copy(update={"passkeys": keys}))
        u.commit()
    return _passkeys(user)


@router.delete("/passkeys/{credential_id}", response_model=list[PasskeyView])
def remove_passkey(
    credential_id: str, request: Request, user: User = Depends(current_user)
) -> list[PasskeyView]:
    """Removes a lost or old passkey. The last one stays: without it only the
    TOTP fallback and a new enrolment link from the server are left. Adding a
    passkey is not offered here on purpose: it takes an enrolment link from
    the command line, so a stolen session cannot plant a key of its own."""
    st = _ctx(request)
    with st.db.uow() as u:
        user = u.users.get(user.id)
        keys = [k for k in user.passkeys if k.credential_id != credential_id]
        if len(keys) == len(user.passkeys):
            raise HTTPException(404, "passkey not found")
        if not keys:
            raise HTTPException(409, "This is your only passkey; it stays.")
        user = u.users.update(user.model_copy(update={"passkeys": keys}))
        u.commit()
    st.audit.write(user.id, "auth.passkey_removed", user.id, credential=credential_id[:12])
    return _passkeys(user)


@router.get("/me", response_model=Me)
def me(user: User = Depends(current_user)) -> Me:
    return _me(user)


__all__ = ["router", "current_user", "require_owner", "Signer"]
