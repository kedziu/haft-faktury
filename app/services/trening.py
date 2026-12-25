"""Osobiste › Zdrowie › BIO i Wyniki: sen, kroki i postęp w ćwiczeniach (tylko odczyt).

Port `src/Trening.gs` z aplikacji vault (google-vault); wspólny scenariusz `bio_treningi` w tests/fixtures/vault-mock pilnuje
zgodności. Źródło: zakładki „BIO” (zegarek) i „Treningi” (siłownia) w vault-osobiste, jeden wiersz = jeden dzień.
Wynik `load()` ma ten sam kształt co `gymApi` (rysuje go app/static/zdrowie.js).
"""
from __future__ import annotations

import math
import re
from datetime import date, timedelta

from . import google
from .osobiste import SHEET_ID, parse_date

TAB_BIO, TAB_TRAIN = "BIO", "Treningi"
WINDOW = 31          # tyle ostatnich dni pokazuje wykres BIO
CUT_SLEEP_MIN = 240  # krótszy zapis snu = ucięty: nie wchodzi do średniej
LOG_DAYS = 7         # tyle ostatnich treningów (dni) pokazują Wyniki
PROG_DAYS = 56       # tyle dni przed ostatnim treningiem ćwiczenia sięga jego wykres
OLD_DAYS = 30        # po tylu dniach bez treningu ćwiczenie jest zwinięte
META = ("data", "zmęczenie", "komentarz", "uwagi")
SKIP_GROUP = ("rehabilitacja", "łokieć")   # prefiks w nagłówku: rehabilitacja to nie obciążenie treningowe, a łokcia nie śledzimy (właściciel, 2026-12-24)

_NUM = r"\d+(?:[.,]\d+)?"
_ITEM = re.compile(rf"\+?(?:({_NUM})\s*(?:kg)?\s*[×x]\s*)?({_NUM}(?:\s*/\s*{_NUM})*)\s*(s|min)?", re.I)


def _round(x: float) -> int:
    """Połówki w górę, jak Math.round w JS (round() w Pythonie zaokrągla do parzystej)."""
    return math.floor(x + 0.5)


def _num(x) -> int | float | None:
    s = re.sub(r"\s", "", str(x or "")).replace(",", ".")
    if not re.fullmatch(r"-?\d+(\.\d+)?", s):
        return None
    f = float(s)
    return int(f) if f == int(f) else f


def _min(x) -> int | None:
    m = re.match(r"(\d{1,2}):(\d{2})", str(x or "").strip())
    return int(m[1]) * 60 + int(m[2]) if m else None


def _at(row: list, i: int) -> str:
    return str(row[i]).strip() if 0 <= i < len(row) else ""


def bio(rows: list[list]) -> list[dict]:
    """Zakładka „BIO” → [{date, sleepMin, deep, rem, light, awake, awakeN, steps, kcal, train, weight, cut}]; date = dzień obudzenia, light = reszta snu (None bez faz),
    awake = minuty wybudzeń (poza snem razem; „23” albo „0:23”), awakeN = ich liczba (0 = noc bez wybudzeń), kcal = aktywne kalorie, train = minuty treningu z zegarka, weight = masa ciała w kg (wpisywana ręcznie)."""
    head = [str(h).strip().lower() for h in (rows[0] if rows else [])]

    def col(name: str) -> int:
        return next((i for i, h in enumerate(head) if h.startswith(name)), -1)
    c_date, c_sleep, c_deep, c_rem, c_awake, c_awake_n, c_steps, c_kcal, c_train, c_weight, c_note = (
        col(n) for n in ("data", "sen razem", "sen głęboki", "sen rem", "wybudzenia (min", "wybudzenia (liczba", "kroki", "aktywne kalorie", "trening: czas", "masa ciała", "uwagi"))
    out = []
    for r in rows[1:] if c_date >= 0 else []:
        day, sleep, deep, rem = parse_date(_at(r, c_date)), _min(_at(r, c_sleep)), _min(_at(r, c_deep)), _min(_at(r, c_rem))
        awake = _num(_at(r, c_awake))
        if day:
            out.append({"date": day, "sleepMin": sleep, "deep": deep, "rem": rem,
                        "light": None if None in (sleep, deep, rem) or deep + rem > sleep else sleep - deep - rem,
                        "awake": _min(_at(r, c_awake)) if awake is None else awake, "awakeN": _num(_at(r, c_awake_n)), "steps": _num(_at(r, c_steps)),
                        "kcal": _num(_at(r, c_kcal)), "train": _min(_at(r, c_train)), "weight": _num(_at(r, c_weight)),
                        "cut": sleep is not None and (sleep < CUT_SLEEP_MIN or "ucięt" in _at(r, c_note).lower())})
    return out


