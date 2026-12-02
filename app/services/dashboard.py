"""Pulpit (jak w aplikacji vault): terminy dokumentów, przeglądy SP-AOX, rachunki, Firma, To-Do/To-Buy, Giełda dziś.

Źródła z Google czytamy równolegle; błąd jednego panelu (np. brak arkusza) nie psuje reszty. Firma (podatki, faktury
zakupowe, należności) pochodzi z bazy tej aplikacji. Tylko odczyt.
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal

import requests
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Invoice, InvoiceStatus, PurchaseInvoice
from . import dom, gielda, osobiste, samolot, taxes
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
_CG_IDS = {"BTC": "bitcoin", "ETH": "ethereum"}
_cg_cache: dict = {"t": 0.0, "d": {}}


def coingecko() -> dict[str, dict]:
    """Kurs USD i zmiana 24 h krypto z CoinGecko (to samo źródło co aplikacja vault), cache 5 min; błąd → pusto."""
    if time.time() - _cg_cache["t"] < 300:
        return _cg_cache["d"]
    try:
        r = requests.get("https://api.coingecko.com/api/v3/coins/markets", timeout=4,
                         params={"vs_currency": "usd", "ids": ",".join(_CG_IDS.values()), "price_change_percentage": "24h"})
        r.raise_for_status()
        back = {v: k for k, v in _CG_IDS.items()}
        d = {back[c["id"]]: {"price": c.get("current_price"), "chg24": c.get("price_change_percentage_24h")}
             for c in r.json() if c.get("id") in back}
    except Exception:
        d = _cg_cache["d"]            # zostaw poprzednie wartości, gdy API chwilowo nie odpowiada
    _cg_cache.update(t=time.time(), d=d)
    return d


def crypto_rows() -> list[dict]:
    live = coingecko()
    out = []
    for c in gielda.crypto():
        l = live.get(c["sym"]) or {}
        chg = l.get("chg24")
        price = l.get("price")
        out.append({**c, "usd": (f"{price:,.2f}".replace(",", " ").replace(".", ",") if price is not None else c["usd"]),
                    "chg": pct2(chg / 100) if chg is not None else "", "cls": "gain" if (chg or 0) > 0 else "loss" if (chg or 0) < 0 else "muted"})
    return out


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
    return {"rows": rows, "crypto": crypto_rows(), "gainers": gainers, "losers": losers, "alerts": alerts}


def firma(db: Session) -> dict:
    today = date.today()
    tax_due = []
    for year in {today.year - 1, today.year}:
        for r in taxes.year_rows(db, year):
            if r.stored and not r.paid and r.total > 0 and r.period < f"{today.year:04d}-{today.month:02d}":
                due = r.due
                tax_due.append({"period": r.period, "due": due, "days": (due - today).days, "sum": r.total,
                                "zus": r.zus.value or Decimal(0), "pit": r.pit.value or Decimal(0), "vat": r.vat.value or Decimal(0)})
    tax_due.sort(key=lambda x: x["due"])
    purchases = db.scalars(select(PurchaseInvoice).where(PurchaseInvoice.paid.is_(False))
                           .order_by(PurchaseInvoice.due_date.is_(None), PurchaseInvoice.due_date, PurchaseInvoice.issue_date)).all()
    issued = db.scalars(select(Invoice).where(Invoice.status == InvoiceStatus.issued, Invoice.paid.is_(False))
                        .order_by(Invoice.payment_due_date)).all()
    recv: dict[str, Decimal] = {}
    for i in issued:
        recv[i.currency] = recv.get(i.currency, Decimal(0)) + i.total_net
    return {"tax_due": tax_due, "purchases": purchases, "receivables": sorted(recv.items()),
            "overdue": [i for i in issued if i.payment_status == "overdue"], "unpaid_count": len(issued),
            "today": today}


def build(db: Session) -> dict:
    jobs = {"docs": documents, "aox": samolot.maintenance, "bills": bills, "todo": todo, "stock": stock}
    with ThreadPoolExecutor(max_workers=5) as ex:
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
