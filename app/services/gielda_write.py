"""Giełda: zapis do arkusza (port z aplikacji Vault / Stock.gs): nowa pozycja, zamknięcie, watchlista, wolne środki.

Zasady jak w Apps Script: tylko kolumny wejściowe, komórek z formułami nie nadpisujemy (nowy wiersz dostaje formuły
skopiowane z wiersza wyżej), po zapisie weryfikacja świeżym odczytem. Saldo wolnych środków jest drugorzędne:
błąd salda nie cofa transakcji, wraca jako `cash.reason`."""
from __future__ import annotations

import re
import threading
import time
from datetime import date

from . import google, osobiste
from .gielda import SHEET_ID, amt, closed_tabs

BANKS = ("s", "a", "x")   # Exante (e) usunięte z nowych transakcji
CASH_BANK = {"a": "alior", "s": "saxo", "x": "okx"}   # kod banku → nazwa w „alokacja”
TABS = {"open": "otwarte", "watch": "watchlist", "alloc": "alokacja"}
_lock = threading.Lock()
_TICKER = re.compile(r"^[A-Z][A-Z0-9_]{0,19}:[A-Z0-9][A-Z0-9.^_-]{0,39}$")


class WriteError(ValueError):
    """Błąd walidacji albo rozjazd z arkuszem (komunikat po polsku, pokazywany użytkownikowi)."""


# --- pomocnicze ---------------------------------------------------------------------------------

