"""Pulpit: skrót terminów i zobowiązań ze wszystkich sekcji (tylko odczyt)."""
from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy.orm import Session

from ..auth import require_user
from ..db import get_db
from ..services import dashboard as svc, dom
from ..templating import templates
from .common import flash, pop_flash, redirect

router = APIRouter(prefix="/pulpit", dependencies=[Depends(require_user)])


@router.get("")
def index(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse(request, "dashboard.html", {"d": svc.build(db), "flashes": pop_flash(request)})


@router.post("/paid")
def paid(request: Request, row: int = Form(...), number: str = Form("")):
    try:
        dom.mark_paid(row, number)
        flash(request, "Rachunek oznaczony jako opłacony")
    except Exception as e:
        flash(request, f"Nie zapisano: {e}", "error")
    return redirect("/pulpit")


@router.post("/done")
def done(request: Request, tab: str = Form(...), row: int = Form(...), text: str = Form("")):
    try:
        dom.list_done(tab, row, text)
        flash(request, "Oznaczono jako zrobione")
    except Exception as e:
        flash(request, f"Nie zapisano: {e}", "error")
    return redirect("/pulpit")
