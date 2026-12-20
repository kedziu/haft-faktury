"""Dodaj lot — port `flightMetaApi` / `flightPlan_` / `flightCommitApi` z aplikacji vault (google-vault, `src/Code.gs`).

LOGBOOK (arkusz logbooka w vault/03-samolot, zakładka `LOGBOOK`): lot zawsze NA KOŃCU — pierwszy wiersz po ostatnim z datą.
„No.” i „Model” (formuła z Settings) są już w wierszu — nie nadpisujemy. Daty i godziny zapisujemy jako liczby (numer seryjny
dnia, ułamek doby), bo formaty komórek są gotowe; „Block Time” = lądowanie − start. Listy (kategoria, warunki, rodzaj, funkcja,
rejestracje) z zakładki `Settings` (B4:H).
JourneyBook (arkusz POT SP-AOX): tylko loty SP-AOX z zaznaczonym „JourneyBook”, na końcu (po ostatnim wierszu z datą w A).
Kolumny po nagłówkach w wierszu „Column 1”: dep, arr, time (= arr − dep, formuła), fuel/oil (opcjonalnie), „total Time”
(= total Time poprzedniego wpisu + time). Kolumn poza tabelą (notatki) nie ruszamy.
Zapis: plan → zgoda → zapis → weryfikacja odczytem (tylko kolumny wpisywane przez nas); przy błędzie czyścimy wpisane komórki.
"""
from __future__ import annotations

import re
import threading
from datetime import date, timedelta

from . import google
from .vault_write import col_letter, parse_num

LOGBOOK_ID = "1Z2rbyNs2NhdXHNYD6oMsqnlhkoNXmT0bMuaydNW0pIw"
LOGBOOK_TAB, SETTINGS_TAB = "LOGBOOK", "Settings"
POT_ID = "1MgWcW-teXm359awBfMzWaYR0x20tRVC_Rnmp_ewLuFw"
JOURNEY_TAB = "JourneyBook"
AOX = "SP-AOX"
DEFAULTS = {"cat": "SE", "cond": "Day", "cmd": "Kędzierski Grzegorz", "aox_type": "Acro"}
JOURNEY_SUM_LAST_ROW = 212   # =SUM(D5:D212) w nagłówku JourneyBook
COLUMNS = ["No.", "Date", "Model", "Reg", "Place", "Time", "Place2", "Time2", "Block Time", "LDGs", "Aircraft Cat",
           "Flight Condition", "Flight Type", "Pilot Function", "Commander Name", "Remarks"]
LOGBOOK_COLS = [("date", "Date", "date"), ("reg", "Reg", "reg"), ("place", "Place", "place"), ("time", "Time", "time"),
                ("place2", "Place2", "place2"), ("time2", "Time2", "time2"), ("block", "Block Time", "block time"),
                ("ldgs", "LDGs", "ldgs"), ("cat", "Aircraft Cat", "aircraft cat"), ("cond", "Flight Condition", "flight condition"),
                ("type", "Flight Type", "flight type"), ("func", "Pilot Function", "pilot function"),
                ("cmd", "Commander Name", "commander name"), ("remarks", "Remarks", "remarks")]
EPOCH = date(1899, 12, 30)
_lock = threading.Lock()


class FlightError(Exception):
    pass


# ─────────────────────────── pomocnicze ───────────────────────────

def _h(x) -> str:
    return " ".join(re.sub(r"[:：]\s*$", "", str("" if x is None else x)).lower().split())


def serial(iso: str) -> int:
    return (date.fromisoformat(iso) - EPOCH).days


def from_serial(n) -> str:
    return (EPOCH + timedelta(days=round(float(n)))).isoformat()


