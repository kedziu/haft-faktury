"""Przeglądy obszarów (Dom, Firma, Osobiste) — port `domApi`, `firmaOverviewApi`, `osobisteApi` z aplikacji vault.

Kafelki {label, value, sub, level} i listy {title, href, items: [{text, sub, right, level, links}]}. Tylko odczyt;
brak jednej zakładki nie psuje przeglądu (pusta lista zamiast błędu). Progi jak w Apps Script (CFG).
"""
from __future__ import annotations

from datetime import date

from . import vault_write as vw

URGENT_DAYS, WARN_DAYS, EXPIRED_RECENT_DAYS = 30, 90, 90


def _rows(tab: str) -> list[dict]:
    try:
        return vw.read_table(tab, fresh=False).rows
    except Exception:   # noqa: BLE001 — jak safe_ w Apps Script
        return []


def level(d: int) -> str:
    return "expired" if d < 0 else "urgent" if d <= URGENT_DAYS else "soon" if d <= WARN_DAYS else "ok"


def days(today: str, iso: str) -> int:
    return (date.fromisoformat(str(iso)[:10]) - date.fromisoformat(today)).days


def money(x) -> str:
    """1234.5 → „1 234,50”."""
    try:
        v = round(float(x or 0) + 0.0, 2)
    except (TypeError, ValueError):
        v = 0.0
    s = f"{abs(v):,.2f}".replace(",", " ").replace(".", ",")
    return ("-" if v < 0 else "") + s


def pln(x) -> str:
    return money(x) + " zł"


def _num(x) -> float:
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def _links(r: dict) -> list[tuple[str, str]]:
    return [(l["url"], "plik." + (l["label"].split() or ["pdf"])[0].lower()) for l in r.get("links", [])]   # makro files bierze rozszerzenie z nazwy


def _is_date(x) -> bool:
    try:
        date.fromisoformat(str(x)[:10])
        return len(str(x)) >= 10
    except ValueError:
        return False


def tax_due(okres: str) -> str:
    """Termin ZUS/PIT za okres RRRR-MM: 20. dnia następnego miesiąca."""
    y, m = int(okres[:4]), int(okres[5:7]) + 1
    if m > 12:
        y, m = y + 1, 1
    return f"{y}-{m:02d}-20"


def tax_unpaid(v: dict, ym: str) -> bool:
    """Do zapłaty: status inny niż „zapłacone” (pusty też), kwota > 0, okres nie późniejszy niż bieżący miesiąc."""
    okres, st = str(v.get("okres") or ""), str(v.get("status") or "").strip().lower()
    if len(okres) < 7 or okres[:7] > ym:
        return False
    if st.startswith(("zapłac", "zaplac", "opłac", "oplac")):
        return False
    return _num(v.get("zus")) + _num(v.get("pit")) + _num(v.get("vat")) > 0


def dom(today: str | None = None) -> dict:
    today = today or date.today().isoformat()
    bills = [r for r in _rows("Rachunki") if r["v"].get("kontrahent") and str(r["v"].get("oplacone")).strip().lower() == "do zapłaty"]
    bills_sum = round(sum(_num(r["v"].get("kwota")) for r in bills), 2)
    terms = [{"text": r["v"]["dokument"], "sub": r["v"].get("obiekt", ""), "date": r["v"]["wazneDo"], "links": _links(r)}
             for r in _rows("Umowy i polisy") if r["v"].get("dokument") and _is_date(r["v"].get("wazneDo"))]
    terms += [{"text": r["v"]["dokument"], "sub": "auto", "date": r["v"]["wazneDo"], "links": _links(r)}
              for r in _rows("Auto") if r["v"].get("dokument") and _is_date(r["v"].get("wazneDo"))]
    for t in terms:
        t["d"] = days(today, t["date"])
    terms.sort(key=lambda t: t["d"])
    nxt = next((t for t in terms if t["d"] >= 0), None)
    try:
        from .dom import lists
        todo = sum(1 for i in lists("To-Do") if i.active)
    except Exception:   # noqa: BLE001
        todo = None
    return {"title": "Dom", "today": today, "tiles": [
        {"label": "Rachunki do zapłaty", "value": str(len(bills)), "sub": pln(bills_sum) if bills else "wszystko opłacone",
         "level": "urgent" if bills else "ok"},
        {"label": "Najbliższy termin", "value": nxt["date"] if nxt else "—", "sub": f"{nxt['text']} · {nxt['d']} dni" if nxt else "brak",
         "level": level(nxt["d"]) if nxt else "ok"},
        {"label": "Zadania do zrobienia", "value": "—" if todo is None else str(todo), "sub": "lista To-Do", "level": ""},
    ], "lists": [
        {"title": "Rachunki do zapłaty", "href": "/dom?tab=rachunki", "items": [
            {"text": f"{r['v']['kontrahent']} · {r['v'].get('nieruchomosc', '')}", "sub": "",
             "right": f"{pln(r['v'].get('kwota'))} · {r['v'].get('data', '')}", "level": "urgent", "links": _links(r)} for r in bills[:8]]},
        {"title": "Terminy — umowy, polisy, auto", "href": "/dom?tab=umowy", "items": [
            {"text": t["text"], "sub": t["sub"], "right": f"{t['date']} ({t['d']} dni)", "level": level(t["d"]), "links": t["links"]}
            for t in terms if t["d"] >= -EXPIRED_RECENT_DAYS][:8]},
    ]}


