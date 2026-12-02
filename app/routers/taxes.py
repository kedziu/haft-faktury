"""Podatki: miesięczne obciążenia ZUS / PIT-28 / VAT. Źródłem prawdy jest zakładka „Podatki” w arkuszu vault-firma (tylko odczyt)."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..auth import require_user
from ..db import get_db
from ..services import google, taxes as svc
from ..services.gdrive_sync import FIRMA_SHEET
from ..templating import templates
from .common import pop_flash

router = APIRouter(prefix="/taxes", dependencies=[Depends(require_user)])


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
