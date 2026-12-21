from datetime import date
from decimal import Decimal as D

from app.ksef import fa3
from app.models import PurchaseInvoice
from app.services import invoices as svc
from app.services.purchases import parse_purchase, sync_purchases
from tests.test_invoices import make_draft


def _xml(db, company, buyer):
    inv = make_draft(db, buyer)
    svc.issue(db, inv)
    db.commit()
    return fa3.build_fa3_xml(inv), inv


def test_parse_purchase_reads_totals_and_seller(db, company, buyer):
    xml, inv = _xml(db, company, buyer)
    d = parse_purchase(xml)
    assert d["number"] == inv.number and d["issue_date"] == inv.issue_date
    assert d["total_gross"] == inv.total_gross and d["total_net"] == inv.total_net
    assert d["seller_name"] == company.name and d["seller_nip"]
    assert d["split_payment"] is True and '"name"' in d["items_json"]


class FakeGw:
    def __init__(self, items):
        self.items = items
        self.known_seen = None

    def iter_invoices(self, role, date_from, date_to, on_wait=None, known=frozenset()):
        assert role == "buyer"
        self.known_seen = set(known)
        for n, x in self.items:
            if n not in known:
                yield n, x


def test_sync_imports_once_and_skips_known(db, company, buyer):
    xml, _ = _xml(db, company, buyer)
    gw = FakeGw([("111-20260101-AAAA-01", xml)])
    r1 = sync_purchases(db, gw, date(2026, 1, 1), date(2026, 12, 31))
    assert len(r1.imported) == 1 and db.query(PurchaseInvoice).count() == 1
    r2 = sync_purchases(db, gw, date(2026, 1, 1), date(2026, 12, 31))
    assert r2.imported == [] and gw.known_seen == {"111-20260101-AAAA-01"}


def test_sync_bad_xml_does_not_stop_others(db, company, buyer):
    xml, _ = _xml(db, company, buyer)
    gw = FakeGw([("bad-1", b"<nie-xml"), ("ok-2", xml)])
    r = sync_purchases(db, gw, date(2026, 1, 1), date(2026, 12, 31))
    assert len(r.imported) == 1 and len(r.errors) == 1


def test_purchases_pages(logged_in, db, company, buyer):
    xml, _ = _xml(db, company, buyer)
    sync_purchases(db, FakeGw([("k-1", xml)]), date(2026, 1, 1), date(2026, 12, 31))
    p = db.query(PurchaseInvoice).one()
    r = logged_in.get("/purchases?year=2026")
    assert r.status_code == 200 and p.seller_name in r.text and "Faktury zakupowe" in r.text
    assert logged_in.get(f"/purchases/{p.id}").status_code == 200
    assert logged_in.get(f"/purchases/{p.id}/xml").content.startswith(b"<?xml")
    logged_in.post(f"/purchases/{p.id}/paid", follow_redirects=False)
    db.expire_all()
    assert p.paid is True


def test_zus_2026_matches_accountant_amount():
    from app.services.taxes import zus_2026
    assert zus_2026(D("62561")) == D("2618.87")      # duży ZUS bez chorobowego + zdrowotna 60–300 tys.
    assert zus_2026(D("40000")) == D("2286.64")      # do 60 tys.
    assert zus_2026(D("310000")) == D("3283.33")     # powyżej 300 tys.


def test_taxes_rows_and_pages(logged_in, db, company, buyer, monkeypatch):
    from app.services import taxes as tx
    inv = make_draft(db, buyer)
    svc.issue(db, inv)
    db.commit()
    sheet = {"2026-10": tx.SheetTax(D("2618.87"), D("2367"), D("12846.11"), True)}
    rows = tx.year_rows(db, 2026, today=date(2026, 11, 30), sheet=sheet)
    nov = next(r for r in rows if r.period == "2026-11")
    assert nov.revenue == inv.total_net and nov.vat.estimated and nov.zus.value is not None
    octo = next(r for r in rows if r.period == "2026-10")
    assert octo.paid and octo.vat.value == D("12846.11") and not octo.vat.estimated and octo.stored
    monkeypatch.setattr(tx, "sheet_periods", lambda refresh=False: sheet)
    r = logged_in.get("/taxes?year=2026")
    assert r.status_code == 200 and "Podatki" in r.text and "2026-10" in r.text and "zapłacone" in r.text
    assert "edit-dlg" in r.text and 'data-field="vat"' in r.text
    assert logged_in.get("/taxes/2026-10").status_code == 404


def test_taxes_sheet_parsing(monkeypatch):
    from app.services import osobiste, taxes as tx
    shown = {"Podatki": [["Okres", "ZUS (PLN)", "PIT-28 (PLN)", "VAT (PLN)", "Status", "Plik"],
                         ["2026-10", "2\u00a0618,87 zł", "2 367,00 zł", "12 846,11 zł", "zapłacone", ""],
                         ["2026-09", "2 618,87", "6 738,00", "", "do zapłaty", ""],
                         ["", "1", "", "", "", ""]]}
    monkeypatch.setattr(osobiste.google, "sheet_values", lambda s, r, formatted=True: shown[r.split("!")[0]])
    monkeypatch.setattr(osobiste.google, "sheet_links", lambda s, r: shown[r.split("!")[0]])
    osobiste._cache.clear()
    p = tx.sheet_periods()
    assert set(p) == {"2026-10", "2026-09"}
    assert p["2026-10"].zus == D("2618.87") and p["2026-10"].vat == D("12846.11") and p["2026-10"].paid is True
    assert p["2026-09"].vat is None and p["2026-09"].paid is False
    assert p["2026-10"].proofs == {} and p["2026-10"].proof_cols is False   # stary układ (kolumna „Plik”)


