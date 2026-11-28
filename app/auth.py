"""Proste logowanie sesyjne — jeden użytkownik z .env. Hasło jako hash scrypt."""
import base64
import hashlib
import hmac
import os

from fastapi import Request
from fastapi.responses import RedirectResponse

from .config import settings

_N, _R, _P = 2**14, 8, 1


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P)
    return f"scrypt${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, salt_b64, dk_b64 = stored.split("$")
    except ValueError:
        return False
    if algo != "scrypt":
        return False
    dk = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt_b64), n=_N, r=_R, p=_P)
    return hmac.compare_digest(dk, base64.b64decode(dk_b64))


def check_credentials(username: str, password: str) -> bool:
    if not settings.admin_password_hash:
        return False
    return hmac.compare_digest(username, settings.admin_user) and verify_password(password, settings.admin_password_hash)


class LoginRequired(Exception):
    pass


def require_user(request: Request) -> str:
    user = request.session.get("user")
    if not user:
        raise LoginRequired()
    return user


def login_redirect(request: Request, _exc) -> RedirectResponse:
    return RedirectResponse(f"/login?next={request.url.path}", status_code=303)
