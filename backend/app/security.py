"""Sessions, CSRF and role checks.

Every API route declares the roles it allows with ``require(...)``. The check
runs on the server: no session -> 401, wrong role -> 403, a state-changing
request without the matching CSRF header -> 403.
"""
import secrets
from dataclasses import dataclass
from typing import Optional

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, HTTPException, Request, Response
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from .config import get_settings

SESSION_COOKIE = "seatsync_session"
CSRF_COOKIE = "seatsync_csrf"
CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().session_secret, salt="seatsync-session")


@dataclass
class Principal:
    kind: str  # "staff" | "student"
    id: int
    role: str
    name: str
    login: str  # staff email or student roll number
    csrf: str

    @property
    def label(self) -> str:
        return self.login


def start_session(response: Response, *, kind: str, id: int, role: str, name: str, login: str) -> dict:
    settings = get_settings()
    csrf = secrets.token_urlsafe(24)
    payload = {"kind": kind, "id": id, "role": role, "name": name, "login": login, "csrf": csrf}
    token = _serializer().dumps(payload)
    max_age = settings.session_max_age_seconds
    response.set_cookie(
        SESSION_COOKIE, token, max_age=max_age, httponly=True, samesite="lax",
        secure=settings.cookie_secure, path="/",
    )
    # Double-submit CSRF token: readable by the page, echoed back in a header.
    response.set_cookie(
        CSRF_COOKIE, csrf, max_age=max_age, httponly=False, samesite="strict",
        secure=settings.cookie_secure, path="/",
    )
    return payload


def end_session(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")


def read_session(request: Request) -> Optional[Principal]:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    try:
        data = _serializer().loads(token, max_age=get_settings().session_max_age_seconds)
    except (BadSignature, SignatureExpired):
        return None
    try:
        return Principal(**data)
    except TypeError:
        return None


def require(*roles: str):
    """Dependency factory: allow only the given roles on this route."""

    def dependency(request: Request) -> Principal:
        principal = read_session(request)
        if principal is None:
            raise HTTPException(status_code=401, detail="Please log in.")
        if principal.role not in roles:
            raise HTTPException(status_code=403, detail="You do not have permission for this action.")
        if request.method not in SAFE_METHODS:
            sent = request.headers.get(CSRF_HEADER, "")
            if not sent or not secrets.compare_digest(sent, principal.csrf):
                raise HTTPException(status_code=403, detail="Missing or invalid CSRF token.")
        return principal

    return Depends(dependency)


def current_principal(request: Request) -> Principal:
    principal = read_session(request)
    if principal is None:
        raise HTTPException(status_code=401, detail="Please log in.")
    return principal
