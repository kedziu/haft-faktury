"""Import historii faktur z eFakturki.

Źródło: plik JSON odczytany ze strony efakturka.pl/moje-faktury/faktury-vat
(klucze "pola", "pola_pozycji", "faktury"). Zasady:
  * kwoty pozycji i sumy przepisywane 1:1 (eFakturka sumuje VAT z pozycji → vat_method="line"),
    żeby faktura w aplikacji była identyczna z tą w KSeF,
  * faktura o istniejącym numerze jest pomijana — import można powtarzać,
  * nabywca dopasowany po NIP; brakujący kontrahent jest dodawany, puste e-mail/telefon uzupełniane,
  * kwota "Zapłacono" zapisywana jako wpłata z datą terminu płatności (eFakturka nie podaje daty wpłaty),
  * opcja assume_unmonitored_paid: faktury bez koloru na liście (niemonitorowane w eFakturce) uznawane
    za opłacone — reszta kwoty zapisywana jako wpłata z notatką, że to założenie,
  * licznik numeracji ustawiany na najwyższy zaimportowany numer w roku.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Contractor, Invoice, InvoiceItem, InvoiceStatus, KsefStatus, NumberSeries, Payment, PaymentMethod
from .calc import VAT_RATES, money
from .invoices import get_company, seller_snapshot
from .validators import normalize_nip

NUMBER_RE = re.compile(r"^(?P<prefix>\S+)\s+(?P<seq>\d+)/(?P<year>\d{4})$")


class EfakturkaFormatError(ValueError):
    pass


@dataclass
class EfakturkaReport:
    imported: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    new_contractors: list[str] = field(default_factory=list)
    updated_contractors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    series: dict[int, int] = field(default_factory=dict)
    gross_total: Decimal = Decimal("0")
    paid_total: Decimal = Decimal("0")
    assumed_paid: list[str] = field(default_factory=list)
    assumed_total: Decimal = Decimal("0")

    def summary(self) -> str:
        lines = [f"Zaimportowano faktur: {len(self.imported)} (brutto {self.gross_total:.2f} zł, wpłaty {self.paid_total:.2f} zł)",
                 f"Pominięto (numer już istnieje): {len(self.skipped)}"]
        if self.assumed_paid:
            lines.append(f"Uznane za opłacone (niemonitorowane): {len(self.assumed_paid)} na {self.assumed_total:.2f} zł")
        if self.new_contractors:
            lines.append(f"Nowi kontrahenci: {len(self.new_contractors)}: " + ", ".join(self.new_contractors))
        if self.updated_contractors:
            lines.append(f"Uzupełnieni kontrahenci (e-mail/telefon): {len(self.updated_contractors)}")
        for y, s in sorted(self.series.items()):
            lines.append(f"Licznik {y}: ostatni numer {s}")
        lines += [f"Uwaga: {w}" for w in self.warnings]
        return "\n".join(lines)


def _num(raw: str | None) -> Decimal:
    if not raw:
        return Decimal("0")
    return Decimal(raw.replace(" ", "").replace(" ", "").replace(",", "."))


def _rate(raw: str) -> str:
    code = raw.strip().rstrip("%").strip().lower()
    if code not in VAT_RATES:
        raise EfakturkaFormatError(f"Nieznana stawka VAT: {raw!r}")
    return code


def _payment_method(raw: str) -> PaymentMethod:
    r = raw.lower()
    if r.startswith("przelew"):
        return PaymentMethod.przelew
    if r.startswith("gotów") or r.startswith("gotow"):
        return PaymentMethod.gotowka
    if r.startswith("karta"):
        return PaymentMethod.karta
    raise EfakturkaFormatError(f"Nieznana forma płatności: {raw!r}")


def parse(data: dict) -> list[dict]:
    try:
        fields, item_fields, rows = data["pola"], data["pola_pozycji"], data["faktury"]
    except (KeyError, TypeError):
        raise EfakturkaFormatError("To nie jest plik eksportu z eFakturki (brak kluczy pola/pola_pozycji/faktury).") from None
    out = []
    for row in rows:
        f = dict(zip(fields, row))
        f["pozycje"] = [dict(zip(item_fields, it)) for it in f.get("pozycje", [])]
        out.append(f)
    return out


def _contractor(db: Session, f: dict, report: EfakturkaReport) -> Contractor:
    nip = normalize_nip(f.get("nabywca_nip"))
    c = db.scalar(select(Contractor).where(Contractor.nip == nip).order_by(Contractor.active.desc())) if nip else None
    if c is None and not nip:
        c = db.scalar(select(Contractor).where(Contractor.name == f["nabywca_nazwa"]))
    if c is None:
        c = Contractor(name=f["nabywca_nazwa"], short_name=f.get("nabywca_skrot") or "", nip=nip,
                       street=f.get("nabywca_adres") or "", postal_code=f.get("nabywca_kod") or "",
                       city=f.get("nabywca_miasto") or "", email=f.get("nabywca_email") or "",
                       phone=f.get("nabywca_telefon") or "", split_payment=bool(f.get("dopisek")))
        db.add(c)
        db.flush()
        report.new_contractors.append(c.name)
        return c
    changed = False
    for attr, key in (("email", "nabywca_email"), ("phone", "nabywca_telefon")):
        if not getattr(c, attr) and f.get(key):
            setattr(c, attr, f[key])
            changed = True
    if f.get("dopisek") and not c.split_payment:
        c.split_payment = True  # nabywca dostawał faktury z MPP
        changed = True
    if changed and c.name not in report.updated_contractors:
        report.updated_contractors.append(c.name)
    return c


ASSUMED_NOTE = "import: uznano za opłaconą (w eFakturce niemonitorowana, brak daty wpłaty)"


def import_invoices(db: Session, data: dict, assume_unmonitored_paid: bool = False) -> EfakturkaReport:
    report = EfakturkaReport()
    company = get_company(db)
    if not company.nip:
        raise EfakturkaFormatError("Najpierw uzupełnij dane sprzedawcy w Ustawieniach.")
    seller = seller_snapshot(company)
    existing = set(db.scalars(select(Invoice.number).where(Invoice.number.is_not(None))))

    for f in parse(data):
        number = (f.get("numer") or "").strip()
        m = NUMBER_RE.match(number)
        if not m:
            raise EfakturkaFormatError(f"Niepoprawny numer faktury: {number!r}")
        if number in existing:
            report.skipped.append(number)
            continue
        seq, year = int(m["seq"]), int(m["year"])
        if m["prefix"] != company.invoice_prefix:
            report.warnings.append(f"{number}: prefiks inny niż w Ustawieniach ({company.invoice_prefix})")

        buyer = _contractor(db, f, report)
        issue = date.fromisoformat(f["data_wystawienia"])
        due = date.fromisoformat(f["termin_zaplaty"]) if f.get("termin_zaplaty") else None
        inv = Invoice(
            status=InvoiceStatus.issued, kind="VAT", source="efakturka", external_ref=str(f.get("efakturka_id") or ""),
            vat_method="line", number=number, year=year, seq=seq, issue_date=issue,
            sale_date=date.fromisoformat(f.get("data_sprzedazy") or f["data_wystawienia"]),
            place_of_issue=f.get("miejsce") or "", currency=f.get("waluta") or "PLN",
            buyer=buyer, seller_snapshot=seller,
            buyer_snapshot={"name": f["nabywca_nazwa"], "nip": normalize_nip(f.get("nabywca_nip")),
                            "street": f.get("nabywca_adres") or "", "postal_code": f.get("nabywca_kod") or "",
                            "city": f.get("nabywca_miasto") or "", "country_code": "PL",
                            "email": f.get("nabywca_email") or ""},
            payment_method=_payment_method(f.get("forma_zaplaty") or "przelew"), payment_due_date=due,
            split_payment=bool(f.get("dopisek")), notes=f.get("uwagi") or "",
            ksef_number=f.get("ksef") or None, ksef_status=KsefStatus.accepted if f.get("ksef") else KsefStatus.none,
            issued_at=datetime.combine(issue, datetime.min.time()),
        )
        for pos, it in enumerate(f["pozycje"], start=1):
            if (it.get("rabat") or "0%").strip() not in ("0%", "0", ""):
                report.warnings.append(f"{number} poz. {pos}: rabat {it['rabat']} — zapisano kwoty po rabacie")
            inv.items.append(InvoiceItem(
                position=pos, name=it["nazwa"], unit=it.get("jm") or "szt.", quantity=_num(it["ilosc"]),
                unit_price_net=money(_num(it["cena_netto"])), vat_rate=_rate(it["vat"]),
                net=money(_num(it["wartosc_netto"])), vat=money(_num(it["wartosc_vat"])),
                gross=money(_num(it["wartosc_brutto"])),
            ))
        if not inv.items:
            raise EfakturkaFormatError(f"{number}: brak pozycji")
        inv.total_net = sum((i.net for i in inv.items), Decimal("0"))
        inv.total_vat = sum((i.vat for i in inv.items), Decimal("0"))
        inv.total_gross = inv.total_net + inv.total_vat

        paid, due_amount = money(_num(f.get("zaplacono"))), money(_num(f.get("do_zaplaty")))
        if paid + due_amount != inv.total_gross:
            report.warnings.append(f"{number}: zapłacono + do zapłaty ({paid + due_amount}) ≠ brutto ({inv.total_gross})")
        if paid > 0:
            inv.payments.append(Payment(amount=paid, paid_on=due or issue, method=inv.payment_method,
                                        note="import z eFakturki (data = termin płatności)"))
            report.paid_total += paid
        remaining = inv.total_gross - paid
        if assume_unmonitored_paid and not f.get("kolor") and remaining > 0:
            inv.payments.append(Payment(amount=remaining, paid_on=due or issue, method=inv.payment_method,
                                        note=ASSUMED_NOTE))
            report.assumed_paid.append(number)
            report.assumed_total += remaining
            report.paid_total += remaining

        db.add(inv)
        existing.add(number)
        report.imported.append(number)
        report.gross_total += inv.total_gross
        report.series[year] = max(report.series.get(year, 0), seq)

    for year, max_seq in report.series.items():
        series = db.get(NumberSeries, year) or NumberSeries(year=year, last_seq=0)
        series.last_seq = max(series.last_seq or 0, max_seq)
        db.add(series)
        report.series[year] = series.last_seq
    db.flush()
    return report
