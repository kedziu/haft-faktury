"""Miesięczne obciążenia: ZUS, PIT-28 (ryczałt), VAT.

Źródłem prawdy jest zakładka „Podatki” w arkuszu vault-firma (Google; odczyt z cache jak reszta arkuszy, zapis kwot i statusu z aplikacji — `write_field`/`toggle_paid`):
okres, ZUS (PLN), PIT-28 (PLN), VAT (PLN), status („zapłacone” = opłacone), Plik ZUS / Plik PIT / Plik VAT (link do PDF
potwierdzenia przelewu; dodawany z poczekalni, typ „przelew” — `vault_write.tax_proof_commit`). Kwoty z arkusza są prawdą.
Dla miesięcy bez wpisu liczymy szacunek z faktur:
  * przychód = netto faktur w PLN (waluta × kurs z faktury), w miesiącu wcześniejszej z dat: sprzedaży / wystawienia,
  * PIT ≈ stawka ryczałtu × przychód, zaokrąglone do pełnych zł (bez odliczeń — księgowa może policzyć mniej),
  * VAT = VAT należny z faktur sprzedażowych w PLN w miesiącu daty sprzedaży (bez odliczenia VAT z zakupów),
  * ZUS = domyślna kwota z Ustawień.
ZUS na 2026 liczymy z publicznych parametrów: podstawa 60% prognozowanego wynagrodzenia (9 420 zł → 5 652 zł),
składki społeczne bez chorobowego (emerytalna 19,52%, rentowa 8%, wypadkowa 1,67%, FP 2,45% = 1 788,29 zł)
oraz zdrowotna na ryczałcie wg przychodu narastająco w roku: do 60 tys. zł 498,35, do 300 tys. zł 830,58,
powyżej 1 495,04 zł. Dla innych lat używamy kwoty z Ustawień.
Terminy: ZUS i PIT-28 — 20., VAT (JPK_V7M) — 25. dnia następnego miesiąca (bez przesunięć na dni wolne).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Invoice, InvoiceStatus
from .calc import money
from .gdrive_sync import FIRMA_SHEET
from .invoices import get_company
from . import google
from .dom import _col_letter
from .osobiste import _cache as _ocache, _get, _table, link_url

ZERO = Decimal("0")
TAB = "Podatki"


@dataclass
class SheetTax:
    """Wiersz zakładki Podatki w arkuszu."""
    zus: Decimal | None
    pit: Decimal | None
    vat: Decimal | None
    paid: bool
    note: str = ""
    proofs: dict = field(default_factory=dict)   # rodzaj (zus|pit|vat) → URL PDF potwierdzenia przelewu
    proof_cols: bool = False                     # arkusz ma kolumny „Plik ZUS/PIT/VAT”


def _amount(raw: str) -> Decimal | None:
    """„2 618,87 zł”, „2618.87”, „-1 000,5” → Decimal (znaki walut, spacje i twarde spacje są ignorowane)."""
    t = re.sub(r"[^0-9,.\-]", "", raw or "").replace(",", ".")
    if t.count(".") > 1:
        head, _, tail = t.rpartition(".")
        t = head.replace(".", "") + "." + tail
    try:
        return Decimal(t) if t not in ("", "-", ".") else None
    except ArithmeticError:
        return None


FIELD_COLS = {"zus": ("zus (pln)", "zus"), "pit": ("pit-28 (pln)", "pit-28", "pit"), "vat": ("vat (pln)", "vat"),
              "status": ("status",), "okres": ("okres",)}
STATUS_PAID, STATUS_DUE = "zapłacone", "do zapłaty"


def _locate(period: str) -> tuple[list, int | None, int]:
    """Świeży odczyt zakładki: (wiersze, numer wiersza okresu w arkuszu lub None, pierwszy wolny wiersz)."""
    with google.fresh():
        rows = google.sheet_values(FIRMA_SHEET, f"{TAB}!A1:L2000")
    if not rows:
        raise ValueError("Zakładka Podatki jest pusta")
    col = ord(_col_letter(rows[0], *FIELD_COLS["okres"])) - ord("A")
    found, last = None, 1
    for n, r in enumerate(rows[1:], start=2):
        cell = str(r[col]).strip() if col < len(r) else ""
        if cell:
            last = n
        if cell[:7] == period:
            found = n
    return rows, found, last + 1


def _put(rows: list, row: int, new: bool, period: str, field: str, value) -> None:
    letter = _col_letter(rows[0], *FIELD_COLS[field])
    if new:   # nowy okres: najpierw komórka „Okres” (tekst RRRR-MM), potem reszta
        google.sheet_update(FIRMA_SHEET, f"{TAB}!{_col_letter(rows[0], *FIELD_COLS['okres'])}{row}", [[period]], raw=True)
    google.sheet_update(FIRMA_SHEET, f"{TAB}!{letter}{row}", [[value]], raw=True)
    _ocache.pop((FIRMA_SHEET, TAB), None)
    google.refresh_sheet(FIRMA_SHEET)


def write_field(period: str, field: str, value: Decimal | None) -> None:
    """Zapisuje jedną kwotę (zus|pit|vat) w zakładce Podatki; brak wiersza okresu = nowy wiersz pod ostatnim."""
    if field not in ("zus", "pit", "vat"):
        raise ValueError("Nieznane pole.")
    rows, row, free = _locate(period)
    _put(rows, row or free, row is None, period, field, "" if value is None else float(value))


def toggle_paid(period: str, paid: bool | None = None) -> bool:
    """Przełącza status okresu („zapłacone” ↔ „do zapłaty”); zwraca nowy stan. Wiersz z odczytu na żywo."""
    rows, row, free = _locate(period)
    if row is not None:
        col = ord(_col_letter(rows[0], *FIELD_COLS["status"])) - ord("A")
        cur = str(rows[row - 1][col]).strip().lower() if col < len(rows[row - 1]) else ""
        now_paid = cur.startswith(("zapłac", "zaplac", "opłac", "oplac"))
    else:
        now_paid = False
    new = (not now_paid) if paid is None else paid
    _put(rows, row or free, row is None, period, "status", STATUS_PAID if new else STATUS_DUE)
    return new


def sheet_periods(refresh: bool = False) -> dict[str, SheetTax]:
    """Okresy z zakładki Podatki (kolumny po nagłówkach): okres → kwoty i status. Puste komórki = brak kwoty."""
    shown, forms = _table(TAB, refresh, FIRMA_SHEET)
    cols = bool(shown) and all(PROOF_COLS[k] in shown[0] for k in PROOF_COLS)
    out: dict[str, SheetTax] = {}
    for r, f in zip(shown, forms):
        m = re.match(r"^(\d{4})-(\d{2})", _get(r, "okres"))
        if not m:
            continue
        status = _get(r, "status").lower()
        proofs = {k: link_url(_get(f, h)) for k, h in PROOF_COLS.items() if link_url(_get(f, h))}
        out[f"{m.group(1)}-{m.group(2)}"] = SheetTax(
            _amount(_get(r, "zus (pln)", "zus")), _amount(_get(r, "pit-28 (pln)", "pit-28", "pit")),
            _amount(_get(r, "vat (pln)", "vat")), status.startswith(("zapłac", "zaplac", "opłac", "oplac")),
            proofs=proofs, proof_cols=cols)
    return out


PROOF_COLS = {"zus": "plik zus", "pit": "plik pit", "vat": "plik vat"}
PROOF_FROM = "2026-01"   # od tego okresu brak PDF przy kwocie to ostrzeżenie (jak TAX_PROOF.FROM w Apps Script)


ZUS_BASE_2026 = Decimal("5652.00")
ZUS_RATES_2026 = (Decimal("19.52"), Decimal("8.00"), Decimal("1.67"), Decimal("2.45"))
HEALTH_2026 = ((Decimal("60000"), Decimal("498.35")), (Decimal("300000"), Decimal("830.58")),
               (None, Decimal("1495.04")))


def zus_2026(cum_revenue: Decimal) -> Decimal:
    social = sum((money(ZUS_BASE_2026 * r / 100) for r in ZUS_RATES_2026), ZERO)
    health = next(h for limit, h in HEALTH_2026 if limit is None or cum_revenue <= limit)
    return social + health


def _period(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def _next_month(year: int, month: int) -> tuple[int, int]:
    return (year + 1, 1) if month == 12 else (year, month + 1)


def due_dates(period: str) -> dict[str, date]:
    y, m = int(period[:4]), int(period[5:])
    ny, nm = _next_month(y, m)
    return {"zus": date(ny, nm, 20), "pit": date(ny, nm, 20), "vat": date(ny, nm, 25)}


@dataclass
class Amount:
    value: Decimal | None
    estimated: bool = False


@dataclass
class TaxRow:
    period: str
    revenue: Decimal
    zus: Amount
    pit: Amount
    vat: Amount
    paid: bool
    note: str
    stored: bool
    proofs: dict = field(default_factory=dict)   # rodzaj → URL PDF potwierdzenia przelewu
    proof_required: bool = False                 # okres od PROOF_FROM i arkusz ma kolumny „Plik …”

    def proof_missing(self, kind: str) -> bool:
        """Kwota wpisana w arkuszu (nie szacunek) > 0 i brak PDF potwierdzenia — tylko dla okresów od PROOF_FROM."""
        a = getattr(self, kind)
        return self.proof_required and self.stored and not a.estimated and (a.value or ZERO) > 0 and kind not in self.proofs

    @property
    def proofs_missing(self) -> list[str]:
        return [k for k in ("zus", "pit", "vat") if self.proof_missing(k)]

    @property
    def total(self) -> Decimal:
        return sum((a.value or ZERO for a in (self.zus, self.pit, self.vat)), ZERO)

    @property
    def due(self) -> date:
        return due_dates(self.period)["zus"]

    @property
    def status(self) -> str:
        if self.paid:
            return "paid"
        if self.total <= 0:
            return "none"
        return "overdue" if min(due_dates(self.period).values()) < date.today() else "due"


def _to_pln(value: Decimal, inv: Invoice) -> Decimal:
    return value * inv.fx_rate if inv.currency != "PLN" and inv.fx_rate else value


def sales_by_month(db: Session, year: int) -> tuple[dict[str, Decimal], dict[str, Decimal]]:
    """(przychód netto PLN, VAT należny PLN) per miesiąc dla wystawionych faktur."""
    revenue: dict[str, Decimal] = {}
    vat: dict[str, Decimal] = {}
    for inv in db.scalars(select(Invoice).where(Invoice.status == InvoiceStatus.issued)):
        rev_date = min(inv.sale_date, inv.issue_date)
        if rev_date.year == year:
            p = _period(rev_date)
            revenue[p] = revenue.get(p, ZERO) + _to_pln(inv.total_net, inv)
        if inv.sale_date.year == year and inv.total_vat:
            p = _period(inv.sale_date)
            vat[p] = vat.get(p, ZERO) + _to_pln(inv.total_vat, inv)
    return revenue, vat


def year_rows(db: Session, year: int, today: date | None = None, sheet: dict | None = None) -> list[TaxRow]:
    today = today or date.today()
    company = get_company(db)
    revenue, vat = sales_by_month(db, year)
    stored = sheet if sheet is not None else sheet_periods()
    last_month = today.month if year == today.year else (12 if year < today.year else 0)
    recent = {_period(today), _period(date(today.year - 1, 12, 1) if today.month == 1 else date(today.year, today.month - 1, 1))}
    rate = Decimal(company.pit_rate or 0) / 100
    rows = []
    for m in range(1, last_month + 1):
        p = f"{year}-{m:02d}"
        t = stored.get(p)
        rev = revenue.get(p, ZERO)
        pit_est = (rev * rate).quantize(Decimal("1"), rounding=ROUND_HALF_UP) if rev > 0 else None
        vat_est = money(vat[p]) if vat.get(p) else None
        if year == 2026 and (p in recent or rev > 0):
            zus_est = zus_2026(sum((revenue.get(f"{year}-{k:02d}", ZERO) for k in range(1, m + 1)), ZERO))
        else:
            zus_est = company.zus_monthly if company.zus_monthly and (p in recent or rev > 0) else None
        est = {"zus": zus_est, "pit": pit_est, "vat": vat_est}
        if t is None:
            rows.append(TaxRow(p, rev, Amount(zus_est, True), Amount(pit_est, True), Amount(vat_est, True),
                               False, "", False))
            continue

        def pick(name: str) -> Amount:
            v = getattr(t, name)
            # wpisana kwota jest prawdą; puste pole w niezapłaconym okresie nadal pokazuje szacunek
            return Amount(v) if v is not None or t.paid else Amount(est[name], est[name] is not None)

        rows.append(TaxRow(p, rev, pick("zus"), pick("pit"), pick("vat"), t.paid, t.note, True,
                           proofs=t.proofs, proof_required=t.proof_cols and p >= PROOF_FROM))
    return list(reversed(rows))
