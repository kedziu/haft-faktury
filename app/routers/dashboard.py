"""Pulpit: skrót terminów i zobowiązań ze wszystkich sekcji (tylko odczyt)."""
from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy.orm import Session

from ..auth import require_user
from ..db import get_db
from ..services import dashboard as svc, dom, poczekalnia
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


@router.post("/pcz")
def pcz(request: Request, id: str = Form(...), action: str = Form(...)):
    """Poczekalnia: „Zatwierdź ✓” (To-Do / To-Buy) albo „Odrzuć” (każdy typ)."""
    try:
        if action == "ok":
            r = poczekalnia.approve(id)
            flash(request, f"Dodano do {r['tab']} (wiersz {r['row']})")
        else:
            poczekalnia.reject(id)
            flash(request, "Odrzucono (pliki w 00-inbox/odrzucone)")
    except Exception as e:
        flash(request, f"Nie zapisano: {e}", "error")
    return redirect("/pulpit")
