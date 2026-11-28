from datetime import date

from fastapi import Request
from fastapi.responses import RedirectResponse


def flash(request: Request, message: str, kind: str = "ok") -> None:
    request.session.setdefault("flash", []).append([kind, message])


def pop_flash(request: Request) -> list:
    return request.session.pop("flash", [])


def redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


def parse_date(raw: str | None, field: str) -> date:
    try:
        return date.fromisoformat((raw or "").strip())
    except ValueError:
        raise ValueError(f"Niepoprawna data w polu: {field}") from None


def parse_optional_date(raw: str | None, field: str) -> date | None:
    return parse_date(raw, field) if raw and raw.strip() else None
