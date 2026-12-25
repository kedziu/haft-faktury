"""Trening z poczekalni (typ `trening`) → zakładka „Treningi” w vault-osobiste, jeden wiersz = jeden dzień.

Port `trn…` z `src/Trening.gs` w aplikacji vault (google-vault); wspólny scenariusz `trening_poczekalnia` w tests/fixtures/vault-mock.
Tę samą zakładkę uzupełnia dziennik treningowy (siła) i zegarek (`health_sync`: bieżnia, rower), więc piszemy TYLKO do pustych komórek.
"""
from __future__ import annotations

import datetime as dt
import re
import unicodedata

from . import google
from .osobiste import SHEET_ID
from .trening import META, TAB_TRAIN

ORDER = ["kardio", "klatka", "plecy", "barki", "ramiona", "nogi", "brzuch", "rehabilitacja"]   # kolejność partii w arkuszu
NEW = "+"   # wybór na karcie: załóż nową kolumnę
ADD = "&"   # przedrostek wyboru: dopisz serie do wpisu, który już jest („&” albo „&Nagłówek kolumny”)
MAX_EX, MAX_NAME, MAX_COMMENT = 40, 80, 500
# słowa, które nie świadczą o podobieństwie ćwiczeń (sprzęt, pozycja, spójniki); porównujemy pierwsze 5 liter
STOP = {"maszy", "sztan", "hantl", "hante", "wycia", "gumy", "guma", "gumam", "lina", "linki", "jedno", "obura", "siedz", "stoja",
        "lezac", "nad", "pod", "przy", "dla", "gore", "glowa"}


def _s(x) -> str:
    return " ".join(("" if x is None else str(x)).split())


def norm(x) -> str:
    s = unicodedata.normalize("NFD", _s(x).lower().replace("ł", "l"))
    return re.sub(r"\s*:\s*", ": ", "".join(c for c in s if not unicodedata.combining(c))).strip()


def split(h) -> tuple[str, str]:
    """Nagłówek „Partia: Nazwa” → (partia, nazwa); bez dwukropka partia = ''."""
    g, colon, n = _s(h).partition(":")
    return (g.strip(), n.strip()) if colon and g else ("", _s(h))


def _stems(name: str) -> list[str]:
    words = [w for w in re.split(r"[^a-z0-9]+", norm(name)) if len(w) >= 3]
    return list(dict.fromkeys(w[:5] for w in words if w[:5] not in STOP))


def similar(a: str, b: str) -> bool:
    """Czy nazwy wyglądają na to samo ćwiczenie: w tej samej partii wystarczy wspólne słowo, w innej wszystkie słowa krótszej nazwy."""
    (ga, na), (gb, nb) = split(a), split(b)
    p, q = _stems(na), _stems(nb)
    same = sum(w in q for w in p)
    return same > 0 and (norm(ga) == norm(gb) or same == min(len(p), len(q)))


_ITEM = re.compile(r"^(\+)?(?:([0-9]+(?:[.,][0-9]+)?)(?:kg)?[x×*])?([0-9]+(?:[.,][0-9]+)?(?:/[0-9]+(?:[.,][0-9]+)?)*)(s|sek|min)?\.?$", re.I)


def set_text(x) -> str:
    """Zapis serii w formacie arkusza („45x10/10” → „45×10/10”); '' = nie da się odczytać."""
    out = []
    for item in re.split(r"\s*;\s*|\s*,\s+", _s(x)):
        m = _ITEM.match(re.sub(r"\s", "", item))
        if not m or (m[1] and not m[2]):
            return ""
        unit = (m[4] or "").lower()
        out.append(((m[1] or "") + (m[2] + "×" if m[2] else "") + m[3]).replace(".", ",") + (" min" if unit == "min" else " s" if unit else ""))
    return ", ".join(out)


def _iso(x) -> str:
    s = _s(x)
    if m := re.match(r"\d{4}-\d{2}-\d{2}", s):
        return m[0]
    m = re.match(r"(\d{2})\.(\d{2})\.(\d{4})", s)
    return f"{m[3]}-{m[2]}-{m[1]}" if m else ""


