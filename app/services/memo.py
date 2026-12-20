"""Memo (zakładka „Memo” w vault-dom): karteczki — odczyt, dodanie, edycja, kolor, „Gotowe” / „Przywróć”.

Port `memoParse_` / `memoAddApi` / `memoEditApi` / `memoDoneApi` z aplikacji vault (Apps Script).
Tabela po nagłówkach w wierszu 1: `#`, `title`, `message`, `compleated`. W kolumnie `compleated` stoi data wykonania
(karteczka zrobiona) albo kolor (yellow/pink/green/blue/orange/purple, też po polsku) — kolor = karteczka aktywna.
Zapis RAW (tekst z „=” zostaje tekstem), w pierwszym wolnym wierszu, z weryfikacją świeżym odczytem.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import date

from . import google

SHEET_ID = "1VTjEkj5hRNc_rn6B7opvae1oYmdkMWiT3lz9AhhUrfM"  # vault-dom
TAB = "Memo"
MAX_TITLE, MAX_MSG = 100, 2000
DONE_HEADERS = ("compleated", "completed", "done", "zrobione")
COLORS = ("yellow", "pink", "green", "blue", "orange", "purple")
COLOR_PL = {"yellow": "żółty", "pink": "różowy", "green": "zielony", "blue": "niebieski", "orange": "pomarańczowy",
            "purple": "fioletowy"}
COLOR_HEX = {"yellow": "#fff3a8", "pink": "#ffd1dc", "green": "#c9f0d4", "blue": "#cfe4ff", "orange": "#ffe0b8",
             "purple": "#e3d4fb"}
_ALIASES = {"żółty": "yellow", "zolty": "yellow", "różowy": "pink", "rozowy": "pink", "zielony": "green",
            "niebieski": "blue", "pomarańczowy": "orange", "pomaranczowy": "orange", "fioletowy": "purple"}
_lock = threading.Lock()


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def color_of(raw) -> str | None:
    v = " ".join(_s(raw).lower().split())
    return v if v in COLORS else _ALIASES.get(v)


@dataclass
class Note:
    row: int
    n: str
    title: str
    message: str
    done: str      # data wykonania (tekst z arkusza) albo ""
    color: str     # kolor z arkusza albo "" (automatyczny)

    @property
    def css(self) -> str:
        """Klasa koloru n1…n6: kolor z arkusza, a gdy pusty — automatyczny wg wiersza (jak memoClass)."""
        return "n" + str((COLORS.index(self.color) if self.color else self.row % 6) + 1)

    @property
    def rot(self) -> float:
        return round(((self.row * 37) % 7 - 3) * 0.55, 2)


def _col(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def parse(values: list[list]) -> dict:
    """{items, free, cols} — kolumny od 1 (0 = brak), free = pierwszy wiersz bez tytułu i treści."""
    head = [" ".join(_s(h).lower().split()) for h in (values[0] if values else [])]
    out = {"items": [], "free": 0, "cols": None}
    if "title" not in head:
        return out
    c = head.index("title")
    has_msg = c + 1 < len(head) and head[c + 1] == "message"
    has_done = has_msg and c + 2 < len(head) and head[c + 2] in DONE_HEADERS
    out["cols"] = {"num": c if c > 0 and head[c - 1] == "#" else 0, "title": c + 1,
                   "msg": c + 2 if has_msg else 0, "done": c + 3 if has_done else 0}
    cell = lambda row, k: _s(row[k]) if 0 <= k < len(row) else ""  # noqa: E731
    for r in range(1, len(values)):
        row = values[r] or []
        title, msg = cell(row, c), cell(row, c + 1) if has_msg else ""
        stat = cell(row, c + 2) if has_done else ""
        color = color_of(stat)
        if title or msg:
            out["items"].append(Note(r + 1, cell(row, c - 1) if out["cols"]["num"] else "", title, msg,
                                     "" if color else stat, color or ""))
        elif not out["free"] and (not stat or color):
            out["free"] = r + 1
    if not out["free"]:
        out["free"] = len(values) + 1
    return out


def _read(refresh: bool = True) -> dict:
    with google.fresh(refresh):
        return parse(google.sheet_values(SHEET_ID, f"{TAB}!A1:L3000"))


def notes(refresh: bool = False) -> dict:
    return _read(refresh)


def clean(title, message, color) -> tuple[str, str, str]:
    t = " ".join(_s(title).split())
    m = ("" if message is None else str(message)).replace("\r", "").strip()
    col = _s(color)
    errors = []
    if not t and not m:
        errors.append("Wpisz tytuł lub treść karteczki.")
    if len(t) > MAX_TITLE:
        errors.append(f"Tytuł jest za długi (maks. {MAX_TITLE} znaków).")
    if len(m) > MAX_MSG:
        errors.append(f"Treść jest za długa (maks. {MAX_MSG} znaków).")
    if col and col not in COLORS:
        errors.append(f"Nieznany kolor: {col} ({', '.join(COLORS)}).")
    if errors:
        raise ValueError(" ".join(errors))
    return t, m, col


def _put(row: int, col: int, value) -> None:
    google.sheet_update(SHEET_ID, f"{TAB}!{_col(col)}{row}", [[value]], raw=True)


def _after(row: int) -> Note | None:
    try:
        google.refresh_sheet(SHEET_ID)
    except Exception:
        pass
    return next((i for i in _read()["items"] if i.row == row), None)


def add(title, message, color="") -> Note:
    t, m, col = clean(title, message, color)
    with _lock:
        p = _read()
        c = p["cols"]
        if not c:
            raise ValueError("W zakładce Memo nie znaleziono kolumny „title”.")
        if m and not c["msg"]:
            raise ValueError("Zakładka Memo nie ma kolumny „message”.")
        if col and not c["done"]:
            raise ValueError("Zakładka Memo nie ma kolumny „compleated” — kolor nie zostanie zapisany.")
        row = p["free"]
        _put(row, c["title"], t)
        if c["msg"]:
            _put(row, c["msg"], m)
        if c["done"]:
            _put(row, c["done"], col)   # kolor albo pusta (wolny wiersz mógł mieć sam kolor)
        if c["num"]:
            with google.fresh():
                cur = google.sheet_values(SHEET_ID, f"{TAB}!{_col(c['num'])}{row}:{_col(c['num'])}{row}")
            if not (cur and cur[0] and _s(cur[0][0])):
                _put(row, c["num"], row - 1)
        back = _after(row)
        if not back or back.title != t or (c["msg"] and back.message != m) or (col and back.color != col):
            raise ValueError(f"Weryfikacja nie powiodła się — wiersz {row} nie zawiera oczekiwanych danych.")
        return back


def _find(items: list[Note], row: int, title: str, want_done: bool | None = None) -> Note | None:
    ok = lambda i: i.title == _s(title) and (want_done is None or bool(i.done) == want_done)  # noqa: E731
    return next((i for i in items if i.row == row and ok(i)), None) or next((i for i in items if ok(i)), None)


def edit(row: int, old_title: str, title, message, color: str | None = None) -> Note:
    """Zmiana tytułu i treści; color=None = bez zmiany koloru (u zrobionej karteczki kolor się nie zmienia)."""
    t, m, col = clean(title, message, color)
    with _lock:
        p = _read()
        c = p["cols"]
        if not c:
            raise ValueError("W zakładce Memo nie znaleziono kolumny „title”.")
        it = _find(p["items"], row, old_title)
        if not it:
            raise ValueError(f"Nie znaleziono karteczki „{old_title}” — odśwież widok.")
        _put(it.row, c["title"], t)
        if c["msg"]:
            _put(it.row, c["msg"], m)
        set_color = color is not None and c["done"] and not it.done
        if set_color:
            _put(it.row, c["done"], col)
        back = _after(it.row)
        if not back or back.title != t or (c["msg"] and back.message != m) or (set_color and back.color != col):
            raise ValueError(f"Weryfikacja nie powiodła się — wiersz {it.row} nie zawiera oczekiwanych danych.")
        return back


def set_done(row: int, title: str, undo: bool = False) -> Note:
    """„Gotowe” wpisuje dzisiejszą datę w compleated, „Przywróć” czyści komórkę (kolor wraca do automatycznego)."""
    with _lock:
        p = _read()
        c = p["cols"]
        if not c:
            raise ValueError("W zakładce Memo nie znaleziono kolumny „title”.")
        if not c["done"]:
            raise ValueError("W zakładce Memo brak kolumny statusu (nagłówek „compleated”, zaraz po „message”).")
        it = _find(p["items"], row, title, undo)
        if not it:
            raise ValueError(f"Nie znaleziono karteczki „{title}” — odśwież widok.")
        _put(it.row, c["done"], "" if undo else date.today().isoformat())
        back = _after(it.row)
        if not back or bool(back.done) == undo:
            raise ValueError(f"Weryfikacja nie powiodła się — status w wierszu {it.row} nie zmienił się.")
        return back
