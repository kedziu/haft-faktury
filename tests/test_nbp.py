from datetime import date
from decimal import Decimal

import pytest

from app.services import nbp

PAYLOAD = {"table": "A", "code": "EUR", "rates": [
    {"no": "216/A/NBP/2026", "effectiveDate": "2026-11-05", "mid": 4.37},
    {"no": "219/A/NBP/2026", "effectiveDate": "2026-11-10", "mid": 4.3895}]}


def test_pick_rate_takes_last_day_before_sale_date():
    r = nbp.pick_rate(PAYLOAD, date(2026, 11, 11))
    assert r.rate == Decimal("4.3895") and r.note == "Kurs NBP 219/A/NBP/2026 z 10.11.2026"


def test_pick_rate_skips_weekend_and_same_day():
    r = nbp.pick_rate(PAYLOAD, date(2026, 11, 10))  # kurs z dnia sprzedaży nie liczy się
    assert r.table_no == "216/A/NBP/2026"
    with pytest.raises(nbp.NbpError):
        nbp.pick_rate(PAYLOAD, date(2026, 11, 5))


def test_save_draft_fetches_rate_when_missing(db, company, buyer, monkeypatch):
    from app.routers import invoices as r
    from app.services import invoices as svc
    monkeypatch.setattr(nbp, "fetch_rate", lambda c, d: nbp.pick_rate(PAYLOAD, date(2026, 11, 11)))
    inv = svc.new_draft(db)
    form = {"buyer_id": str(buyer.id), "issue_date": "2026-11-16", "sale_date": "2026-11-11", "place_of_issue": "X",
            "payment_method": "przelew", "payment_due_date": "", "split_payment": False, "notes": "",
            "currency": "EUR", "fx_rate": "", "fx_note": "", "language": "pl",
            "items": [{"name": "A", "quantity": "1", "unit": "dni", "price": "100", "vat": "23"}]}
    r._apply_form(db, inv, form)
    assert inv.fx_rate == Decimal("4.3895") and inv.fx_note.startswith("Kurs NBP 219/A")
