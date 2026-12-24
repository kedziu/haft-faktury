import re
from decimal import Decimal, InvalidOperation
from datetime import date

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..auth import require_user
from ..db import get_db
from ..models import NumberSeries
from ..services import invoices as svc
from ..services.validators import is_valid_nip, normalize_nip
from ..templating import templates
from . import android
from .common import flash, pop_flash, redirect

router = APIRouter(prefix="/settings", dependencies=[Depends(require_user)])

TEXT_FIELDS = ("name", "nip", "street", "postal_code", "city", "phone", "email", "bank_name", "bank_account",
               "place_of_issue", "issuer_name", "default_notes", "tagline", "invoice_prefix", "vat_bank_account",
               "number_format")


@router.get("")
def show(request: Request, db: Session = Depends(get_db)):
    year = date.today().year
    series = db.get(NumberSeries, year)
    return templates.TemplateResponse(request, "settings.html", {
        "c": svc.get_company(db), "year": year, "last_seq": series.last_seq if series else 0,
        "next_number": svc.peek_next_number(db, year), "flashes": pop_flash(request), "android": android.release(),
    })


@router.post("")
async def save(request: Request, db: Session = Depends(get_db)):
    f = await request.form()
    c = svc.get_company(db)
    nip = normalize_nip(f.get("nip"))
    if nip and not is_valid_nip(nip):
        flash(request, "NIP sprzedawcy jest niepoprawny.", "bad")
        return redirect("/settings")
    for k in TEXT_FIELDS:
        setattr(c, k, (f.get(k) or "").strip())
    c.nip = nip or ""
    for acc, cur in (("bank_account", "bank_currency"), ("vat_bank_account", "vat_bank_currency")):
        raw = getattr(c, acc)
        m = re.search(r"\s*\[([A-Za-z]{3})\]\s*$", raw)
        if m:  # dopisek [EUR] wpisany ręcznie przy numerze → przenieś do wyboru waluty
            setattr(c, acc, raw[:m.start()].strip())
            if not f.get(cur):
                setattr(c, cur, m.group(1).upper())
                continue
        sel = (f.get(cur) or "").upper()
        setattr(c, cur, sel if sel in ("PLN", "EUR", "USD") else "")
    c.number_format = c.number_format or "{prefix} {seq}/{year}"
    try:
        c.number_format.format(prefix=c.invoice_prefix, seq=1, year=2026)
    except (KeyError, IndexError, ValueError):
        flash(request, "Niepoprawny szablon numeru. Użyj pól {prefix}, {seq}, {year}.", "bad")
        return redirect("/settings")
    for k, default in (("pit_rate", "8.5"), ("zus_monthly", "0")):
        try:
            setattr(c, k, Decimal((f.get(k) or default).replace(",", ".").strip()))
        except InvalidOperation:
            setattr(c, k, Decimal(default))
    try:
        c.default_payment_days = max(0, int(f.get("default_payment_days") or 7))
    except ValueError:
        c.default_payment_days = 7
    db.commit()
    flash(request, "Zapisano dane firmy.")
    return redirect("/settings")


@router.post("/numbering")
async def numbering(request: Request, db: Session = Depends(get_db)):
    f = await request.form()
    try:
        year, last_seq = int(f.get("year")), int(f.get("last_seq"))
        if last_seq < 0:
            raise ValueError("Licznik nie może być ujemny.")
        svc.set_series(db, year, last_seq)
        db.commit()
        flash(request, f"Następna faktura w {year}: {svc.peek_next_number(db, year)}.")
    except ValueError as e:
        db.rollback()
        flash(request, str(e), "bad")
    return redirect("/settings")
