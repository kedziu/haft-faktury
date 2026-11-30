"""Podatki: miesięczne obciążenia ZUS / PIT-28 / VAT."""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import require_user
from ..db import get_db
from ..models import TaxPeriod
from ..services import taxes as svc
from ..services.calc import money
from ..templating import templates
from .common import flash, pop_flash, redirect

router = APIRouter(prefix="/taxes", dependencies=[Depends(require_user)])
PERIOD_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _dec(raw: str | None) -> Decimal | None:
    raw = (raw or "").strip().replace(" ", "").replace(",", ".")
    if not raw:
        return None
    try:
        return money(Decimal(raw))
    except InvalidOperation:
        raise ValueError(f"Niepoprawna kwota: {raw}")


def _row(db: Session, period: str) -> svc.TaxRow:
    if not PERIOD_RE.match(period):
        raise HTTPException(404)
    rows = {r.period: r for r in svc.year_rows(db, int(period[:4]))}
    if period in rows:
        return rows[period]
    t = db.scalar(select(TaxPeriod).where(TaxPeriod.period == period))
    return svc.TaxRow(period, Decimal("0"), svc.Amount(t.zus if t else None), svc.Amount(t.pit if t else None),
                      svc.Amount(t.vat if t else None), bool(t and t.paid), t.note if t else "", t is not None)


@router.get("")
def index(request: Request, year: int | None = None, db: Session = Depends(get_db)):
    year = 2026  # na razie tylko rok 2026
    rows = svc.year_rows(db, year)
    totals = {k: sum((getattr(r, k).value or Decimal("0") for r in rows), Decimal("0")) for k in ("zus", "pit", "vat")}
    totals["all"] = sum(totals.values(), Decimal("0"))
    return templates.TemplateResponse(request, "taxes/list.html", {
        "rows": rows, "year": year, "totals": totals, "due_dates": svc.due_dates, "flashes": pop_flash(request)})


@router.get("/{period}")
def edit(period: str, request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse(request, "taxes/edit.html", {"r": _row(db, period), "flashes": pop_flash(request)})


@router.post("/{period}")
async def save(period: str, request: Request, db: Session = Depends(get_db)):
    r = _row(db, period)
    f = await request.form()
    try:
        svc.save_period(db, period, zus=_dec(f.get("zus")), pit=_dec(f.get("pit")), vat=_dec(f.get("vat")),
                        paid=f.get("paid") == "on", note=(f.get("note") or "").strip())
        db.commit()
    except ValueError as e:
        db.rollback()
        flash(request, str(e), "bad")
        return redirect(f"/taxes/{period}")
    return redirect(f"/taxes?year={period[:4]}")


@router.post("/{period}/field/{field}")
async def set_field(period: str, field: str, request: Request, db: Session = Depends(get_db)):
    """Zmiana jednej kwoty (dwuklik na liście). Puste pole czyści wpis."""
    if not PERIOD_RE.match(period) or field not in ("zus", "pit", "vat"):
        raise HTTPException(404)
    f = await request.form()
    try:
        svc.set_field(db, period, field, _dec(f.get("value")))
        db.commit()
    except ValueError as e:
        db.rollback()
        raise HTTPException(400, str(e))
    return JSONResponse({"ok": True})


@router.post("/{period}/paid")
def toggle_paid(period: str, request: Request, db: Session = Depends(get_db)):
    r = _row(db, period)
    svc.save_period(db, period, zus=r.zus.value, pit=r.pit.value, vat=r.vat.value, paid=not r.paid, note=r.note)
    db.commit()
    return redirect(f"/taxes?year={period[:4]}")
