from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from app.ksef import fa3
from app.ksef.qr import verification_url
from app.models import InvoiceStatus, PaymentMethod
from app.services import invoices as svc


def make_draft(db, buyer, price="761.00", issue=date(2026, 11, 3)):
    inv = svc.new_draft(db)
    svc.save_draft(db, inv, buyer=buyer,
                   items=[svc.ItemInput("kpl nadruków i haftów", D("1"), "szt.", D(price), "23")],
                   issue_date=issue, sale_date=issue, place_of_issue="Radłów",
                   payment_method=PaymentMethod.przelew, payment_due_date=issue + timedelta(days=7),
                   split_payment=True, notes="BDO 000469334")
    db.commit()
    return inv


def test_issue_assigns_sequential_numbers(db, company, buyer):
    svc.set_series(db, 2026, 66)
    db.commit()
    a, b = make_draft(db, buyer), make_draft(db, buyer)
    assert a.number is None
    svc.issue(db, a); svc.issue(db, b); db.commit()
    assert (a.number, b.number) == ("FV 67/2026", "FV 68/2026")
    assert a.total_gross == D("936.03")
    assert a.seller_snapshot["nip"] == "6221473941"


def test_numbering_resets_per_year(db, company, buyer):
    a = make_draft(db, buyer, issue=date(2026, 12, 31))
    b = make_draft(db, buyer, issue=date(2027, 1, 2))
    svc.issue(db, a); svc.issue(db, b); db.commit()
    assert (a.number, b.number) == ("FV 1/2026", "FV 1/2027")


def test_rollback_does_not_burn_number(db, company, buyer):
    a = make_draft(db, buyer)
    svc.issue(db, a)
    db.rollback()
    b = make_draft(db, buyer)
    svc.issue(db, b); db.commit()
    assert b.number == "FV 1/2026"


def test_cannot_lower_series_below_issued(db, company, buyer):
    a = make_draft(db, buyer); svc.issue(db, a); db.commit()
    with pytest.raises(svc.InvoiceError):
        svc.set_series(db, 2026, 0)


def test_issued_invoice_is_locked(db, company, buyer):
    inv = make_draft(db, buyer); svc.issue(db, inv); db.commit()
    with pytest.raises(svc.InvoiceError):
        svc.save_draft(db, inv, buyer=buyer, items=[svc.ItemInput("x", D("1"), "szt.", D("1"))],
                       issue_date=inv.issue_date, sale_date=inv.sale_date, place_of_issue="",
                       payment_method=PaymentMethod.przelew, payment_due_date=None, split_payment=False, notes="")


def test_buyer_snapshot_is_frozen(db, company, buyer):
    inv = make_draft(db, buyer); svc.issue(db, inv); db.commit()
    buyer.name = "Nowa nazwa"
    db.commit()
    assert inv.buyer_snapshot["name"] == "West Frost sp. z o.o."


def test_issue_requires_seller_data(db, buyer):
    inv = make_draft(db, buyer)
    with pytest.raises(svc.InvoiceError, match="Ustawieniach"):
        svc.issue(db, inv)


def test_paid_flag_and_status(db, company, buyer):
    inv = make_draft(db, buyer); svc.issue(db, inv); db.commit()
    assert inv.payment_status in ("unpaid", "overdue") and inv.amount_due == inv.total_gross
    inv.paid = True
    db.commit(); db.refresh(inv)
    assert inv.payment_status == "paid" and inv.amount_due == 0


def test_fa3_xml_contains_key_fields(db, company, buyer):
    inv = make_draft(db, buyer); svc.issue(db, inv); db.commit()
    xml = fa3.build_fa3_xml(inv).decode()
    for fragment in ("<P_2>FV 1/2026</P_2>", "<P_13_1>761.00</P_13_1>", "<P_14_1>175.03</P_14_1>",
                     "<P_15>936.03</P_15>", "<P_18A>1</P_18A>", "<NIP>6222697335</NIP>",
                     "<NrRB>09114020040000350281297628</NrRB>", 'kodSystemowy="FA (3)"'):
        assert fragment in xml, fragment


@pytest.mark.skipif(not fa3.SCHEMA_PATH.exists(), reason="brak oficjalnego XSD FA(3) w app/ksef/schema/")
def test_fa3_xml_validates_against_xsd(db, company, buyer):
    inv = make_draft(db, buyer); svc.issue(db, inv); db.commit()
    assert fa3.validate(fa3.build_fa3_xml(inv)) == []


def test_qr_url_format():
    url = verification_url("6221473941", date(2026, 11, 3), b"<xml/>")
    prefix = "https://qr.ksef.mf.gov.pl/invoice/6221473941/03-11-2026/"
    assert url.startswith(prefix) and len(url.removeprefix(prefix)) == 43 and "=" not in url


def test_wipe_data(db):
    from app.models import Contractor, Invoice, NumberSeries
    from app.services.invoices import wipe_data, set_series
    db.add(Contractor(name="X"))
    set_series(db, 2026, 5)
    db.flush()
    counts = wipe_data(db, reset_series=True)
    assert counts["contractors"] == 1 and counts["series"] == 1
    assert db.query(Invoice).count() == 0 and db.query(Contractor).count() == 0
    assert db.query(NumberSeries).count() == 0


def test_pdf_shows_split_payment_and_live_bank_account(db):
    from app.services import invoices as svc
    from app.services.pdf import render_invoice_html
    c = svc.get_company(db)
    c.bank_account, c.vat_bank_account = "11111111111111111111111111", "22222222222222222222222222"
    inv = svc.new_draft(db)
    inv.split_payment = True
    db.add(inv); db.flush()
    html = render_invoice_html(inv)
    assert "Mechanizm podzielonej płatności" in html
    assert "1111" in html.replace(" ", "")


def test_refresh_seller_before_ksef_build(db, company, buyer):
    inv = make_draft(db, buyer); svc.issue(db, inv); db.commit()
    company.email = "nowy@example.com"
    svc.refresh_seller(db, inv)
    assert inv.seller_snapshot["email"] == "nowy@example.com"
    assert "nowy@example.com" in fa3.build_fa3_xml(inv).decode()
    inv.ksef_xml = "<x/>"
    company.email = "inny@example.com"
    svc.refresh_seller(db, inv)  # po zbudowaniu XML dane są zamrożone
    assert inv.seller_snapshot["email"] == "nowy@example.com"
