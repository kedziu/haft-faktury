from decimal import Decimal as D

import pytest

from app.models import Contractor, Invoice, NumberSeries, PaymentMethod
from app.services import invoices as svc
from app.services.efakturka import EfakturkaFormatError, import_invoices
from app.services.pdf import invoice_context

FIELDS = ["numer", "data_wystawienia", "data_sprzedazy", "ksef", "dopisek", "miejsce", "waluta", "uwagi",
          "nabywca_skrot", "nabywca_nazwa", "nabywca_adres", "nabywca_kod", "nabywca_miasto", "nabywca_nip",
          "nabywca_email", "nabywca_telefon", "forma_zaplaty", "termin_zaplaty", "zaplacono", "do_zaplaty",
          "kolor", "efakturka_id", "pozycje"]
ITEM = ["nazwa", "pkwiu", "jm", "ilosc", "cena_netto", "rabat", "vat", "wartosc_netto", "wartosc_vat", "wartosc_brutto"]


def inv(num, nip, name, items, paid="0,00", due="", form="przelew 7 dni", ksef="", mpp="mechanizm podzielonej płatności"):
    return [num, "2026-03-02", "2026-03-02", ksef, mpp, "Radłów", "PLN", "BDO 000469334", name[:10], name,
            "Testowa 1", "63-400", "Ostrów Wlkp", nip, "kontakt@example.com", "", form, "2026-03-09", paid, due,
            "", "123", items]


# FV 7: eFakturka liczy brutto pozycji 723,85 (my liczylibyśmy 723,86) — import zachowuje oryginał
DATA = {"pola": FIELDS, "pola_pozycji": ITEM, "faktury": [
    inv("FV 7/2026", "6222697335", "West Frost sp. z o.o.",
        [["haft", "", "szt.", "107", "5,50", "0%", "23%", "588,50", "135,35", "723,85"]], due="723,85"),
    inv("FV 8/2026", "6220103797", "HHD RAWO",
        [["haft logo", "", "szt.", "10", "9,50", "0%", "23%", "95,00", "21,85", "116,85"],
         ["nadruk", "", "szt.", "2", "10,00", "0%", "23%", "20,00", "4,60", "24,60"]],
        paid="141,45", due="0,00", form="gotówka", ksef="6221473941-20260302-ABC", mpp=""),
]}


def test_import_preserves_source_amounts(db, company, buyer):
    report = import_invoices(db, DATA)
    db.commit()
    assert report.imported == ["FV 7/2026", "FV 8/2026"] and not report.warnings
    fv7 = db.query(Invoice).filter_by(number="FV 7/2026").one()
    assert fv7.total_gross == D("723.85") and fv7.vat_method == "line" and fv7.source == "efakturka"
    assert fv7.buyer_id == buyer.id and fv7.payment_status in ("unpaid", "overdue")
    ctx = invoice_context(fv7)
    assert ctx["total_gross"] == D("723.85") and ctx["in_words"].endswith("85/100")
    fv8 = db.query(Invoice).filter_by(number="FV 8/2026").one()
    assert fv8.payment_method == PaymentMethod.gotowka and fv8.payment_status == "paid"
    assert fv8.ksef_number == "6221473941-20260302-ABC" and not fv8.split_payment
    assert len(fv8.items) == 2 and fv8.total_gross == D("141.45")
    assert report.new_contractors == ["HHD RAWO"]
    assert db.get(NumberSeries, 2026).last_seq == 8
    assert svc.peek_next_number(db, 2026) == "FV 9/2026"


def test_import_is_idempotent(db, company, buyer):
    import_invoices(db, DATA); db.commit()
    again = import_invoices(db, DATA); db.commit()
    assert again.imported == [] and again.skipped == ["FV 7/2026", "FV 8/2026"]
    assert db.query(Invoice).count() == 2


def test_import_updates_contractor_contact(db, company, buyer):
    import_invoices(db, DATA); db.commit()
    db.refresh(buyer)
    assert buyer.email == "kontakt@example.com" and buyer.split_payment


def test_import_rejects_bad_file(db, company):
    with pytest.raises(EfakturkaFormatError):
        import_invoices(db, {"cos": []})


