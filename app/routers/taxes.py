"""Podatki: miesięczne obciążenia ZUS / PIT-28 / VAT. Źródłem prawdy jest zakładka „Podatki” w arkuszu vault-firma (odczyt i zapis kwot/statusu)."""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ..auth import require_user
from ..db import get_db
from ..services import google, taxes as svc
from ..services.calc import money
from ..services.gdrive_sync import FIRMA_SHEET
from ..templating import templates
from .common import pop_flash, redirect

router = APIRouter(prefix="/taxes", dependencies=[Depends(require_user)])
PERIOD_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _dec(raw: str | None) -> Decimal | None:
    raw = (raw or "").strip().replace(" ", "").replace(" ", "").replace(",", ".")
    if not raw:
        return None
    try:
        return money(Decimal(raw))
    except InvalidOperation:
        raise ValueError(f"Niepoprawna kwota: {raw}")


@router.get("")
def index(request: Request, year: int | None = None, refresh: int = 0, db: Session = Depends(get_db)):
    year = year or date.today().year
    error = ""
    try:
        with google.fresh(bool(refresh)):
            sheet = svc.sheet_periods(bool(refresh))
        rows = svc.year_rows(db, year, sheet=sheet)
    except Exception as e:   # brak dostępu do arkusza nie wywraca strony
        rows, error = [], str(e)
    totals = {k: sum((getattr(r, k).value or Decimal("0") for r in rows), Decimal("0")) for k in ("zus", "pit", "vat")}
    totals["all"] = sum(totals.values(), Decimal("0"))
    return templates.TemplateResponse(request, "taxes/list.html", {
        "rows": rows, "year": year, "totals": totals, "due_dates": svc.due_dates, "error": error,
        "sheet_url": f"https://docs.google.com/spreadsheets/d/{FIRMA_SHEET}/edit", "flashes": pop_flash(request)})


@router.post("/{period}/field/{field}")
async def set_field(period: str, field: str, request: Request):
    """Zmiana jednej kwoty (dwuklik na liście) — zapis do zakładki Podatki w arkuszu. Puste pole czyści komórkę."""
    if not PERIOD_RE.match(period) or field not in ("zus", "pit", "vat"):
        raise HTTPException(404)
    f = await request.form()
    try:
        svc.write_field(period, field, _dec(f.get("value")))
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(502, f"Zapis do arkusza nie powiódł się: {e}")
    return JSONResponse({"ok": True})


@router.post("/{period}/paid")
def toggle_paid(period: str):
    if not PERIOD_RE.match(period):
        raise HTTPException(404)
    try:
        svc.toggle_paid(period)
    except Exception as e:
        raise HTTPException(502, f"Zapis do arkusza nie powiódł się: {e}")
    return redirect(f"/taxes?year={period[:4]}")
