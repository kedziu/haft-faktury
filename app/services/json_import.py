"""Import własnych faktur z pliku JSON (np. przepisanych z arkusza).

Format: {"invoices": [{"number": "01/2026", "issue_date": "2026-07-10", "sale_date": "...",
  "currency": "EUR", "fx_rate": "4.3895", "fx_note": "...", "place": "...",
  "buyer": {"name", "street", "postal_code", "city", "country_code", "nip", "vat_ue"},
  "items": [{"name", "quantity", "unit", "price", "vat"}], "payment_method": "przelew",
  "due_date": null, "split_payment": false, "notes": "...", "paid_on": null}]}
Kwoty liczone tak jak przy wystawianiu w aplikacji (VAT od sumy netto w stawce). Faktury o istniejącym
numerze są pomijane (import można powtarzać); licznik ustawiany na najwyższy numer w roku.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Contractor, Invoice, InvoiceItem, InvoiceStatus, NumberSeries, PaymentMethod
from .calc import VAT_RATES, line_amounts, summarize
from .invoices import buyer_snapshot, get_company, seller_snapshot
from .validators import normalize_nip

NUM_RE = re.compile(r"(\d+)/(\d{4})$")


def import_contractors(db: Session, data: dict) -> list[str]:
    """Dodaje kontrahentów z listy "contractors" (nazwa + opcjonalnie projekt/kraj); istniejące (nazwa+projekt) pomija."""
    added = []
    for c in data.get("contractors", []):
        project = c.get("project", "")
        if db.scalar(select(Contractor).where(Contractor.name == c["name"], Contractor.project == project)):
            continue
        nip = normalize_nip(c.get("nip")) if c.get("nip") else None
        db.add(Contractor(name=c["name"], nip=nip, street=c.get("street", ""), postal_code=c.get("postal_code", ""),
                          city=c.get("city", ""), country_code=c.get("country_code", "PL"), project=project,
                          vat_ue=c.get("vat_ue", ""), notes=c.get("notes", "")))
        added.append(c["name"] + (f" [{project}]" if project else ""))
    db.flush()
    return added


def import_invoices(db: Session, data: dict) -> dict:
    company = get_company(db)
    contractors_added = import_contractors(db, data)
    if not company.nip:
        raise ValueError("Najpierw uzupełnij dane sprzedawcy (load-company lub Ustawienia).")
    seller = seller_snapshot(company)
    existing = set(db.scalars(select(Invoice.number).where(Invoice.number.is_not(None))))
    imported, skipped, series = [], [], {}
    for f in data["invoices"]:
        number = f["number"]
        if number in existing:
            skipped.append(number)
            continue
        m = NUM_RE.search(number)
        seq, year = int(m[1]), int(m[2])
        b = f["buyer"]
        nip = normalize_nip(b.get("nip")) if b.get("nip") else None
        vat_ue = (b.get("vat_ue") or "").replace(" ", "").upper()
        buyer = None
        project = b.get("project", "")
        if nip:
            q = select(Contractor).where(Contractor.nip == nip)
            if project:  # ten sam NIP może mieć osobne wpisy dla różnych projektów (np. Brunel: HKN / Baltic Power)
                q = q.where(Contractor.project == project)
            buyer = db.scalar(q)
        elif not vat_ue:
            buyer = db.scalar(select(Contractor).where(Contractor.name == b["name"], Contractor.project == project))
        elif vat_ue:
            buyer = db.scalar(select(Contractor).where(Contractor.vat_ue == vat_ue, Contractor.project == project))
        if buyer is None:
            buyer = Contractor(name=b["name"], nip=nip, vat_ue=vat_ue, street=b.get("street", ""),
                               postal_code=b.get("postal_code", ""), city=b.get("city", ""),
                               country_code=b.get("country_code", "PL"), project=project,
                               split_payment=bool(f.get("split_payment")))
            db.add(buyer)
            db.flush()
        issue = date.fromisoformat(f["issue_date"])
        inv = Invoice(
            status=InvoiceStatus.issued, kind="VAT", source="import", vat_method="rate", number=number,
            year=year, seq=seq, issue_date=issue, sale_date=date.fromisoformat(f.get("sale_date") or f["issue_date"]),
            language=f.get("language", "pl"), place_of_issue=f.get("place", company.place_of_issue), currency=f.get("currency", "PLN"),
            fx_rate=Decimal(f["fx_rate"]) if f.get("fx_rate") else None, fx_note=f.get("fx_note", ""),
            buyer=buyer, seller_snapshot=seller, buyer_snapshot=buyer_snapshot(buyer),
            payment_method=PaymentMethod(f.get("payment_method", "przelew")),
            payment_due_date=date.fromisoformat(f["due_date"]) if f.get("due_date") else None,
            split_payment=bool(f.get("split_payment")), notes=f.get("notes", ""),
            issued_at=datetime.combine(issue, datetime.min.time()))
        for pos, it in enumerate(f["items"], start=1):
            if it["vat"] not in VAT_RATES:
                raise ValueError(f"{number}: nieznana stawka {it['vat']}")
            q, p = Decimal(str(it["quantity"])), Decimal(str(it["price"]))
            a = line_amounts(q, p, it["vat"])
            inv.items.append(InvoiceItem(position=pos, name=it["name"], unit=it.get("unit", "szt."), quantity=q,
                                         unit_price_net=p, vat_rate=it["vat"], net=a.net, vat=a.vat, gross=a.gross))
        _, inv.total_net, inv.total_vat, inv.total_gross = summarize(inv.items)
        if f.get("paid_on"):
            inv.paid = True
        db.add(inv)
        existing.add(number)
        imported.append(f"{number} ({inv.total_gross} {inv.currency})")
        series[year] = max(series.get(year, 0), seq)
    for year, mx in series.items():
        s = db.get(NumberSeries, year) or NumberSeries(year=year, last_seq=0)
        s.last_seq = max(s.last_seq or 0, mx)
        db.add(s)
    db.flush()
    return {"imported": imported, "skipped": skipped, "series": series, "contractors": contractors_added}
