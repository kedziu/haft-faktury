"""Logika faktur: zapis szkicu, wystawienie (nadanie numeru), płatności."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import insert, select, text
from sqlalchemy.orm import Session

from ..models import (
    Company, Contractor, Invoice, InvoiceItem, InvoiceStatus, NumberSeries, Payment, PaymentMethod,
)
from .calc import DEFAULT_VAT, line_amounts, money, summarize


class InvoiceError(ValueError):
    pass


@dataclass
class ItemInput:
    name: str
    quantity: Decimal
    unit: str
    unit_price_net: Decimal
    vat_rate: str = DEFAULT_VAT


def get_company(db: Session) -> Company:
    company = db.get(Company, 1)
    if company is None:
        company = Company(id=1)
        db.add(company)
        db.flush()
    return company


def _with_currency(account: str, currency: str) -> str:
    return f"{account} [{currency}]" if account and currency else account


def seller_snapshot(c: Company) -> dict:
    return {
        "name": c.name, "nip": c.nip, "street": c.street, "postal_code": c.postal_code, "city": c.city,
        "country_code": c.country_code, "phone": c.phone, "email": c.email,
        "bank_name": c.bank_name, "bank_account": _with_currency(c.bank_account, c.bank_currency),
        "vat_bank_account": _with_currency(c.vat_bank_account, c.vat_bank_currency),
        "issuer_name": c.issuer_name, "tagline": c.tagline,
    }


def buyer_snapshot(c: Contractor) -> dict:
    return {
        "name": c.name, "nip": c.nip, "street": c.street, "postal_code": c.postal_code, "city": c.city,
        "country_code": c.country_code, "email": c.email, "vat_ue": c.vat_ue,
    }


def new_draft(db: Session) -> Invoice:
    company = get_company(db)
    today = date.today()
    return Invoice(
        status=InvoiceStatus.draft,
        issue_date=today,
        sale_date=today,
        place_of_issue=company.place_of_issue,
        payment_due_date=today + timedelta(days=company.default_payment_days),
        notes=company.default_notes,
        payment_method=PaymentMethod.przelew,
    )


def save_draft(
    db: Session,
    invoice: Invoice,
    *,
    buyer: Contractor | None,
    items: list[ItemInput],
    issue_date: date,
    sale_date: date,
    place_of_issue: str,
    payment_method: PaymentMethod,
    payment_due_date: date | None,
    split_payment: bool,
    notes: str,
    currency: str = "PLN",
    fx_rate: Decimal | None = None,
    fx_note: str = "",
    language: str = "pl",
) -> Invoice:
    if not invoice.is_editable:
        raise InvoiceError("Wystawionej faktury nie można edytować — wystaw korektę.")
    if not items:
        raise InvoiceError("Faktura musi mieć co najmniej jedną pozycję.")
    if payment_due_date and payment_due_date < issue_date:
        raise InvoiceError("Termin płatności nie może być wcześniejszy niż data wystawienia.")

    invoice.buyer = buyer
    invoice.buyer_snapshot = buyer_snapshot(buyer) if buyer else None
    invoice.issue_date = issue_date
    invoice.sale_date = sale_date
    invoice.place_of_issue = place_of_issue
    invoice.payment_method = payment_method
    invoice.payment_due_date = payment_due_date
    invoice.split_payment = split_payment
    invoice.notes = notes
    invoice.language = language if language in ("pl", "en") else "pl"
    invoice.currency = (currency or "PLN").upper()
    invoice.fx_rate = fx_rate if invoice.currency != "PLN" else None
    invoice.fx_note = fx_note if invoice.currency != "PLN" else ""

    invoice.items.clear()
    for pos, it in enumerate(items, start=1):
        if not it.name.strip():
            raise InvoiceError(f"Pozycja {pos}: brak nazwy.")
        if it.quantity <= 0:
            raise InvoiceError(f"Pozycja {pos}: ilość musi być większa od zera.")
        amounts = line_amounts(it.quantity, it.unit_price_net, it.vat_rate)
        invoice.items.append(InvoiceItem(
            position=pos, name=it.name.strip(), unit=it.unit.strip() or "szt.", quantity=it.quantity,
            unit_price_net=money(it.unit_price_net), vat_rate=it.vat_rate,
            net=amounts.net, vat=amounts.vat, gross=amounts.gross,
        ))
    _, invoice.total_net, invoice.total_vat, invoice.total_gross = summarize(invoice.items)
    db.add(invoice)
    db.flush()
    return invoice


DEFAULT_NUMBER_FORMAT = "{prefix} {seq}/{year}"


def format_number(prefix: str, seq: int, year: int, fmt: str = DEFAULT_NUMBER_FORMAT) -> str:
    """Domyślnie "FV 67/2026"; własny szablon np. "{seq:02d}/{year}" → "01/2026"."""
    return fmt.format(prefix=prefix, seq=seq, year=year).strip()


def _next_seq(db: Session, year: int) -> int:
    """Atomowo zwiększa licznik roku. Wywoływane w tej samej transakcji co zapis faktury —
    rollback cofa licznik, więc nie powstają dziury w numeracji."""
    if db.get(NumberSeries, year) is None:
        db.execute(insert(NumberSeries).values(year=year, last_seq=0))
    seq = db.execute(
        text("UPDATE number_series SET last_seq = last_seq + 1 WHERE year = :y RETURNING last_seq"),
        {"y": year},
    ).scalar_one()
    db.expire_all()
    return seq


def issue(db: Session, invoice: Invoice) -> Invoice:
    if invoice.status != InvoiceStatus.draft:
        raise InvoiceError("Ta faktura jest już wystawiona.")
    if invoice.buyer_snapshot is None:
        raise InvoiceError("Wybierz nabywcę przed wystawieniem.")
    if not invoice.items:
        raise InvoiceError("Faktura nie ma pozycji.")
    company = get_company(db)
    missing = [label for label, v in (("nazwa", company.name), ("NIP", company.nip)) if not v]
    if missing:
        raise InvoiceError(f"Uzupełnij dane sprzedawcy w Ustawieniach: {', '.join(missing)}.")

    year = invoice.issue_date.year
    seq = _next_seq(db, year)
    invoice.year, invoice.seq = year, seq
    invoice.number = format_number(company.invoice_prefix, seq, year, company.number_format)
    invoice.seller_snapshot = seller_snapshot(company)
    invoice.status = InvoiceStatus.issued
    invoice.issued_at = datetime.now()
    db.flush()
    return invoice


def peek_next_number(db: Session, year: int) -> str:
    company = get_company(db)
    series = db.get(NumberSeries, year)
    return format_number(company.invoice_prefix, (series.last_seq if series else 0) + 1, year, company.number_format)


def set_series(db: Session, year: int, last_seq: int) -> None:
    max_used = db.scalar(select(Invoice.seq).where(Invoice.year == year).order_by(Invoice.seq.desc()).limit(1)) or 0
    if last_seq < max_used:
        raise InvoiceError(f"W {year} wystawiono już fakturę nr {max_used}; licznik nie może być niższy.")
    series = db.get(NumberSeries, year) or NumberSeries(year=year)
    series.last_seq = last_seq
    db.add(series)
    db.flush()


def wipe_data(db: Session, reset_series: bool = False) -> dict:
    """Kasuje wszystkie faktury (z pozycjami i płatnościami) i kontrahentów.
    Zostawia dane firmy; liczniki tylko na żądanie. Tylko do użytku z CLI."""
    from sqlalchemy import delete
    counts = {}
    for name, model in (("payments", Payment), ("items", InvoiceItem), ("invoices", Invoice),
                        ("contractors", Contractor)):
        counts[name] = db.execute(delete(model)).rowcount
    if reset_series:
        counts["series"] = db.execute(delete(NumberSeries)).rowcount
    db.flush()
    return counts


def add_payment(db: Session, invoice: Invoice, amount: Decimal, paid_on: date,
                method: PaymentMethod, note: str = "") -> Payment:
    if invoice.status != InvoiceStatus.issued:
        raise InvoiceError("Płatność można dodać tylko do wystawionej faktury.")
    if amount <= 0:
        raise InvoiceError("Kwota płatności musi być dodatnia.")
    p = Payment(invoice=invoice, amount=money(amount), paid_on=paid_on, method=method, note=note)
    db.add(p)
    db.flush()
    return p


def duplicate(db: Session, src: Invoice) -> Invoice:
    """Nowy szkic z tymi samymi pozycjami i nabywcą (np. powtarzalne zlecenie)."""
    draft = new_draft(db)
    items = [ItemInput(i.name, i.quantity, i.unit, i.unit_price_net, i.vat_rate) for i in src.items]
    return save_draft(
        db, draft, buyer=src.buyer, items=items, issue_date=draft.issue_date, sale_date=draft.sale_date,
        place_of_issue=draft.place_of_issue, payment_method=src.payment_method,
        payment_due_date=draft.payment_due_date, split_payment=src.split_payment, notes=src.notes,
    )


def delete_test_invoice(db: Session, number: str, allow_import: bool = False) -> None:
    """Usuwa testową fakturę wystawioną w aplikacji i cofa licznik — tylko dla OSTATNIEJ faktury w roku,
    bez numeru KSeF, wystawionej tutaj (nie z importu). Dostępne wyłącznie z CLI."""
    inv = db.scalar(select(Invoice).where(Invoice.number == number))
    if inv is None:
        raise InvoiceError(f"Nie ma faktury {number}.")
    if inv.status != InvoiceStatus.issued or (inv.source != "app" and not allow_import):
        raise InvoiceError("Można usunąć tylko fakturę wystawioną w tej aplikacji.")
    if inv.ksef_number:
        raise InvoiceError("Faktura ma numer KSeF — nie można jej usunąć, wystaw korektę.")
    series = db.get(NumberSeries, inv.year)
    max_seq = db.scalar(select(Invoice.seq).where(Invoice.year == inv.year).order_by(Invoice.seq.desc()).limit(1))
    if inv.seq != max_seq or (series and series.last_seq != inv.seq):
        raise InvoiceError("To nie jest ostatnia faktura w roku — usunięcie zrobiłoby dziurę w numeracji.")
    db.delete(inv)
    if series:
        series.last_seq = inv.seq - 1
    db.flush()
