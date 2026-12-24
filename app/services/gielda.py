"""Giełda (osobny arkusz Google Sheets, tylko odczyt): otwarte, watchlist, zamknięte, obligacje, konta, kursy krypto."""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date
from decimal import Decimal

from . import google
from .dom import num
from .osobiste import _get, _table

SHEET_ID = "1YVfcx87DkbQu17iW3GczCDXclUzTdlCqYip2ek9XObs"
BANKS = {"a": "Alior", "s": "Saxo", "x": "OKX", "e": "Exante"}   # litera z arkusza → nazwa banku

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

TEXT_COLS = {"data kupna", "data sprzedaży", "bank", "nazwa", "ticker", "waluta", "grupa", "uwagi", "obligacja", "data zakupu", "data wykupu"}   # reszta to liczby


def is_num(c: str) -> bool:
    return c not in TEXT_COLS


def today() -> str:
    return date.today().isoformat()


def label(c: str) -> str:
    return LABELS.get(c, c)


def closed_tabs(refresh: bool = False) -> dict[int, int]:
    """Zakładki zamknieteRRRR: {rok: gid}, od najnowszego."""
    with google.fresh(refresh):
        tabs = google.sheet_tabs(SHEET_ID)
    out = {int(m.group(1)): gid for t, gid in tabs if (m := re.match(r"^zamkniete(\d{4})$", t))}
    return dict(sorted(out.items(), reverse=True))


def table(kind: str, year: int = 0, refresh: bool = False) -> list[dict]:
    tab = {"zamkniete": f"zamkniete{year}"}.get(kind, kind)
    shown, _ = _table(tab, refresh, SHEET_ID, last="U1000", links=False)
    key = {"otwarte": "nazwa", "watchlist": "nazwa", "zamkniete": "nazwa", "obligacje": "obligacja"}[kind]
    for i, s in enumerate(shown):
        s["_row"] = i + 2   # numer wiersza w arkuszu (do zapisu: usuwanie z watchlisty)
    rows = [s for s in shown if _get(s, key)]
    if kind == "otwarte":
        rows.sort(key=lambda s: _get(s, "data kupna"), reverse=True)
    elif kind == "zamkniete":
        rows.sort(key=lambda s: _get(s, "data sprzedaży", "data kupna"), reverse=True)
    for r in rows:   # w tabelach tylko litera banku (a/s/x…); pełna nazwa w dymku (bank_name)
        letter = str(r.get("bank", "")).strip().lower()
        r["bank_name"] = BANKS.get(letter, str(r.get("bank", "")))
        r["bank"] = letter.upper()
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


def _kursy_block(grid: list[list]) -> tuple[dict[str, float], list[dict]]:
    """Zakładka „kursy”: waluty w E (waluta) i F (kurs PLN); pod nimi blok krypto — nagłówek „krypto” w E, potem wiersze
    E ticker, F cena USD, G zmiana 24h (ułamek, formuła GOOGLEFINANCE). Zwraca (kursy walut do PLN, krypto z USD i zmianą)."""
    fx: dict[str, float] = {"PLN": 1.0}
    crypto: list[dict] = []
    in_crypto = False
    for r in grid[1:]:
        r = list(r) + [""] * (7 - len(r))
        e = str(r[4]).strip().upper()
        if e == "KRYPTO":
            in_crypto = True
            continue
        if not e:
            continue
        if in_crypto:
            usd = amt(r[5])
            if re.match(r"^[A-Z]{2,5}$", e) and usd and usd > 0:
                chg = pct_frac(r[6]) if str(r[6]).strip() else None
                crypto.append({"sym": e, "usd_val": usd, "chg": chg})
        else:
            v = amt(r[5])
            if v:
                fx[e] = v
    return fx, crypto


def crypto() -> list[dict]:
    """BTC/ETH z zakładki „kursy”: cena USD i PLN (USD × kurs USD) oraz zmiana 24h z arkusza (formatowane jak w vault)."""
    fx, rows = _kursy_block(google.sheet_values(SHEET_ID, "kursy!A1:G60"))
    out = []
    for c in rows:
        chg = c["chg"]
        out.append({"sym": c["sym"], "usd": money(c["usd_val"]), "pln": mny(c["usd_val"] * fx["USD"]) if fx.get("USD") else "",
                    "chg": chg, "chg_txt": (("+" if chg > 0 else "−" if chg < 0 else "") + f"{abs(chg) * 100:.2f}".replace(".", ",") + "%") if chg is not None else "",
                    "chg_cls": "gain" if (chg or 0) > 0 else "loss" if (chg or 0) < 0 else "muted"})
    return out


