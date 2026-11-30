"""Wysyłka wystawionych faktur do KSeF: kolejka, ponawianie, rozliczanie statusu.

Stany (Invoice.ksef_status):
  none      — nie wysłano (np. faktury z eFakturki sprzed wdrożenia lub gdy auto-wysyłka wyłączona)
  pending   — w kolejce / wysłano, czeka na numer KSeF; błędy przejściowe (sieć, token) zostają tutaj
              z opisem w ksef_error i są ponawiane co RETRY_AFTER
  accepted  — KSeF nadał numer; zapisane: numer, referencja, dokładny XML, UPO
  rejected  — KSeF odrzucił fakturę (błąd trwały); do decyzji człowieka
Przed ponowną wysyłką zawsze sprawdzamy w KSeF, czy faktura o tym numerze już tam nie jest
(np. po utraconej odpowiedzi), żeby nie wygenerować duplikatu.
"""
from __future__ import annotations

import hashlib
import logging
import threading
from datetime import datetime, timedelta
from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..ksef.client import Gateway, KsefNotConfigured, KsefRejected, get_gateway
from ..ksef.fa3 import build_fa3_xml, validate
from ..models import Invoice, InvoiceStatus, KsefStatus
from .invoices import get_company

log = logging.getLogger("invoice.ksef")
RETRY_AFTER = timedelta(minutes=5)
POLL_SECONDS = 60


class KsefError(Exception):
    pass


def ksef_enabled() -> bool:
    return bool(settings.ksef_token)


def queue(db: Session, inv: Invoice) -> None:
    """Wstawia fakturę do kolejki wysyłki. Dozwolone dla wystawionych, jeszcze nieprzyjętych."""
    if inv.status != InvoiceStatus.issued:
        raise KsefError("Do KSeF można wysłać tylko wystawioną fakturę.")
    if not inv.ksef_applicable:
        raise KsefError("Faktury sprzed 2026 roku nie są wysyłane do KSeF.")
    if inv.ksef_status == KsefStatus.accepted or inv.ksef_number:
        raise KsefError("Ta faktura ma już numer KSeF.")
    inv.ksef_status = KsefStatus.pending
    inv.ksef_error = None
    db.flush()


def _accept(inv: Invoice, number: str, reference: str | None = None, upo: str | None = None) -> None:
    inv.ksef_status = KsefStatus.accepted
    inv.ksef_number = number
    inv.ksef_reference = reference or inv.ksef_reference
    if upo:
        inv.ksef_upo = upo
    inv.ksef_error = None


def process_invoice(db: Session, inv: Invoice, gw: Gateway, *, force: bool = False,
                    now: datetime | None = None) -> None:
    if inv.ksef_status != KsefStatus.pending:
        return
    now = now or datetime.now()
    if not force and inv.ksef_sent_at and now - inv.ksef_sent_at < RETRY_AFTER:
        return
    try:
        if inv.ksef_xml is None:
            from .invoices import refresh_seller
            refresh_seller(db, inv)
            xml = build_fa3_xml(inv)
            errors = validate(xml)
            if errors:
                inv.ksef_status = KsefStatus.rejected
                inv.ksef_error = "XML niezgodny ze schematem FA(3): " + "; ".join(errors[:3])
                return
            inv.ksef_xml = xml.decode("utf-8")
            inv.ksef_xml_sha256 = hashlib.sha256(xml).hexdigest()
        if inv.ksef_sent_at is not None:  # wcześniejsza próba — najpierw sprawdź, czy faktura nie jest już w KSeF
            number = gw.find_ksef_number(inv.number, inv.issue_date)
            if number:
                _accept(inv, number)
                return
        inv.ksef_sent_at = now
        db.commit()  # zapamiętaj próbę przed wysyłką
        result = gw.send(inv.ksef_xml.encode("utf-8"))
        _accept(inv, result.ksef_number, result.reference, result.upo)
    except KsefRejected as e:
        inv.ksef_status = KsefStatus.rejected
        inv.ksef_error = str(e)[:2000]
    except KsefNotConfigured as e:
        inv.ksef_error = str(e)
    except Exception as e:  # sieć, uwierzytelnienie, przeciążenie — ponowimy
        log.exception("KSeF: błąd wysyłki %s", inv.number)
        inv.ksef_error = f"{type(e).__name__}: {e}"[:2000]


def process_pending(db: Session, gateway_factory: Callable[[str], Gateway] = get_gateway, *,
                    force: bool = False, invoice_id: int | None = None) -> int:
    """Przetwarza kolejkę. Zwraca liczbę faktur, których dotknięto."""
    stmt = select(Invoice).where(Invoice.status == InvoiceStatus.issued, Invoice.ksef_status == KsefStatus.pending)
    if invoice_id is not None:
        stmt = stmt.where(Invoice.id == invoice_id)
    invoices = list(db.scalars(stmt.order_by(Invoice.year, Invoice.seq)))
    if not invoices:
        return 0
    try:
        gw = gateway_factory(get_company(db).nip)
    except KsefNotConfigured as e:
        for inv in invoices:
            inv.ksef_error = str(e)
        db.commit()
        return 0
    except Exception as e:
        for inv in invoices:
            inv.ksef_error = f"{type(e).__name__}: {e}"[:2000]
        db.commit()
        return 0
    for inv in invoices:
        process_invoice(db, inv, gw, force=force)
        db.commit()
        if inv.ksef_status == KsefStatus.accepted:  # PDF z numerem KSeF i QR → Dysk Google
            from . import gdrive_sync
            threading.Thread(target=gdrive_sync.sync_in_background, args=(inv.id,), daemon=True).start()
    return len(invoices)


_stop = threading.Event()
_thread: threading.Thread | None = None


def _loop():
    from ..db import SessionLocal
    while not _stop.wait(POLL_SECONDS):
        try:
            with SessionLocal() as db:
                process_pending(db)
        except Exception:
            log.exception("KSeF: błąd w pętli tła")


def start_worker() -> None:
    global _thread
    if not ksef_enabled() or _thread is not None:
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="ksef-worker", daemon=True)
    _thread.start()


def stop_worker() -> None:
    global _thread
    _stop.set()
    _thread = None


def send_now_in_background(invoice_id: int) -> None:
    """Natychmiastowa próba po kliknięciu — poza żądaniem HTTP, żeby strona nie wisiała."""
    def run():
        from ..db import SessionLocal
        try:
            with SessionLocal() as db:
                process_pending(db, force=True, invoice_id=invoice_id)
        except Exception:
            log.exception("KSeF: błąd wysyłki w tle")
    threading.Thread(target=run, name=f"ksef-send-{invoice_id}", daemon=True).start()