def days(rows: list[dict], today: date) -> list[dict]:
    """Ostatnie WINDOW dni po kolei (dzień bez wiersza = same None); [] = brak danych."""
    by: dict[date, dict] = {}
    for d in rows:
        if d["date"] <= today:
            by.setdefault(d["date"], d)
    if not by:
        return []
    start = max(min(by), today - timedelta(days=WINDOW - 1))
    empty = {"sleepMin": None, "deep": None, "rem": None, "light": None, "awake": None, "awakeN": None, "steps": None, "kcal": None, "train": None, "weight": None, "cut": False}
    every = (start + timedelta(days=i) for i in range((today - start).days + 1))
    return [{**by.get(d, empty), "date": d.isoformat()} for d in every]


def _items(text: str) -> list[tuple]:
    """Komórka → pozycje (plus, ciężar albo None, tekst ciężaru, [wartości serii], "" | "s" | "min"); czego nie da się odczytać, to pomijamy.
    Rozdziela „, ”: „45×10/8” ciężar × powtórzenia, „+10×8” masa ciała z dociążeniem, „12/10/8” masa ciała, „45/45 s” na czas, „35 min” kardio."""
    found = (_ITEM.fullmatch(item.strip()) for item in re.split(r"[,;]\s+", text))
    return [(m[0].startswith("+"), float(m[1].replace(",", ".")) if m[1] else None, m[1] or "",
             [float(v.strip().replace(",", ".")) for v in m[2].split("/")], (m[3] or "").lower()) for m in found if m]


def cell(text: str) -> tuple[int, float]:
    """(liczba serii, minuty kardio)."""
    items = _items(text)
    return sum(len(x[3]) for x in items if x[4] != "min"), sum(sum(x[3]) for x in items if x[4] == "min")


def _short(x: float) -> str:
    return f"{x:g}".replace(".", ",")


def best(text: str) -> dict[str, tuple[float, float, str]]:
    """Najlepszy wynik dnia w każdej mierze: min = suma minut, s = najdłuższa seria, kg = największy ciężar,
    reps = najwięcej powtórzeń w serii. Wynik to (wartość, powtórzenia, seria): przy równym ciężarze lepsza jest seria z większą
    liczbą powtórzeń. „+10×8” to masa ciała, więc liczą się powtórzenia."""
    out: dict[str, tuple[float, float, str]] = {}

    def put(kind: str, value: float, label: str, reps: float = 0):
        if kind not in out or (value, reps) > out[kind][:2]:
            out[kind] = (value, reps, label)
    for plus, w, w_text, reps, unit in _items(text):
        if unit == "min":
            put("min", out.get("min", (0,))[0] + sum(reps), "")
            continue
        for r in reps:
            if unit == "s":
                put("s", r, "")
            elif w is not None and not plus:
                put("kg", w, f"{w_text}×{_short(r)}", r)
            else:
                put("reps", r, f"+{w_text}×{_short(r)}" if w is not None else "")
    return out


def _cols(rows: list[list]) -> list[tuple[int, str, str]]:
    """Kolumny ćwiczeń w „Treningi”: (indeks, partia, nazwa); bez META i pominiętych prefiksów."""
    out = []
    for i, x in enumerate(rows[0] if rows else []):
        h = str(x).strip()
        if h and h.lower() not in META and not h.lower().startswith(SKIP_GROUP):
            group, sep, name = h.partition(":")
            out.append((i, group.strip(), name.strip()) if sep and group else (i, "Inne", h))
    return out


