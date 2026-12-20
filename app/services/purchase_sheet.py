"""Faktury zakupowe z KSeF → zakładka „Faktury kosztowe” w vault-firma, żeby widziała je aplikacja vault (Apps Script).

Kolumny po nagłówkach: Okres (RRRR-MM, tekst), Kontrahent, Waluta, Kwota (brutto), VAT (tylko PLN), Numer, Plik, Opłacone
(„OPŁACONE” / „DO ZAPŁATY”) oraz „KSeF” (numer KSeF — klucz, po którym nie dublujemy wiersza; nagłówek dopisujemy, gdy go brak).
Wiersz istniejący (po KSeF albo po numerze faktury i kontrahencie) tylko uzupełniamy: puste komórki, KSeF i Opłacone.
Nowy wiersz: okresy malejąco, jak w aplikacji vault. Plik zostaje pusty (z KSeF mamy XML, nie PDF). Weryfikacja odczytem.
"""
from __future__ import annotations

import threading

from ..models import PurchaseInvoice
from . import google
from .gdrive_sync import FIRMA_SHEET

TAB = "Faktury kosztowe"
PAID, DUE = "OPŁACONE", "DO ZAPŁATY"
COLS = {"okres": ("okres",), "kontrahent": ("kontrahent",), "waluta": ("waluta",), "kwota": ("kwota",), "vat": ("vat",),
        "numer": ("numer",), "plik": ("plik",), "oplacone": ("opłacone", "oplacone"), "ksef": ("ksef", "numer ksef")}
_lock = threading.Lock()


def _col(i0: int) -> str:
    n, s = i0 + 1, ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _norm(x) -> str:
    return " ".join(str(x or "").split()).lower()


def values_for(p: PurchaseInvoice) -> dict:
    return {"okres": p.issue_date.strftime("%Y-%m"), "kontrahent": p.seller_name, "waluta": p.currency,
            "kwota": float(p.total_gross), "vat": float(p.total_vat) if p.currency == "PLN" and p.total_vat else "",
            "numer": p.number, "oplacone": PAID if p.paid else DUE, "ksef": p.ksef_number}


def _layout(g: list[list]) -> tuple[dict, list]:
    head = [_norm(h) for h in (g[0] if g else [])]
    cols, missing = {}, []
    for k, names in COLS.items():
        hit = next((i for i, h in enumerate(head) if h in names), None)
        if hit is None:
            missing.append(k)
        else:
            cols[k] = hit
    return cols, missing


def plan(p: PurchaseInvoice, g: list[list]) -> dict:
    """Co zrobić z fakturą: {"action": "insert"|"update"|"none", "row", "cells": {klucz: wartość}}."""
    cols, missing = _layout(g)
    need = [k for k in missing if k != "ksef"]
    if need:
        raise ValueError("W zakładce Faktury kosztowe brak kolumn: " + ", ".join(need))
    v = values_for(p)
    cell = lambda r, k: (str(r[cols[k]]).strip() if k in cols and cols[k] < len(r) else "")  # noqa: E731
    row = None
    for n, r in enumerate(g[1:], start=2):
        if "ksef" in cols and cell(r, "ksef") == p.ksef_number:
            row = n
            break
        if p.number and _norm(cell(r, "numer")) == _norm(p.number) and _norm(cell(r, "kontrahent")) == _norm(p.seller_name):
            row = n
            break
    if row:
        r = g[row - 1]
        cells = {k: v[k] for k in ("okres", "kontrahent", "waluta", "kwota", "vat", "numer") if not cell(r, k) and v[k] != ""}
        if cell(r, "ksef") != p.ksef_number:
            cells["ksef"] = p.ksef_number
        if _norm(cell(r, "oplacone")) != _norm(v["oplacone"]):
            cells["oplacone"] = v["oplacone"]
        return {"action": "update" if cells else "none", "row": row, "cells": cells}
    last = max((n for n, r in enumerate(g[1:], start=2) if cell(r, "okres") or cell(r, "kontrahent")), default=1)
    pos = next((n for n, r in enumerate(g[1:last], start=2) if cell(r, "okres") and cell(r, "okres")[:7] < v["okres"]), last + 1)
    return {"action": "insert", "row": pos, "cells": {k: x for k, x in v.items() if x != ""}}


def write(p: PurchaseInvoice, dry_run: bool = False) -> dict:
    with _lock:
        with google.fresh():
            g = google.sheet_values(FIRMA_SHEET, f"{TAB}!A1:Z3000")
        pl = plan(p, g)
        if dry_run or pl["action"] == "none":
            return pl
        cols, _ = _layout(g)
        if "ksef" not in cols:   # nowa kolumna „KSeF” na końcu tabeli
            cols["ksef"] = max((i for i, h in enumerate(g[0]) if str(h).strip()), default=-1) + 1
            google.sheet_update(FIRMA_SHEET, f"{TAB}!{_col(cols['ksef'])}1", [["KSeF"]], raw=True)
        row = pl["row"]
        if pl["action"] == "insert":
            google.sheet_insert_row(FIRMA_SHEET, google.sheet_gid(FIRMA_SHEET, TAB), row - 1)
        for k, x in pl["cells"].items():
            google.sheet_update(FIRMA_SHEET, f"{TAB}!{_col(cols[k])}{row}", [[x]], raw=True)
        with google.fresh():
            back = google.sheet_values(FIRMA_SHEET, f"{TAB}!A{row}:{_col(max(cols.values()))}{row}")
        back = back[0] if back else []
        got = lambda k: str(back[cols[k]]).strip() if cols[k] < len(back) else ""  # noqa: E731
        if got("ksef") != p.ksef_number or _norm(got("oplacone")) != _norm(values_for(p)["oplacone"]):
            raise google.GoogleError(f"Weryfikacja wiersza {row} w zakładce Faktury kosztowe nie powiodła się")
        try:
            from .osobiste import _cache
            _cache.pop((FIRMA_SHEET, TAB), None)
            google.refresh_sheet(FIRMA_SHEET)
        except Exception:
            pass
        return pl


def update_paid_in_background(pid: int) -> None:
    """Po „Opłacona” w kontenerze: jeśli faktura ma już wiersz w Faktury kosztowe, uaktualnij „Opłacone” (bez dopisywania)."""
    import logging
    from ..db import SessionLocal
    log = logging.getLogger("purchase_sheet")

    def work():
        with SessionLocal() as db:
            p = db.get(PurchaseInvoice, pid)
            if not p or not google.TOKEN_FILE.exists():
                return
            try:
                with google.fresh():
                    g = google.sheet_values(FIRMA_SHEET, f"{TAB}!A1:Z3000")
                if plan(p, g)["action"] == "update":
                    write(p)
            except Exception:
                log.exception("purchase sheet %s", p.number)
    threading.Thread(target=work, daemon=True).start()
