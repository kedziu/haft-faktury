"""Osobiste › Zdrowie › Treningi: plan treningu z poczekalni, wykonywany w aplikacji (minutnik i odhaczanie serii: app/static/plan.js).

Port `src/Plan.gs` z aplikacji vault (google-vault); wspólny scenariusz `plan_treningu` w tests/fixtures/vault-mock.
Trener (czat) wgrywa do 00-inbox JSON typu `plan-treningu`, jeden plik = jeden trening. Plan nic nie zapisuje, więc nie wymaga zatwierdzania.
„Zapisz w historii” dopisuje wykonane serie do zakładki „Treningi” (trening_write) i przenosi plan do `przetworzone`.
"""
from __future__ import annotations

import datetime as dt
import re

from . import google, trening_write as tw
from .osobiste import SHEET_ID
from .trening import META, TAB_TRAIN

REST, MIN_REST, MAX_SETS, MAX_NOTE = 90, 15, 20, 300
_NUM = r"[0-9]+(?:[.,][0-9]+)?"
_REST = re.compile(rf"({_NUM})\s*(s|sek|min)?\.?", re.I)
_REPS = re.compile(rf"({_NUM})(?:\s*(?:-|–|do)\s*({_NUM}))?\s*(s|sek|min)?\.?", re.I)
_KG = re.compile(rf"(\+)?\s*({_NUM})\s*(?:kg)?", re.I)


def _num(x: str) -> int | float:
    f = float(x.replace(",", "."))
    return int(f) if f == int(f) else f


def rest_s(x) -> int | None:
    """„90 s”, „2 min” albo liczba sekund → sekundy; None = brak. ValueError, gdy nie da się odczytać (samo „2” to raczej minuty)."""
    s = tw._s(x)
    if not s:
        return None
    m = _REST.fullmatch(s)
    unit = (m[2] or "").lower() if m else ""
    v = int(_num(m[1]) * (60 if unit == "min" else 1) + 0.5) if m else 0
    if not m or (not unit and v < MIN_REST):
        raise ValueError(s)
    return v


def clean(doc: dict) -> tuple[dict, list[str]]:
    """JSON → ({data, tytul, uwagi, cwiczenia: [{name, sets, lo, hi, unit, weight, plus, rest, note}]}, błędy); opis pól przy `plnClean_`."""
    v = {"data": tw._s(doc.get("data")), "tytul": tw._s(doc.get("tytul")) or "Trening", "uwagi": tw._s(doc.get("uwagi")), "cwiczenia": []}
    errors: list[str] = []
    if not v["data"]:
        errors.append("Brak pola „data”")
    else:
        try:
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", v["data"]):
                raise ValueError
            dt.date.fromisoformat(v["data"])
        except ValueError:
            errors.append("„data” musi mieć format RRRR-MM-DD")
    rows = doc.get("cwiczenia")
    if not isinstance(rows, list) or not rows:
        errors.append("„cwiczenia” musi być niepustą listą, np. [{\"cwiczenie\": \"Klatka: Wyciskanie płasko\", \"serie\": 4, "
                      "\"powtorzenia\": \"8-10\", \"ciezar\": 45, \"przerwa\": \"3 min\"}]")
        return v, errors
    if len(rows) > tw.MAX_EX:
        errors.append(f"Za dużo ćwiczeń (maks. {tw.MAX_EX})")
        return v, errors
    for i, e in enumerate(rows, 1):
        e = e if isinstance(e, dict) else {}
        g, n = tw.split(e.get("cwiczenie"))
        name = f"{g}: {n}" if g else n
        if not n or not re.match(r"[a-ząćęłńóśźż0-9]", name, re.I) or len(name) > tw.MAX_NAME:
            errors.append(f"Ćwiczenie {i}: brak albo niepoprawna nazwa w polu „cwiczenie”")
            continue
        sets, reps, kg = tw._s(e.get("serie")), _REPS.fullmatch(tw._s(e.get("powtorzenia"))), _KG.fullmatch(tw._s(e.get("ciezar")))
        try:
            rest, bad_rest = rest_s(e.get("przerwa")), False
        except ValueError:
            rest, bad_rest = None, True
        if not g:
            errors.append(f"{name}: dodaj partię, np. „Klatka: {n}”")
        elif any(tw.norm(x["name"]) == tw.norm(name) for x in v["cwiczenia"]):
            errors.append(f"{name}: to ćwiczenie jest w planie dwa razy")
        elif not re.fullmatch(r"[0-9]+", sets) or not 1 <= int(sets) <= MAX_SETS:
            errors.append(f"{name}: „serie” to liczba serii od 1 do {MAX_SETS}")
        elif not reps:
            errors.append(f"{name}: nie umiem odczytać „powtorzenia” (np. \"8-10\", 12, \"45 s\", \"25 min\")")
        elif tw._s(e.get("ciezar")) and not kg:
            errors.append(f"{name}: „ciezar” to liczba kilogramów, np. 45 albo \"+10\" przy masie ciała")
        elif bad_rest:
            errors.append(f"{name}: „przerwa” podaj z jednostką, np. \"90 s\" albo \"2 min\"")
        else:
            unit, lo, weight = (reps[3] or "").lower(), _num(reps[1]), _num(kg[2]) if kg else 0
            v["cwiczenia"].append({"name": name, "sets": int(sets), "lo": lo, "hi": _num(reps[2]) if reps[2] else lo,
                                   "unit": "min" if unit == "min" else "s" if unit else "", "weight": weight or None,
                                   "plus": bool(weight and kg[1]), "rest": REST if rest is None else rest, "note": tw._s(e.get("uwagi"))[:MAX_NOTE]})
    return v, errors


