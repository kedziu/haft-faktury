"""Miesięczne obciążenia: ZUS, PIT-28 (ryczałt), VAT.

Kwoty wpisane/zaimportowane (od księgowej) są prawdą. Dla miesięcy bez wpisu liczymy szacunek z faktur:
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

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Invoice, InvoiceStatus, TaxPeriod
from .calc import money
from .invoices import get_company

ZERO = Decimal("0")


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


def year_rows(db: Session, year: int, today: date | None = None) -> list[TaxRow]:
    today = today or date.today()
    company = get_company(db)
    revenue, vat = sales_by_month(db, year)
    stored = {t.period: t for t in db.scalars(select(TaxPeriod).where(TaxPeriod.period.like(f"{year}-%")))}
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

        rows.append(TaxRow(p, rev, pick("zus"), pick("pit"), pick("vat"), t.paid, t.note, True))
    if year < today.year:  # w latach minionych pokazuj tylko miesiące z jakimikolwiek danymi
        rows = [r for r in rows if r.stored or r.revenue or r.total]
    return list(reversed(rows))


def set_field(db: Session, period: str, field: str, value) -> TaxPeriod:
    """Zapisuje jedną kwotę (zus|pit|vat); pozostałe pola okresu zostają bez zmian."""
    if field not in ("zus", "pit", "vat"):
        raise ValueError("Nieznane pole.")
    t = db.scalar(select(TaxPeriod).where(TaxPeriod.period == period))
    if t is None:
        t = TaxPeriod(period=period)
        db.add(t)
    setattr(t, field, value)
    db.flush()
    return t


def save_period(db: Session, period: str, *, zus, pit, vat, paid: bool, note: str = "") -> TaxPeriod:
    t = db.scalar(select(TaxPeriod).where(TaxPeriod.period == period))
    if t is None:
        t = TaxPeriod(period=period)
        db.add(t)
    t.zus, t.pit, t.vat, t.paid, t.note = zus, pit, vat, paid, note
    db.flush()
    return t
