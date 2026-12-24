"""Osobiste › BIO i Treningi: gotowość na dziś i trening kontra regeneracja (tylko odczyt).

Port `src/Trening.gs` z aplikacji vault (google-vault); wspólny scenariusz `gotowosc` w tests/fixtures/vault-mock pilnuje
zgodności. Źródło: zakładki „BIO” (zegarek) i „Treningi” (siłownia) w vault-osobiste, jeden wiersz = jeden dzień.
Wynik `stats()` ma ten sam kształt co `gymApi` (rysuje go app/static/zdrowie.js).
"""
from __future__ import annotations

import math
import re
from datetime import date, timedelta

from . import google
from .osobiste import SHEET_ID, parse_date

TAB_BIO, TAB_TRAIN = "BIO", "Treningi"
WINDOW = 31          # tyle ostatnich dni pokazuje wykres
BASE_DAYS = 14       # średnia własna z tylu poprzednich dni
BASE_MIN = 5         # mniej pomiarów = jeszcze nie ma średniej
CUT_SLEEP_MIN = 240  # krótszy zapis snu = ucięty: nie wchodzi do średniej ani do wyniku
TRAIN_LOOKBACK = 3   # zmęczenie z ostatniego dnia treningowego, najwyżej sprzed tylu dni
GOOD, FAIR = 80, 60
MAX = {"sleep": 35, "rhr": 25, "hrv": 20, "fatigue": 10}   # razem 90; wynik to % punktów z dostępnych części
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
    """Zakładka „BIO” → [{date, sleepMin, deep, rem, light, steps, hrv, rhr, cut}]; date = dzień obudzenia, light = reszta snu (None bez faz)."""
    head = [str(h).strip().lower() for h in (rows[0] if rows else [])]

    def col(name: str) -> int:
        return next((i for i, h in enumerate(head) if h.startswith(name)), -1)
    c_deep, c_rem, c_steps = col("sen głęboki"), col("sen rem"), col("kroki")
    c_date, c_sleep, c_rhr, c_hrv, c_note = (col(n) for n in ("data", "sen razem", "tętno spoczynkowe", "hrv", "uwagi"))
    out = []
    for r in rows[1:] if c_date >= 0 else []:
        day, sleep = parse_date(_at(r, c_date)), _min(_at(r, c_sleep))
        deep, rem = _min(_at(r, c_deep)), _min(_at(r, c_rem))
        light = None if None in (sleep, deep, rem) or deep + rem > sleep else sleep - deep - rem
        if day:
            out.append({"date": day, "sleepMin": sleep, "deep": deep, "rem": rem, "light": light, "steps": _num(_at(r, c_steps)),
                        "hrv": _num(_at(r, c_hrv)), "rhr": _num(_at(r, c_rhr)),
                        "cut": sleep is not None and (sleep < CUT_SLEEP_MIN or "ucięt" in _at(r, c_note).lower())})
    return out


def cell(text: str) -> tuple[int, bool, float, float]:
    """(serie, czy z ciężarem, objętość kg × powt., minuty kardio). Pozycje rozdziela „, ”: „45×10/8” ciężar × powtórzenia,
    „+10×8” masa ciała z dociążeniem, „12/10/8” masa ciała, „45/45 s” serie na czas, „35 min” kardio."""
    sets, load, volume, cardio = 0, False, 0.0, 0.0
    for item in re.split(r"[,;]\s+", text):
        m = _ITEM.fullmatch(item.strip())
        if not m:
            continue
        reps, unit = [float(v.strip().replace(",", ".")) for v in m[2].split("/")], (m[3] or "").lower()
        if unit == "min":
            cardio += sum(reps)
            continue
        sets += len(reps)
        if m[1] and not unit:
            load, volume = True, volume + float(m[1].replace(",", ".")) * sum(reps)
    return sets, load, volume, cardio


def sessions(rows: list[list]) -> list[dict]:
    """Zakładka „Treningi” → [{date, groups, sets, volume, cardio, fatigue}]; volume None = trening bez ciężarów.
    Każda kolumna poza META to ćwiczenie „Kategoria: Nazwa”; zestaw ćwiczeń jest dowolny, nowa kolumna liczy się sama."""
    head = [str(h).strip() for h in (rows[0] if rows else [])]
    low = [h.lower() for h in head]
    if "data" not in low:
        return []
    c_date, c_fat = low.index("data"), low.index("zmęczenie") if "zmęczenie" in low else -1
    cols = [(i, h.split(":")[0].strip() if h.find(":") > 0 else "Inne") for i, h in enumerate(head)
            if h and low[i] not in META and not low[i].startswith(SKIP_GROUP)]
    out = []
    for r in rows[1:]:
        day, fatigue = parse_date(_at(r, c_date)), _num(_at(r, c_fat))
        groups, sets, load, volume, cardio = [], 0, False, 0.0, 0.0
        for i, g in cols:
            t = _at(r, i)
            if t:
                n, w, v, c = cell(t)
                sets, load, volume, cardio = sets + n, load or w, volume + v, cardio + c
                if g not in groups:
                    groups.append(g)
        if day and (groups or fatigue is not None):
            out.append({"date": day, "groups": groups, "sets": sets, "volume": None if sets and not load else _round(volume),
                        "cardio": _round(cardio), "fatigue": fatigue})
    return out


