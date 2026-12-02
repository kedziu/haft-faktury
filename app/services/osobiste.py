"""Osobiste (vault-osobiste w Google Sheets): Dokumenty i Zdrowie — tylko odczyt, źródło prawdy to Google."""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime

from . import google

SHEET_ID = "13lAg_GuDJ1JihevnGfZyenWDGw8R6Z85zvI9UOEen-M"  # vault-osobiste
TTL = 60  # s — cache odczytu, żeby nie pytać Google przy każdym kliknięciu
_cache: dict[tuple[str, str], tuple[float, tuple]] = {}
_FILE_ID = re.compile(r"/d/([\w-]+)|[?&]id=([\w-]+)")


@dataclass
class DocRow:
    area: str
    name: str
    valid_to: date | None
    valid_raw: str
    file: str
    url: str
    extra: dict = field(default_factory=dict)
    links: list = field(default_factory=list)

    @property
    def days_left(self) -> int | None:
        return (self.valid_to - date.today()).days if self.valid_to else None

    @property
    def level(self) -> str:
        d = self.days_left
        if d is None:
            return ""
        return "gone" if d < 0 else "bad" if d <= 30 else "warn" if d <= 90 else "ok"


@dataclass
class HealthRow:
    day: date | None
    day_raw: str
    category: str
    title: str
    file: str
    url: str
    links: list = field(default_factory=list)


def parse_date(s: str) -> date | None:
    s = (s or "").strip()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            pass
    return None


_LINK = re.compile(r'HYPERLINK\(\s*"([^"]+)"\s*[,;]\s*"([^"]*)"\s*\)', re.I)


def parse_links(formula: str) -> list[tuple[str, str]]:
    """Wszystkie linki (url, nazwa pliku) z komórki z jedną lub kilkoma formułami HYPERLINK."""
    return [(m.group(1), m.group(2)) for m in _LINK.finditer(formula or "")]


def link_url(formula: str) -> str:
    """URL z komórki =HYPERLINK("url";"nazwa") (separator , lub ;)."""
    m = re.search(r'HYPERLINK\(\s*"([^"]+)"', formula or "", re.I)
    return m.group(1) if m else ""


def _table(tab: str, refresh: bool = False, sheet_id: str = SHEET_ID, last: str = "L2000",
           head_first: str | None = None, links: bool = True) -> tuple[list[dict], list[dict]]:
    """(wiersze jako słowniki nagłówek→tekst, to samo dla formuł); kolumny szukane po nagłówkach.
    Nagłówek to wiersz 1 albo (head_first) pierwszy wiersz, którego pierwsza komórka to dana nazwa (np. „Column 1”)."""
    now = time.time()
    key = (sheet_id, tab)
    hit = _cache.get(key)
    if hit and not refresh and now - hit[0] < TTL:
        return hit[1]
    with google.fresh(refresh):
        shown = google.sheet_values(sheet_id, f"{tab}!A1:{last}")
        forms = google.sheet_links(sheet_id, f"{tab}!A1:{last}") if links else shown
    h = 0
    if head_first:
        h = next((i for i, r in enumerate(shown) if r and str(r[0]).strip() == head_first), 0)
    head = [str(x).strip().lower() for x in (shown[h] if shown else [])]

    def to_dicts(rows):
        out = []
        for r in rows[h + 1:]:
            out.append({head[i]: (r[i] if i < len(r) else "") for i in range(len(head)) if head[i]})
        return out
    res = (to_dicts(shown), to_dicts(forms))
    _cache[key] = (now, res)
    return res


def _get(d: dict, *keys: str) -> str:
    for k in keys:
        v = d.get(k)
        if v not in (None, ""):
            return str(v).strip()
    return ""


def documents(refresh: bool = False) -> list[DocRow]:
    shown, forms = _table("Dokumenty", refresh)
    out = []
    for s, f in zip(shown, forms):
        name = _get(s, "dokument")
        if not name:
            continue
        vr = _get(s, "ważne do", "wazne do")
        out.append(DocRow(_get(s, "obszar"), name, parse_date(vr), vr, _get(s, "plik"), link_url(_get(f, "plik")),
                          links=parse_links(_get(f, "plik"))))
    return out


def health(refresh: bool = False) -> list[HealthRow]:
    shown, forms = _table("Zdrowie", refresh)
    out = []
    for s, f in zip(shown, forms):
        title = _get(s, "badanie")
        if not title:
            continue
        dr = _get(s, "data")
        out.append(HealthRow(parse_date(dr), dr, _get(s, "kategoria"), title, _get(s, "plik"), link_url(_get(f, "plik")),
                             links=parse_links(_get(f, "plik"))))
    out.sort(key=lambda h: h.day or date.min)  # konwencja vault: Zdrowie rosnąco po dacie
    return out