def parse_hm(s) -> int | None:
    m = re.match(r"^(\d{1,2}):(\d{2})$", str(s or "").strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return None
    return int(m.group(1)) * 60 + int(m.group(2))


def fmt_hm(mins: int) -> str:
    return f"{mins // 60}:{mins % 60:02d}"


def fmt_hh(mins: int) -> str:
    return f"{mins // 60:02d}:{mins % 60:02d}"


def cell_iso(raw, disp="") -> str:
    """Data z komórki: numer seryjny (UNFORMATTED_VALUE), tekst RRRR-MM-DD albo tekst wyświetlany DD.MM.RRRR / DD-MM-RRRR."""
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return from_serial(raw)
    for s in (str(raw or ""), str(disp or "")):
        if re.match(r"^\d{4}-\d{2}-\d{2}", s):
            return s[:10]
        m = re.match(r"^(\d{1,2})[./-](\d{1,2})[./-](\d{4})$", s.strip())
        if m:
            try:
                return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
            except ValueError:
                return ""
    return ""


def cell_min(raw, disp="") -> int | None:
    """Godzina z komórki: ułamek doby albo tekst GG:MM."""
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return round(float(raw) * 1440)
    m = re.match(r"^(\d{1,3}):(\d{2})", str(disp or raw or "").strip())
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def _cell(g: list, r: int, c: int):
    """g: wiersze 0-based, r/c: numery 1-based."""
    return g[r - 1][c - 1] if 0 < r <= len(g) and 0 < c <= len(g[r - 1]) else ""


def _blank(x) -> bool:
    return x is None or str(x).strip() == ""


def defaults(v: dict) -> dict:
    """Puste pole dostaje wartość domyślną: kategoria SE, warunki Day, dowódca; na SP-AOX rodzaj lotu Acro (flightDefaults_)."""
    o = dict(v)
    for k in ("cat", "cond", "cmd"):
        if _blank(o.get(k)):
            o[k] = DEFAULTS[k]
    if _blank(o.get("type")) and str(o.get("reg") or "").strip().upper() == AOX:
        o["type"] = DEFAULTS["aox_type"]
    return o


# ─────────────────────────── odczyt arkuszy ───────────────────────────

def lists(fresh: bool = False) -> dict:
    with google.fresh(fresh):
        v = google.sheet_values(LOGBOOK_ID, f"{SETTINGS_TAB}!B4:H500", formatted=True)
    col = lambda i: [str(r[i]).strip() for r in v if i < len(r) and str(r[i]).strip()]  # noqa: E731
    planes = {}
    for r in v:
        reg = str(r[6]).strip() if len(r) > 6 else ""
        if reg:
            planes[reg] = str(r[5]).strip() if len(r) > 5 else ""
    return {"cat": col(0), "cond": col(1), "type": col(2), "func": col(3), "planes": planes, "regs": list(planes)}


def _logbook(fresh: bool = True) -> dict:
    rng = f"{LOGBOOK_TAB}!A1:P6000"
    with google.fresh(fresh):
        raw = google.sheet_values(LOGBOOK_ID, rng, formatted=False)
        disp = google.sheet_values(LOGBOOK_ID, rng)
        fml = google.sheet_links(LOGBOOK_ID, rng)
    head = [_h(x) for x in (raw[0] if raw else [])] + [""] * 16
    idx = {}
    for key, label, name in LOGBOOK_COLS:
        if name not in head:
            raise FlightError(f"LOGBOOK: brak kolumny „{label}”.")
        idx[key] = head.index(name) + 1
    idx["no"] = head.index("no.") + 1 if "no." in head else 1
    idx["model"] = head.index("model") + 1 if "model" in head else 3
    last = 1
    for r in range(len(raw), 1, -1):
        if not _blank(_cell(raw, r, idx["date"])):
            last = r
            break
    return {"raw": raw, "disp": disp, "fml": fml, "idx": idx, "last": last, "target": last + 1}


def _journey(fresh: bool = True) -> dict:
    rng = f"{JOURNEY_TAB}!A1:Z800"
    with google.fresh(fresh):
        raw = google.sheet_values(POT_ID, rng, formatted=False)
        disp = google.sheet_values(POT_ID, rng)
    header = next((i + 1 for i, r in enumerate(raw) if r and _h(r[0]) == "column 1"), 0)
    if not header:
        raise FlightError("JourneyBook: nie znalazłem wiersza nagłówka („Column 1”).")
    heads = [_h(x) for x in raw[header - 1]]
    col = lambda *names: next((i + 1 for i, h in enumerate(heads) if h in names), 0)  # noqa: E731
    cols = {"date": 1, "dep": col("dep"), "arr": col("arr"), "time": col("time"), "fuel": col("fuel"), "oil": col("oil"),
            "total": col("total time", "razem", "razem (h)", "total")}
    for k, label in (("dep", "dep"), ("arr", "arr"), ("time", "time"), ("total", "total Time")):
        if not cols[k]:
            raise FlightError(f"JourneyBook: brak kolumny „{label}” w wierszu nagłówka.")
    last = header
    for r in range(len(raw), header, -1):
        if not _blank(_cell(raw, r, 1)):
            last = r
            break
    prev = 0
    for r in range(last, header - 1, -1):
        if not _blank(_cell(raw, r, cols["total"])):
            prev = r
            break
    return {"raw": raw, "disp": disp, "header": header, "last": last, "target": last + 1, "prev": prev, "cols": cols,
            "width": cols["total"], "head": [str(_cell(disp, header, c)) for c in range(1, cols["total"] + 1)]}


def _row_disp(g: list, r: int, width: int) -> list[str]:
    return [str(_cell(g, r, c)) for c in range(1, width + 1)]


# ─────────────────────────── walidacja i plan ───────────────────────────

def _on(x) -> bool:
    return x is True or str(x).strip().lower() in ("true", "on", "1", "tak")


def validate(v: dict, ls: dict) -> tuple[dict, list[str], list[str]]:
    """Jak validateFlight_: (wartości, błędy, ostrzeżenia)."""
    v = defaults(v)
    errors, warnings, o = [], [], {}
    s = lambda k: str(v.get(k) if v.get(k) is not None else "").strip()  # noqa: E731
    o["date"] = s("date")
    try:
        date.fromisoformat(o["date"])
        ok = bool(re.match(r"^\d{4}-\d{2}-\d{2}$", o["date"]))
    except ValueError:
        ok = False
    if not ok:
        errors.append("Data: podaj poprawną datę.")
    o["reg"] = s("reg").upper()
    if not o["reg"]:
        errors.append("Samolot: wybierz rejestrację.")
    elif o["reg"] not in ls["regs"]:
        errors.append(f"Samolot: rejestracja „{o['reg']}” nie jest na liście w Settings (LOGBOOK).")
    o["place"] = s("place")
    o["place2"] = s("place2") or o["place"]
    if not o["place"]:
        errors.append("Skąd: podaj lotnisko startu.")
    o["start"], o["end"] = parse_hm(s("time")), parse_hm(s("time2"))
    if o["start"] is None:
        errors.append("Start: podaj godzinę w formacie GG:MM.")
    if o["end"] is None:
        errors.append("Lądowanie: podaj godzinę w formacie GG:MM.")
    o["block"] = None
    if o["start"] is not None and o["end"] is not None:
        o["block"] = o["end"] - o["start"]
        if o["block"] < 0:
            o["block"] += 1440
            warnings.append("Lądowanie jest „wcześniej” niż start — policzyłem lot przez północ.")
        if o["block"] == 0:
            errors.append("Czas lotu wynosi 0 — sprawdź godziny.")
        elif o["block"] > 240:
            warnings.append(f"Czas lotu {fmt_hm(o['block'])} — to długo, sprawdź godziny.")
    try:
        o["ldgs"] = int(s("ldgs") or "1")
        if not 0 <= o["ldgs"] <= 99:
            raise ValueError
    except ValueError:
        o["ldgs"] = 1
        errors.append("Lądowania: podaj liczbę 0–99.")
    for key, label in (("cat", "Kategoria"), ("cond", "Warunki"), ("type", "Rodzaj lotu"), ("func", "Funkcja")):
        o[key] = s(key)
        if not o[key]:
            errors.append(f"{label}: wybierz wartość.")
        elif o[key] not in ls[key]:
            hit = next((x for x in ls[key] if x.lower() == o[key].lower()), None)
            if hit:
                o[key] = hit
            else:
                errors.append(f"{label}: „{o[key]}” nie jest na liście w Settings.")
    o["cmd"] = s("cmd")
    if not o["cmd"]:
        errors.append("Dowódca: podaj imię i nazwisko.")
    o["remarks"] = s("remarks")
    o["journey"] = o["reg"] == AOX and _on(v.get("journey"))
    for key, label in (("fuel", "Paliwo"), ("oil", "Olej")):
        o[key] = None if s(key) == "" else parse_num(s(key))
        if s(key) != "" and (o[key] is None or o[key] < 0):
            errors.append(f"{label}: podaj liczbę litrów.")
    o["model"] = ls["planes"].get(o["reg"], "")
    return o, errors, warnings


def plan(values: dict, fresh: bool = True) -> dict:
    """Co i gdzie zostanie dopisane (nic nie zapisuje)."""
    ls = lists(fresh)
    o, errors, warnings = validate(values, ls)
    lb = _logbook(fresh)
    idx, raw, disp = lb["idx"], lb["raw"], lb["disp"]
    if not errors:
        for r in range(2, lb["last"] + 1):
            if (cell_iso(_cell(raw, r, idx["date"]), _cell(disp, r, idx["date"])) == o["date"]
                    and str(_cell(raw, r, idx["reg"])).strip() == o["reg"]
                    and cell_min(_cell(raw, r, idx["time"]), _cell(disp, r, idx["time"])) == o["start"]):
                errors.append(f"Taki lot już jest w LOGBOOK (wiersz {r}: {o['date']}, {o['reg']}, start {fmt_hh(o['start'])}).")
        ld = cell_iso(_cell(raw, lb["last"], idx["date"]), _cell(disp, lb["last"], idx["date"]))
        if ld and o["date"] < ld:
            warnings.append(f"Ten lot jest starszy niż ostatni wpis w LOGBOOK ({ld}) — zostanie dopisany na końcu, jak prosisz.")
    no = str(_cell(disp, lb["target"], idx["no"]))
    t = lb["target"]
    has_model = str(_cell(lb["fml"], t, idx["model"])).startswith("=")
    preview = [no, o["date"], o["model"] or "(z formuły)", o["reg"], o["place"], fmt_hh(o["start"]) if o["start"] is not None else "",
               o["place2"], fmt_hh(o["end"]) if o["end"] is not None else "", fmt_hm(o["block"]) if o["block"] else "",
               str(o["ldgs"]), o["cat"], o["cond"], o["type"], o["func"], o["cmd"], o["remarks"]]
    out = {"errors": errors, "warnings": warnings, "values": o, "journey": None,
           "logbook": {"row": t, "no": no, "columns": COLUMNS, "preview": preview, "has_model_formula": has_model,
                       "neighbours": [{"row": r, "display": _row_disp(disp, r, 16)} for r in range(max(lb["last"] - 1, 2), lb["last"] + 1)]}}
    if o["journey"] and not errors:
        J = _journey(fresh)
        if J["target"] > JOURNEY_SUM_LAST_ROW:
            warnings.append(f"JourneyBook: suma w nagłówku (D2) obejmuje tylko wiersze do {JOURNEY_SUM_LAST_ROW} — rozszerz formułę.")
        jp = [""] * J["width"]

        def put(k, x):
            if J["cols"][k]:
                jp[J["cols"][k] - 1] = x
        y, m, d = o["date"].split("-")
        put("date", f"{d}-{m}-{y}")
        put("dep", fmt_hh(o["start"]))
        put("arr", fmt_hh(o["end"]))
        put("time", fmt_hm(o["block"]))
        put("fuel", "" if o["fuel"] is None else f"{o['fuel']:g}")
        put("oil", "" if o["oil"] is None else f"{o['oil']:g}")
        put("total", "(formuła)")
        out["journey"] = {"row": J["target"], "columns": J["head"], "preview": jp,
                          "neighbours": [{"row": r, "display": _row_disp(J["disp"], r, J["width"])}
                                         for r in range(max(J["last"] - 1, J["header"] + 1), J["last"] + 1)]}
    return out


# ─────────────────────────── zapis ───────────────────────────

def commit(values: dict) -> dict:
    """LOGBOOK, potem JourneyBook; weryfikacja odczytem; przy błędzie czyści wpisane komórki."""
    undo: list[tuple[str, str]] = []
    with _lock:
        try:
            p = plan(values)   # ponownie, na świeżym stanie arkuszy
            if p["errors"]:
                raise FlightError("\n".join(p["errors"]))
            o, row = p["values"], p["logbook"]["row"]
            lb = _logbook()
            idx = lb["idx"]

            def put(sid, cell, x, raw=True):
                google.sheet_update(sid, cell, [[x]], raw=raw)
                undo.append((sid, cell))

            def lput(key, x):
                put(LOGBOOK_ID, f"{LOGBOOK_TAB}!{col_letter(idx[key])}{row}", x)
            lput("date", serial(o["date"]))
            lput("reg", o["reg"])
            lput("place", o["place"])
            lput("time", o["start"] / 1440)
            lput("place2", o["place2"])
            lput("time2", o["end"] / 1440)
            lput("block", o["block"] / 1440)
            lput("ldgs", o["ldgs"])
            for k in ("cat", "cond", "type", "func", "cmd"):
                lput(k, o[k])
            if o["remarks"]:
                lput("remarks", o["remarks"])
            if not p["logbook"]["has_model_formula"] and o["model"]:
                lput("model", o["model"])
            with google.fresh():
                back = google.sheet_values(LOGBOOK_ID, f"{LOGBOOK_TAB}!A{row}:P{row}", formatted=False)
                bd = google.sheet_values(LOGBOOK_ID, f"{LOGBOOK_TAB}!A{row}:P{row}")
            b, d = (back or [[]])[0], (bd or [[]])[0]
            g = lambda key, src: src[idx[key] - 1] if idx[key] - 1 < len(src) else ""  # noqa: E731
            if (cell_iso(g("date", b), g("date", d)) != o["date"] or str(g("reg", b)).strip() != o["reg"]
                    or cell_min(g("time", b), g("time", d)) != o["start"] or cell_min(g("time2", b), g("time2", d)) != o["end"]):
                raise FlightError(f"Weryfikacja LOGBOOK nie powiodła się — wiersz {row} nie zawiera oczekiwanych danych.")
            jrow = None
            if o["journey"]:
                J = _journey()
                r, C, W = J["target"], J["cols"], J["width"]
                if J["last"] >= J["header"] + 1:
                    google.sheet_copy_formulas(POT_ID, google.sheet_gid(POT_ID, JOURNEY_TAB), J["last"], r, 1, W, paste="PASTE_FORMAT")
                cell = lambda c: f"{JOURNEY_TAB}!{col_letter(c)}{r}"  # noqa: E731
                put(POT_ID, cell(C["date"]), serial(o["date"]))
                put(POT_ID, cell(C["dep"]), o["start"] / 1440)
                put(POT_ID, cell(C["arr"]), o["end"] / 1440)
                put(POT_ID, cell(C["time"]), f"={col_letter(C['arr'])}{r}-{col_letter(C['dep'])}{r}", raw=False)
                if o["fuel"] is not None and C["fuel"]:
                    put(POT_ID, cell(C["fuel"]), o["fuel"])
                if o["oil"] is not None and C["oil"]:
                    put(POT_ID, cell(C["oil"]), o["oil"])
                if J["prev"]:   # suma narastająca od poprzedniego wpisu z „total Time”
                    put(POT_ID, cell(C["total"]), f"={col_letter(C['total'])}{J['prev']}+{col_letter(C['time'])}{r}", raw=False)
                rng = f"{JOURNEY_TAB}!A{r}:{col_letter(W)}{r}"
                with google.fresh():
                    jb = (google.sheet_values(POT_ID, rng, formatted=False) or [[]])[0]
                    jd = (google.sheet_values(POT_ID, rng) or [[]])[0]
                jg = lambda k, src: src[C[k] - 1] if C[k] - 1 < len(src) else ""  # noqa: E731
                if (cell_iso(jg("date", jb), jg("date", jd)) != o["date"] or cell_min(jg("dep", jb), jg("dep", jd)) != o["start"]
                        or cell_min(jg("arr", jb), jg("arr", jd)) != o["end"] or cell_min(jg("time", jb), jg("time", jd)) != o["block"]):
                    raise FlightError(f"Weryfikacja JourneyBook nie powiodła się — wiersz {r}.")
                jrow = r
        except Exception:
            for sid, cell in reversed(undo):
                try:
                    google.sheet_update(sid, cell, [[""]], raw=True)
                except Exception:
                    pass
            raise
    for sid in (LOGBOOK_ID, POT_ID):
        try:
            google.refresh_sheet(sid)
        except Exception:
            pass
    try:
        from .osobiste import _cache
        _cache.pop((LOGBOOK_ID, LOGBOOK_TAB), None)
        _cache.pop((POT_ID, JOURNEY_TAB), None)
    except Exception:
        pass
    return {"ok": True, "logbook_row": row, "logbook_no": p["logbook"]["no"], "journey_row": jrow,
            "logbook_url": f"https://docs.google.com/spreadsheets/d/{LOGBOOK_ID}/edit#range=A{row}",
            "journey_url": f"https://docs.google.com/spreadsheets/d/{POT_ID}/edit#range=A{jrow}" if jrow else None}


def meta() -> dict:
    """Do formularza: listy z Settings, wartości z ostatniego lotu i domyślne."""
    ls = lists()
    lb = _logbook(fresh=False)
    d, idx = lb["disp"], lb["idx"]
    g = lambda k: str(_cell(d, lb["last"], idx[k]))  # noqa: E731
    return {"today": date.today().isoformat(), "lists": ls, "aox": AOX, "next_row": lb["target"],
            "last": {"date": g("date"), "reg": g("reg"), "place": g("place"), "place2": g("place2"),
                     "cat": DEFAULTS["cat"], "cond": DEFAULTS["cond"], "type": DEFAULTS["aox_type"] if AOX in ls["regs"] else g("type"),
                     "func": g("func"), "cmd": DEFAULTS["cmd"]},
            "defaults": DEFAULTS}


def from_inbox(v: dict) -> dict:
    """Pola JSON lotu z poczekalni → wartości formularza (flightType → type, godziny GG:MM, wartości domyślne) — pczLotForm_."""
    def hm(x):
        m = re.match(r"^(\d{1,2}):(\d{2})$", str(x or "").strip())
        return f"{int(m.group(1)):02d}:{m.group(2)}" if m else str(x or "").strip()
    o = {k: str(v.get(k) if v.get(k) is not None else "").strip() for k in
         ("date", "reg", "place", "place2", "time", "time2", "ldgs", "cat", "cond", "func", "cmd", "remarks", "fuel", "oil")}
    o["type"] = str(v.get("flightType") or v.get("type") or "").strip()
    o["reg"] = o["reg"].upper()
    o["journey"] = _on(v.get("journey"))
    o = defaults(o)
    o["time"], o["time2"] = hm(o["time"]), hm(o["time2"])
    return o


LOT_LABELS = {"date": "data", "reg": "samolot", "place": "skąd", "time": "start", "time2": "lądowanie", "cat": "kategoria",
              "cond": "warunki", "type": "rodzaj lotu", "func": "funkcja", "cmd": "dowódca"}


def missing(form: dict) -> list[str]:
    """Wymagane pola lotu, których brakuje (po wartościach domyślnych) — pczLotMissing_."""
    return [LOT_LABELS[k] for k in LOT_LABELS if _blank(form.get(k))]
