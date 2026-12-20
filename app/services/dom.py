"""Dom (vault-dom w Google Sheets): Rachunki, Liczniki, Umowy i polisy, Auto, To-Do, To-Buy.

Zapis: „Opłacone” w Rachunkach oraz To-Do / To-Buy (dodanie, „Zrobione”, „Przywróć”) — jak w aplikacji vault."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from datetime import date as _date

from . import google
from .osobiste import DocRow, _cache, _get, _table, link_url, parse_date, parse_links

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
    row: int = 0   # numer wiersza w arkuszu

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
    row: int = 0   # numer wiersza w arkuszu

    @property
    def active(self) -> bool:
        return self.done is None and not self.done_raw


def bills(refresh: bool = False) -> list[Bill]:
    shown, forms = _table("Rachunki", refresh, SHEET_ID)
    out = []
    for i, (s, f) in enumerate(zip(shown, forms), start=2):
        vendor = _get(s, "kontrahent")
        if not vendor:
            continue
        st = _get(s, "opłacone", "oplacone")
        dr = _get(s, "data wystawienia")
        out.append(Bill(_get(s, "nieruchomość", "nieruchomosc"), vendor, parse_date(dr), dr, _get(s, "numer faktury"),
                        _get(s, "kwota"), st.upper().startswith("OPŁ") or st.upper().startswith("OPL"), st,
                        _get(s, "plik"), link_url(_get(f, "plik")), parse_links(_get(f, "plik")), i))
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
    """To-Do / To-Buy: w kolumnie compleated low/normal/high (lub pusta) = aktywne z priorytetem, każdy inny
    tekst (data, „x”, „ok”…) = zrobione — jak `todoParse_` w Apps Script."""
    shown, _ = _table(tab, refresh, SHEET_ID)
    out = []
    for i, s in enumerate(shown, start=2):
        text = _get(s, "task", "item")
        if not text:
            continue
        c = _get(s, "compleated", "completed", "done", "zrobione")
        d = parse_date(c)
        prio = PRIORITIES.get(c.lower())
        out.append(ListItem(_get(s, "#"), text, _get(s, "details"), d, "" if prio else c, prio or "normal", i))
    out.sort(key=lambda i: (not i.active, PRIO_ORDER[i.priority] if i.active else 0, i.done and -i.done.toordinal() or 0))
    return out


def meters(refresh: bool = False) -> list[dict]:
    shown, _ = _table("Liczniki", refresh, SHEET_ID)
    rows = [s for s in shown if _get(s, "medium")]
    rows.sort(key=lambda s: _get(s, "okres do"), reverse=True)
    return rows


def _col_letter(header: list, *names: str) -> str:
    for i, h in enumerate(header):
        if str(h).strip().lower() in names:
            return chr(ord("A") + i)
    raise ValueError("Nie znaleziono kolumny " + "/".join(names))


def _norm(x: str) -> str:
    return " ".join(str(x or "").split()).lower()


def _write_cell(tab: str, row: int, names: tuple, check: tuple[str, str, str], value: str) -> None:
    """Wpisuje wartość w kolumnie `names` wiersza `row` — po sprawdzeniu świeżym odczytem, że w tym wierszu nadal
    stoi ta sama pozycja (check = (kolumna1, kolumna2, oczekiwana wartość)); arkusz mógł się przesunąć."""
    with google.fresh():   # zapis tylko po świeżym odczycie
        rows = google.sheet_values(SHEET_ID, f"{tab}!A1:L2000")
    if row < 2 or row > len(rows):
        raise ValueError("Wiersz poza zakresem — odśwież pulpit")
    head = [str(h).strip().lower() for h in rows[0]]
    cur = {head[i]: (rows[row - 1][i] if i < len(rows[row - 1]) else "") for i in range(len(head)) if head[i]}
    if _norm(_get(cur, check[0], check[1])) != _norm(check[2]):
        raise ValueError("Wiersz się zmienił w arkuszu — odśwież pulpit")
    col = _col_letter(rows[0], *names)
    google.sheet_update(SHEET_ID, f"{tab}!{col}{row}", [[value]], raw=False)
    _cache.pop((SHEET_ID, tab), None)
    google.refresh_sheet(SHEET_ID)   # następny widok od razu pokazuje zmianę


def mark_paid(row: int, number: str) -> None:
    """Rachunki: „Opłacone” = OPŁACONE (tak samo jak w aplikacji vault)."""
    _write_cell("Rachunki", row, ("opłacone", "oplacone"), ("numer faktury", "numer faktury", number), "OPŁACONE")


def list_done(tab: str, row: int, text: str) -> None:
    """To-Do / To-Buy: dzisiejsza data w kolumnie compleated (pozycja znika z aktywnych)."""
    if tab not in ("To-Do", "To-Buy"):
        raise ValueError("Nieznana lista")
    _write_cell(tab, row, ("compleated", "completed", "done", "zrobione"), ("task", "item", text),
                _date.today().isoformat())


def list_undo(tab: str, row: int, text: str) -> None:
    """To-Do / To-Buy: „Przywróć” czyści datę w compleated (pozycja wraca do aktywnych z priorytetem normal)."""
    if tab not in ("To-Do", "To-Buy"):
        raise ValueError("Nieznana lista")
    _write_cell(tab, row, ("compleated", "completed", "done", "zrobione"), ("task", "item", text), "")


def list_add(tab: str, text: str, details: str = "", prio: str = "normal") -> dict:
    """To-Do / To-Buy: nowa pozycja w pierwszym wolnym wierszu (jak todoAddApi). Aktywny duplikat to błąd."""
    from . import poczekalnia as pcz
    typ = {"To-Do": "to-do", "To-Buy": "to-buy"}.get(tab)
    if not typ:
        raise ValueError("Nieznana lista")
    v, errors = pcz.todo_values({"text": text, "details": details, "prio": prio})
    if errors:
        raise ValueError(" ".join(errors))
    if any(_norm(i.text) == _norm(v["text"]) for i in lists(tab, refresh=True) if i.active):
        raise ValueError(f"„{v['text']}” już jest na liście {tab}.")
    return pcz.add_to_list(typ, v)
