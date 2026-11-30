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
    return {"rows": rows, "total": total, "last_date": _get(rows[0], "column 1") if rows else ""}


def maintenance() -> list[list[str]]:
    """„Zgodność z POT” — surowa siatka (bez pustych wierszy i kolumn z *** ), tylko do podglądu."""
    g = google.sheet_values(POT_ID, "'Zgodność z POT'!A1:H20")
    return [[(c if c not in ("***",) else "") for c in r] for r in g if any(str(c).strip() for c in r)]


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