def progress(rows: list[list], today: date) -> dict | None:
    """Postęp w ćwiczeniach według partii; kształt opisany przy `gymProgress_` w Trening.gs. None = brak treningów."""
    head, cols = [str(h).strip().lower() for h in (rows[0] if rows else [])], _cols(rows)
    if "data" not in head:
        return None
    log = [(parse_date(_at(r, head.index("data"))), r) for r in rows[1:]]
    log = sorted(((d, r) for d, r in log if d and d <= today and any(_at(r, c[0]) for c in cols)), key=lambda x: x[0])
    if not log:
        return None
    monday = today - timedelta(days=today.weekday())
    none = 0 if log[0][0] < monday else None   # przed tym tygodniem nie ma wpisów: nie ma z czym porównać
    groups: dict[str, dict] = {}
    for i, group, name in cols:
        done = [(d, _at(r, i), best(_at(r, i))) for d, r in log]
        done = [x for x in done if x[2]]
        if not done:
            continue
        g = groups.setdefault(group, {"name": group, "sets": 0, "prevSets": none, "min": 0, "prevMin": none, "items": []})
        for d, text, _ in done:
            sets, minutes = cell(text)
            if d >= monday:
                g["sets"], g["min"] = g["sets"] + sets, g["min"] + minutes
            elif d >= monday - timedelta(days=7):
                g["prevSets"], g["prevMin"] = g["prevSets"] + sets, g["prevMin"] + minutes
        last, _, top = done[-1]
        kind = next(k for k in ("min", "s", "kg", "reps") if k in top)
        scored = [(d, b[kind]) for d, _, b in done if kind in b]

        def point(x: tuple) -> dict:
            return {"date": x[0].isoformat(), "value": x[1][0], "set": x[1][2]}
        points = [point(x) for x in scored if x[0] >= last - timedelta(days=PROG_DAYS)]
        record = point(max(scored, key=lambda x: x[1][:2]))   # wszystkie treningi; przy remisie pierwszy
        g["items"].append({"name": name, "kind": kind, "points": points, "record": record,
                           "recent": [{"date": d.isoformat(), "text": x} for d, x, _ in done[:-4:-1]],
                           "change": _round((points[-1]["value"] / points[0]["value"] - 1) * 100) if len(points) > 1 else None,
                           "old": last < today - timedelta(days=OLD_DAYS)})
    return {"oldDays": OLD_DAYS, "groups": list(groups.values())} if groups else None


def log(rows: list[list], today: date) -> list[dict]:
    """Ostatnie treningi, od najnowszego: [{date, fatigue, comment, items: [{group, name, text}]}]; tu także rehabilitacja, bo to zapis dnia, nie postęp."""
    head = [str(h).strip() for h in (rows[0] if rows else [])]
    low = [h.lower() for h in head]
    if "data" not in low:
        return []
    out = []
    for r in rows[1:]:
        day, items = parse_date(_at(r, low.index("data"))), []
        for i, h in enumerate(head):
            text = _at(r, i)
            if h and text and h.lower() not in META:
                group, sep, name = h.partition(":")
                items.append({"group": group.strip(), "name": name.strip(), "text": text} if sep and group else {"group": "Inne", "name": h, "text": text})
        if day and day <= today and items:
            fatigue, comment = (_at(r, low.index(n)) if n in low else "" for n in ("zmęczenie", "komentarz"))
            out.append({"date": day.isoformat(), "fatigue": fatigue, "comment": comment, "items": items})
    return sorted(out, key=lambda x: x["date"], reverse=True)[:LOG_DAYS]


def load(refresh: bool = False, today: date | None = None) -> dict | None:
    """{today, days, training, log}; None = brak danych w obu zakładkach."""
    with google.fresh(refresh):
        b = google.sheet_values(SHEET_ID, f"{TAB_BIO}!A1:Z3000")
        t = google.sheet_values(SHEET_ID, f"{TAB_TRAIN}!A1:GZ3000")
    today = today or date.today()
    res = {"today": today.isoformat(), "days": days(bio(b), today), "training": progress(t, today), "log": log(t, today)}
    return res if res["days"] or res["log"] else None
