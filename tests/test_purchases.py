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


def test_taxes_rows_and_pages(logged_in, db, company, buyer):
    from app.models import Company, TaxPeriod
    from app.services import taxes as tx
    inv = make_draft(db, buyer)
    svc.issue(db, inv)
    db.commit()
    rows = tx.year_rows(db, 2026, today=date(2026, 11, 30))
    nov = next(r for r in rows if r.period == "2026-11")
    assert nov.revenue == inv.total_net and nov.vat.estimated and nov.zus.value is not None
    tx.save_period(db, "2026-10", zus=D("2618.87"), pit=D("2367"), vat=D("12846.11"), paid=True)
    db.commit()
    r = logged_in.get("/taxes?year=2026")
    assert r.status_code == 200 and "Podatki" in r.text and "2026-10" in r.text
    assert logged_in.get("/taxes/2026-10").status_code == 200
    logged_in.post("/taxes/2026-11/paid", follow_redirects=False)
    db.expire_all()
    assert db.query(TaxPeriod).filter_by(period="2026-11").one().paid is True
    assert logged_in.get("/taxes/9999-99").status_code == 404


def test_taxes_edit_single_field(logged_in, db, company, buyer):
    from app.models import TaxPeriod
    r = logged_in.post("/taxes/2026-10/field/vat", data={"value": "12 846,11"})
    assert r.status_code == 200
    t = db.query(TaxPeriod).filter_by(period="2026-10").one()
    assert t.vat == D("12846.11") and t.zus is None and t.pit is None
    assert logged_in.post("/taxes/2026-10/field/zus", data={"value": "abc"}).status_code == 400
    assert logged_in.post("/taxes/2026-10/field/xxx", data={"value": "1"}).status_code == 404
    logged_in.post("/taxes/2026-10/field/vat", data={"value": ""})
    db.expire_all()
    assert t.vat is None
    page = logged_in.get("/taxes").text
    assert 'data-field="vat"' in page and "edit-dlg" in page