def firma(today: str | None = None) -> dict:
    today = today or date.today().isoformat()
    year, ym = today[:4], today[:7]
    inv, cost = _rows("Faktury"), _rows("Faktury kosztowe")
    try:
        tax_tbl = vw.read_table("Podatki", fresh=False)
    except Exception:   # noqa: BLE001
        tax_tbl = None
    tax = tax_tbl.rows if tax_tbl else []
    proof_miss = list(reversed(vw.proof_missing(tax_tbl, ym))) if tax_tbl else []   # zapłacone bez PDF przelewu, najnowsze pierwsze
    certs = [r for r in _rows("Dokumenty") if str(r["v"].get("obszar") or "").strip().lower() == "firma"]
    dk = lambda r: str(r["v"].get("dataWyst") or r["v"].get("okres") or "")  # noqa: E731
    this_year = lambda rows: [r for r in rows if dk(r)[:4] == year and dk(r)[:7] <= ym]  # noqa: E731

    def by_cur(rows, key):
        o: dict = {}
        for r in this_year(rows):
            if r["v"].get("waluta") and r["v"].get(key) not in ("", None):
                o[r["v"]["waluta"]] = round(o.get(r["v"]["waluta"], 0) + _num(r["v"][key]), 2)
        return " + ".join(f"{money(v)} {c}" for c, v in o.items()) or "—"
    unpaid = sorted(({"v": r["v"], "links": _links(r), "due": tax_due(r["v"]["okres"])} for r in tax if tax_unpaid(r["v"], ym)),
                    key=lambda x: x["due"])
    for x in unpaid:
        x["d"] = days(today, x["due"])
        x["sum"] = round(_num(x["v"].get("zus")) + _num(x["v"].get("pit")) + _num(x["v"].get("vat")), 2)
    cw = sorted(({"r": r, "d": days(today, r["v"]["wazneDo"])} for r in certs if r["v"].get("nazwa") and _is_date(r["v"].get("wazneDo"))),
                key=lambda x: x["d"])
    nc = next((x for x in cw if x["d"] >= 0), None)
    inv_sorted = sorted(inv, key=dk, reverse=True)
    return {"title": "Firma", "today": today, "tiles": [
        {"label": f"Przychód {year}", "value": by_cur(inv, "przychod"), "sub": f"{len(this_year(inv))} faktur", "level": ""},
        {"label": "Podatki do zapłaty", "value": str(len(unpaid)),
         "sub": f"{pln(sum(x['sum'] for x in unpaid))} · termin {unpaid[0]['due']}" if unpaid else "wszystko zapłacone",
         "level": level(unpaid[0]["d"]) if unpaid else "ok"},
        {"label": f"Koszty {year}", "value": by_cur(cost, "kwota"), "sub": f"{len(this_year(cost))} faktur", "level": ""},
        {"label": "Najbliższy certyfikat", "value": nc["r"]["v"]["wazneDo"] if nc else "—",
         "sub": f"{nc['r']['v']['nazwa']} · {nc['d']} dni" if nc else "brak", "level": level(nc["d"]) if nc else "ok"},
    ], "lists": [
        {"title": "Podatki do zapłaty", "href": "/taxes", "items": [
            {"text": f"Podatki za {x['v']['okres']} · {pln(x['sum'])}",
             "sub": f"ZUS {money(x['v'].get('zus'))} · PIT-28 {money(x['v'].get('pit'))} · VAT {money(x['v'].get('vat'))}",
             "right": f"termin {x['due']} ({x['d']} dni)", "level": level(x["d"]), "links": x["links"]} for x in unpaid[:6]]},
    ] + ([
        {"title": "Brak potwierdzeń przelewu", "href": "/taxes", "items": [
            {"text": f"Podatki za {x['okres']}", "sub": "brak PDF: " + ", ".join(x["labels"]), "right": "dodaj przez poczekalnię",
             "level": "soon", "links": []} for x in proof_miss[:8]]},
    ] if proof_miss else []) + [
        {"title": "Ostatnie faktury", "href": "/", "items": [
            {"text": f"{r['v'].get('kontrahent', '')} · {dk(r)}", "sub": f"FV {r['v']['numer']}" if r["v"].get("numer") else "",
             "right": f"{money(r['v'].get('przychod'))} {r['v'].get('waluta', '')}", "level": "", "links": _links(r)} for r in inv_sorted[:6]]},
        {"title": "Certyfikaty — terminy", "href": "/firma/uprawnienia", "items": [
            {"text": x["r"]["v"]["nazwa"], "sub": "", "right": f"{x['r']['v']['wazneDo']} ({x['d']} dni)", "level": level(x["d"]),
             "links": _links(x["r"])} for x in cw if x["d"] >= -EXPIRED_RECENT_DAYS][:8]},
    ]}