def last(rows: list[list], name: str) -> dict | None:
    """Ostatni wpis ćwiczenia w „Treningi” {date, text}. Kolumna jak przy zapisie: ta sama nazwa, a bez niej jedyna o tej nazwie w innej partii."""
    head = [str(h) for h in (rows[0] if rows else [])]
    low = [h.strip().lower() for h in head]
    if "data" not in low:
        return None
    col = next((i for i, h in enumerate(head) if tw.norm(h) == tw.norm(name)), -1)
    if col < 0:
        same = [i for i, h in enumerate(head) if tw.norm(tw.split(h)[1]) == tw.norm(tw.split(name)[1])]
        col = same[0] if len(same) == 1 else -1
    if col < 0:
        return None
    cd = low.index("data")
    done = [(tw._iso(r[cd]), str(r[col]).strip()) for r in rows[1:] if col < len(r) and cd < len(r)]
    done = [x for x in done if x[0] and x[1]]
    return dict(zip(("date", "text"), max(done, key=lambda x: x[0]))) if done else None


def plans() -> dict:
    """{today, plans: [{id, date, title, note, exercises, errors}], columns}: plany czekające w 00-inbox (jak `planyApi`)."""
    from . import poczekalnia as p
    res: dict = {"today": tw._today(), "plans": [], "columns": []}
    for f in p._files(p.inbox_id()):
        if not f["name"].lower().endswith(".json"):
            continue
        doc, errs = p.parse(google.drive_text(f["id"], f.get("mimeType", "")))
        if errs or p.type_key(doc.get("typ")) != "plan-treningu":
            continue
        v, errs = clean(doc)
        res["plans"].append({"id": f["id"], "base": p.base_name(f["name"]), "date": v["data"], "title": v["tytul"], "note": v["uwagi"],
                             "exercises": v["cwiczenia"], "errors": errs})
    if not res["plans"]:
        return res
    res["plans"].sort(key=lambda x: (x["date"], x["base"]))
    with google.fresh():
        rows = google.sheet_values(SHEET_ID, f"{TAB_TRAIN}!A1:GZ3000")
    res["columns"] = [h for x in (rows[0] if rows else []) if (h := str(x).strip()) and h.lower() not in META]
    for x in res["plans"]:
        for e in x["exercises"]:
            e["last"] = last(rows, e["name"])
    return res


def _result(result) -> dict:
    v, errors = tw.clean(result if isinstance(result, dict) else {})
    if errors:
        raise ValueError("\n".join(errors))
    return v


def check(result: dict, choices: list[str] | None = None) -> dict:
    """Podgląd zapisu: co trafi do której kolumny (result = jak JSON typu `trening`)."""
    p = tw.plan(_result(result), choices, live=True)
    return {k: p[k] for k in ("row", "exercises", "columns", "errors", "warnings")}


def finish(item_id: str, result: dict, choices: list[str] | None = None) -> dict:
    """Koniec treningu: zapis do „Treningi”, potem plan do `przetworzone`. Powtórzenie po zerwanym połączeniu jest bezpieczne
    (to, co już zapisane, nie zapisze się drugi raz), a brak planu w poczekalni nie blokuje zapisu wykonanych serii."""
    from . import poczekalnia as p
    res = tw.commit(_result(result), choices, live=True)
    try:
        folder, j, group = p._set(item_id)
        doc, _ = p.parse(google.drive_text(j["id"], j.get("mimeType", "")))
        if p.type_key((doc or {}).get("typ")) == "plan-treningu":
            p._move(folder, p.DONE, group)
    except Exception as e:   # noqa: BLE001 — trening jest już zapisany
        res["note"] = f"Plan nie został przeniesiony do „przetworzone”: {e}"
    return res


def reject(item_id: str) -> None:
    from . import poczekalnia as p
    p.reject(item_id)
