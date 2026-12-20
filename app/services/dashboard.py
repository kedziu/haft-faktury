"""Pulpit (jak w aplikacji vault): do zatwierdzenia (poczekalnia), terminy dokumentów, przeglądy SP-AOX, rachunki, Firma, To-Do/To-Buy, Giełda dziś.

Źródła z Google czytamy równolegle; błąd jednego panelu (np. brak arkusza) nie psuje reszty. Firma (podatki, faktury
zakupowe, należności) pochodzi z bazy tej aplikacji. Zapis tylko po kliknięciu (opłacone, zrobione, zatwierdzenie z poczekalni).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Invoice, InvoiceStatus, PurchaseInvoice
from . import dom, gielda, osobiste, poczekalnia, samolot, taxes
from .gielda import amt, money, pct_frac

WARN_DAYS, URGENT_DAYS, OLD_DAYS = 90, 30, 90


def _sg(v: float) -> str:
    return "+" if v > 0 else "−" if v < 0 else ""


def pc(v: float | None) -> str:
    """Jak `pc` w aplikacji vault: znak, do 2 miejsc po przecinku (bez zer na końcu)."""
    if v is None:
        return ""
    t = f"{abs(v) * 100:.2f}".rstrip("0").rstrip(".").replace(".", ",")
    return f"{_sg(v)}{t}%"


def pct2(v: float | None) -> str:
    return "" if v is None else f"{_sg(v)}{abs(v) * 100:.2f}%".replace(".", ",")


def nf(v: float) -> str:
    """Jak `nf`: od 1000 bez groszy, poniżej do 2 miejsc."""
    t = f"{abs(v):,.0f}" if abs(v) >= 1000 else f"{abs(v):.2f}".rstrip("0").rstrip(".")
    return ("−" if v < 0 else "") + t.replace(",", " ").replace(".", ",")
ALERT_PCT = 0.03   # „blisko alertu”: cena bliżej niż 3% od alert low/high


def _level(d: int) -> str:
    # jak chipsy w tabelach: po terminie szary (old), do 30 dni czerwony (expired), do 90 żółty (soon)
    return "old" if d < 0 else "expired" if d <= URGENT_DAYS else "soon"


def days_txt(d: int) -> str:
    return f"po terminie {-d} dni" if d < 0 else "dziś" if d == 0 else f"za {d} dni"


def documents() -> dict:
    items = []
    srcs = [(lambda: osobiste.documents(), lambda r: (r.area or "osobiste").capitalize()),
            (lambda: dom.docs("Umowy i polisy"), lambda r: "Umowy i polisy" + (f" · {r.area}" if r.area else "")),
            (lambda: dom.docs("Auto"), lambda r: "Auto"),
            (lambda: samolot.insurance(), lambda r: "Samolot · Ubezpieczenie")]
    for get, label in srcs:
        try:
            rows = get()
        except Exception:   # brak jednej zakładki nie psuje całości
            continue
        for r in rows:
            if r.valid_to:
                items.append({"name": r.name, "label": label(r), "date": r.valid_to, "days": r.days_left, "links": r.links,
                              "url": r.url})
    soon = sorted((i for i in items if -OLD_DAYS <= i["days"] <= WARN_DAYS), key=lambda i: i["days"])
    old = sorted((i for i in items if i["days"] < -OLD_DAYS), key=lambda i: -i["days"])
    for i in soon + old:
        i["level"], i["txt"] = ("old" if i in old else _level(i["days"])), days_txt(i["days"])
    return {"soon": soon, "old": old}


def bills() -> dict:
    rows = [b for b in dom.bills() if not b.paid]
    rows.sort(key=lambda b: b.day or date.max)
    return {"rows": rows, "total": money(sum(float(b.value) for b in rows), "zł")}


def todo() -> list[dict]:
    out = []
    for tab, label, key in (("To-Do", "☑ To-Do", "todo"), ("To-Buy", "🛒 To-Buy", "tobuy")):
        items = [i for i in dom.lists(tab) if i.active]
        out.append({"key": key, "label": label, "items": items})
    return out


def stock() -> dict:
    cur: dict[str, dict] = {}
    for p in gielda.open_positions():
        if p["cur"] and p["value"] is not None and p["day"] is not None and p["day"] > -1:
            prev = p["value"] / (1 + p["day"])
            c = cur.setdefault(p["cur"], {"cur": p["cur"], "day": 0.0, "base": 0.0})
            c["day"] += p["value"] - prev
            c["base"] += prev
    rows = []
    for k in sorted(cur, key=lambda k: gielda.CUR_ORDER.index(k) if k in gielda.CUR_ORDER else 99):
        c = cur[k]
        rows.append({"cur": k, "day": money(c["day"], k, True), "pct": pct2(c["day"] / c["base"]) if c["base"] else "",
                     "cls": "gain" if c["day"] >= 0 else "loss"})
    watch = []
    for s in gielda.table("watchlist"):
        price, day = amt(s.get("cena")), pct_frac(s.get("dziś %"))
        watch.append({"name": s.get("nazwa") or s.get("ticker", ""), "ticker": s.get("ticker", ""), "price": price, "day": day,
                      "low": amt(s.get("alert low")), "high": amt(s.get("alert high"))})
    with_day = [w for w in watch if w["day"] is not None]
    fmt = lambda w: {**w, "txt": pc(w["day"]), "cls": "gain" if w["day"] >= 0 else "loss"}  # noqa: E731
    gainers = [fmt(w) for w in sorted((w for w in with_day if w["day"] > 0), key=lambda w: -w["day"])[:5]]
    losers = [fmt(w) for w in sorted((w for w in with_day if w["day"] < 0), key=lambda w: w["day"])[:5]]
    alerts = []
    for w in watch:
        p = w["price"]
        if not p or p <= 0:
            continue
        near = []
        if w["low"] is not None:
            near.append(("low", w["low"], p <= w["low"], abs(p - w["low"]) / p))
        if w["high"] is not None:
            near.append(("high", w["high"], p >= w["high"], abs(p - w["high"]) / p))
        near = sorted((a for a in near if a[2] or a[3] < ALERT_PCT), key=lambda a: a[3])[:1]
        for kind, level, crossed, dist in near:
            alerts.append({"name": w["name"], "ticker": w["ticker"], "kind": kind, "level": nf(level),
                           "crossed": crossed, "dist": dist, "txt": "przekroczony" if crossed else pc(dist).lstrip("+−") + " od ceny"})
    alerts.sort(key=lambda a: a["dist"])
    return {"rows": rows, "crypto": gielda.crypto(), "gainers": gainers, "losers": losers, "alerts": alerts}


def firma(db: Session, today: date | None = None, sheet: dict | None = None) -> dict:
    """Podatki do zapłaty: okresy z wierszem w zakładce Podatki bez statusu „zapłacone”, z kwotą > 0. Bieżący miesiąc
    wchodzi, gdy kwoty są już wpisane w arkuszu (same szacunki aplikacji nie są jeszcze zobowiązaniem)."""
    today = today or date.today()
    cur = f"{today.year:04d}-{today.month:02d}"
    sheet = sheet if sheet is not None else taxes.sheet_periods()
    tax_due = []
    for year in {today.year - 1, today.year}:
        for r in taxes.year_rows(db, year, today=today, sheet=sheet):
            amounts = (r.zus, r.pit, r.vat)
            current_ok = r.period == cur and not any(a.estimated for a in amounts)
            if r.stored and not r.paid and r.total > 0 and (r.period < cur or current_ok):
                dd = taxes.due_dates(r.period)
                tax_due.append({"period": r.period, "due": dd["zus"], "due_vat": dd["vat"], "days": (dd["zus"] - today).days,
                                "sum": r.total, "estimated": any(a.estimated for a in amounts),
                                "zus": r.zus.value or Decimal(0), "pit": r.pit.value or Decimal(0), "vat": r.vat.value or Decimal(0)})
    tax_due.sort(key=lambda x: x["due"])
    purchases = db.scalars(select(PurchaseInvoice).where(PurchaseInvoice.paid.is_(False))
                           .order_by(PurchaseInvoice.due_date.is_(None), PurchaseInvoice.due_date, PurchaseInvoice.issue_date)).all()
    issued = db.scalars(select(Invoice).where(Invoice.status == InvoiceStatus.issued, Invoice.paid.is_(False))
                        .order_by(Invoice.payment_due_date)).all()
    recv: dict[str, Decimal] = {}
    for i in issued:
        recv[i.currency] = recv.get(i.currency, Decimal(0)) + i.total_net
    return {"tax_due": tax_due, "tax_total": sum((x["sum"] for x in tax_due), Decimal(0)), "purchases": purchases, "receivables": sorted(recv.items()),
            "overdue": [i for i in issued if i.payment_status == "overdue"], "unpaid_count": len(issued),
            "today": today}


def build(db: Session) -> dict:
    jobs = {"docs": documents, "aox": samolot.maintenance, "bills": bills, "todo": todo, "stock": stock, "pcz": poczekalnia.scan}
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {k: ex.submit(fn) for k, fn in jobs.items()}
        res = {}
        for k, f in futs.items():
            try:
                res[k] = f.result()
            except Exception as e:   # jeden panel z błędem nie psuje pulpitu
                res[k] = None
                res.setdefault("errors", {})[k] = str(e)
    try:
        res["firma"] = firma(db)
    except Exception as e:
        res["firma"] = None
        res.setdefault("errors", {})["firma"] = str(e)
    return res
