"""Samolot (Google Sheets, tylko odczyt): Logbook, JourneyBook/POT SP-AOX (kopie w vault-new/03-samolot),
CRS i Ubezpieczenie (vault-samolot), status zgodności z POT."""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from . import google
from .dom import num
from .osobiste import DocRow, _get, _table, link_url, parse_date, parse_links

VAULT_ID = "1OKJuov3A4SdlLQ3K-Q7VDmMZQZ7c9PrGfRg6I0sv96Q"  # vault-samolot
LOGBOOK_ID = "1Z2rbyNs2NhdXHNYD6oMsqnlhkoNXmT0bMuaydNW0pIw"
POT_ID = "1MgWcW-teXm359awBfMzWaYR0x20tRVC_Rnmp_ewLuFw"
AOX = "SP-AOX"


def minutes(s: str) -> int:
    m = re.match(r"^\s*(\d+):(\d{2})", s or "")
    return int(m.group(1)) * 60 + int(m.group(2)) if m else 0


def hm(mins: int) -> str:
    return f"{mins // 60}:{mins % 60:02d}"


@dataclass
class Flight:
    n: str
    day: date
    day_raw: str
    model: str
    reg: str
    dep: str
    start: str
    arr: str
    land: str
    block: str
    ldgs: int
    ftype: str
    function: str
    remarks: str

    @property
    def mins(self) -> int:
        return minutes(self.block)


def flights(refresh: bool = False) -> list[Flight]:
    shown, _ = _table("LOGBOOK", refresh, LOGBOOK_ID, last="P6000", links=False)
    out = []
    for s in shown:
        d = parse_date(_get(s, "date"))
        if not d:
            continue
        ldg = _get(s, "ldgs")
        out.append(Flight(_get(s, "no."), d, d.isoformat(), _get(s, "model"), _get(s, "reg"), _get(s, "place"),
                          _get(s, "time"), _get(s, "place2"), _get(s, "time2"), _get(s, "block time"),
                          int(ldg) if ldg.isdigit() else 0, _get(s, "flight type"), _get(s, "pilot function"),
                          _get(s, "remarks")))
    out.sort(key=lambda f: (f.day, int(f.n) if f.n.isdigit() else 0), reverse=True)
    return out


def stats(fl: list[Flight]) -> dict:
    today = date.today()

    def agg(items):
        return {"h": hm(sum(f.mins for f in items)), "flights": len(items), "ldgs": sum(f.ldgs for f in items)}

    def since(days):
        return agg([f for f in fl if f.day >= today - timedelta(days=days)])
    by_reg, by_type, by_year = defaultdict(int), defaultdict(int), defaultdict(int)
    for f in fl:
        by_reg[f.reg or "?"] += f.mins
        by_type[f.ftype or "?"] += f.mins
        by_year[f.day.year] += f.mins
    srt = lambda d, rev=True: [(k, hm(v)) for k, v in sorted(d.items(), key=lambda kv: kv[1] if rev else kv[0], reverse=rev)]
    return {"total": agg(fl), "d30": since(30), "d90": since(90), "d365": since(365),
            "last": fl[0] if fl else None, "last_days": (today - fl[0].day).days if fl else None,
            "aox": hm(by_reg.get(AOX, 0)), "by_reg": srt(by_reg), "by_type": srt(by_type),
            "by_year": [(k, hm(v)) for k, v in sorted(by_year.items(), reverse=True)]}


def journey(refresh: bool = False) -> dict:
    """JourneyBook: wpisy (najnowsze pierwsze), „total Time” z ostatniego wpisu lotu/CRS."""
    shown, _ = _table("JourneyBook", refresh, POT_ID, last="I400", head_first="Column 1", links=False)
    rows = [s for s in shown if _get(s, "column 1")]
    total = next((_get(s, "total time") for s in reversed(rows) if _get(s, "total time")), "")
    rows.reverse()
    cols = list(rows[0].keys()) if rows else []
    return {"columns": cols, "headers": [c[:1].upper() + c[1:] for c in cols], "rows": rows, "total": total, "last_date": _get(rows[0], "column 1") if rows else ""}


AOX_FH_WARN, AOX_DAYS_WARN = 10, 30   # jak w aplikacji vault: ostrzeżenie gdy FH/dni do przeglądu <= tyle
_MAINT_COLS = [("całkowity", "Całkowity nalot"), ("od naprawy", "Od naprawy"), ("przegląd przy", "Przegląd przy"),
               ("fh do przeglądu", "FH do przeglądu"), ("dni do przeglądu", "Dni do przeglądu")]


def _hnorm(s) -> str:
    return re.sub(r"\s+", " ", str(s or "").strip().lower())


