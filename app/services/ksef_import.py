"""Import historii faktur sprzedażowych z KSeF (XML FA(3) → faktury w aplikacji).

Zasady:
  * źródło prawdy to XML z KSeF: dane sprzedawcy/nabywcy zamrożone w fakturze dokładnie jak w XML,
    zapisujemy też sam XML (z niego QR na wydruku) i numer KSeF,
  * faktura o istniejącym numerze KSeF lub numerze faktury jest pomijana — import można powtarzać,
  * obsługujemy zwykłe faktury VAT (RodzajFaktury=VAT); korekty, zaliczkowe i nietypowe stawki
    (np. "np I", "oo") są pomijane z ostrzeżeniem w raporcie, żeby nie zapisać błędnych danych,
  * kwoty sum bierzemy z XML (P_13_x/P_14_x/P_15); jeśli wyliczenie z pozycji się różni, ostrzeżenie,
  * licznik numeracji ustawiany na najwyższy zaimportowany numer w roku.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Iterable

from lxml import etree
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (Contractor, Invoice, InvoiceItem, InvoiceStatus, KsefStatus, NumberSeries, Payment,
                      PaymentMethod)
from .calc import VAT_RATES, line_amounts, money
from .invoices import get_company
from .validators import normalize_nip

NS = {"f": "http://crd.gov.pl/wzor/2025/06/25/13775/"}
NUMBER_RE = re.compile(r"^(?P<prefix>.*?)(?P<seq>\d+)/(?P<year>\d{4})$")
RATE_MAP = {"23": "23", "22": "23", "8": "8", "7": "8", "5": "5", "0 KR": "0", "zw": "zw"}
FORM_MAP = {"1": PaymentMethod.gotowka, "2": PaymentMethod.karta, "6": PaymentMethod.przelew}


class SkipInvoice(Exception):
    pass


@dataclass
class KsefImportReport:
    imported: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)
    new_contractors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    series: dict[int, int] = field(default_factory=dict)
    gross_total: Decimal = Decimal("0")

    def summary(self) -> str:
        lines = [f"Zaimportowano faktur: {len(self.imported)} (brutto {self.gross_total:.2f})",
                 f"Pominięto (już są w aplikacji): {len(self.skipped)}"]
        if self.unsupported:
            lines.append(f"Pominięto (nieobsługiwane): {len(self.unsupported)}: " + "; ".join(self.unsupported))
        if self.new_contractors:
            lines.append(f"Nowi kontrahenci: {len(self.new_contractors)}")
        for y, s in sorted(self.series.items()):
            lines.append(f"Licznik {y}: ostatni numer {s}")
        lines += [f"Uwaga: {w}" for w in self.warnings]
        return "\n".join(lines)


def _t(node, path: str) -> str | None:
    el = node.find(path, NS)
    return el.text.strip() if el is not None and el.text and el.text.strip() else None


def _dec(raw: str | None, default: Decimal | None = None) -> Decimal:
    if raw is None:
        if default is None:
            raise SkipInvoice("brak wymaganej kwoty")
        return default
    return Decimal(raw)


def _party(node) -> dict:
    d = {"name": _t(node, "f:DaneIdentyfikacyjne/f:Nazwa") or "", "nip": _t(node, "f:DaneIdentyfikacyjne/f:NIP") or "",
         "country_code": _t(node, "f:Adres/f:KodKraju") or "PL", "street": "", "postal_code": "", "city": "",
         "email": _t(node, "f:DaneKontaktowe/f:Email") or "", "phone": _t(node, "f:DaneKontaktowe/f:Telefon") or ""}
    l1, l2 = _t(node, "f:Adres/f:AdresL1") or "", _t(node, "f:Adres/f:AdresL2") or ""
    d["street"] = l1
    m = re.match(r"^(\d{2}-\d{3})\s+(.*)$", l2)
    d["postal_code"], d["city"] = (m.group(1), m.group(2)) if m else ("", l2)
    return d


def parse_fa3(xml: bytes) -> dict:
    """Wyciąga z XML FA(3) dane potrzebne do zapisania faktury. SkipInvoice = nieobsługiwana."""
    root = etree.fromstring(xml)
    fa = root.find("f:Fa", NS)
    if fa is None:
        raise SkipInvoice("brak elementu Fa")
    kind = _t(fa, "f:RodzajFaktury") or "VAT"
    if kind != "VAT":
        raise SkipInvoice(f"rodzaj faktury {kind} (obsługujemy tylko VAT)")
    out = {"kind": kind, "number": _t(fa, "f:P_2"), "issue_date": date.fromisoformat(_t(fa, "f:P_1")),
           "currency": _t(fa, "f:KodWaluty") or "PLN", "place": _t(fa, "f:P_1M") or ""}
    sale = _t(fa, "f:P_6")
    out["sale_date"] = date.fromisoformat(sale) if sale else out["issue_date"]
    out["seller"] = _party(root.find("f:Podmiot1", NS))
    out["buyer"] = _party(root.find("f:Podmiot2", NS))
    out["split_payment"] = _t(fa, "f:Adnotacje/f:P_18A") == "1"
    out["gross"] = _dec(_t(fa, "f:P_15"))
    net = vat = Decimal("0")
    for i in ("1", "2", "3"):
        net += _dec(_t(fa, f"f:P_13_{i}"), Decimal("0"))
        vat += _dec(_t(fa, f"f:P_14_{i}"), Decimal("0"))
    for tag in ("P_13_6_1", "P_13_7"):
        net += _dec(_t(fa, f"f:{tag}"), Decimal("0"))
    for tag in ("P_13_4", "P_13_5", "P_13_6_2", "P_13_6_3", "P_13_8", "P_13_9", "P_13_10", "P_13_11"):
        if _t(fa, f"f:{tag}"):
            raise SkipInvoice(f"pole {tag} (sprzedaż poza standardowymi stawkami) nieobsługiwana")
    out["net"], out["vat"] = net, vat
    items = []
    for w in fa.findall("f:FaWiersz", NS):
        rate_raw = _t(w, "f:P_12")
        if rate_raw not in RATE_MAP:
            raise SkipInvoice(f"stawka VAT {rate_raw!r} nieobsługiwana")
        rate = RATE_MAP[rate_raw]
        qty = _dec(_t(w, "f:P_8B"), Decimal("1"))
        price = _t(w, "f:P_9A")
        net_line = _t(w, "f:P_11")
        if price is None and net_line is None:
            raise SkipInvoice("pozycja bez ceny netto (faktura z cenami brutto?)")
        net_v = money(_dec(net_line)) if net_line is not None else money(qty * _dec(price))
        unit_price = _dec(price) if price is not None else (net_v / qty if qty else net_v)
        vat_v = money(net_v * VAT_RATES[rate][0])
        items.append({"position": int(_t(w, "f:NrWierszaFa") or len(items) + 1), "name": _t(w, "f:P_7") or "",
                      "unit": _t(w, "f:P_8A") or "szt.", "quantity": qty, "unit_price": money(unit_price),
                      "rate": rate, "net": net_v, "vat": vat_v})
    if not items:
        raise SkipInvoice("brak pozycji")
    out["items"] = items
    plat = fa.find("f:Platnosc", NS)
    out["paid"] = out["paid_on"] = out["due"] = out["method"] = None
    out["bank_account"] = ""
    if plat is not None:
        out["paid"] = _t(plat, "f:Zaplacono") == "1"
        pd = _t(plat, "f:DataZaplaty")
        out["paid_on"] = date.fromisoformat(pd) if pd else None
        due = _t(plat, "f:TerminPlatnosci/f:Termin")
        out["due"] = date.fromisoformat(due) if due else None
        out["method"] = FORM_MAP.get(_t(plat, "f:FormaPlatnosci") or "", PaymentMethod.przelew)
        out["bank_account"] = _t(plat, "f:RachunekBankowy/f:NrRB") or ""
    notes = [v for d in fa.findall("f:DodatkowyOpis", NS) if (v := _t(d, "f:Wartosc"))]
    out["notes"] = "\n".join(notes)
    return out


def _contractor(db: Session, party: dict, report: KsefImportReport) -> Contractor:
    nip = normalize_nip(party["nip"]) if party["nip"] else None
    c = db.scalar(select(Contractor).where(Contractor.nip == nip)) if nip else db.scalar(
        select(Contractor).where(Contractor.name == party["name"]))
    if c is None:
        c = Contractor(name=party["name"], nip=nip, street=party["street"], postal_code=party["postal_code"],
                       city=party["city"], email=party["email"], phone=party["phone"],
                       country_code=party["country_code"], split_payment=False)
        db.add(c)
        db.flush()
        report.new_contractors.append(c.name)
    return c


def import_xml_invoices(db: Session, source: Iterable[tuple[str, bytes]]) -> KsefImportReport:
    """source: pary (numer KSeF, XML). Nie robi commit."""
    report = KsefImportReport()
    company = get_company(db)
    have_numbers = set(db.scalars(select(Invoice.number).where(Invoice.number.is_not(None))))
    have_ksef = set(db.scalars(select(Invoice.ksef_number).where(Invoice.ksef_number.is_not(None))))
    for ksef_number, xml in source:
        if ksef_number in have_ksef:
            report.skipped.append(ksef_number)
            continue
        try:
            f = parse_fa3(xml)
        except SkipInvoice as e:
            report.unsupported.append(f"{ksef_number}: {e}")
            continue
        number = f["number"]
        if number in have_numbers:
            report.skipped.append(number)
            continue
        m = NUMBER_RE.match(number)
        year, seq = (int(m["year"]), int(m["seq"])) if m else (f["issue_date"].year, None)
        if not m:
            report.warnings.append(f"{number}: numer w innym formacie — licznik nie został zaktualizowany")
        if f["seller"]["nip"] and company.nip and normalize_nip(f["seller"]["nip"]) != normalize_nip(company.nip):
            report.warnings.append(f"{number}: NIP sprzedawcy w XML ({f['seller']['nip']}) ≠ NIP w Ustawieniach")
        seller = {**f["seller"], "bank_account": f["bank_account"] or company.bank_account,
                  "bank_name": company.bank_name, "issuer_name": company.issuer_name, "tagline": company.tagline}
        buyer = _contractor(db, f["buyer"], report)
        inv = Invoice(
            status=InvoiceStatus.issued, kind="VAT", source="ksef", external_ref=ksef_number, vat_method="rate",
            number=number, year=year, seq=seq, issue_date=f["issue_date"], sale_date=f["sale_date"],
            place_of_issue=f["place"], currency=f["currency"], buyer=buyer, seller_snapshot=seller,
            buyer_snapshot={**f["buyer"]}, payment_method=f["method"] or PaymentMethod.przelew,
            payment_due_date=f["due"], split_payment=f["split_payment"], notes=f["notes"],
            ksef_status=KsefStatus.accepted, ksef_number=ksef_number, ksef_xml=xml.decode("utf-8"),
            ksef_xml_sha256=hashlib.sha256(xml).hexdigest(),
            issued_at=datetime.combine(f["issue_date"], datetime.min.time()))
        for it in f["items"]:
            inv.items.append(InvoiceItem(position=it["position"], name=it["name"], unit=it["unit"],
                                         quantity=it["quantity"], unit_price_net=it["unit_price"],
                                         vat_rate=it["rate"], net=it["net"], vat=it["vat"], gross=it["net"] + it["vat"]))
        inv.total_net, inv.total_vat, inv.total_gross = money(f["net"]), money(f["vat"]), money(f["gross"])
        calc_net = sum((i.net for i in inv.items), Decimal("0"))
        if calc_net != inv.total_net:
            report.warnings.append(f"{number}: suma netto z pozycji ({calc_net}) ≠ P_13 z XML ({inv.total_net})")
        if f["paid"]:
            inv.payments.append(Payment(amount=inv.total_gross, paid_on=f["paid_on"] or f["issue_date"],
                                        method=inv.payment_method, note="import z KSeF (pole Zapłacono)"))
        db.add(inv)
        have_numbers.add(number)
        have_ksef.add(ksef_number)
        report.imported.append(number)
        report.gross_total += inv.total_gross
        if seq is not None:
            report.series[year] = max(report.series.get(year, 0), seq)
    for year, max_seq in list(report.series.items()):
        series = db.get(NumberSeries, year) or NumberSeries(year=year, last_seq=0)
        series.last_seq = max(series.last_seq or 0, max_seq)
        db.add(series)
        report.series[year] = series.last_seq
    db.flush()
    return report
