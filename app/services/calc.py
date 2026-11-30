"""Wyliczenia kwot. Wszystko na Decimal, zaokrąglenie do groszy ROUND_HALF_UP.

VAT w podsumowaniu liczony jest od sumy netto w danej stawce (tak jak pola P_13_x / P_14_x w FA(3)).
VAT na pozycji jest informacyjny; przy wielu pozycjach suma VAT z pozycji może różnić się o grosze
od podsumowania — to dopuszczalne i wiążące jest podsumowanie per stawka.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")

# kod stawki → (procent, etykieta)
VAT_RATES: dict[str, tuple[Decimal, str]] = {
    "23": (Decimal("0.23"), "23%"),
    "8": (Decimal("0.08"), "8%"),
    "5": (Decimal("0.05"), "5%"),
    "0": (Decimal("0"), "0%"),
    "zw": (Decimal("0"), "zw"),
    "np": (Decimal("0"), "np"),  # poza terytorium kraju (np. usługa dla firmy z UE, odwrotne obciążenie u nabywcy)
}
DEFAULT_VAT = "23"


def money(value) -> Decimal:
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def parse_decimal(raw: str | None, field: str = "wartość") -> Decimal:
    if raw is None or str(raw).strip() == "":
        raise ValueError(f"Brak pola: {field}")
    cleaned = str(raw).strip().replace(" ", "").replace(" ", "").replace(",", ".")
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        raise ValueError(f"Niepoprawna liczba w polu {field}: {raw!r}") from None


@dataclass
class LineAmounts:
    net: Decimal
    vat: Decimal
    gross: Decimal


def line_amounts(quantity: Decimal, unit_price_net: Decimal, vat_rate: str) -> LineAmounts:
    if vat_rate not in VAT_RATES:
        raise ValueError(f"Nieznana stawka VAT: {vat_rate}")
    net = money(quantity * unit_price_net)
    vat = money(net * VAT_RATES[vat_rate][0])
    return LineAmounts(net, vat, net + vat)


@dataclass
class RateSummary:
    rate: str
    label: str
    net: Decimal
    vat: Decimal
    gross: Decimal


def summarize(items, method: str = "rate") -> tuple[list[RateSummary], Decimal, Decimal, Decimal]:
    """items: obiekty z polami net, vat_rate (i vat dla method="line").
    method="rate": VAT od sumy netto w stawce; method="line": suma VAT z pozycji.
    Zwraca (podsumowanie per stawka, netto, vat, brutto)."""
    by_rate: dict[str, Decimal] = {}
    vat_by_rate: dict[str, Decimal] = {}
    for it in items:
        by_rate[it.vat_rate] = by_rate.get(it.vat_rate, Decimal("0")) + it.net
        if method == "line":
            vat_by_rate[it.vat_rate] = vat_by_rate.get(it.vat_rate, Decimal("0")) + it.vat
    rows = []
    for code in VAT_RATES:  # stała kolejność
        if code in by_rate:
            net = money(by_rate[code])
            vat = money(vat_by_rate[code]) if method == "line" else money(net * VAT_RATES[code][0])
            rows.append(RateSummary(code, VAT_RATES[code][1], net, vat, net + vat))
    total_net = sum((r.net for r in rows), Decimal("0"))
    total_vat = sum((r.vat for r in rows), Decimal("0"))
    return rows, total_net, total_vat, total_net + total_vat


def format_pln(value: Decimal | None) -> str:
    """1234.5 → '1 234.50 zł' (kropka dziesiętna jak na obecnych fakturach)."""
    if value is None:
        return ""
    q = money(value)
    sign = "-" if q < 0 else ""
    whole, frac = f"{abs(q):.2f}".split(".")
    groups = []
    while whole:
        groups.insert(0, whole[-3:])
        whole = whole[:-3]
    return f"{sign}{' '.join(groups)}.{frac} zł"


CURRENCY_SUFFIX = {"PLN": "zł"}


def format_money(value: Decimal | None, currency: str = "PLN") -> str:
    """Kwota z walutą: '1 234.50 zł' dla PLN, '12 750.00 EUR' dla pozostałych."""
    if value is None:
        return ""
    text = format_pln(value)
    base = text.removesuffix(" zł")
    return f"{base} {CURRENCY_SUFFIX.get(currency, currency)}"