def test_fa3_uses_source_totals(db, company, buyer):
    from app.ksef.fa3 import build_fa3_xml
    import_invoices(db, DATA); db.commit()
    xml = build_fa3_xml(db.query(Invoice).filter_by(number="FV 7/2026").one()).decode()
    assert "<P_14_1>135.35</P_14_1>" in xml and "<P_15>723.85</P_15>" in xml


def _issue(db, buyer):
    from datetime import date
    d = svc.new_draft(db)
    svc.save_draft(db, d, buyer=buyer, items=[svc.ItemInput("test", D("1"), "szt.", D("100"))],
                   issue_date=date(2026, 11, 28), sale_date=date(2026, 11, 28), place_of_issue="",
                   payment_method=PaymentMethod.przelew, payment_due_date=None, split_payment=False, notes="")
    svc.issue(db, d); db.commit()
    return d


def test_delete_test_invoice_rolls_back_counter(db, company, buyer):
    t = _issue(db, buyer)
    assert t.number == "FV 1/2026"
    svc.delete_test_invoice(db, "FV 1/2026"); db.commit()
    assert db.query(Invoice).count() == 0 and db.get(NumberSeries, 2026).last_seq == 0


def test_delete_test_invoice_only_last(db, company, buyer):
    _issue(db, buyer); _issue(db, buyer)
    with pytest.raises(svc.InvoiceError, match="ostatnia"):
        svc.delete_test_invoice(db, "FV 1/2026")


def test_delete_refuses_imported(db, company, buyer):
    import_invoices(db, DATA); db.commit()
    with pytest.raises(svc.InvoiceError):
        svc.delete_test_invoice(db, "FV 8/2026")


def test_import_after_test_invoice_conflict_is_skipped(db, company, buyer):
    """Testowa FV 1/2026 zajmuje numer → import by ją pominął; dlatego trzeba ją najpierw usunąć."""
    _issue(db, buyer)
    data = {**DATA, "faktury": [inv("FV 1/2026", "6222697335", "West Frost sp. z o.o.",
                                    [["x", "", "szt.", "1", "1,00", "0%", "23%", "1,00", "0,23", "1,23"]], due="1,23")]}
    assert import_invoices(db, data).skipped == ["FV 1/2026"]


def test_web_import_dry_run_and_real(logged_in, db, buyer):
    import json
    files = {"file": ("e.json", json.dumps(DATA).encode(), "application/json")}
    r = logged_in.post("/settings/import-efakturka", files=files, data={"dry_run": "on"})
    assert r.status_code == 200 and "nic nie zapisano" in r.text and db.query(Invoice).count() == 0
    files = {"file": ("e.json", json.dumps(DATA).encode(), "application/json")}
    r = logged_in.post("/settings/import-efakturka", files=files)
    assert r.status_code == 200 and "Import zapisany" in r.text and db.query(Invoice).count() == 2
    bad = logged_in.post("/settings/import-efakturka", files={"file": ("x.json", b"nie json", "application/json")})
    assert bad.status_code == 422


def test_assume_unmonitored_paid(db, company, buyer):
    data = {**DATA, "faktury": [list(r) for r in DATA["faktury"]]}
    data["faktury"][0][20] = "czerwony"   # FV 7 monitorowana → zostaje nieopłacona
    extra = inv("FV 9/2026", "6222697335", "West Frost sp. z o.o.",
                [["x", "", "szt.", "1", "100,00", "0%", "23%", "100,00", "23,00", "123,00"]], due="123,00")
    data["faktury"].append(extra)        # bez koloru, nieopłacona → uznana za opłaconą
    report = import_invoices(db, data, assume_unmonitored_paid=True)
    db.commit()
    assert report.assumed_paid == ["FV 9/2026"] and report.assumed_total == D("123.00")
    assert db.query(Invoice).filter_by(number="FV 9/2026").one().payment_status == "paid"
    assert db.query(Invoice).filter_by(number="FV 7/2026").one().payment_status != "paid"
    fv8 = db.query(Invoice).filter_by(number="FV 8/2026").one()
    assert len(fv8.payments) == 1  # już opłacona w eFakturce — bez dodatkowej wpłaty