def clean(doc: dict) -> tuple[dict, list[str]]:
    """JSON → ({data, zmeczenie, komentarz, cwiczenia: [{name, text}]}, błędy). Powtórzone ćwiczenie łączymy w jedną komórkę."""
    v = {"data": _s(doc.get("data")), "zmeczenie": _s(doc.get("zmeczenie")), "komentarz": _s(doc.get("komentarz")), "cwiczenia": []}
    errors = []
    if not v["data"]:
        errors.append("Brak pola „data”")
    else:
        try:
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", v["data"]):
                raise ValueError
            dt.date.fromisoformat(v["data"])
        except ValueError:
            errors.append("„data” musi mieć format RRRR-MM-DD")
    if v["zmeczenie"] and not re.fullmatch(r"10|[0-9]", v["zmeczenie"]):
        errors.append("„zmeczenie” musi być liczbą całkowitą od 0 do 10")
    if len(v["komentarz"]) > MAX_COMMENT:
        errors.append(f"„komentarz” jest za długi (maks. {MAX_COMMENT} znaków)")
    rows = doc.get("cwiczenia")
    if not isinstance(rows, list) or not rows:
        errors.append("„cwiczenia” musi być niepustą listą, np. [{\"cwiczenie\": \"Klatka: Wyciskanie płasko\", \"serie\": \"45×10/10/8\"}]")
        return v, errors
    if len(rows) > MAX_EX:
        errors.append(f"Za dużo ćwiczeń (maks. {MAX_EX})")
        return v, errors
    for i, e in enumerate(rows, 1):
        e = e if isinstance(e, dict) else {}
        g, n = split(e.get("cwiczenie"))
        name, raw = (f"{g}: {n}" if g else n), _s(e.get("serie"))
        if not n or not re.match(r"[a-ząćęłńóśźż0-9]", name, re.I) or len(name) > MAX_NAME:
            errors.append(f"Ćwiczenie {i}: brak albo niepoprawna nazwa w polu „cwiczenie”")
            continue
        text = set_text(raw)
        if not text:
            errors.append(f"{name}: nie umiem odczytać serii „{raw}” (np. 45×10/10/8, 12/10/8, +10×8/8, 45/45 s, 30 min)")
            continue
        dup = next((x for x in v["cwiczenia"] if norm(x["name"]) == norm(name)), None)
        if dup:
            dup["text"] += ", " + text
        else:
            v["cwiczenia"].append({"name": name, "text": text})
    return v, errors


def new_col(head: list[str], group: str) -> int:
    """Indeks nowej kolumny: koniec swojej partii, a nowej partii: wg ORDER (nieznana przed rehabilitacją)."""
    g, groups = norm(group), [norm(split(h)[0]) for h in head]
    if g in groups:
        return max(i for i, x in enumerate(groups) if x == g) + 1
    rank = lambda x: ORDER.index(x) if x in ORDER else len(ORDER) - 1.5  # noqa: E731
    return max((i + 1 for i, h in enumerate(head) if h and (h.lower() in META or rank(groups[i]) < rank(g))), default=0)


def _state(cur: str, text: str) -> str:
    if not cur:
        return "write"
    return "same" if (set_text(cur) or norm(cur)) == (set_text(text) or norm(text)) else "conflict"