def _col(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _cell(rows: list[list], i: int, j: int):
    return rows[i][j] if i < len(rows) and j < len(rows[i]) else ""


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _read(tab: str, rng: str, formatted: bool = False) -> list[list]:
    with google.fresh():
        return google.sheet_values(SHEET_ID, f"{TABS.get(tab, tab)}!{rng}", formatted)


def _forms(tab: str, rng: str) -> list[list]:
    with google.fresh():
        return google.sheet_links(SHEET_ID, f"{TABS.get(tab, tab)}!{rng}")


def _is_formula(v) -> bool:
    return _s(v).startswith("=")


def _num(v, name: str, required: bool = True) -> float | None:
    if v is None or _s(v) == "":
        if required:
            raise WriteError(f"Pole „{name}” jest wymagane.")
        return None
    x = amt(v)
    if x is None or x <= 0:
        raise WriteError(f"Pole „{name}” musi być liczbą większą od zera.")
    return x


def _text(v, name: str, required: bool = False, maxlen: int = 120) -> str:
    t = " ".join(_s(v).split())
    if required and not t:
        raise WriteError(f"Pole „{name}” jest wymagane.")
    if (t and t[0] in "=+-@") or len(t) > maxlen:
        raise WriteError(f"Pole „{name}” ma niedozwolony znak na początku albo jest za długie.")
    return t


def _date(v) -> str:
    t = _s(v) or date.today().isoformat()
    try:
        return date.fromisoformat(t).isoformat()
    except ValueError:
        raise WriteError("Data musi mieć format RRRR-MM-DD.") from None


def ticker_ok(v) -> str:
    t = _s(v).upper()
    if not _TICKER.match(t):
        raise WriteError("Podaj ticker z giełdą, np. WSE:CDR lub CURRENCY:BTCUSD.")
    if t.startswith("CURRENCY:") and not re.match(r"^CURRENCY:[A-Z]{6,8}$", t):
        raise WriteError("Podaj parę walutową, np. CURRENCY:BTCUSD.")
    return t


def _first_free(tab: str, cols: list[int], width: int) -> int:
    data = _read(tab, f"A2:{_col(width)}1500")
    for i, row in enumerate(data):
        if all(_s(_cell([row], 0, c - 1)) == "" for c in cols):
            return i + 2
    return len(data) + 2


def _ensure_formulas(tab: str, r: int, c1: int, c2: int, probe: int) -> None:
    if r > 2 and not _is_formula(_cell(_forms(tab, f"{_col(probe)}{r}:{_col(probe)}{r}"), 0, 0)):
        google.sheet_copy_formulas(SHEET_ID, google.sheet_gid(SHEET_ID, TABS.get(tab, tab)), r - 1, r, c1, c2)


def _write(tab: str, r: int, c1: int, values: list) -> None:
    """Jeden zakres w wierszu r od kolumny c1; None = komórka bez zmian; komórek z formułą nie ruszamy."""
    forms = _forms(tab, f"{_col(c1)}{r}:{_col(c1 + len(values) - 1)}{r}")
    row = [None if (v is None or _is_formula(_cell(forms, 0, j))) else v for j, v in enumerate(values)]
    if all(v is None for v in row):
        return
    google.sheet_update(SHEET_ID, f"{TABS.get(tab, tab)}!{_col(c1)}{r}:{_col(c1 + len(row) - 1)}{r}", [row], raw=False)


def _invalidate() -> None:
    for k in [k for k in osobiste._cache if k[0] == SHEET_ID]:
        osobiste._cache.pop(k, None)
    try:
        google.refresh_sheet(SHEET_ID)
    except Exception:
        pass


def _eq(a, b) -> bool:
    return a is not None and b is not None and abs(float(a) - float(b)) < 1e-6


# --- wolne środki ---------------------------------------------------------------------------------

def _bank_key(label) -> str:
    return re.sub(r"obligac\w*", "", _s(label).lower()).strip()


def adjust_cash(bank_code: str, cur: str, delta: float) -> dict:
    """Zmienia wolne środki banku w walucie o delta (kupno ujemna, sprzedaż dodatnia). Nie rzuca wyjątków."""
    bank = CASH_BANK.get(_s(bank_code).lower())
    out = {"applied": False, "bank": bank or "", "cur": cur, "delta": delta}
    try:
        if not bank:
            out["reason"] = f"dla banku „{_s(bank_code) or '—'}” nie prowadzimy wolnych środków"
            return out
        rows = _read("alloc", "A1:G80")
        found = None
        for i, r in enumerate(rows):
            if i < 2:
                continue
            raw = _s(_cell(rows, i, 1)).lower()
            if not raw or "obligac" in raw:
                continue
            if raw == bank and _s(_cell(rows, i, 2)).upper() == cur:
                found = i + 1
                break
        if not found:
            out["reason"] = f"brak wiersza „{bank} {cur.lower()}” w alokacji — dodaj go w arkuszu"
            return out
        if _is_formula(_cell(_forms("alloc", f"E{found}:E{found}"), 0, 0)):
            out["reason"] = f"komórka wolnych środków w wierszu {found} zawiera formułę"
            return out
        before = amt(_cell(rows, found - 1, 4)) or 0.0
        nxt = round(before + delta, 8)
        google.sheet_update(SHEET_ID, f"alokacja!E{found}", [[nxt]], raw=False)
        back = amt(_cell(_read("alloc", f"E{found}:E{found}"), 0, 0))
        if back is None or abs(back - nxt) > 1e-6:
            out["reason"] = f"weryfikacja zapisu salda nie powiodła się (wiersz {found})"
            return out
        out.update(applied=True, row=found, before=before, after=nxt, negative=nxt < -1e-9)
    except Exception as e:   # saldo jest drugorzędne wobec transakcji
        out["reason"] = str(e)
    return out


def set_cash(p: dict) -> dict:
    """Ręczna zmiana wolnych środków (jak stockCashApi): p = {mode: add|sub|set, amount, cur, bank: alior|saxo|okx}.
    Brak wiersza waluty w banku: wpłata/ustaw tworzy go pod ostatnim wierszem banku, wypłata to błąd.
    Wypłata nie może zejść poniżej zera; komórka z formułą nie jest ruszana. Weryfikacja odczytem."""
    mode, cur, bank = _s(p.get("mode")), _s(p.get("cur")).upper(), _s(p.get("bank")).lower()
    if mode not in ("add", "sub", "set"):
        raise WriteError("Nieznana operacja.")
    if not re.match(r"^[A-Z]{3,5}$", cur):
        raise WriteError("Podaj walutę (np. PLN).")
    if bank not in CASH_BANK.values():
        raise WriteError("Podaj bank (Alior, Saxo lub OKX).")
    if mode == "set":
        amount = amt(p.get("amount")) if _s(p.get("amount")) else None
        if amount is None or amount < 0:
            raise WriteError("Saldo musi być liczbą nie mniejszą od zera.")
    else:
        amount = _num(p.get("amount"), "Kwota", True)
    with _lock:
        rows = _read("alloc", "A1:G80")
        found, last, label = None, 0, bank
        for i, r in enumerate(rows):
            raw = _s(_cell(rows, i, 1))
            if i < 2 or not raw or "obligac" in raw.lower() or raw.lower() != bank:
                continue
            last, label = i + 1, raw
            if _s(_cell(rows, i, 2)).upper() == cur:
                found = i + 1
                break
        created = False
        if found:
            if _is_formula(_cell(_forms("alloc", f"E{found}:E{found}"), 0, 0)):
                raise WriteError(f"Wolne środki w wierszu {found} liczy formuła — zmień ją w arkuszu.")
            before = amt(_cell(rows, found - 1, 4)) or 0.0
        else:
            if mode == "sub":
                raise WriteError(f"Brak wolnych środków {cur} w tym banku.")
            gid = google.sheet_gid(SHEET_ID, TABS["alloc"])
            if last:
                google.sheet_insert_row(SHEET_ID, gid, last)   # nowy wiersz pod ostatnim wierszem banku
                found = last + 1
                google.sheet_copy_formulas(SHEET_ID, gid, last, found, 4, 4)   # „zainwestowane”: formuła z wiersza wyżej
            else:
                found = max(len(rows), 2) + 1
            google.sheet_update(SHEET_ID, f"alokacja!B{found}:C{found}", [[label, cur.lower()]], raw=True)
            before, created = 0.0, True
        nxt = round(before + amount if mode == "add" else before - amount if mode == "sub" else amount, 8)
        if nxt < -1e-9:
            raise WriteError(f"Nie możesz wypłacić więcej niż saldo ({before:g} {cur}).")
        google.sheet_update(SHEET_ID, f"alokacja!E{found}", [[nxt]], raw=False)
        back = amt(_cell(_read("alloc", f"E{found}:E{found}"), 0, 0))
        if back is None or abs(back - nxt) > 1e-6:
            raise WriteError(f"Weryfikacja zapisu nie powiodła się — wiersz {found} w alokacji.")
        _invalidate()
    return {"row": found, "bank": bank, "cur": cur, "before": before, "after": nxt, "created": created}


def quote(ticker: str) -> dict:
    """Sprawdzenie tickera (jak stockQuoteApi, bez tymczasowej zakładki): notowanie z otwartych lub watchlisty."""
    t = ticker_ok(ticker)
    for tab, ci, ni, cc, pc in (("open", 3, 2, 4, 7), ("watch", 1, 0, 2, 3)):
        for r in _read(tab, "A2:H1500", formatted=True):
            if _s(_cell([r], 0, ci)).upper() == t:
                price = amt(_cell([r], 0, pc))
                return {"ticker": t, "status": "ok" if price else "unavailable", "name": _s(_cell([r], 0, ni)),
                        "cur": _s(_cell([r], 0, cc)).upper(), "price": price,
                        "source": "otwarte" if tab == "open" else "watchlista"}
    pair = re.match(r"^CURRENCY:([A-Z]{3,5})([A-Z]{3})$", t)
    return {"ticker": t, "status": "unknown", "cur": pair.group(2) if pair else "", "name": "", "price": None,
            "message": "Tickera nie ma w portfelu ani na watchliście — cenę pokaże arkusz po zapisie."}


# --- nowa pozycja ---------------------------------------------------------------------------------

def add_position(p: dict) -> dict:
    """p = {date, bank, name, ticker, cur, buy, qty, stop, target, group, cash}"""
    ticker = ticker_ok(p.get("ticker"))
    name = _text(p.get("name"), "Nazwa", True)
    cur = _s(p.get("cur")).upper()
    bank = _s(p.get("bank")).lower()
    if not re.match(r"^[A-Z]{3}$", cur):
        raise WriteError("Waluta musi być 3-literowym kodem (np. PLN).")
    if bank and bank not in BANKS:
        raise WriteError(f"Nieznany bank: {bank}")
    pair = re.match(r"^CURRENCY:([A-Z]{3,5})([A-Z]{3})$", ticker)
    if pair and cur != pair.group(2):
        raise WriteError(f"Dla {ticker} wybierz walutę {pair.group(2)}.")
    buy, qty = _num(p.get("buy"), "Cena kupna"), _num(p.get("qty"), "Ilość")
    stop, target = _num(p.get("stop"), "Stop-loss", False), _num(p.get("target"), "Cel", False)
    group = _text(p.get("group"), "Grupa", False, 60)
    day = _date(p.get("date"))
    with _lock:
        r = _first_free("open", [3, 4, 6], 7)
        _ensure_formulas("open", r, 8, 19, 8)
        _write("open", r, 1, [day, bank, name, ticker, cur, buy, qty])
        if stop is not None or target is not None:
            _write("open", r, 12, [stop, target])
        if group:
            _write("open", r, 20, [group])
        if pair:
            google.sheet_update(SHEET_ID, f"otwarte!H{r}", [[f"=IFERROR(GOOGLEFINANCE(D{r}))"]], raw=False)
        time.sleep(1.5)
        back = _read("open", f"A{r}:H{r}")
        if _s(_cell(back, 0, 3)).upper() != ticker or not _eq(amt(_cell(back, 0, 6)), qty) or not _eq(amt(_cell(back, 0, 5)), buy):
            raise WriteError(f"Weryfikacja nie powiodła się — wiersz {r} nie zawiera oczekiwanych danych.")
        price = amt(_cell(back, 0, 7))
        cash = adjust_cash(bank, cur, -buy * qty) if p.get("cash", True) else None
        _invalidate()
    return {"row": r, "price": price, "price_ok": price is not None, "cash": cash, "name": name, "cur": cur}


# --- zamknięcie pozycji --------------------------------------------------------------------------

def _closed_tab(year: int) -> tuple[str, bool]:
    """(zakładka zamknieteRRRR dla roku sprzedaży, czy właśnie utworzona). Brakująca powstaje tylko dla bieżącego roku:
    kopia najnowszej bez transakcji, z formułami K–M w wierszu 2 (jak stkClosedForSale_ w Apps Script)."""
    tab, tabs = f"zamkniete{year}", closed_tabs(refresh=True)
    if year in tabs:
        return tab, False
    if year != date.today().year or not tabs:
        raise WriteError(f"Brak zakładki „{tab}”. Sprawdź datę sprzedaży.")
    src_year, src = next(iter(tabs.items()))
    forms = _forms(f"zamkniete{src_year}", "K2:K1500")
    row = next((i + 2 for i in range(len(forms)) if _is_formula(_cell(forms, i, 0))), None)
    if not row:
        raise WriteError(f"W zakładce „zamkniete{src_year}” brak formuły P/L w kolumnie K, nie ma z czego zrobić nowej.")
    names = [t for t, _ in google.sheet_tabs(SHEET_ID)]
    gid = int(f"{year}0001")

    def rng(r1: int, c1: int, c2: int | None = None, r2: int | None = None) -> dict:   # wiersze i kolumny od 1, włącznie
        out = {"sheetId": gid, "startRowIndex": r1 - 1, "startColumnIndex": c1 - 1}
        return out | ({"endColumnIndex": c2} if c2 else {}) | ({"endRowIndex": r2} if r2 else {})

    def clear(r: dict) -> dict:
        return {"updateCells": {"range": r, "fields": "userEnteredValue"}}
    google.sheet_batch(SHEET_ID, [
        {"duplicateSheet": {"sourceSheetId": src, "insertSheetIndex": names.index(f"zamkniete{src_year}"),
                            "newSheetId": gid, "newSheetName": tab}},
        *([{"copyPaste": {"source": rng(row, 11, 13, row), "destination": rng(2, 11, 13, 2), "pasteType": "PASTE_FORMULA"}}] if row > 2 else []),
        clear(rng(2, 1, 10)), clear(rng(3, 11, 13)), clear(rng(2, 14))])   # N to tablica z nagłówka, O uwagi
    if any(_s(v) for r in _read(tab, "A2:J1500") for v in r):
        raise WriteError(f"Zakładka „{tab}” powstała, ale nie jest pusta. Sprawdź ją w arkuszu; pozycja nie została zmieniona.")
    return tab, True


def close_position(p: dict) -> dict:
    """p = {row, ticker, qty, price, date, note, cash}. Częściowa sprzedaż = osobny rekord w zamkniętych."""
    r0 = int(p.get("row") or 0)
    if r0 < 2:
        raise WriteError("Nieprawidłowy wiersz pozycji.")
    qty, sell = _num(p.get("qty"), "Ilość sprzedana"), _num(p.get("price"), "Cena sprzedaży")
    sell_date = _date(p.get("date"))
    note = _text(p.get("note"), "Uwagi", False, 200)
    with _lock:
        row = _read("open", f"A{r0}:M{r0}")
        ticker = _s(_cell(row, 0, 3))
        if not ticker or ticker != _s(p.get("ticker")):
            raise WriteError("Arkusz zmienił się od ostatniego odświeżenia. Odśwież widok i spróbuj ponownie.")
        held = amt(_cell(row, 0, 6))
        if held is None or qty > held + 1e-9:
            raise WriteError(f"Nie możesz sprzedać więcej niż {held} szt.")
        buy_txt = _s(_cell(_read("open", f"A{r0}:A{r0}", formatted=True), 0, 0))
        buy_date = buy_txt if re.match(r"^\d{4}-\d{2}-\d{2}$", buy_txt) else None
        bank, cur = _s(_cell(row, 0, 1)).lower(), _s(_cell(row, 0, 4)).upper()
        year = int(sell_date[:4])
        closed, created = _closed_tab(year)
        r = _first_free(closed, [4, 5, 7], 10)
        _ensure_formulas(closed, r, 11, 13, 11)
        _write(closed, r, 1, [buy_date, sell_date, bank, _s(_cell(row, 0, 2)), ticker, cur, amt(_cell(row, 0, 5)), qty, sell, qty])
        if note:
            _write(closed, r, 15, [note])
        cb = _read(closed, f"A{r}:J{r}")
        if _s(_cell(cb, 0, 4)) != ticker or not _eq(amt(_cell(cb, 0, 9)), qty) or not _eq(amt(_cell(cb, 0, 8)), sell):
            raise WriteError(f"Weryfikacja zapisu transakcji nie powiodła się (wiersz {r} w zamkniętych). Pozycja w „otwarte” nie została zmieniona.")
        remaining = round(held - qty, 8)
        if remaining <= 1e-9:
            google.sheet_update(SHEET_ID, f"otwarte!A{r0}:G{r0}", [[""] * 7], raw=False)
            google.sheet_update(SHEET_ID, f"otwarte!L{r0}:M{r0}", [["", ""]], raw=False)
        else:
            _write("open", r0, 7, [remaining])
        time.sleep(0.8)
        pl = amt(_cell(_read(closed, f"K{r}:K{r}"), 0, 0))
        cash = adjust_cash(bank, cur, sell * qty) if p.get("cash", True) else None
        _invalidate()
    return {"closed_row": r, "closed_tab": closed, "tab_created": created, "pl": pl, "remaining": max(remaining, 0.0), "cash": cash, "name": _s(_cell(row, 0, 2)), "cur": cur}


# --- watchlista ----------------------------------------------------------------------------------

def watch_add(p: dict) -> dict:
    ticker = ticker_ok(p.get("ticker"))
    name = _text(p.get("name"), "Nazwa", True)
    group = _text(p.get("group"), "Grupa", False, 60)
    with _lock:
        rows = _read("watch", "A2:B1500")
        for i, row in enumerate(rows):
            if _s(_cell([row], 0, 1)).upper() == ticker:
                raise WriteError(f"Ticker {ticker} jest już na watchliście (wiersz {i + 2}).")
        r = _first_free("watch", [1, 2], 2)
        _ensure_formulas("watch", r, 3, 11, 3)
        _write("watch", r, 1, [name, ticker])
        if group:
            _write("watch", r, 12, [group])
        time.sleep(1.2)
        back = _read("watch", f"A{r}:D{r}")
        if _s(_cell(back, 0, 1)).upper() != ticker:
            raise WriteError(f"Weryfikacja nie powiodła się — wiersz {r} nie zawiera oczekiwanych danych.")
        _invalidate()
    return {"row": r, "price_ok": amt(_cell(back, 0, 3)) is not None, "name": name}


def watch_remove(p: dict) -> dict:
    r = int(p.get("row") or 0)
    with _lock:
        if r < 2 or _s(_cell(_read("watch", f"B{r}:B{r}"), 0, 0)) != _s(p.get("ticker")):
            raise WriteError("Arkusz zmienił się od ostatniego odświeżenia. Odśwież widok.")
        google.sheet_update(SHEET_ID, f"watchlist!A{r}:B{r}", [["", ""]], raw=False)
        google.sheet_update(SHEET_ID, f"watchlist!L{r}", [[""]], raw=False)
        if _s(_cell(_read("watch", f"B{r}:B{r}"), 0, 0)):
            raise WriteError(f"Weryfikacja nie powiodła się — ticker nadal jest w wierszu {r}.")
        _invalidate()
    return {"ok": True}


def cash_summary(c: dict | None) -> tuple[str, str]:
    """(typ flasha, tekst) o wolnych środkach po transakcji; ("", "") gdy pominięto."""
    if not c:
        return "", ""
    lab = f"{c.get('bank', '').capitalize()} {str(c.get('cur', '')).upper()}".strip()
    if not c.get("applied"):
        return "warn", f"Wolne środki nie zostały zmienione: {c.get('reason', 'nieznany powód')}."
    txt = f"Wolne środki {lab}: {c['before']:,.2f} → {c['after']:,.2f}".replace(",", " ").replace(".", ",")
    return ("warn", txt + " (saldo ujemne!)") if c.get("negative") else ("ok", txt)
