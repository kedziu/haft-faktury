"""Faktury zakupowe: pobieranie z KSeF (rola nabywcy) i zapis w bazie.

Źródło prawdy to XML FA(3) — zapisujemy go w całości, a wygodne pola (kwoty, sprzedawca, pozycje)
wyciągamy do kolumn. Parser jest tolerancyjny: nie odrzuca korekt ani nietypowych stawek,
bo przy zakupach liczy się, żeby faktura trafiła do rejestru, a nie żeby dało się ją wystawić.
"""
from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal

from lxml import etree
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import PurchaseInvoice
from .calc import money
from .ksef_import import NS, _t

KSEF_START = date(2026, 2, 1)  # obowiązkowy KSeF — wcześniejszych faktur zwykle tam nie ma
_P13 = re.compile(r"\{[^}]*\}P_13_\d+(_\d+)?$")
_P14 = re.compile(r"\{[^}]*\}P_14_[1-5]$")


def parse_purchase(xml: bytes) -> dict:
    root = etree.fromstring(xml)
    fa = root.find("f:Fa", NS)
    if fa is None:
        raise ValueError("brak elementu Fa")
    seller = root.find("f:Podmiot1", NS)
    net = sum((Decimal(e.text) for e in fa if _P13.match(e.tag) and e.text), Decimal("0"))
    vat = sum((Decimal(e.text) for e in fa if _P14.match(e.tag) and e.text), Decimal("0"))
    gross = Decimal(_t(fa, "f:P_15") or "0")
    sale = _t(fa, "f:P_6")
    items = []
    for w in fa.findall("f:FaWiersz", NS):
        items.append({
            "name": _t(w, "f:P_7") or "", "unit": _t(w, "f:P_8A") or "", "qty": _t(w, "f:P_8B") or "",
            "price": _t(w, "f:P_9A") or _t(w, "f:P_9B") or "", "net": _t(w, "f:P_11") or _t(w, "f:P_11A") or "",
            "rate": _t(w, "f:P_12") or ""})
    l1, l2 = _t(seller, "f:Adres/f:AdresL1") or "", _t(seller, "f:Adres/f:AdresL2") or ""
    plat = fa.find("f:Platnosc", NS)
    due = _t(plat, "f:TerminPlatnosci/f:Termin") if plat is not None else None
    paid_flag = plat is not None and _t(plat, "f:Zaplacono") == "1"
    notes = [v for d in fa.findall("f:DodatkowyOpis", NS) if (v := _t(d, "f:Wartosc"))]
    return {
        "number": _t(fa, "f:P_2") or "", "kind": _t(fa, "f:RodzajFaktury") or "VAT",
        "issue_date": date.fromisoformat(_t(fa, "f:P_1")), "sale_date": date.fromisoformat(sale) if sale else None,
        "due_date": date.fromisoformat(due) if due else None, "currency": _t(fa, "f:KodWaluty") or "PLN",
        "seller_name": _t(seller, "f:DaneIdentyfikacyjne/f:Nazwa") or "",
        "seller_nip": _t(seller, "f:DaneIdentyfikacyjne/f:NIP") or _t(seller, "f:DaneIdentyfikacyjne/f:NrVatUE") or "",
        "seller_country": _t(seller, "f:Adres/f:KodKraju") or "PL",
        "seller_address": ", ".join(x for x in (l1, l2) if x),
        "total_net": money(net), "total_vat": money(vat), "total_gross": money(gross),
        "split_payment": _t(fa, "f:Adnotacje/f:P_18A") == "1",
        "bank_account": (_t(plat, "f:RachunekBankowy/f:NrRB") if plat is not None else "") or "",
        "notes": "\n".join(notes), "items_json": json.dumps(items, ensure_ascii=False), "paid": paid_flag,
    }


@dataclass
class PurchaseReport:
    imported: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    stopped: str = ""

    def summary(self) -> str:
        out = f"Zaimportowano faktur zakupowych: {len(self.imported)}"
        if self.imported:
            out += " (" + "; ".join(self.imported) + ")"
        if self.errors:
            out += f". Błędy: {len(self.errors)}: " + "; ".join(self.errors[:3])
        if self.stopped:
            out += ". " + self.stopped
        return out


def sync_purchases(db: Session, gw, date_from: date | None = None, date_to: date | None = None) -> PurchaseReport:
    """Pobiera faktury, w których firma jest nabywcą. Znane numery KSeF nie są pobierane ponownie."""
    report = PurchaseReport()
    known = set(db.scalars(select(PurchaseInvoice.ksef_number)))
    date_from = date_from or KSEF_START
    date_to = date_to or date.today()

    def _wait(msg: str) -> None:
        report.stopped = msg

    for ksef_number, xml in gw.iter_invoices("buyer", date_from, date_to, on_wait=_wait, known=known):
        try:
            data = parse_purchase(xml)
        except Exception as e:  # noqa: BLE001 — jedna zła faktura nie zatrzymuje reszty
            report.errors.append(f"{ksef_number}: {e}")
            continue
        db.add(PurchaseInvoice(ksef_number=ksef_number, ksef_xml=xml.decode("utf-8"), **data))
        db.commit()
        known.add(ksef_number)
        report.imported.append(f"{data['number'] or ksef_number} ({data['seller_name']})")
    return report


# --- synchronizacja w tle (przycisk w aplikacji) ---------------------------------------------

_state: dict = {"running": False, "message": "", "finished_at": None}
_lock = threading.Lock()


def sync_status() -> dict:
    return dict(_state)


def start_background_sync(nip: str) -> bool:
    """Uruchamia pobieranie w wątku; False, gdy już trwa."""
    with _lock:
        if _state["running"]:
            return False
        _state.update(running=True, message="Pobieranie z KSeF…", finished_at=None)

    def work() -> None:
        from ..db import SessionLocal
        from ..ksef.client import get_gateway
        try:
            with SessionLocal() as db:
                report = sync_purchases(db, get_gateway(nip))
            _state["message"] = report.summary()
        except Exception as e:  # noqa: BLE001
            _state["message"] = f"Błąd pobierania z KSeF: {e}"[:500]
        finally:
            _state.update(running=False, finished_at=datetime.now())

    threading.Thread(target=work, daemon=True).start()
    return True
