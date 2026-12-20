"""Faktury zakupowe (z KSeF): lista, szczegóły, pobieranie."""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import require_user
from ..db import get_db
from ..models import PurchaseInvoice
from ..services import invoices as svc
from ..services import purchases as purchases_svc
from ..templating import templates
from .common import flash, pop_flash, redirect

router = APIRouter(prefix="/purchases", dependencies=[Depends(require_user)])


@router.get("")
def list_purchases(request: Request, year: int | None = None, show: str = "all", db: Session = Depends(get_db)):
    year = year or date.today().year
    rows = db.scalars(select(PurchaseInvoice).where(
        PurchaseInvoice.issue_date >= date(year, 1, 1), PurchaseInvoice.issue_date <= date(year, 12, 31))
        .order_by(PurchaseInvoice.issue_date.desc(), PurchaseInvoice.id.desc())).all()
    pln = [r for r in rows if r.currency == "PLN"]
    stats = {
        "count": len(rows), "foreign": len(rows) - len(pln),
        "net": sum((r.total_net for r in pln), Decimal("0")),
        "vat": sum((r.total_vat for r in pln), Decimal("0")),
        "unpaid": sum(1 for r in rows if not r.paid),
    }
    if show == "unpaid":
        rows = [r for r in rows if not r.paid]
    return templates.TemplateResponse(request, "purchases/list.html", {
        "rows": rows, "year": year, "show": show, "stats": stats,
        "sync": purchases_svc.sync_status(), "flashes": pop_flash(request),
    })


@router.post("/sync")
def sync(request: Request, db: Session = Depends(get_db)):
    nip = svc.get_company(db).nip.replace("-", "")
    if not nip:
        flash(request, "Uzupełnij NIP w Ustawieniach.", "bad")
    elif purchases_svc.start_background_sync(nip):
        flash(request, "Pobieranie z KSeF rozpoczęte — odśwież listę za chwilę.")
    else:
        flash(request, "Pobieranie już trwa.", "bad")
    return redirect("/purchases")


def _get(db: Session, pid: int) -> PurchaseInvoice:
    p = db.get(PurchaseInvoice, pid)
    if p is None:
        raise HTTPException(404, "Nie ma takiej faktury")
    return p


@router.get("/{pid}")
def detail(pid: int, request: Request, db: Session = Depends(get_db)):
    p = _get(db, pid)
    return templates.TemplateResponse(request, "purchases/detail.html", {
        "p": p, "items": json.loads(p.items_json or "[]"), "flashes": pop_flash(request)})


@router.post("/{pid}/paid")
def toggle_paid(pid: int, request: Request, db: Session = Depends(get_db)):
    p = _get(db, pid)
    p.paid = not p.paid
    db.commit()
    from ..services import purchase_sheet
    purchase_sheet.update_paid_in_background(p.id)   # „Opłacone” w Faktury kosztowe, jeśli faktura już tam jest
    return redirect(f"/purchases/{pid}")


@router.post("/{pid}/vault")
def to_vault(pid: int, request: Request, db: Session = Depends(get_db)):
    """Zapis faktury zakupowej w zakładce Faktury kosztowe (vault-firma) — widać ją wtedy w aplikacji vault."""
    from ..services import purchase_sheet
    p = _get(db, pid)
    try:
        r = purchase_sheet.write(p)
        msg = {"insert": f"Dopisano w Faktury kosztowe (wiersz {r['row']}).", "update": f"Uzupełniono wiersz {r['row']} w Faktury kosztowe.",
               "none": f"Faktura jest już w Faktury kosztowe (wiersz {r['row']})."}[r["action"]]
        flash(request, msg)
    except Exception as e:
        flash(request, f"Nie zapisano w vault: {e}", "bad")
    return redirect(f"/purchases/{pid}")


@router.get("/{pid}/xml")
def xml(pid: int, db: Session = Depends(get_db)):
    p = _get(db, pid)
    return Response(p.ksef_xml.encode("utf-8"), media_type="application/xml",
                    headers={"Content-Disposition": f'attachment; filename="{p.ksef_number}.xml"'})