# ───────── Podsumowanie jak w aplikacji vault: KPI w PLN, konta z pierścieniami, wyniki wg grup ─────────
BANK_NAMES = {"alior": "Alior", "saxo": "Saxo", "okx": "OKX"}
BANK_ORDER = ["alior", "saxo", "okx"]
CUR_ORDER = ["PLN", "USD", "EUR", "GBP", "CHF"]   # jak STOCK.CUR_ORDER w aplikacji vault
PIE_PAL = ["#2f9e8a", "#d99a4e", "#5b8bb0", "#b06fa0", "#7fa96a", "#c4695a", "#8d8ad0"]


def amt(s) -> float | None:
    """„1 234,56 zł” / „-0,6%” / 12.5 → liczba (procenty NIE są dzielone przez 100)."""
    t = re.sub(r"[^0-9,.\-]", "", str(s if s is not None else "").replace("\xa0", ""))
    t = t.replace(",", ".")
    try:
        return float(t) if t not in ("", "-", ".") else None
    except ValueError:
        return None


def pct_frac(s) -> float | None:
    v = amt(s)
    return None if v is None else v / 100


def money(x: float | None, cur: str = "", sign: bool = False, d: int = 2) -> str:
    if x is None:
        return "—"
    t = f"{x:{'+' if sign else ''},.{d}f}".replace(",", " ").replace(".", ",")
    return f"{t} {cur}".strip()


def mny(x: float | None, cur: str = "", sign: bool = False) -> str:
    """Jak w aplikacji vault: od 1000 bez groszy, poniżej z dwoma miejscami."""
    return money(x, cur, sign, 0 if x is not None and abs(x) >= 1000 else 2)


def pct(x: float | None) -> str:
    return "—" if x is None else f"{x * 100:+.1f}%".replace(".", ",")


def rates(refresh: bool = False) -> dict[str, float]:
    """Kursy do PLN z zakładki „kursy”: waluty E/F; krypto = cena USD (blok „krypto”) × kurs USD."""
    with google.fresh(refresh):
        fx, rows = _kursy_block(google.sheet_values(SHEET_ID, "kursy!A1:G60"))
    if fx.get("USD"):
        for c in rows:
            fx.setdefault(c["sym"], c["usd_val"] * fx["USD"])
    return fx


def _alloc() -> list[dict]:
    out = []
    for r in google.sheet_values(SHEET_ID, "alokacja!A1:G60")[2:]:
        r = list(r) + [""] * (5 - len(r))
        raw = str(r[1]).strip().lower()
        if not raw:
            continue
        bonds = "obligac" in raw
        bank = (re.sub(r"obligac\w*", "", raw).strip() or "obligacje") if bonds else raw
        cur, inv, cash = str(r[2]).strip().upper(), amt(r[3]), amt(r[4])
        if cur and (inv is not None or cash is not None):
            out.append({"bank": bank, "bonds": bonds, "cur": cur, "inv": inv, "cash": cash})
    return out


