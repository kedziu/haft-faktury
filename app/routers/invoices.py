from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import extract, func, select
from sqlalchemy.orm import Session, selectinload

from ..auth import require_user
from ..db import get_db
from ..ksef.fa3 import build_fa3_xml
from ..models import Contractor, Invoice, InvoiceStatus, Payment, PaymentMethod
from ..config import settings
from ..services import invoices as svc
from ..services import ksef_sync
from ..services import nbp
from ..services.calc import DEFAULT_VAT, VAT_RATES, money, parse_decimal, summarize
from ..services.pdf import render_invoice_pdf
from ..templating import templates
from .common import flash, parse_date, parse_optional_date, pop_flash, redirect

router = APIRouter(dependencies=[Depends(require_user)])


def _get(db: Session, invoice_id: int) -> Invoice:
    inv = db.get(Invoice, invoice_id, options=[selectinload(Invoice.items), selectinload(Invoice.payments)])
    if inv is None:
        raise HTTPException(404, "Nie ma takiej faktury")
    return inv


def _contractors(db: Session) -> list[dict]:
    """Kontrahenci do wyszukiwarki w formularzu, z liczbą faktur (najczęstsi pokazywani na starcie)."""
    counts = dict(db.execute(
        select(Invoice.buyer_id, func.count()).where(Invoice.status == InvoiceStatus.issued).group_by(Invoice.buyer_id)
    ).all())
    rows = db.scalars(select(Contractor).where(Contractor.active).order_by(Contractor.name)).all()
    return [{"id": c.id, "name": c.name, "short": c.short_name or "", "nip": c.nip or "", "city": c.city or "",
             "street": c.street or "", "postal": c.postal_code or "", "mpp": c.split_payment, "n": counts.get(c.id, 0),
             "country": c.country_code or "PL"}
            for c in rows]


def _form_from_invoice(inv: Invoice) -> dict:
    items = [
        {"name": i.name, "quantity": f"{i.quantity.normalize():f}", "unit": i.unit,
         "price": f"{i.unit_price_net:.2f}", "vat": i.vat_rate}
        for i in inv.items
    ] or [{"name": "", "quantity": "1", "unit": "szt.", "price": "", "vat": DEFAULT_VAT}]
    return {
        "buyer_id": str(inv.buyer_id or ""), "issue_date": inv.issue_date.isoformat(),
        "sale_date": inv.sale_date.isoformat(), "place_of_issue": inv.place_of_issue,
        "payment_method": inv.payment_method.value,
        "payment_due_date": inv.payment_due_date.isoformat() if inv.payment_due_date else "",
        "split_payment": inv.split_payment, "notes": inv.notes, "items": items,
        "language": inv.language, "currency": inv.currency, "fx_rate": f"{inv.fx_rate:.4f}" if inv.fx_rate else "", "fx_note": inv.fx_note,
    }


async def _read_form(request: Request) -> dict:
    f = await request.form()
    names, qtys, units, prices, vats = (f.getlist(k) for k in
                                        ("item_name", "item_qty", "item_unit", "item_price", "item_vat"))
    items = [
        {"name": n, "quantity": q, "unit": u, "price": p, "vat": v}
        for n, q, u, p, v in zip(names, qtys, units, prices, vats)
        if n.strip() or p.strip()  # pomiń puste wiersze
    ]
    return {
        "buyer_id": f.get("buyer_id", ""), "issue_date": f.get("issue_date", ""),
        "sale_date": f.get("sale_date", ""), "place_of_issue": f.get("place_of_issue", ""),
        "payment_method": f.get("payment_method", "przelew"), "payment_due_date": f.get("payment_due_date", ""),
        "split_payment": f.get("split_payment") == "on", "notes": f.get("notes", ""), "items": items,
        "language": f.get("language", "pl"), "currency": f.get("currency", "PLN"), "fx_rate": f.get("fx_rate", ""), "fx_note": f.get("fx_note", ""),
    }


