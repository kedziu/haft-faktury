from datetime import datetime, timedelta
from decimal import Decimal as D

import pytest

from app.ksef import fa3
from app.ksef.client import KsefNotConfigured, KsefRejected, SendResult
from app.models import InvoiceStatus, KsefStatus
from app.services import invoices as svc
from app.services import ksef_sync
from tests.test_invoices import make_draft


class FakeGateway:
    def __init__(self, result=None, error=None, existing=None):
        self.result, self.error, self.existing = result, error, existing
        self.sent = []

    def send(self, xml):
        self.sent.append(xml)
        if self.error:
            raise self.error
        return self.result or SendResult("REF-1", "6221473941-20261103-AAAAAA-BB", "<upo/>")

    def find_ksef_number(self, invoice_number, issue_date):
        return self.existing


@pytest.fixture
def issued(db, company, buyer):
    inv = make_draft(db, buyer)
    svc.issue(db, inv)
    db.commit()
    return inv


def test_queue_requires_issued(db, company, buyer):
    inv = make_draft(db, buyer)
    with pytest.raises(ksef_sync.KsefError):
        ksef_sync.queue(db, inv)


def test_accepted_flow_stores_number_xml_upo(db, issued):
    ksef_sync.queue(db, issued); db.commit()
    gw = FakeGateway()
    assert ksef_sync.process_pending(db, lambda nip: gw) == 1
    assert issued.ksef_status == KsefStatus.accepted
    assert issued.ksef_number.startswith("6221473941-")
    assert issued.ksef_upo == "<upo/>" and issued.ksef_reference == "REF-1"
    assert issued.ksef_xml.encode() == gw.sent[0]
    assert len(issued.ksef_xml_sha256) == 64
    assert fa3.validate(gw.sent[0]) == []
    with pytest.raises(ksef_sync.KsefError):  # nie wysyłamy drugi raz
        ksef_sync.queue(db, issued)


def test_not_queued_invoice_is_untouched(db, issued):
    gw = FakeGateway()
    assert ksef_sync.process_pending(db, lambda nip: gw) == 0 and gw.sent == []
    assert issued.ksef_status == KsefStatus.none


def test_rejected_is_permanent(db, issued):
    ksef_sync.queue(db, issued); db.commit()
    ksef_sync.process_pending(db, lambda nip: FakeGateway(error=KsefRejected("zły NIP nabywcy")))
    assert issued.ksef_status == KsefStatus.rejected and "zły NIP" in issued.ksef_error
    gw = FakeGateway()
    assert ksef_sync.process_pending(db, lambda nip: gw) == 0  # odrzuconych nie ponawiamy sami


def test_transient_error_retries_after_delay_and_checks_ksef_first(db, issued):
    ksef_sync.queue(db, issued); db.commit()
    ksef_sync.process_pending(db, lambda nip: FakeGateway(error=ConnectionError("brak sieci")))
    assert issued.ksef_status == KsefStatus.pending and "brak sieci" in issued.ksef_error
    gw = FakeGateway(existing="6221473941-20261103-CCCCCC-DD")
    ksef_sync.process_invoice(db, issued, gw)  # za wcześnie na ponowienie
    assert gw.sent == [] and issued.ksef_status == KsefStatus.pending
    ksef_sync.process_invoice(db, issued, gw, now=datetime.now() + timedelta(minutes=6))
    assert gw.sent == []  # faktura już była w KSeF → bez duplikatu
    assert issued.ksef_status == KsefStatus.accepted and issued.ksef_number.endswith("DD")


def test_not_configured_keeps_pending_with_message(db, issued):
    ksef_sync.queue(db, issued); db.commit()

    def factory(nip):
        raise KsefNotConfigured("Brak INVOICE_KSEF_TOKEN w .env")
    ksef_sync.process_pending(db, factory)
    assert issued.ksef_status == KsefStatus.pending and "TOKEN" in issued.ksef_error


def test_web_send_button_without_token(db, issued, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.setattr(ksef_sync.settings, "ksef_token", "")
    c = TestClient(app)
    c.post("/login", data={"username": "admin", "password": "test-pass"})
    r = c.post(f"/invoices/{issued.id}/ksef/send", follow_redirects=False)
    assert r.status_code in (302, 303)
    page = c.get(f"/invoices/{issued.id}").text
    assert "Wyślij do KSeF" in page


def test_xsd_valid_for_mixed_rates_and_variants(db, company, buyer):
    from datetime import date, timedelta
    from app.models import PaymentMethod
    inv = svc.new_draft(db)
    svc.save_draft(db, inv, buyer=buyer, items=[
        svc.ItemInput("A", D("2.5"), "szt.", D("10.10"), "23"),
        svc.ItemInput("B", D("1"), "kpl", D("99.99"), "8"),
        svc.ItemInput("C", D("3"), "szt.", D("5.00"), "5"),
        svc.ItemInput("D", D("1"), "szt.", D("7.00"), "0"),
        svc.ItemInput("E", D("1"), "szt.", D("8.00"), "zw"),
    ], issue_date=date(2026, 11, 3), sale_date=date(2026, 11, 1), place_of_issue="Radłów",
        payment_method=PaymentMethod.gotowka, payment_due_date=date(2026, 11, 3) + timedelta(days=0),
        split_payment=False, notes="")
    svc.issue(db, inv); db.commit()
    assert fa3.validate(fa3.build_fa3_xml(inv)) == []