def banks_view(rt: dict[str, float]) -> list[dict]:
    bk: dict[str, dict] = {}
    for a in _alloc():
        o = bk.setdefault(a["bank"], {"key": a["bank"], "label": BANK_NAMES.get(a["bank"], a["bank"].capitalize()),
                                      "inv": 0.0, "cash": 0.0, "bonds_inv": 0.0, "cur": {}, "missing": []})
        r = rt.get(a["cur"])
        if not r:
            if a["cur"] not in o["missing"]:
                o["missing"].append(a["cur"])
            continue
        inv, cash = a["inv"] or 0.0, a["cash"] or 0.0
        o["inv"] += inv * r
        o["cash"] += cash * r
        if a["bonds"]:
            o["bonds_inv"] += inv * r
            continue
        c = o["cur"].setdefault(a["cur"], {"cur": a["cur"], "inv": 0.0, "cash": 0.0, "inv_cur": 0.0, "cash_cur": 0.0})
        c["inv"] += inv * r
        c["cash"] += cash * r
        c["inv_cur"] += inv
        c["cash_cur"] += cash
    out = []
    for o in sorted(bk.values(), key=lambda x: BANK_ORDER.index(x["key"]) if x["key"] in BANK_ORDER else 99):
        cur = sorted(o["cur"].values(), key=lambda c: -(c["inv"] + c["cash"]))
        cur = [c for c in cur if abs(c["inv_cur"]) > 1e-9 or abs(c["cash_cur"]) > 1e-9]
        tot = sum(c["inv"] + c["cash"] for c in cur)
        segs, off = [], 0.0
        for i, c in enumerate(cur):
            col = PIE_PAL[i % len(PIE_PAL)]
            c["color"], c["share"] = col, round((c["inv"] + c["cash"]) / tot * 100) if tot else 0
            for key, val, op in (("inv", c["inv"], 1), ("cash", c["cash"], .45)):
                p = val / tot * 100 if tot else 0
                if p > 0:
                    segs.append({"color": col, "op": op, "dash": f"{p:.2f} {100 - p:.2f}", "off": f"{-off:.2f}",
                                 "tip": f"{c['cur']}, {'zainwestowane' if key == 'inv' else 'wolne środki'}: {mny(val, 'PLN')}"})
                off += p
            c["inv_txt"], c["cash_txt"] = mny(c["inv_cur"], c["cur"]), mny(c["cash_cur"], c["cur"])
            c["pln_txt"] = mny(c["inv"] + c["cash"], "PLN")
        btot = o["inv"] + o["cash"]
        out.append({**o, "currencies": cur, "segs": segs, "total_txt": mny(btot, "PLN"),
                    "cash_pct": round(max(o["cash"], 0) / btot * 100) if btot > 0 else 0,
                    "tip": ""})
    return out


def open_positions(refresh: bool = False) -> list[dict]:
    out = []
    for s in table("otwarte", refresh=refresh):
        qty, buy, price, pl = (amt(_get(s, k)) for k in ("ilość", "cena kupna", "cena bieżąca", "p/l (waluta pozycji)"))
        out.append({"name": _get(s, "nazwa"), "cur": _get(s, "waluta").upper(), "group": _get(s, "grupa"),
                    "cost": (buy or 0) * (qty or 0) if buy is not None and qty is not None else 0.0,
                    "value": price * qty if price is not None and qty is not None else None,
                    "pl": pl, "day": pct_frac(_get(s, "dziś %"))})
    return out


def groups_view(pos: list[dict]) -> list[dict]:
    order, gm = [], {}
    for p in pos:
        if not p["cur"]:
            continue
        label = p["group"].strip() or "Bez grupy"
        g = gm.get(label.upper())
        if not g:
            g = gm[label.upper()] = {"label": label, "positions": 0, "cur": {}}
            order.append(g)
        c = g["cur"].setdefault(p["cur"], {"cur": p["cur"], "cost": 0.0, "cost_priced": 0.0, "value": 0.0, "pl": 0.0,
                                           "priced": 0, "no_price": 0, "day_pl": 0.0, "day_base": 0.0, "day_n": 0})
        g["positions"] += 1
        c["cost"] += p["cost"]
        if p["value"] is not None and p["pl"] is not None:
            c["cost_priced"] += p["cost"]
            c["value"] += p["value"]
            c["pl"] += p["pl"]
            c["priced"] += 1
            if p["day"] is not None and p["day"] > -1:
                prev = p["value"] / (1 + p["day"])
                c["day_pl"] += p["value"] - prev
                c["day_base"] += prev
                c["day_n"] += 1
        else:
            c["no_price"] += 1
    res = []
    for g in order:
        cs = []
        for k in sorted(g["cur"]):
            c = g["cur"][k]
            c["pl_pct"] = c["pl"] / c["cost_priced"] if c["cost_priced"] else None
            c["day"] = c["day_pl"] if c["day_n"] else None
            c["day_pct"] = c["day_pl"] / c["day_base"] if c["day_n"] and c["day_base"] else None
            cs.append(c)
        res.append({"label": g["label"], "positions": g["positions"], "currencies": cs})
    return res