def _apply_form(db: Session, inv: Invoice, form: dict) -> Invoice:
    buyer = db.get(Contractor, int(form["buyer_id"])) if form["buyer_id"] else None
    items = []
    for n, it in enumerate(form["items"], start=1):
        if it["vat"] not in VAT_RATES:
            raise ValueError(f"Pozycja {n}: nieznana stawka VAT")
        items.append(svc.ItemInput(
            name=it["name"], quantity=parse_decimal(it["quantity"], f"ilość (poz. {n})"), unit=it["unit"],
            unit_price_net=parse_decimal(it["price"], f"cena (poz. {n})"), vat_rate=it["vat"],
        ))
    currency = (form.get("currency") or "PLN").upper()
    sale = parse_date(form["sale_date"], "data sprzedaży")
    if currency != "PLN" and not form.get("fx_rate", "").strip():
        try:  # brak kursu w formularzu → pobierz z NBP (dzień roboczy przed datą sprzedaży)
            r = nbp.fetch_rate(currency, sale)
            form["fx_rate"], form["fx_note"] = f"{r.rate:.4f}", r.note
        except nbp.NbpError as e:
            raise ValueError(f"Brak kursu NBP: {e} Wpisz kurs ręcznie.") from e
    return svc.save_draft(
        db, inv, buyer=buyer, items=items,
        issue_date=parse_date(form["issue_date"], "data wystawienia"),
        sale_date=parse_date(form["sale_date"], "data sprzedaży"),
        place_of_issue=form["place_of_issue"].strip(),
        payment_method=PaymentMethod(form["payment_method"]),
        payment_due_date=parse_optional_date(form["payment_due_date"], "termin płatności"),
        split_payment=form["split_payment"], notes=form["notes"].strip(),
        currency=form.get("currency") or "PLN", language=form.get("language") or "pl",
        fx_rate=parse_decimal(form["fx_rate"], "kurs") if form.get("fx_rate", "").strip() else None,
        fx_note=form.get("fx_note", "").strip(),
    )


def _render_form(request, db, form, inv=None, error=None, status_code=200):
    return templates.TemplateResponse(request, "invoices/form.html", {
        "form": form, "inv": inv, "error": error, "contractors": _contractors(db),
        "payment_methods": list(PaymentMethod), "flashes": pop_flash(request),
        "next_number": svc.peek_next_number(db, date.today().year),
    }, status_code=status_code)


# --- lista ---------------------------------------------------------------

@router.get("/")
def index(request: Request, year: int | None = None, show: str = "all", db: Session = Depends(get_db)):
    year = year or date.today().year
    q = (select(Invoice).options(selectinload(Invoice.payments), selectinload(Invoice.buyer))
         .where(extract("year", Invoice.issue_date) == year)
         .order_by(Invoice.status, Invoice.seq.desc(), Invoice.id.desc()))
    invoices = db.scalars(q).all()
    issued = [i for i in invoices if i.status == InvoiceStatus.issued]
    pln = [i for i in issued if i.currency == "PLN"]  # kwoty w innych walutach nie są sumowane z PLN
    stats = {
        "count": len(issued),
        "foreign": len(issued) - len(pln),
        "gross": sum((i.total_gross for i in pln), Decimal("0")),
        "due": sum((i.amount_due for i in pln), Decimal("0")),
        "overdue": sum(1 for i in issued if i.payment_status == "overdue"),
    }
    if show == "unpaid":
        invoices = [i for i in issued if i.payment_status != "paid"]
    elif show == "drafts":
        invoices = [i for i in invoices if i.status == InvoiceStatus.draft]
    return templates.TemplateResponse(request, "invoices/list.html", {
        "invoices": invoices, "year": year, "show": show, "stats": stats, "flashes": pop_flash(request),
    })


# --- tworzenie / edycja --------------------------------------------------

@router.get("/api/nbp-rate")
def nbp_rate(currency: str, sale_date: str):
    """Kurs NBP z dnia roboczego poprzedzającego datę sprzedaży (do automatycznego wypełnienia formularza)."""
    try:
        r = nbp.fetch_rate(currency, date.fromisoformat(sale_date))
    except (nbp.NbpError, ValueError) as e:
        return JSONResponse({"error": str(e)}, status_code=502)
    return {"rate": f"{r.rate:.4f}", "note": r.note, "effective": r.effective.isoformat()}


@router.get("/invoices/new")
def new_form(request: Request, buyer_id: int | None = None, db: Session = Depends(get_db)):
    draft = svc.new_draft(db)
    form = _form_from_invoice(draft)
    if buyer_id:
        form["buyer_id"] = str(buyer_id)
        buyer = db.get(Contractor, buyer_id)
        form["split_payment"] = bool(buyer and buyer.split_payment)
    return _render_form(request, db, form)