def osobiste(today: str | None = None) -> dict:
    today = today or date.today().isoformat()
    year = today[:4]
    zdr = [r for r in _rows("Zdrowie") if r["v"].get("data")]
    doc = [r for r in _rows("Dokumenty") if r["v"].get("nazwa")]
    latest = sorted(zdr, key=lambda r: str(r["v"]["data"]), reverse=True)
    wd = sorted(({"r": r, "d": days(today, r["v"]["wazneDo"])} for r in doc if _is_date(r["v"].get("wazneDo"))), key=lambda x: x["d"])
    valid = [x for x in wd if x["d"] >= 0]
    soon = valid[0] if valid else None
    return {"title": "Osobiste", "today": today, "tiles": [
        {"label": "Ostatnie badanie", "value": latest[0]["v"]["data"] if latest else "—", "sub": latest[0]["v"].get("badanie", "") if latest else "", "level": ""},
        {"label": f"Badania w {year}", "value": str(sum(1 for r in zdr if str(r["v"]["data"])[:4] == year)), "sub": f"wszystkich: {len(zdr)}", "level": ""},
        {"label": "Najbliższy termin dokumentu", "value": soon["r"]["v"]["wazneDo"] if soon else "—",
         "sub": f"{soon['r']['v']['nazwa']} · {soon['d']} dni" if soon else "brak", "level": level(soon["d"]) if soon else "ok"},
        {"label": "Dokumenty ważne", "value": f"{len(valid)} / {len(doc)}", "sub": "osobiste", "level": ""},
    ], "lists": [
        {"title": "Ostatnie badania", "href": "/osobiste?tab=zdrowie", "items": [
            {"text": r["v"].get("badanie", ""), "sub": r["v"].get("kategoria", ""), "right": r["v"]["data"], "level": "", "links": _links(r)}
            for r in latest[:6]]},
        {"title": "Dokumenty — terminy", "href": "/osobiste?tab=dokumenty", "items": [
            {"text": x["r"]["v"]["nazwa"], "sub": x["r"]["v"].get("obszar") or "osobiste", "right": f"{x['r']['v']['wazneDo']} ({x['d']} dni)",
             "level": level(x["d"]), "links": _links(x["r"])} for x in wd if x["d"] >= -EXPIRED_RECENT_DAYS][:8]},
    ]}