def test_taxes_proof_links(monkeypatch):
    from app.services import osobiste, taxes as tx
    head = ["Okres", "ZUS (PLN)", "PIT-28 (PLN)", "VAT (PLN)", "Status", "Plik ZUS", "Plik PIT", "Plik VAT"]
    shown = [head, ["2026-11", "3 283,33", "4 601,00", "12 924,00", "zapłacone", "PDF", "", ""]]
    forms = [head, ["2026-11", "3 283,33", "4 601,00", "12 924,00", "zapłacone", '=HYPERLINK("https://drive.google.com/file/d/ZUS1234567890/view";"PDF")', "", ""]]
    monkeypatch.setattr(osobiste.google, "sheet_values", lambda s, r, formatted=True: shown)
    monkeypatch.setattr(osobiste.google, "sheet_links", lambda s, r: forms)
    osobiste._cache.clear()
    p = tx.sheet_periods()["2026-11"]
    assert p.proof_cols and p.proofs == {"zus": "https://drive.google.com/file/d/ZUS1234567890/view"}
    row = tx.TaxRow("2026-11", D(0), tx.Amount(D("3283.33")), tx.Amount(D("4601")), tx.Amount(D("12924")), True, "", True,
                    proofs=p.proofs, proof_required=True)
    assert row.proofs_missing == ["pit", "vat"] and not row.proof_missing("zus")
    osobiste._cache.clear()


def test_taxes_page_survives_sheet_error(logged_in, monkeypatch):
    from app.services import taxes as tx

    def boom(refresh=False):
        raise RuntimeError("brak dostępu")
    monkeypatch.setattr(tx, "sheet_periods", boom)
    r = logged_in.get("/taxes")
    assert r.status_code == 200 and "Nie udało się odczytać arkusza Podatki" in r.text


class FakeTaxSheet:
    def __init__(self):
        self.rows = [["Okres", "ZUS (PLN)", "PIT-28 (PLN)", "VAT (PLN)", "Status", "Plik"],
                     ["2026-10", "2 618,87 zł", "", "", "do zapłaty", ""]]
        self.writes = []

    def values(self, sid, rng, formatted=True):
        return [list(r) for r in self.rows]

    def update(self, sid, rng, vals, raw=True):
        self.writes.append((rng, vals[0][0], raw))


def _fake_sheet(monkeypatch):
    from app.services import google, taxes as tx
    f = FakeTaxSheet()
    monkeypatch.setattr(google, "sheet_values", f.values)
    monkeypatch.setattr(google, "sheet_update", f.update)
    monkeypatch.setattr(google, "refresh_sheet", lambda sid: None)
    return f


def test_taxes_edit_writes_to_sheet(logged_in, monkeypatch):
    f = _fake_sheet(monkeypatch)
    assert logged_in.post("/taxes/2026-10/field/vat", data={"value": "12 846,11"}).status_code == 200
    assert f.writes == [("Podatki!D2", 12846.11, True)]
    f.writes.clear()
    assert logged_in.post("/taxes/2026-10/field/vat", data={"value": ""}).status_code == 200
    assert f.writes == [("Podatki!D2", "", True)]
    # nowy okres → nowy wiersz pod ostatnim
    f.writes.clear()
    assert logged_in.post("/taxes/2026-12/field/zus", data={"value": "3283,33"}).status_code == 200
    assert f.writes == [("Podatki!A3", "2026-12", True), ("Podatki!B3", 3283.33, True)]
    assert logged_in.post("/taxes/2026-10/field/zus", data={"value": "abc"}).status_code == 400
    assert logged_in.post("/taxes/2026-10/field/xxx", data={"value": "1"}).status_code == 404


def test_taxes_toggle_paid_writes_status(logged_in, monkeypatch):
    f = _fake_sheet(monkeypatch)
    logged_in.post("/taxes/2026-10/paid", follow_redirects=False)
    assert f.writes == [("Podatki!E2", "zapłacone", True)]
    f.rows[1][4] = "zapłacone"
    f.writes.clear()
    logged_in.post("/taxes/2026-10/paid", follow_redirects=False)
    assert f.writes == [("Podatki!E2", "do zapłaty", True)]
    f.writes.clear()
    logged_in.post("/taxes/2026-11/paid", follow_redirects=False)           # brak wiersza → nowy, „zapłacone”
    assert f.writes == [("Podatki!A3", "2026-11", True), ("Podatki!E3", "zapłacone", True)]


def test_taxes_page_shows_proof_icons(logged_in, monkeypatch):
    from app.services import taxes as tx
    sheet = {"2026-11": tx.SheetTax(D("3283.33"), D("4601"), D("12924"), True, proofs={"zus": "https://drive.google.com/file/d/ZUS1234567890/view"}, proof_cols=True),
             "2025-11": tx.SheetTax(D("100"), None, None, True, proof_cols=True)}
    monkeypatch.setattr(tx, "sheet_periods", lambda refresh=False: sheet)
    html = logged_in.get("/taxes?year=2026").text
    assert 'href="https://drive.google.com/file/d/ZUS1234567890/view"' in html
    assert html.count('class="proof miss"') == 2 and "brak PDF" in html
    assert 'class="proof' not in logged_in.get("/taxes?year=2025").text   # przed 2026 nie wymagamy