def _hours(s: str) -> float | None:
    """„-00:36” → -0,6; „1042.5” → 1042,5; inaczej None."""
    t = str(s or "").strip().replace(",", ".")
    m = re.match(r"^(-?)(\d+):(\d{2})$", t)
    if m:
        v = int(m.group(2)) + int(m.group(3)) / 60
        return -v if m.group(1) else v
    try:
        return float(t)
    except ValueError:
        return None


def _hhmm(v: float) -> str:
    sign, m = ("-" if v < 0 else ""), round(abs(v) * 60)
    return f"{sign}{m // 60:02d}:{m % 60:02d}" if sign else f"{m // 60}:{m % 60:02d}"


def maintenance_table(grid: list[list]) -> dict | None:
    """Tabela „SP-AOX · przeglądy” z arkusza „Zgodność z POT”: nagłówki po nazwach, „***” = puste,
    liczby jako GG:MM, wiersz ostrzegawczy gdy FH <= 10 lub dni <= 30."""
    grid = [[str(c) for c in r] for r in grid]
    h, idx = -1, []
    for r, row in enumerate(grid):
        hn = [_hnorm(c) for c in row]
        f = [next((n for n, c in enumerate(hn) if c.startswith(k)), -1) for k, _ in _MAINT_COLS]
        if all(i >= 0 for i in f):
            h, idx = r, f
            break
    if h < 0:
        return None
    as_of = next((c.strip().replace("/", ".") for c in grid[h][:idx[0]] if re.match(r"^\d{1,2}[/.]\d{1,2}[/.]\d{4}$", c.strip())), "")
    rows = []
    for row in grid[h + 1:]:
        el = next((c.strip() for c in row[1:idx[0]] if c.strip() and c.strip() != "***"), "")
        if not el:
            break
        cells = [(row[i].strip() if i < len(row) else "") for i in idx]
        cells = ["" if c == "***" else c for c in cells]
        fh, days = _hours(cells[3]), _hours(cells[4])
        notes = []
        if fh is not None and fh <= AOX_FH_WARN:
            notes.append(f"{_hhmm(fh)} FH do przeglądu")
        if days is not None and days <= AOX_DAYS_WARN:
            notes.append(f"termin minął {abs(int(days))} dni temu" if days < 0 else f"{int(days)} dni do przeglądu")
        shown = [c if i == 4 or _hours(c) is None or ":" in c else _hhmm(_hours(c)) for i, c in enumerate(cells)]
        rows.append({"element": el, "cells": shown, "warn": bool(notes), "note": ", ".join(notes),
                     "fh_neg": fh is not None and fh < 0, "days_neg": days is not None and days < 0})
    return {"headers": ["Element"] + [t for _, t in _MAINT_COLS], "rows": rows, "as_of": as_of}


def maintenance() -> dict | None:
    return maintenance_table(google.sheet_values(POT_ID, "'Zgodność z POT'!A1:L30"))


PIE_PAL = ["#2f9e8a", "#d99a4e", "#5b8bb0", "#b06fa0", "#7fa96a", "#c4695a", "#8d8ad0"]


def pie(rows: list[tuple[str, str]]) -> dict:
    """Pierścień (stroke-dasharray, pathLength=100) + legenda z udziałem godzin; rows = [(nazwa, 'g:mm')], 5 największych + „Inne”."""
    items = sorted(((k, minutes(v)) for k, v in rows if minutes(v) > 0), key=lambda x: -x[1])
    total = sum(m for _, m in items)
    top = items[:5] + ([("Inne", sum(m for _, m in items[5:]))] if len(items) > 5 else [])
    segs, off = [], 0.0
    for i, (k, m) in enumerate(top):
        pct = m / total * 100 if total else 0
        segs.append({"key": k, "hm": hm(m), "pct": round(pct), "dash": f"{pct:.2f} {100 - pct:.2f}", "off": f"{-off:.2f}",
                     "color": PIE_PAL[i % len(PIE_PAL)]})
        off += pct
    return {"total": hm(total), "segs": segs}


def crs(refresh: bool = False) -> list[dict]:
    shown, forms = _table("CRS", refresh, VAULT_ID)
    out = []
    for s, f in zip(shown, forms):
        if _get(s, "numer"):
            s = dict(s)
            s["_url"] = link_url(_get(f, "plik"))
            s["_links"] = parse_links(_get(f, "plik"))
            out.append(s)
    out.sort(key=lambda r: _get(r, "data wystawienia"), reverse=True)
    return out


def insurance(refresh: bool = False) -> list[DocRow]:
    shown, forms = _table("Ubezpieczenie", refresh, VAULT_ID)
    out = []
    for s, f in zip(shown, forms):
        name = _get(s, "numer polisy")
        if name:
            vr = _get(s, "ważne do", "wazne do")
            out.append(DocRow("", name, parse_date(vr), vr, _get(s, "plik"), link_url(_get(f, "plik")),
                              links=parse_links(_get(f, "plik"))))
    out.sort(key=lambda d: (d.valid_to is None, d.valid_to), reverse=True)
    return out