def portfolio(refresh: bool = False) -> dict:
    rt = rates(refresh)
    banks = banks_view(rt)
    pos = open_positions(refresh)
    groups = groups_view(pos)
    bonds = [b for b in table("obligacje", refresh=refresh) if not re.search("razem", _get(b, "obligacja"), re.I)]
    b_cost = sum(amt(_get(b, "koszt pln")) or 0 for b in bonds)
    b_val = sum(amt(_get(b, "wycena pln (ręcznie)")) or 0 for b in bonds if amt(_get(b, "wycena pln (ręcznie)")) is not None)
    bond = {"count": len(bonds), "cost": b_cost, "value": b_val, "pl": b_val - sum(amt(_get(b, "koszt pln")) or 0 for b in bonds if amt(_get(b, "wycena pln (ręcznie)")) is not None)}
    cash = sum(b["cash"] for b in banks)
    bank_inv = sum(b["inv"] for b in banks)
    bonds_alloc = sum(b["bonds_inv"] for b in banks)
    open_val = day = day_base = 0.0
    has_day = False
    for g in groups:
        for c in g["currencies"]:
            r = rt.get(c["cur"])
            if r:
                open_val += c["value"] * r
                if c["day"] is not None:
                    day += c["day"] * r
                    day_base += c["day_base"] * r
                    has_day = True
    stocks = (bank_inv - bonds_alloc) if banks else open_val
    bonds_pln = bond["value"] if bond["count"] else bonds_alloc
    invested = stocks + bonds_pln
    total = invested + cash
    kpis = []
    if total > 0:
        ip = round(invested / total * 100)
        kpis = [("Portfel razem", mny(total, "PLN"), f"{ip}% zainw. · {100 - ip}% gotówka", ""),
                ("Zainwestowane", mny(invested, "PLN"), f"akcje {mny(stocks, 'PLN')}" + (f" · oblig. {mny(bonds_pln, 'PLN')}" if bonds_pln else ""), ""),
                ("Wolne środki", mny(cash, "PLN"), f"{100 - ip}% portfela", ""),
                ("Dziś (otwarte)", mny(day, "PLN", True) if has_day else "—",
                 (pct(day / day_base) + " od wczoraj") if has_day and day_base else "brak zmiany dziennej",
                 ("gain" if day >= 0 else "loss") if has_day else "")]
    for g in groups:
        for c in g["currencies"]:
            c["pl_txt"] = mny(c["pl"], c["cur"], True) if c["priced"] else "—"
            c["pl_cls"] = ("gain" if c["pl"] >= 0 else "loss") if c["priced"] else "muted"
            c["val_txt"] = mny(c["value"], c["cur"]) if c["priced"] else "—"
            c["cost_txt"] = mny(c["cost"], c["cur"])
            c["plpct_txt"] = pct(c["pl_pct"])
            c["plpct_cls"] = ("gain" if (c["pl_pct"] or 0) >= 0 else "loss")
            c["day_txt"] = mny(c["day"], c["cur"], True) if c["day"] is not None else ""
            c["day_cls"] = ("gain" if (c["day"] or 0) >= 0 else "loss")
            c["daypct_txt"] = pct(c["day_pct"]) if c["day_pct"] is not None else ""
    bond["pl_txt"], bond["pl_cls"] = mny(bond["pl"], "PLN", True), ("gain" if bond["pl"] >= 0 else "loss")
    bond["val_txt"], bond["cost_txt"] = mny(bond["value"], "PLN"), mny(bond["cost"], "PLN")
    return {"kpis": kpis, "banks": banks, "groups": groups, "bond": bond}


# ───────── Otwarte: pozycje zwijane po tickerze (transze) i grupach — jak w aplikacji vault ─────────
def _n(x: float | None, d: int = 2) -> str:
    return "—" if x is None else f"{x:,.{d}f}".replace(",", " ").replace(".", ",").rstrip("0").rstrip(",") if d > 2 else \
        f"{x:,.{d}f}".replace(",", " ").replace(".", ",")


def _sg(v: float | None) -> str:
    return "muted" if v is None else ("gain" if v >= 0 else "loss")


