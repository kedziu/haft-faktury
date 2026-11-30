from datetime import date, timedelta
from decimal import Decimal as D

from app.ksef import fa3
from app.models import Invoice, InvoiceStatus, KsefStatus
from app.services import invoices as svc
from app.services.ksef_import import import_xml_invoices, parse_fa3
from tests.test_invoices import make_draft


def _xml_from_app(db, buyer, price="761.00"):
    inv = make_draft(db, buyer, price=price)
    svc.issue(db, inv); db.commit()
    return inv, fa3.build_fa3_xml(inv)


def test_roundtrip_import_from_generated_xml(db, company, buyer):
    inv, xml = _xml_from_app(db, buyer)
    f = parse_fa3(xml)
    assert f["number"] == "FV 1/2026" and f["gross"] == D("936.03") and f["split_payment"] is True
    # symulacja czystej bazy: usuń fakturę i zaimportuj z XML
    svc.wipe_data(db, reset_series=True); db.commit()
    rep = import_xml_invoices(db, [("6221473941-20261103-AAAAAA-BB", xml)])
    db.commit()
    assert rep.imported == ["FV 1/2026"] and not rep.warnings and rep.series == {2026: 1}
    got = db.query(Invoice).one()
    assert got.source == "ksef" and got.ksef_status == KsefStatus.accepted
    assert got.total_gross == D("936.03") and got.total_vat == D("175.03")
    assert got.items[0].name == "kpl nadruków i haftów" and got.items[0].unit_price_net == D("761.00")
    assert got.buyer.nip == "6222697335" and got.buyer_snapshot["city"] == "Ostrów Wlkp"
    assert got.payment_due_date == date(2026, 11, 10) and got.notes == "BDO 000469334"
    # powtórny import nic nie dubluje
    rep2 = import_xml_invoices(db, [("6221473941-20261103-AAAAAA-BB", xml)])
    assert rep2.imported == [] and len(rep2.skipped) == 1


def test_unsupported_kinds_are_reported_not_imported(db, company, buyer):
    _, xml = _xml_from_app(db, buyer)
    bad = xml.replace(b"<RodzajFaktury>VAT</RodzajFaktury>", b"<RodzajFaktury>KOR</RodzajFaktury>")
    svc.wipe_data(db); db.commit()
    rep = import_xml_invoices(db, [("X-1", bad)])
    assert rep.imported == [] and "KOR" in rep.unsupported[0]


def test_json_import_foreign_invoices_validate_and_number(db, company):
    import json
    from pathlib import Path
    from app.services.json_import import import_invoices as imp
    data = json.loads(Path("imports/jdg-2026.json").read_text(encoding="utf-8"))
    res = imp(db, data); db.commit()
    assert len(res["imported"]) == 5 and res["series"] == {2026: 5}
    b = {i.number: i for i in db.query(Invoice).all()}
    assert b["05/2026"].total_net == D("12750.00") and b["05/2026"].total_vat == D("2932.50")
    assert b["05/2026"].total_gross == D("15682.50") and b["05/2026"].fx_rate == D("4.3895")
    assert b["01/2026"].total_vat == D("0.00") and b["01/2026"].total_gross == D("14400.00")
    for inv in b.values():
        assert fa3.validate(fa3.build_fa3_xml(inv)) == [], inv.number
    assert "P_13_8" in fa3.build_fa3_xml(b["01/2026"]).decode() and "NrVatUE" in fa3.build_fa3_xml(b["01/2026"]).decode()
    assert imp(db, data)["imported"] == []  # powtórka nic nie dubluje
    from app.services.pdf import render_invoice_pdf
    assert render_invoice_pdf(b["05/2026"]).startswith(b"%PDF")


def test_history_import_and_pre_2026_blocked_from_ksef(db, company):
    import json
    from pathlib import Path
    from app.models import Invoice, KsefStatus
    from app.services import ksef_sync
    from app.services.json_import import import_invoices
    data = json.loads((Path(__file__).parent.parent / "imports" / "jdg-historia.json").read_text(encoding="utf-8"))
    res = import_invoices(db, data)
    db.commit()
    assert len(res["imported"]) == len(data["invoices"]) and len(res["contractors"]) == 6
    inv = db.query(Invoice).filter_by(number="01/2023").one()
    assert inv.paid and inv.items[0].vat_rate == "np" and inv.total_vat == 0 and not inv.ksef_applicable
    assert inv.buyer.project == "HKN" and inv.buyer.name == "Brunel" and inv.buyer.country_code == "NL"
    assert inv.items[0].name == "wind turbine installation - April" and inv.language == "en"
    try:
        ksef_sync.queue(db, inv)
        raise AssertionError("powinno być zablokowane")
    except ksef_sync.KsefError as e:
        assert "sprzed 2026" in str(e)
    assert inv.ksef_status == KsefStatus.none
