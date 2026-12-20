"""Status faktury w zakładce Faktury (vault-firma), żeby aplikacja vault (Apps Script) widziała to, co wie tylko kontener.

Kolumny (po nagłówkach; gdy ich brak, dopisujemy nagłówek w pierwszej wolnej kolumnie wiersza 1):
  „KSeF” — numer KSeF (pusty, dopóki KSeF go nie nada),
  „Termin płatności” — RRRR-MM-DD jako tekst,
  „Zapłacono” — „zapłacona” albo „do zapłaty” (po terminie liczy już aplikacja z terminu).
Wiersz faktury szukamy po numerze (`06-2026`), jak `gdrive_sync`. Brak wiersza = nic nie piszemy (zrobi to sync na Dysk).
Błąd nie psuje faktury — zwracamy go w wyniku, wołający loguje.
"""
from __future__ import annotations

import logging
import threading

from ..models import Invoice, InvoiceStatus
from . import google
from .gdrive_sync import FIRMA_SHEET, TAB, eligible, sheet_number

log = logging.getLogger("sheet_status")
COLS = {"ksef": ("ksef", "numer ksef", "nr ksef"), "termin": ("termin płatności", "termin platnosci", "termin"),
        "zaplata": ("zapłacono", "zaplacono", "zapłata", "status płatności")}
HEADERS = {"ksef": "KSeF", "termin": "Termin płatności", "zaplata": "Zapłacono"}
PAID, DUE = "zapłacona", "do zapłaty"
_lock = threading.Lock()


def _col(i0: int) -> str:
    n, s = i0 + 1, ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def values_for(inv: Invoice) -> dict:
    return {"ksef": inv.ksef_number or "", "termin": inv.payment_due_date.isoformat() if inv.payment_due_date else "",
            "zaplata": PAID if inv.paid else DUE}


def write(inv: Invoice) -> dict:
    """Wpisuje KSeF / termin / status w wierszu faktury. Zwraca {"row", "written"} albo {"skipped"} / {"error"}."""
    if inv.status != InvoiceStatus.issued or not inv.number or not eligible(inv):
        return {"skipped": "faktura nie trafia do vault"}
    try:
        with _lock:
            with google.fresh():
                g = google.sheet_values(FIRMA_SHEET, f"{TAB}!A1:Z2000")
            if not g:
                return {"skipped": "pusta zakładka"}
            head = [str(h).strip().lower() for h in g[0]]
            num = next((i for i, h in enumerate(head) if h == "numer"), None)
            if num is None:
                return {"error": "brak kolumny „Numer” w zakładce Faktury"}
            want = sheet_number(inv)
            row = next((n for n, r in enumerate(g[1:], start=2) if len(r) > num and str(r[num]).strip() == want), None)
            if not row:
                return {"skipped": f"brak wiersza {want} w zakładce Faktury"}
            cols, nxt = {}, max((i for i, h in enumerate(head) if h), default=-1) + 1
            for k, names in COLS.items():
                hit = next((i for i, h in enumerate(head) if h in names), None)
                if hit is None:   # nowa kolumna na końcu tabeli
                    hit = nxt
                    nxt += 1
                    google.sheet_update(FIRMA_SHEET, f"{TAB}!{_col(hit)}1", [[HEADERS[k]]], raw=True)
                cols[k] = hit
            vals = values_for(inv)
            cur = g[row - 1]
            written = []
            for k, i in cols.items():
                old = str(cur[i]).strip() if i < len(cur) else ""
                if old != vals[k]:
                    google.sheet_update(FIRMA_SHEET, f"{TAB}!{_col(i)}{row}", [[vals[k]]], raw=True)
                    written.append(k)
            if written:
                with google.fresh():
                    back = google.sheet_values(FIRMA_SHEET, f"{TAB}!A{row}:{_col(max(cols.values()))}{row}")
                back = back[0] if back else []
                for k, i in cols.items():
                    if (str(back[i]).strip() if i < len(back) else "") != vals[k]:
                        return {"error": f"weryfikacja kolumny {HEADERS[k]} w wierszu {row} nie powiodła się"}
            return {"row": row, "written": written}
    except Exception as e:   # status w arkuszu jest drugorzędny wobec faktury
        log.exception("sheet status %s", inv.number)
        return {"error": str(e)}


def write_in_background(invoice_id: int) -> None:
    from ..db import SessionLocal

    def work():
        with SessionLocal() as db:
            inv = db.get(Invoice, invoice_id)
            if inv and google.TOKEN_FILE.exists():
                res = write(inv)
                if res.get("error"):
                    log.warning("sheet status %s: %s", inv.number, res["error"])
    threading.Thread(target=work, daemon=True).start()