def _base(by: dict, day: date, key: str) -> float | None:
    v = []
    for i in range(1, BASE_DAYS + 1):
        d = by.get(day - timedelta(days=i))
        if d and d[key] is not None and not (key == "sleepMin" and d["cut"]):
            v.append(d[key])
    return sum(v) / len(v) if len(v) >= BASE_MIN else None


def _has_night(d: dict | None) -> bool:
    return bool(d) and (d["sleepMin"] is not None or d["hrv"] is not None)


def ready(by: dict, train: list[dict], day: date) -> dict:
    """Gotowość rano danego dnia: części z punktami i wynik 0–100 (None + reason, gdy nie da się policzyć)."""
    night, prev = by.get(day) or {}, day - timedelta(days=1)
    parts = []

    def add(key, value, avg, on, lost, skip=""):   # avg=True: część bez średniej (zmęczenie)
        ok = not skip and value is not None and avg is not None
        parts.append({"key": key, "value": value, "avg": None if avg is None or avg is True else _round(avg * 10) / 10,
                      "on": on.isoformat() if on else None, "max": MAX[key],
                      "pts": _round(max(0, min(MAX[key], MAX[key] - lost(value, avg)))) if ok else None,
                      "skip": "" if ok else skip or ("brak danych" if value is None else "za mało dni do średniej")})
    add("sleep", night.get("sleepMin"), _base(by, day, "sleepMin"), day,
        lambda v, a: 15 * max(0, a - v) / 60, "ucięty zapis" if night.get("cut") else "")   # 15 pkt za godzinę poniżej średniej
    add("hrv", night.get("hrv"), _base(by, day, "hrv"), day,
        lambda v, a: max(0, (a - v) / a * 100 - 5))                                         # 1 pkt za 1%, pierwsze 5% bez straty
    add("rhr", (by.get(prev) or {}).get("rhr"), _base(by, prev, "rhr"), prev,
        lambda v, a: 4 * max(0, v - a - 1))                                                 # wartość dnia jest znana dopiero nazajutrz
    past = [s for s in train if s["fatigue"] is not None and day - timedelta(days=TRAIN_LOOKBACK) <= s["date"] < day]
    last = max(past, key=lambda s: s["date"]) if past else None
    add("fatigue", last and last["fatigue"], True, last and last["date"], lambda v, a: 2 * max(0, v - 4))   # do 4/10 bez straty

    used = [p for p in parts if p["pts"] is not None]
    res = {"date": day.isoformat(), "parts": parts, "score": None, "level": "", "reason": ""}
    if not _has_night(night):
        res["reason"] = "brak danych z nocy"
    elif not any(p["key"] in ("sleep", "hrv") for p in used):
        res["reason"] = "ucięty zapis snu" if night["cut"] else "za mało dni do średniej"
    else:
        res["score"] = _round(100 * sum(p["pts"] for p in used) / sum(p["max"] for p in used))
        res["level"] = "good" if res["score"] >= GOOD else "fair" if res["score"] >= FAIR else "low"
    return res


def stats(days: list[dict], train: list[dict], today: date) -> dict | None:
    """Całość dla widoku: gotowość z ostatniej zapisanej nocy (`late` = ile dni temu) i ostatnie WINDOW dni; None = brak danych."""
    by, by_train = {d["date"]: d for d in days}, {}
    for s in train:
        by_train.setdefault(s["date"], s)
    seen = [d for d in [*by, *by_train] if d <= today]
    if not seen:
        return None
    trained = sorted(d for d in by_train if d <= today)
    nights = [d for d in by if d <= today and _has_night(by[d])]
    start = max(min(seen), today - timedelta(days=WINDOW - 1))
    out = []
    for i in range((today - start).days + 1):
        d = start + timedelta(days=i)
        n, r, s = by.get(d) or {}, ready(by, train, d), by_train.get(d)
        # dzień bez wiersza między pierwszym a ostatnim wpisem = wolny (0); poza tym zakresem nie wiadomo (None)
        none = 0 if trained and trained[0] <= d <= trained[-1] else None
        out.append({"date": d.isoformat(), "score": r["score"], "level": r["level"], "sleepMin": n.get("sleepMin"),
                    "deep": n.get("deep"), "rem": n.get("rem"), "light": n.get("light"), "steps": n.get("steps"),
                    "cut": n.get("cut", False), "hrv": n.get("hrv"), "rhr": n.get("rhr"), "sets": s["sets"] if s else none, "volume": s["volume"] if s else none,
                    "cardio": s["cardio"] if s else none, "groups": s["groups"] if s else []})
    last = max(nights) if nights else today
    return {"today": today.isoformat(), "from": start.isoformat(), "late": (today - last).days, "ready": ready(by, train, last), "days": out}


def load(refresh: bool = False, today: date | None = None) -> dict | None:
    with google.fresh(refresh):
        b = google.sheet_values(SHEET_ID, f"{TAB_BIO}!A1:Z3000")
        t = google.sheet_values(SHEET_ID, f"{TAB_TRAIN}!A1:GZ3000")
    return stats(bio(b), sessions(t), today or date.today())