def plan_rows(rows: list[list], v: dict, today: str, choices: list[str] | None = None, live: bool = False) -> dict:
    """Plan zapisu (czyste, jak trnPlan_). choices = wybory z karty wg kolejności ćwiczeń (nagłówek istniejącej kolumny, NEW albo '').
    Stany: write (pusta komórka), same (już wpisane), conflict (inny wpis, zostaje), new (nowa kolumna), choose (podobna już jest).
    live = trening wykonany w aplikacji (plan_treningu), często drugi tego dnia: zmęczenie = wyższe, komentarz dopisany, serie można
    dopisać wyborem ADD, a brak zmian nie jest błędem (ponowiony zapis)."""
    head = [_s(h) for h in (rows[0] if rows else [])]
    low = [h.lower() for h in head]
    errors: list[str] = []
    warnings: list[str] = []
    p = {"row": None, "is_new": True, "exercises": [], "fields": [], "columns": [], "errors": errors, "warnings": warnings}
    if "data" not in low:
        errors.append(f"Zakładka „{TAB_TRAIN}” nie ma kolumny „Data”.")
        return p
    cd = low.index("data")
    if v["data"] > today:
        errors.append("Data treningu jest z przyszłości: " + v["data"])
    dates = [(d, i) for i, r in enumerate(rows[1:], 2) if (d := _iso(r[cd]) if cd < len(r) else "")]
    mine = [i for d, i in dates if d == v["data"]]
    if len(mine) > 1:
        errors.append(f"Data {v['data']} jest w arkuszu w dwóch wierszach ({' i '.join(map(str, mine))}); popraw arkusz.")
    later, before = [i for d, i in dates if d > v["data"]], [i for d, i in dates if d < v["data"]]
    p["is_new"] = not mine
    p["row"] = mine[0] if mine else min(later) if later else max(before) + 1 if before else 2
    line = rows[p["row"] - 1] if mine else []
    cur = lambda i: _s(line[i]) if i < len(line) else ""  # noqa: E731
    cols = p["columns"]
    cols += [{"h": h, "cur": cur(i)} for i, h in enumerate(head) if h and h.lower() not in META]
    exact = lambda name: next((c for c in cols if norm(c["h"]) == norm(name)), None)  # noqa: E731

    for name, text in (("Zmęczenie", v["zmeczenie"]), ("Komentarz", v["komentarz"])):
        if not text:
            continue
        if name.lower() not in low:
            warnings.append(f"Brak kolumny „{name}”, pomijam.")
            continue
        c = cur(low.index(name.lower()))
        state = _state(c, text)
        if live and state == "conflict":
            note = name == "Komentarz"
            state = "same" if (text in c if note else c.isdigit() and int(c) >= int(text)) else "write"
            if note and state == "write":
                text = f"{c}; {text}"
        p["fields"].append({"name": name, "text": text, "state": state, "target": name, "current": c, "similar": []})

    for i, e in enumerate(v["cwiczenia"]):
        name, text = e["name"], e["text"]
        group, short = split(name)
        pick = (choices or [])[i] if i < len(choices or []) else ""
        add = live and pick.startswith(ADD)
        pick = pick[len(ADD):] if add else pick
        x = {"name": name, "text": text, "state": "", "target": "", "current": "", "similar": []}
        hit = exact(name)
        if not hit:   # ta sama nazwa pod inną partią (albo bez partii w JSON)
            same = [c for c in cols if norm(split(c["h"])[1]) == norm(short)]
            if len(same) == 1:
                hit = same[0]
                if group:
                    warnings.append(f"„{name}” trafi do istniejącej kolumny „{hit['h']}”.")
        if not hit:
            x["similar"] = [c["h"] for c in cols if similar(name, c["h"])]
            if pick and pick != NEW:
                hit = exact(pick)
                if not hit:
                    errors.append(f"Nie ma już kolumny „{pick}”. Odśwież pulpit.")
        if hit:
            x["target"], x["current"], x["state"] = hit["h"], hit["cur"], _state(hit["cur"], text)
            if live and x["state"] == "conflict":
                if hit["cur"].endswith(", " + text):   # ponowiony zapis po zerwanym połączeniu
                    x["state"] = "same"
                elif add:
                    x["state"], x["text"] = "write", f"{hit['cur']}, {text}"
        else:
            g = next((q for c in cols if norm(q := split(c["h"])[0]) == norm(group)), "")   # pisownia partii jak w arkuszu
            x["target"] = f"{g or group[:1].upper() + group[1:]}: {short}"
            x["state"] = "choose" if x["similar"] and pick != NEW else "new"
            if not group:
                errors.append(f"„{name}”: nie ma takiej kolumny, a do nowej potrzebna jest partia, np. „Klatka: {name}”")
            elif not g and norm(group) not in ORDER:
                warnings.append("Nowa partia: " + group)
        if not live and re.fullmatch(r"[1-5]×[0-9]+", text):
            warnings.append(f"{name}: „{text}” znaczy {text[0]} kg i jedna seria, nie liczba serii. Sprawdź.")
        p["exercises"].append(x)

    seen = set()
    for x in p["exercises"]:
        if x["state"] == "choose":
            continue
        if x["target"] in seen:
            errors.append(f"Dwa ćwiczenia trafiają do tej samej kolumny „{x['target']}”.")
        seen.add(x["target"])
    kardio = lambda h: h.lower().startswith("kardio:")  # noqa: E731
    if any(kardio(x["target"]) and x["state"] in ("write", "new", "choose") for x in p["exercises"]):
        warnings += [f"Tego dnia jest już {c['h']} {c['cur']}. Sprawdź, czy to nie to samo kardio (np. z zegarka)."
                     for c in cols if kardio(c["h"]) and c["cur"]]
    if not live and not errors and all(x["state"] in ("same", "conflict") for x in p["exercises"] + p["fields"]):
        errors.append(f"Nie ma nic do dopisania: ten trening jest już w arkuszu (wiersz {p['row']}).")
    return p


def _today() -> str:
    from .health_sync import TZ
    return dt.datetime.now(TZ).date().isoformat()


def plan(v: dict, choices: list[str] | None = None, fresh: bool = True, live: bool = False) -> dict:
    with google.fresh(fresh):
        rows = google.sheet_values(SHEET_ID, f"{TAB_TRAIN}!A1:GZ3000")
    return plan_rows(rows, v, _today(), choices, live)


def commit(v: dict, choices: list[str] | None = None, live: bool = False) -> dict:
    """Zapis po zatwierdzeniu: plan na świeżym stanie → nowe kolumny → wiersz dnia → puste komórki → weryfikacja odczytem.
    Wypełnionych komórek nie zmienia (skipped). Blokada wspólna z zapisem z zegarka."""
    from . import health_sync as hs
    with hs._lock:
        p = plan(v, choices, live=live)
        if p["errors"]:
            raise ValueError("\n".join(p["errors"]))
        if left := [x["name"] for x in p["exercises"] if x["state"] == "choose"]:
            raise ValueError("Wybierz kolumnę dla: " + ", ".join(left))
        items = p["fields"] + p["exercises"]
        todo = [x for x in items if x["state"] in ("write", "new")]
        sh = hs.Sheet(TAB_TRAIN, False)
        try:
            for x in todo:
                if x["state"] == "new":
                    sh.add_column(x["target"], new_col(sh.head, split(x["target"])[0]))
            day, at = dt.date.fromisoformat(v["data"]), {_s(h).lower(): i for i, h in enumerate(sh.head)}
            sh.write(day, {at[x["target"].lower()]: int(x["text"]) if x["target"] == "Zmęczenie" else x["text"] for x in todo})
            sh.verify()
        finally:
            google.refresh_sheet(SHEET_ID)
        return {"tab": TAB_TRAIN, "row": sh.dates[day] + 1, "written": [x["target"] for x in todo],
                "skipped": [x["target"] for x in items if x["state"] == "conflict"]}