def open_groups(q: str = "", refresh: bool = False) -> list[dict]:
    """[{label, count, items:[{key,name,ticker,cur,lots,...}]}] — kolejność grup i pozycji jak w arkuszu;
    pozycje o tym samym tickerze i walucie scalone w jedną (ilość, średnia cena kupna, P/L), transze do rozwinięcia."""
    shown, _ = _table("otwarte", refresh, SHEET_ID, last="U1000", links=False)
    q = q.strip().lower()
    items: dict[str, dict] = {}
    order: list[str] = []
    for ridx, s in enumerate(shown, start=2):
        ticker = _get(s, "ticker")
        if not ticker:
            continue
        name = _get(s, "nazwa")
        if q and q not in f"{name} {ticker}".lower():
            continue
        cur = _get(s, "waluta").upper()
        qty, buy, price = (amt(_get(s, k)) for k in ("ilość", "cena kupna", "cena bieżąca"))
        pl, plp, day = amt(_get(s, "p/l (waluta pozycji)")), pct_frac(_get(s, "p/l %")), pct_frac(_get(s, "dziś %"))
        cost = buy * qty if buy is not None and qty is not None else 0.0
        lot = {"row": ridx, "date": _get(s, "data kupna"), "bank_code": _get(s, "bank").lower(), "bank": _get(s, "bank").upper(), "bank_name": BANKS.get(_get(s, "bank").lower(), _get(s, "bank")),
               "qty": qty or 0.0, "buy": buy, "pl": pl, "plp": plp,
               "value": price * qty if price is not None and qty is not None else None, "cost": cost}
        key = f"{ticker}|{cur}"
        g = items.get(key)
        if not g:
            g = items[key] = {"key": key, "name": name, "ticker": ticker, "cur": cur, "group": _get(s, "grupa"),
                              "lots": [], "qty": 0.0, "cost": 0.0, "pl": 0.0, "value": 0.0, "cost_p": 0.0, "priced": 0,
                              "price": price, "day": day}
            order.append(key)
        g["lots"].append(lot)
        g["qty"] += lot["qty"]
        g["cost"] += cost
        if not g["group"] and _get(s, "grupa"):
            g["group"] = _get(s, "grupa")
        if pl is not None and lot["value"] is not None:
            g["pl"] += pl
            g["value"] += lot["value"]
            g["cost_p"] += cost
            g["priced"] += 1
    groups: dict[str, dict] = {}
    for k in order:
        g = items[k]
        label = g["group"] or "Bez grupy"
        g["avg_txt"] = _n(g["cost"] / g["qty"]) if g["qty"] else "—"
        g["qty_txt"] = _n(g["qty"], 4)
        g["price_txt"] = _n(g["price"]) if g["price"] is not None else ""
        g["day_txt"], g["day_cls"] = (pct(g["day"]), _sg(g["day"])) if g["day"] is not None else ("—", "muted")
        has = g["priced"] > 0
        plp = g["pl"] / g["cost_p"] if g["cost_p"] else None
        g["pl_txt"], g["pl_cls"] = (money(g["pl"], g["cur"], True), _sg(g["pl"])) if has else ("—", "muted")
        g["plp_txt"], g["plp_cls"] = (pct(plp), _sg(plp)) if plp is not None else ("—", "muted")
        g["val_txt"] = money(g["value"], g["cur"]) if has else "—"
        g["multi"] = len(g["lots"]) > 1
        for l in g["lots"]:
            l["qty_txt"], l["buy_txt"] = _n(l["qty"], 4), _n(l["buy"])
            l["pl_txt"], l["pl_cls"] = (money(l["pl"], g["cur"], True), _sg(l["pl"])) if l["pl"] is not None else ("—", "muted")
            l["plp_txt"], l["plp_cls"] = (pct(l["plp"]), _sg(l["plp"])) if l["plp"] is not None else ("—", "muted")
            l["val_txt"] = money(l["value"], g["cur"]) if l["value"] is not None else "—"
        groups.setdefault(label, {"label": label, "count": 0, "items": []})
        groups[label]["items"].append(g)
        groups[label]["count"] += len(g["lots"])
    return list(groups.values())
