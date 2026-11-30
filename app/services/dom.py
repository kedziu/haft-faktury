"""Dom (vault-dom w Google Sheets, tylko odczyt): Rachunki, Liczniki, Umowy i polisy, Auto, To-Do, To-Buy."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from .osobiste import DocRow, _get, _table, link_url, parse_date, parse_links

SHEET_ID = "1VTjEkj5hRNc_rn6B7opvae1oYmdkMWiT3lz9AhhUrfM"  # vault-dom
PRIORITIES = {"low": "low", "niski": "low", "normal": "normal", "normalny": "normal", "high": "high", "wysoki": "high"}
PRIO_ORDER = {"high": 0, "normal": 1, "low": 2}


def num(s: str) -> Decimal | None:
    try:
        return Decimal(str(s).replace(" ", "").replace(" ", "").replace(",", "."))
    except InvalidOperation:
        return None


@dataclass
class Bill:
    prop: str
    vendor: str
    day: date | None
    day_raw: str
    number: str
    amount: str
    paid: bool
    status: str
    file: str
    url: str
    links: list = None

    @property
    def value(self) -> Decimal:
        return num(self.amount) or Decimal("0")


@dataclass
class ListItem:
    n: str
    text: str
    details: str
    done: date | None
    done_raw: str
    priority: str  # low | normal | high

    @property
    def active(self) -> bool:
        return self.done is None


def bills(refresh: bool = False) -> list[Bill]:
    shown, forms = _table("Rachunki", refresh, SHEET_ID)
    out = []
    for s, f in zip(shown, forms):
        vendor = _get(s, "kontrahent")
        if not vendor:
            continue
        st = _get(s, "opłacone", "oplacone")
        dr = _get(s, "data wystawienia")
        out.append(Bill(_get(s, "nieruchomość", "nieruchomosc"), vendor, parse_date(dr), dr, _get(s, "numer faktury"),
                        _get(s, "kwota"), st.upper().startswith("OPŁ") or st.upper().startswith("OPL"), st,
                        _get(s, "plik"), link_url(_get(f, "plik")), parse_links(_get(f, "plik"))))
    out.sort(key=lambda b: b.day or date.min, reverse=True)
    return out


def docs(tab: str, refresh: bool = False) -> list[DocRow]:
    """Umowy i polisy (Obiekt) oraz Auto (bez kolumny obiektu)."""
    shown, forms = _table(tab, refresh, SHEET_ID)
    out = []
    for s, f in zip(shown, forms):
        name = _get(s, "dokument")
        if not name:
            continue
        vr = _get(s, "ważne do", "wazne do")
        out.append(DocRow(_get(s, "obiekt"), name, parse_date(vr), vr, _get(s, "plik"), link_url(_get(f, "plik")),
                          links=parse_links(_get(f, "plik"))))
    out.sort(key=lambda d: (d.valid_to is None, d.valid_to))
    return out


def lists(tab: str, refresh: bool = False) -> list[ListItem]:
    """To-Do / To-Buy: w kolumnie compleated data = zrobione, low/normal/high = aktywne z priorytetem."""
    shown, _ = _table(tab, refresh, SHEET_ID)
    out = []
    for s in shown:
        text = _get(s, "task", "item")
        if not text:
            continue
        c = _get(s, "compleated", "completed", "done", "zrobione")
        d = parse_date(c)
        prio = PRIORITIES.get(c.lower(), "normal")
        out.append(ListItem(_get(s, "#"), text, _get(s, "details"), d, c if d else "", prio))
    out.sort(key=lambda i: (not i.active, PRIO_ORDER[i.priority] if i.active else 0, i.done and -i.done.toordinal() or 0))
    return out


def meters(refresh: bool = False) -> list[dict]:
    shown, _ = _table("Liczniki", refresh, SHEET_ID)
    rows = [s for s in shown if _get(s, "medium")]
    rows.sort(key=lambda s: _get(s, "okres do"), reverse=True)
    return rows
