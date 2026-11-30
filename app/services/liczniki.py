"""Liczniki (zakładka „Liczniki” w vault-dom, tylko odczyt): kafelki i wykresy SVG — port z aplikacji vault.

Wykresy pokazują wartości NA DOBĘ, bo okresy faktur mają różną długość.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from html import escape

from .dom import meters, num
from .osobiste import _get, parse_date

MON = ["sty", "lut", "mar", "kwi", "maj", "cze", "lip", "sie", "wrz", "paź", "lis", "gru"]


@dataclass
class Row:
    medium: str
    obiekt: str
    od: date | None
    do: date | None
    value: float | None   # None = brak danych, 0 = zużycie zerowe
    unit: str
    out: float | None
    after: float | None
    invoice: str
    note: str

    @property
    def days(self) -> int:
        return max((self.do - self.od).days + 1, 1) if self.od and self.do else 0


def _f(s: str) -> float | None:
    if s is None or str(s).strip() == "":
        return None
    n = num(s)
    return float(n) if n is not None else None


def parse(refresh: bool = False) -> list[Row]:
    rows = []
    for s in meters(refresh):
        rows.append(Row(_get(s, "medium").strip(), _get(s, "obiekt").strip(), parse_date(_get(s, "okres od")),
                        parse_date(_get(s, "okres do")), _f(_get(s, "zużycie")), _get(s, "jednostka").strip(),
                        _f(_get(s, "oddane do sieci (kwh)")), _f(_get(s, "magazyn po (kwh)")), _get(s, "faktura").strip(), _get(s, "uwagi").strip()))
    return rows


def nf(x: float, d: int = 1) -> str:
    """Liczba po polsku: spacja tysięcy, przecinek dziesiętny."""
    r = round(x, d)
    s = f"{r:,.{d}f}".replace(",", " ").replace(".", ",")
    if "," in s:
        s = s.rstrip("0").rstrip(",")
    return s


def nice(v: float) -> float:
    if not v > 0:
        return 1.0
    e = 10 ** math.floor(math.log10(v))
    f = v / e
    return (1 if f <= 1 else 2 if f <= 2 else 5 if f <= 5 else 10) * e


def short(d: date) -> str:
    return f"{d.day} {MON[d.month - 1]}"


def _grid(W, H, L, R, T, B, mx, dec) -> str:
    g = ""
    for k in range(5):
        v = mx * k / 4
        y = T + (H - T - B) * (1 - v / mx)
        g += f'<line x1="{L}" x2="{W - R}" y1="{y:.1f}" y2="{y:.1f}" class="lc-g"/><text x="{L - 6}" y="{y + 3.5:.1f}" class="lc-t" text-anchor="end">{nf(v, dec)}</text>'
    return g


def bars_svg(title: str, series: list[str], items: list[dict], unit: str, tot_unit: str) -> str:
    """items: {from, to (date), days, vals[], totals[], invoice}"""
    if not items:
        return '<div class="empty">Brak danych.</div>'
    W, H, L, R, T, B = 640, 230, 46, 8, 16, 30
    ns, n = len(series), len(items)
    vals = [v for it in items for v in it["vals"] if v is not None]
    mx = nice(max(vals + [0.0001]))
    dec = 2 if mx < 5 else 1 if mx < 20 else 0
    slot = (W - L - R) / n
    bw = min(28, slot * 0.8 / ns)
    s = _grid(W, H, L, R, T, B, mx, dec)
    for i, it in enumerate(items):
        cx = L + slot * (i + .5)
        tip = f"{short(it['from'])} – {short(it['to'])} ({it['days']} dni)"
        for k, v in enumerate(it["vals"]):
            if v is not None:
                tip += f"\n{series[k]}: {nf(it['totals'][k], 1)} {tot_unit} · {nf(v, 2)} {unit}"
        if it["invoice"]:
            tip += f"\n{it['invoice']}"
        s += f"<g><title>{escape(tip)}</title>"
        for k, v in enumerate(it["vals"]):
            if v is None:
                continue
            x = cx - bw * ns / 2 + bw * k
            h = max((H - T - B) * v / mx, 1 if v > 0 else 0)
            y = T + (H - T - B) * (1 - v / mx)
            s += f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw - 1:.1f}" height="{h:.1f}" rx="2" class="lc-s{k}"/>'
            if ns == 1 and n <= 14:
                s += f'<text x="{x + (bw - 1) / 2:.1f}" y="{y - 4:.1f}" class="lc-v" text-anchor="middle">{nf(v, dec)}</text>'
        s += (f'<text x="{cx:.1f}" y="{H - 12}" class="lc-t" text-anchor="middle">{MON[it["to"].month - 1]}</text>'
              f'<text x="{cx:.1f}" y="{H - 1}" class="lc-t lc-y" text-anchor="middle">{str(it["to"].year)[2:]}</text></g>')
    out = f'<svg viewBox="0 0 {W} {H}" class="lc-svg" role="img" aria-label="{escape(title)}">{s}</svg>'
    if ns > 1:
        out += '<div class="lc-leg">' + "".join(f'<span><i class="lc-s{k}"></i>{escape(x)}</span>' for k, x in enumerate(series)) + "</div>"
    return out


def storage_svg(points: list[tuple[date, float]]) -> str:
    if len(points) < 2:
        return '<div class="empty">Brak danych o magazynie energii.</div>'
    W, H, L, R, T, B = 960, 250, 50, 16, 18, 30
    t0, t1 = points[0][0].toordinal(), points[-1][0].toordinal()
    span = (t1 - t0) or 1
    mx = nice(max(v for _, v in points))
    x = lambda d: L + (W - L - R) * (d.toordinal() - t0) / span  # noqa: E731
    y = lambda v: T + (H - T - B) * (1 - v / mx)  # noqa: E731
    s = _grid(W, H, L, R, T, B, mx, 0)
    d = date.fromordinal(t0)
    m = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    while m.toordinal() <= t1:
        s += f'<text x="{x(m):.1f}" y="{H - 8}" class="lc-t" text-anchor="middle">{MON[m.month - 1]}</text>'
        m = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    line = " ".join(("L" if i else "M") + f"{x(d):.1f} {y(v):.1f}" for i, (d, v) in enumerate(points))
    s += f'<path d="{line} L{x(points[-1][0]):.1f} {y(0):.1f} L{x(points[0][0]):.1f} {y(0):.1f} Z" class="lc-area"/><path d="{line}" class="lc-line"/>'
    for i, (d, v) in enumerate(points):
        s += f'<g><title>{d.strftime("%d.%m.%Y")}\n{nf(v, 0)} kWh</title><circle cx="{x(d):.1f}" cy="{y(v):.1f}" r="4" class="lc-dot"/></g>'
        if i == len(points) - 1:
            s += f'<text x="{x(d) - 8:.1f}" y="{y(v) - 10:.1f}" class="lc-v" text-anchor="end">{nf(v, 0)} kWh</text>'
    return f'<svg viewBox="0 0 {W} {H}" class="lc-svg" role="img" aria-label="Stan magazynu energii">{s}</svg>'


def stats(rows: list[Row]) -> dict:
    def med(m, o=None):
        r = [x for x in rows if x.medium.lower() == m.lower() and (not o or x.obiekt.lower() == o.lower())]
        return sorted(r, key=lambda x: x.od or date.min)

    def with_val(a):
        return [x for x in a if x.value is not None and x.od and x.do]

    def total(a, k="value"):
        return sum(getattr(x, k) or 0 for x in a)

    def avg_month(a):
        d = sum(x.days for x in a)
        return total(a) / d * 30.4 if d else 0

    prad = med("Prąd", "Kaszubska 25")
    prad_v = with_val(prad)
    stored = [x for x in prad if x.after is not None and x.do]
    gdy, woda, gaz = with_val(med("Prąd", "Wielkokacka 4/73")), with_val(med("Woda")), with_val(med("Gaz"))
    out_rows = [x for x in prad_v if x.out is not None]
    last = stored[-1] if stored else None
    prev = stored[-2] if len(stored) > 1 else None

    def tile(label, value, sub):
        return {"label": label, "value": value, "sub": sub}

    tiles = [
        tile("Magazyn energii", f"{nf(last.after, 0)} kWh" if last else "—",
             (f"po rozliczeniu do {last.do.isoformat()}" + (f" · {'+' if last.after - prev.after >= 0 else ''}{nf(last.after - prev.after, 0)} kWh w okresie" if prev else "")) if last else "brak danych"),
        tile("Oddane do sieci", f"{nf(total(out_rows, 'out'), 0)} kWh" if out_rows else "—",
             f"od {out_rows[0].od.isoformat()} · Kaszubska 25" if out_rows else "brak danych"),
        tile("Pobór z sieci · Kaszubska", f"{nf(total(prad_v), 0)} kWh" if prad_v else "—",
             f"średnio {nf(avg_month(prad_v), 0)} kWh / mies." if prad_v else "brak danych"),
        tile("Prąd · Gdynia", f"{nf(total(gdy), 0)} kWh" if gdy else "—", f"średnio {nf(avg_month(gdy), 0)} kWh / mies." if gdy else "brak danych"),
        tile("Woda", f"{nf(total(woda), 0)} m³" if woda else "—", f"średnio {nf(avg_month(woda), 1)} m³ / mies." if woda else "brak danych"),
        tile("Gaz", f"{nf(total(gaz), 0)} m³" if gaz else "—", f"od {gaz[0].od.isoformat()}" if gaz else "brak danych"),
    ]

    def item(r, vals, totals, mul=1):
        return {"from": r.od, "to": r.do, "days": r.days, "vals": [None if v is None else round(v * mul, 3) for v in vals],
                "totals": totals, "invoice": r.invoice}

    def per_day(r, v=None):
        v = r.value if v is None else v
        return None if v is None else v / r.days

    charts = [
        {"title": "Prąd · Kaszubska 25 (kWh na dobę)", "svg": bars_svg("Prąd · Kaszubska 25", ["Pobór", "Oddane do sieci"],
            [item(r, [per_day(r), per_day(r, r.out)], [r.value, r.out]) for r in prad_v], "kWh/dobę", "kWh")},
        {"title": "Prąd · Wielkokacka 4/73 (kWh na dobę)", "svg": bars_svg("Prąd · Wielkokacka 4/73", ["Pobór"],
            [item(r, [per_day(r)], [r.value]) for r in gdy], "kWh/dobę", "kWh")},
        {"title": "Woda · Kaszubska 25 (litry na dobę)", "svg": bars_svg("Woda · Kaszubska 25", ["Zużycie"],
            [item(r, [per_day(r)], [r.value], 1000) for r in woda], "l/dobę", "m³")},
        {"title": "Gaz · Kaszubska 25 (m³ na dobę)", "svg": bars_svg("Gaz · Kaszubska 25", ["Zużycie"],
            [item(r, [per_day(r)], [r.value]) for r in gaz], "m³/dobę", "m³")},
    ]
    return {"tiles": tiles, "storage": storage_svg([(x.do, x.after) for x in stored]), "charts": charts}