@router.post("/invoices/new")
async def create(request: Request, db: Session = Depends(get_db)):
    form = await _read_form(request)
    try:
        inv = _apply_form(db, svc.new_draft(db), form)
        db.commit()
    except ValueError as e:
        db.rollback()
        return _render_form(request, db, form, error=str(e), status_code=422)
    flash(request, "Zapisano szkic faktury.")
    return redirect(f"/invoices/{inv.id}")


@router.get("/invoices/{invoice_id}/edit")
def edit_form(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    inv = _get(db, invoice_id)
    if not inv.is_editable:
        flash(request, "Wystawionej faktury nie można edytować.", "bad")
        return redirect(f"/invoices/{inv.id}")
    return _render_form(request, db, _form_from_invoice(inv), inv=inv)


@router.post("/invoices/{invoice_id}/edit")
async def update(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    inv = _get(db, invoice_id)
    form = await _read_form(request)
    try:
        _apply_form(db, inv, form)
        db.commit()
    except ValueError as e:
        db.rollback()
        return _render_form(request, db, form, inv=inv, error=str(e), status_code=422)
    flash(request, "Zapisano zmiany.")
    return redirect(f"/invoices/{inv.id}")


# --- szczegóły i akcje ---------------------------------------------------

@router.get("/invoices/{invoice_id}")
def detail(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    inv = _get(db, invoice_id)
    rows, _net, vat, _gross = summarize(inv.items, inv.vat_method)
    vat_pln = money(vat * inv.fx_rate) if inv.currency != "PLN" and inv.fx_rate else None
    return templates.TemplateResponse(request, "invoices/detail.html", {
        "inv": inv, "rate_rows": rows, "vat_pln": vat_pln, "payment_methods": list(PaymentMethod), "today": date.today(),
        "flashes": pop_flash(request),
        "next_number": svc.peek_next_number(db, inv.issue_date.year) if inv.is_editable else None,
    })


@router.post("/invoices/{invoice_id}/issue")
def issue(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    inv = _get(db, invoice_id)
    try:
        svc.issue(db, inv)
        if settings.ksef_auto_send and ksef_sync.ksef_enabled():
            ksef_sync.queue(db, inv)
        db.commit()
        if inv.ksef_status.value == "pending":
            ksef_sync.send_now_in_background(inv.id)
        flash(request, f"Wystawiono fakturę {inv.number}.")
    except ValueError as e:
        db.rollback()
        flash(request, str(e), "bad")
    return redirect(f"/invoices/{invoice_id}")


@router.post("/invoices/{invoice_id}/payments")
async def add_payment(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    inv = _get(db, invoice_id)
    f = await request.form()
    try:
        amount = parse_decimal(f.get("amount"), "kwota")
        svc.add_payment(db, inv, amount, parse_date(f.get("paid_on"), "data wpłaty"),
                        PaymentMethod(f.get("method", "przelew")), (f.get("note") or "").strip())
        db.commit()
        flash(request, "Dodano płatność.")
    except ValueError as e:
        db.rollback()
        flash(request, str(e), "bad")
    return redirect(f"/invoices/{invoice_id}")


MPP_PARTS = {"net": "MPP – netto", "vat": "MPP – VAT"}


@router.post("/invoices/{invoice_id}/payments/mpp/{part}")
async def add_mpp_part(invoice_id: int, part: str, request: Request, db: Session = Depends(get_db)):
    """MPP: osobna wpłata za część netto (rachunek zwykły) i za część VAT (rachunek VAT)."""
    if part not in MPP_PARTS:
        raise HTTPException(404)
    inv = _get(db, invoice_id)
    f = await request.form()
    try:
        if not inv.split_payment:
            raise ValueError("Faktura nie jest w MPP.")
        if any(p.note == MPP_PARTS[part] for p in inv.payments):
            raise ValueError("Ta część jest już opłacona.")
        amount = inv.total_net if part == "net" else inv.total_vat
        svc.add_payment(db, inv, amount, parse_date(f.get("paid_on") or date.today().isoformat(), "data wpłaty"),
                        inv.payment_method, MPP_PARTS[part])
        db.commit()
        flash(request, f"Dodano płatność: {MPP_PARTS[part]}.")
    except ValueError as e:
        db.rollback()
        flash(request, str(e), "bad")
    return redirect(f"/invoices/{invoice_id}")


@router.post("/invoices/{invoice_id}/mark-paid")
def mark_paid(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    inv = _get(db, invoice_id)
    try:
        if inv.amount_due <= 0:
            raise ValueError("Faktura jest już opłacona.")
        svc.add_payment(db, inv, inv.amount_due, date.today(), inv.payment_method, "oznaczono jako opłaconą")
        db.commit()
        flash(request, "Oznaczono jako opłaconą.")
    except ValueError as e:
        db.rollback()
        flash(request, str(e), "bad")
    return redirect(f"/invoices/{invoice_id}")


@router.post("/invoices/{invoice_id}/payments/{payment_id}/delete")
def delete_payment(invoice_id: int, payment_id: int, request: Request, db: Session = Depends(get_db)):
    p = db.get(Payment, payment_id)
    if p is None or p.invoice_id != invoice_id:
        raise HTTPException(404)
    db.delete(p)
    db.commit()
    flash(request, "Usunięto płatność.")
    return redirect(f"/invoices/{invoice_id}")


@router.post("/invoices/{invoice_id}/delete")
def delete_draft(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    inv = _get(db, invoice_id)
    if not inv.is_editable:
        flash(request, "Wystawionej faktury nie można usunąć — numeracja musi być ciągła.", "bad")
        return redirect(f"/invoices/{invoice_id}")
    db.delete(inv)
    db.commit()
    flash(request, "Usunięto szkic.")
    return redirect("/")


@router.post("/invoices/{invoice_id}/duplicate")
def duplicate(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    copy = svc.duplicate(db, _get(db, invoice_id))
    db.commit()
    flash(request, "Utworzono nowy szkic na podstawie faktury.")
    return redirect(f"/invoices/{copy.id}/edit")


# --- eksport -------------------------------------------------------------

def _filename(inv: Invoice, ext: str) -> str:
    base = (inv.number or f"szkic-{inv.id}").replace(" ", "_").replace("/", "_")
    return f"Faktura_{base}.{ext}"


@router.get("/invoices/{invoice_id}/pdf")
def pdf(invoice_id: int, copy: str = "Oryginał", db: Session = Depends(get_db)):
    inv = _get(db, invoice_id)
    label = copy if copy in ("Oryginał", "Kopia") else "Oryginał"
    qr_url = None
    if inv.ksef_number and inv.ksef_xml and inv.issue_date:
        from ..ksef.qr import verification_url
        qr_url = verification_url(svc.get_company(db).nip.replace("-", ""), inv.issue_date, inv.ksef_xml.encode("utf-8"))
    data = render_invoice_pdf(inv, copy_label=label, ksef_qr_url=qr_url)
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{_filename(inv, "pdf")}"'})


@router.post("/invoices/{invoice_id}/ksef/send")
def ksef_send(invoice_id: int, request: Request, db: Session = Depends(get_db)):
    inv = _get(db, invoice_id)
    if not ksef_sync.ksef_enabled():
        flash(request, "KSeF nie jest skonfigurowany (brak INVOICE_KSEF_TOKEN w .env).", "bad")
        return redirect(f"/invoices/{invoice_id}")
    try:
        ksef_sync.queue(db, inv)
        db.commit()
    except ksef_sync.KsefError as e:
        db.rollback()
        flash(request, str(e), "bad")
        return redirect(f"/invoices/{invoice_id}")
    ksef_sync.send_now_in_background(inv.id)
    flash(request, "Wysyłam do KSeF — odśwież stronę za chwilę, żeby zobaczyć wynik.")
    return redirect(f"/invoices/{invoice_id}")


@router.get("/invoices/{invoice_id}/upo.xml")
def ksef_upo(invoice_id: int, db: Session = Depends(get_db)):
    inv = _get(db, invoice_id)
    if not inv.ksef_upo:
        raise HTTPException(404, "Brak UPO dla tej faktury")
    return Response(inv.ksef_upo, media_type="application/xml",
                    headers={"Content-Disposition": f'attachment; filename="UPO {_filename(inv, "xml")}"'})


@router.get("/invoices/{invoice_id}/fa3.xml")
def fa3_xml(invoice_id: int, db: Session = Depends(get_db)):
    inv = _get(db, invoice_id)
    if inv.status != InvoiceStatus.issued:
        raise HTTPException(400, "XML FA(3) jest dostępny po wystawieniu faktury")
    xml = inv.ksef_xml.encode("utf-8") if inv.ksef_xml else build_fa3_xml(inv)  # wysłany XML ma pierwszeństwo
    return Response(xml, media_type="application/xml",
                    headers={"Content-Disposition": f'attachment; filename="{_filename(inv, "xml")}"'})
