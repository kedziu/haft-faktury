"""Giełda (osobny arkusz Google Sheets, tylko odczyt): otwarte, watchlist, zamknięte, obligacje, konta, kursy krypto."""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from . import google
from .dom import num
from .osobiste import _get, _table

SHEET_ID = "1YVfcx87DkbQu17iW3GczCDXclUzTdlCqYip2ek9XObs"
BANKS = {"a": "Alior", "s": "Saxo", "e": "Exante", "x": "?"}

COLS = {
    "otwarte": ["data kupna", "bank", "nazwa", "ticker", "waluta", "cena kupna", "ilość", "cena bieżąca",
                "p/l (waluta pozycji)", "p/l %", "dziś %", "alert low", "alert high", "grupa"],
    "watchlist": ["nazwa", "ticker", "waluta", "cena", "dziś %", "tydz -1", "tydz -2", "tydz -3", "alert low", "alert high"],
    "zamkniete": ["data kupna", "data sprzedaży", "bank", "nazwa", "ticker", "waluta", "cena kupna", "ilość sprzedana",
                  "cena sprzedaży", "p/l (waluta transakcji)", "p/l %", "cena dziś", "zmiana od sprzedaży", "uwagi"],
    "obligacje": ["obligacja", "bank", "data zakupu", "koszt pln", "wycena pln (ręcznie)", "oprocentowanie (rocznie)",
                  "data wykupu", "dni do wykupu", "p/l pln", "p/l %", "odsetki / rok (szac.)"],
}
LABELS = {"p/l (waluta pozycji)": "P/L", "p/l (waluta transakcji)": "P/L", "p/l %": "P/L %", "p/l pln": "P/L PLN",
          "wycena pln (ręcznie)": "wycena PLN", "koszt pln": "koszt PLN", "oprocentowanie (rocznie)": "oproc. roczne",
          "odsetki / rok (szac.)": "odsetki / rok", "zmiana od sprzedaży": "od sprzedaży"}
SIGNED = {"p/l (waluta pozycji)", "p/l (waluta transakcji)", "p/l %", "p/l pln", "dziś %", "zmiana od sprzedaży",
          "tydz -1", "tydz -2", "tydz -3"}


def label(c: str) -> str:
    return LABELS.get(c, c)


def table(kind: str, year: int = 2026, refresh: bool = False) -> list[dict]:
    tab = {"zamkniete": f"zamkniete{year}"}.get(kind, kind)
    shown, _ = _table(tab, refresh, SHEET_ID, last="U1000", links=False)
    key = {"otwarte": "nazwa", "watchlist": "nazwa", "zamkniete": "nazwa", "obligacje": "obligacja"}[kind]
    rows = [s for s in shown if _get(s, key)]
    if kind == "otwarte":
        rows.sort(key=lambda s: _get(s, "data kupna"), reverse=True)
    elif kind == "zamkniete":
        rows.sort(key=lambda s: _get(s, "data sprzedaży", "data kupna"), reverse=True)
    for r in rows:
        r["bank"] = BANKS.get(str(r.get("bank", "")).strip().lower(), r.get("bank", ""))
    return rows


def summary(refresh: bool = False) -> list[dict]:
    """Podsumowanie otwartych pozycji wg waluty: koszt, wartość, P/L."""
    cur = defaultdict(lambda: {"cost": Decimal(0), "value": Decimal(0), "n": 0})
    for s in table("otwarte", refresh=refresh):
        q, p0, p1 = num(_get(s, "ilość")), num(_get(s, "cena kupna")), num(_get(s, "cena bieżąca"))
        if q is None or p0 is None or p1 is None:
            continue
        c = cur[_get(s, "waluta") or "?"]
        c["cost"] += q * p0
        c["value"] += q * p1
        c["n"] += 1
    out = []
    for k, c in sorted(cur.items()):
        pl = c["value"] - c["cost"]
        out.append({"cur": k, "n": c["n"], "cost": c["cost"], "value": c["value"], "pl": pl,
                    "pct": (pl / c["cost"] * 100) if c["cost"] else Decimal(0)})
    return out


def accounts() -> list[dict]:
    """Konta: zainwestowane i wolne środki wg banku i waluty (zakładka alokacja: B bank, C waluta, D, E)."""
    g = google.sheet_values(SHEET_ID, "alokacja!A1:G40")
    banks: dict[str, list] = defaultdict(list)
    for r in g[2:]:
        if len(r) >= 5 and str(r[1]).strip():
            banks[str(r[1]).strip()].append({"cur": str(r[2]).upper(), "invested": r[3], "free": r[4]})
    return [{"bank": b, "rows": rows} for b, rows in banks.items()]


def crypto() -> list[dict]:
    g = google.sheet_values(SHEET_ID, "kursy!A1:C40")
    start = next((i for i, r in enumerate(g) if r and str(r[0]).strip().lower() == "krypto"), None)
    out = []
    if start is not None:
        for r in g[start + 1:]:
            if r and str(r[0]).strip() in ("BTC", "ETH") and len(r) >= 3:
                out.append({"sym": r[0], "usd": r[1], "pln": r[2]})
    return out
