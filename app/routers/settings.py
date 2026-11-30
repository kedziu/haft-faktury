import json
from datetime import date

from fastapi import APIRouter, Depends, Request, UploadFile
from sqlalchemy.orm import Session

from ..auth import require_user
from ..db import get_db
from ..models import NumberSeries
from ..services import invoices as svc
from ..services.efakturka import EfakturkaFormatError, import_invoices
from ..services.validators import is_valid_nip, normalize_nip
from ..templating import templates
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
        "next_number": svc.peek_next_number(db, year), "flashes": pop_flash(request),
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
    c.number_format = c.number_format or "{prefix} {seq}/{year}"
    try:
        c.number_format.format(prefix=c.invoice_prefix, seq=1, year=2026)
    except (KeyError, IndexError, ValueError):
        flash(request, "Niepoprawny szablon numeru. Użyj pól {prefix}, {seq}, {year}.", "bad")
        return redirect("/settings")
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


MAX_IMPORT_BYTES = 5 * 1024 * 1024


@router.post("/import-efakturka")
async def import_efakturka(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    upload: UploadFile | None = form.get("file")
    dry_run = form.get("dry_run") == "on"
    assume_paid = form.get("assume_paid") == "on"
    error, report = None, None
    if not upload or not getattr(upload, "filename", ""):
        error = "Wybierz plik JSON z eFakturki."
    else:
        raw = await upload.read(MAX_IMPORT_BYTES + 1)
        if len(raw) > MAX_IMPORT_BYTES:
            error = "Plik jest za duży (limit 5 MB)."
        else:
            try:
                report = import_invoices(db, json.loads(raw.decode("utf-8")), assume_unmonitored_paid=assume_paid)
                if dry_run:
                    db.rollback()
                else:
                    db.commit()
            except (ValueError, KeyError, TypeError) as e:  # JSONDecodeError i EfakturkaFormatError to ValueError
                db.rollback()
                error = f"Nie udało się zaimportować: {e}"
    return templates.TemplateResponse(request, "import_report.html", {
        "report": report, "error": error, "dry_run": dry_run, "flashes": pop_flash(request),
    }, status_code=422 if error else 200)
