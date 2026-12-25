"""Health Sync (zegarek → pliki CSV na Dysku) → zakładki „BIO” i „Treningi” w vault-osobiste, potem archiwum plików.

Dwa razy dziennie (SLOTS) i po starcie, gdy przebieg przepadł; ręcznie: `python -m app.cli health-sync [--dry-run]`.
- BIO: jeden wiersz = jeden dzień, szukany po dacie. Ostatnie RECENT_DAYS dni poprawiamy (pliki się spóźniają), w starszych
  tylko uzupełniamy puste komórki. Pustym nic nie zastępujemy, „Masa ciała (kg)” należy do właściciela, a w „Uwagach”
  podmieniamy wyłącznie zdania, które sami piszemy.
- Treningi: tylko bieżnia i rower („Kardio: …”); siłę dopisuje zadanie z dziennika treningowego
  albo trening zatwierdzony w poczekalni (`trening_write`).
- Archiwum: po udanym zapisie pliki starsze niż KEEP_DAYS dni i zastąpione pliki zbiorcze idą do „Health Sync/archiwum/RRRR-MM”.
  Nic nie jest kasowane.
Rodzaj pliku bierzemy z nazwy: „RHR” i „Heart rate” mają w dziennych plikach ten sam nagłówek.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import logging
import re
import threading
from collections import defaultdict
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from ..config import BASE_DIR
from . import google
from .osobiste import SHEET_ID
from .trening import TAB_BIO, TAB_TRAIN

log = logging.getLogger(__name__)

ROOT = "1rjJtSNp2MBvAOR-FIycsqhIZEH2TLaTr"   # folder „Health Sync” na Dysku
ARCHIVE = "archiwum"
FOLDER_MIME = "application/vnd.google-apps.folder"
RECENT_DAYS = 3
KEEP_DAYS = 5
SILENT_DAYS = 2      # po tylu dniach bez nowego pliku ostrzegamy
SLOTS = (7, 21)
RETRY = dt.timedelta(minutes=15)
TZ = ZoneInfo("Europe/Warsaw")
STATE_FILE = BASE_DIR / "data" / "health_sync.json"
EPOCH = dt.date(1899, 12, 30)
DAY = dt.timedelta(days=1)

KINDS = {"Sleep": "sleep", "Steps": "steps", "RHR": "rhr", "HRV": "hrv", "Oxygen saturation": "spo2",
         "Energy burned": "kcal"}
COLS = {"sleep": "sen razem", "deep": "sen głęboki", "rem": "sen rem", "onset": "zaśnięcie", "awake": "wybudzenia (min", "awake_n": "wybudzenia (liczba",
        "rhr": "tętno spoczynkowe",
        "hrv": "hrv", "spo2": "spo", "steps": "kroki", "kcal": "aktywne kalorie", "train": "trening: czas", "train_avg": "trening: średnie",
        "train_max": "trening: maks", "note": "uwagi"}


class HealthSyncError(Exception):
    pass


# ───────── pliki ─────────

@dataclass
class File:
    id: str
    name: str
    parent: str
    modified: str
    kind: str          # „Sleep”, „Steps”, … albo „activity”
    start: dt.date
    end: dt.date

    @property
    def span(self) -> bool:
        """Plik zbiorczy (tydzień, 31 dni)."""
        return self.start != self.end

    @property
    def readable(self) -> bool:
        return self.kind in KINDS or (self.kind == "activity" and self.name.lower().endswith(".csv"))


_D = r"(\d{4})\.(\d\d)\.(\d\d)"
_RANGE = re.compile(rf"^(.+?) {_D}-{_D}\b")
_WEEK = re.compile(r"^(.+?) (\d{1,2})-(\d{4})\b")
_DAILY = re.compile(rf"^(.+?) {_D}\b.*Health Connect\.csv$")
_ACT = re.compile(rf"(?:^|\s){_D} \d\d\.\d\d")


def parse_name(name: str) -> tuple[str, dt.date, dt.date] | None:
    """Nazwa pliku → (rodzaj, od, do); None = nieznana nazwa (takiego pliku nie ruszamy)."""
    try:
        if m := _RANGE.match(name):
            n = [int(x) for x in m.groups()[1:]]
            return m[1], dt.date(*n[:3]), dt.date(*n[3:])
        if m := _DAILY.match(name):
            d = dt.date(int(m[2]), int(m[3]), int(m[4]))
            return m[1], d, d
        if m := _WEEK.match(name):
            return m[1], dt.date.fromisocalendar(int(m[3]), int(m[2]), 1), dt.date.fromisocalendar(int(m[3]), int(m[2]), 7)
        if m := _ACT.search(name):
            d = dt.date(int(m[1]), int(m[2]), int(m[3]))
            return "activity", d, d
    except ValueError:
        pass
    return None


def list_files() -> list[File]:
    out = []
    for folder in google.drive_children(ROOT):
        if folder["mimeType"] != FOLDER_MIME or folder["name"] == ARCHIVE:
            continue
        for f in google.drive_children(folder["id"]):
            p = parse_name(f["name"]) if f["mimeType"] != FOLDER_MIME else None
            if p:
                out.append(File(f["id"], f["name"], folder["id"], f.get("modifiedTime", ""), *p))
    return out


def newest_spans(files: list[File]) -> dict[str, File]:
    """Najnowszy plik zbiorczy każdego rodzaju (przy tym samym końcu dłuższy); starsze są nim zastąpione."""
    out: dict[str, File] = {}
    for f in files:
        if f.span:
            cur = out.get(f.kind)
            if not cur or (f.end, -f.start.toordinal(), f.modified) > (cur.end, -cur.start.toordinal(), cur.modified):
                out[f.kind] = f
    return out


def to_archive(files: list[File], today: dt.date) -> list[File]:
    keep = {f.id for f in newest_spans(files).values()}
    return [f for f in files if f.end < today - KEEP_DAYS * DAY or (f.span and f.id not in keep)]


# ───────── dane ─────────

def _ts(s: str) -> dt.datetime:
    return dt.datetime.strptime(s.strip(), "%Y.%m.%d %H:%M:%S")


def _float(s) -> float:
    try:
        return float(s)
    except (TypeError, ValueError):
        return 0.0


class Data:
    """Scalony odczyt plików; dodawać od najnowszego — nowszy plik wygrywa ze starszym."""

    def __init__(self):
        self.sleep: list[tuple[dt.datetime, int, str]] = []
        self.points: dict[str, dict[dt.date, dict[dt.datetime, float]]] = {k: {} for k in ("steps", "rhr", "hrv", "spo2", "kcal")}
        self.acts: dict[dt.datetime, dict] = {}

    def add(self, f: File, text: str) -> None:
        rows = [r for r in csv.reader(io.StringIO(text.lstrip("\ufeff"))) if r]
        head = rows[0] if rows else []
        if f.kind == "activity":
            if not {"Date", "Activity type", "Elapsed time"} <= set(head):
                raise ValueError("nieznany nagłówek")
            for r in rows[1:]:
                a = dict(zip(head, r))
                self.acts.setdefault(_ts(a["Date"]), a)
            return
        need = 4 if f.kind == "Sleep" else 3
        if head[:1] != ["Date"] or len(head) < need or (f.kind == "Energy burned" and head[2] != "Active calories"):
            raise ValueError("nieznany nagłówek")
        if f.kind == "Sleep":
            new = [(_ts(r[0]), int(float(r[2])), r[3].strip().lower()) for r in rows[1:]]
            self.sleep += [(s, d, st) for s, d, st in new
                           if not any(s < b + dt.timedelta(seconds=q) and b < s + dt.timedelta(seconds=d) for b, q, _ in self.sleep)]
            return
        by: dict[dt.date, dict] = defaultdict(dict)
        for r in rows[1:]:
            t = _ts(r[0])
            by[t.date()][t] = float(r[2])
        for d, v in by.items():
            self.points[KINDS[f.kind]].setdefault(d, v)

    def nights(self) -> tuple[dict, dict]:
        """(noce, drzemki) według dnia pobudki: listy (fazy, początek, koniec). Przerwa od godziny dzieli sen na części."""
        ses, end = [], None
        for s, d, st in sorted(self.sleep):
            if end is None or s - end >= dt.timedelta(hours=1):
                ses.append([])
            ses[-1].append((s, d, st))
            end = s + dt.timedelta(seconds=d)
        nights, naps = defaultdict(list), defaultdict(list)
        for x in ses:
            a, b = x[0][0], x[-1][0] + dt.timedelta(seconds=x[-1][1])
            if 9 <= a.hour < 20 and b - a < dt.timedelta(hours=3):
                naps[a.date()].append((x, a, b))
            else:
                nights[(a + DAY).date() if a.hour >= 18 else a.date()].append((x, a, b))
        return nights, naps

    def activities(self, day: dt.date) -> list[tuple[dt.datetime, dict]]:
        return [(t, self.acts[t]) for t in sorted(self.acts) if t.date() == day]


def _half_up(x: float, digits: int = 0) -> float:
    k = 10 ** digits
    return int(x * k + 0.5) / k


def _awake(stages: list) -> tuple[int, int]:
    """(minuty, liczba) wybudzeń: czuwanie między zaśnięciem a ostateczną pobudką; kolejne wpisy awake to jedno wybudzenie."""
    asleep = [i for i, (_, _, st) in enumerate(stages) if st != "awake"]
    night = stages[asleep[0]:asleep[-1]] if asleep else []
    count = sum(st == "awake" and night[i - 1][2] != "awake" for i, (_, _, st) in enumerate(night))
    return sum(q for _, q, st in night if st == "awake") // 60, count


def bio_days(data: Data, days: list[dt.date]) -> dict[dt.date, dict]:
    """Dzień → {klucz z COLS: wartość jak w arkuszu (czas = ułamek doby)}; brak klucza = brak danych. note = lista naszych zdań."""
    nights, naps = data.nights()
    last_sleep = max((s for s, _, _ in data.sleep), default=None)
    first_sleep = min((s for s, _, _ in data.sleep), default=None)
    out = {}
    for d in days:
        v: dict = {}
        note = []
        midnight = dt.datetime.combine(d, dt.time())
        span = None
        if N := nights.get(d):
            m = defaultdict(int)
            for x, _, _ in N:
                for _, q, st in x:
                    m[st] += q // 60
            v["sleep"] = (m["light"] + m["deep"] + m["rem"]) / 1440
            v["deep"], v["rem"] = m["deep"] / 1440, m["rem"] / 1440
            on = next((s for x, _, _ in N for s, _, st in x if st != "awake"), N[0][1])
            v["onset"] = (on.hour * 60 + on.minute) / 1440
            v["awake"], v["awake_n"] = _awake([s for x, _, _ in N for s in x])
            span = (N[0][1], N[-1][2])
            if len(N) > 1:
                note.append("Sen w częściach: " + ", ".join(f"{a:%H:%M}–{b:%H:%M}" for _, a, b in N) + ".")
        elif last_sleep and last_sleep >= midnight + dt.timedelta(hours=18) and first_sleep < midnight:
            # są już późniejsze noce, a tej nie ma: zegarek jej nie zapisał (inaczej plik mógł jeszcze nie dojść)
            span = (midnight, midnight + dt.timedelta(hours=6))
            note.append(NO_SLEEP)
        for x, a, _ in naps.get(d, []):
            note.append(f"Drzemka {sum(q for _, q, _ in x) // 60} min o {a.hour}:{a:%M}, niewliczona do snu.")
        if span:
            for key, digits in (("hrv", 0), ("spo2", 1)):
                vals = [p for day in (d - DAY, d) for t, p in data.points[key].get(day, {}).items() if span[0] <= t <= span[1]]
                if vals:
                    v[key] = _half_up(sum(vals) / len(vals), digits)
        if rhr := data.points["rhr"].get(d):
            v["rhr"] = rhr[max(rhr)]
        if steps := data.points["steps"].get(d):
            v["steps"] = int(sum(steps.values()))
        if kcal := data.points["kcal"].get(d):   # tylko Active calories; Resting i Total w plikach są błędne
            v["kcal"] = int(_half_up(sum(kcal.values())))
        if A := data.activities(d):
            sec = [int(_float(a["Elapsed time"])) for _, a in A]
            hr = [(h, s) for (_, a), s in zip(A, sec) if (h := _float(a.get("Average heart rate"))) > 0 and s > 0]
            if sum(sec):
                v["train"] = sum(sec) / 86400
            if hr:
                v["train_avg"] = _half_up(sum(h * s for h, s in hr) / sum(s for _, s in hr))
            if mx := max(_float(a.get("Max heart rate")) for _, a in A):
                v["train_max"] = mx
            note.append("Treningi: " + ", ".join(f"{a['Activity type']} {t:%H:%M} ({s // 60} min)" for (t, a), s in zip(A, sec)) + ".")
        if v:
            v["note"] = note
            out[d] = v
    return out


NO_SLEEP = "Brak zapisu snu. HRV i SpO₂ to średnie z godzin 0:00–6:00."
_END = r".*?\.(?=\s+[A-ZĄĆĘŁŃÓŚŹŻ]|\s*$)"
_SLEEP_NOTES = re.compile(rf"(?:Sen w (?:\w+ )?częściach:{_END}|Brak zapisu snu\.|HRV i SpO₂ to średnie z godzin 0:00–6:00\.|Drzemka \d+ min o{_END})\s*")
_TRAIN_NOTES = re.compile(rf"(?:Treningi: {_END}|Trening od{_END})\s*")
_PARTIAL = re.compile(rf"Dzień niepełny:{_END}\s*")


def merge_note(old: str, v: dict) -> str:
    """„Uwagi”: nasze zdania na nowo, reszta (tekst właściciela) bez zmian. Zdań, do których nie mamy danych, nie usuwamy."""
    s = _PARTIAL.sub("", old)
    if "sleep" in v or NO_SLEEP in v["note"]:
        s = _SLEEP_NOTES.sub("", s)
    if "train" in v:
        s = _TRAIN_NOTES.sub("", s)
    return " ".join(x for x in [s.strip(), *(n for n in v["note"] if n not in s)] if x)


def cardio(a: dict) -> str | None:
    """Rodzaj treningu z zegarka → „Bieżnia” / „Rower”; None = nie kardio z siłowni."""
    t = f"{a.get('Activity type', '')} {a.get('Activity name', '')}".lower().replace("_", " ")
    if a.get("indoor") and re.search(r"walk|run", t):
        return "Bieżnia"
    if re.search(r"treadmill|bieżni|indoor (run|walk)|(run|walk)\w* indoor", t):
        return "Bieżnia"
    if re.search(r"\b(bike|biking|cycl\w*|spinning|rower\w*)\b|indoor cycl", t):
        return "Rower"
    return None


# ───────── arkusz ─────────

def _letter(i: int) -> str:
    s, i = "", i + 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _cell(row: list, i: int):
    x = row[i] if 0 <= i < len(row) else ""
    return "" if x is None else x


def _day(x) -> dt.date | None:
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        return EPOCH + dt.timedelta(days=int(x)) if 0 < x < 200000 else None
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)$", str(x).strip())
    try:
        return dt.date(*map(int, m.groups())) if m else None
    except ValueError:
        return None


def _same(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) < 1e-5
    return str(a).strip() == str(b).strip()


class Sheet:
    """Zakładka „wiersz = dzień” z nagłówkami w wierszu 1; zapis tylko zmienionych komórek i weryfikacja odczytem."""

    def __init__(self, tab: str, dry: bool):
        self.tab, self.dry, self.changes, self._gid = tab, dry, [], None
        self.want: dict[tuple[dt.date, str], object] = {}
        self.read()

    def read(self) -> None:
        with google.fresh():
            self.rows = google.sheet_values(SHEET_ID, f"{self.tab}!A1:GZ3000", formatted=False)
        self.head = [str(h).strip() for h in (self.rows[0] if self.rows else [])]
        self.date_col = next((i for i, h in enumerate(self.head) if h.lower() == "data"), -1)
        if self.date_col < 0:
            raise HealthSyncError(f"Brak kolumny „Data” w zakładce {self.tab}")
        self.dates: dict[dt.date, int] = {}   # dzień → indeks wiersza od 0
        for i, r in enumerate(self.rows[1:], 1):
            if d := _day(_cell(r, self.date_col)):
                if d in self.dates:
                    raise HealthSyncError(f"{self.tab}: data {d} jest w dwóch wierszach ({self.dates[d] + 1} i {i + 1})")
                self.dates[d] = i

    @property
    def gid(self) -> int:
        if self._gid is None:
            self._gid = google.sheet_gid(SHEET_ID, self.tab)
        return self._gid

    def col(self, prefix: str) -> int:
        return next((i for i, h in enumerate(self.head) if h.lower().startswith(prefix)), -1)

    def get(self, day: dt.date, col: int):
        return _cell(self.rows[self.dates[day]], col) if day in self.dates else ""

    def _put(self, row: int, col: int, values: list) -> None:
        google.sheet_update(SHEET_ID, f"{self.tab}!{_letter(col)}{row + 1}:{_letter(col + len(values) - 1)}{row + 1}", [values])

    def _add_row(self, day: dt.date) -> None:
        """Nowy wiersz w kolejności dat, z formatem sąsiada."""
        before = [i for d, i in self.dates.items() if d < day]
        after = [i for d, i in self.dates.items() if d > day]
        at = min(after) if after else max(before) + 1 if before else 1
        if after or any(str(x).strip() for x in (self.rows[at] if at < len(self.rows) else [])):
            google.sheet_insert_row(SHEET_ID, self.gid, at)
        if before or after:
            src = max(before) if before else at + 1
            google.sheet_copy_formulas(SHEET_ID, self.gid, src + 1, at + 1, 1, len(self.head), paste="PASTE_FORMAT")
        self._put(at, self.date_col, [(day - EPOCH).days])
        self.read()

    def write(self, day: dt.date, cells: dict[int, object]) -> None:
        if not cells:
            return
        self.changes.append(f"{self.tab} {day}: " + ("nowy wiersz; " if day not in self.dates else "")
                            + "; ".join(f"{self.head[c]} = {_show(self.head[c], x)}" for c, x in sorted(cells.items())))
        if self.dry:
            return
        if day not in self.dates:
            self._add_row(day)
        todo = sorted(cells)
        while todo:   # sąsiednie kolumny jednym zapisem
            run = [todo.pop(0)]
            while todo and todo[0] == run[-1] + 1:
                run.append(todo.pop(0))
            self._put(self.dates[day], run[0], [cells[c] for c in run])
        self.want.update({(day, self.head[c]): x for c, x in cells.items()})

    def add_column(self, header: str, at: int) -> int:
        self.changes.append(f"{self.tab}: nowa kolumna „{header}”")
        if self.dry:
            self.head.insert(at, header)
            self.rows = [r[:at] + [""] + r[at:] for r in self.rows]
            return at
        google.sheet_insert_col(SHEET_ID, self.gid, at, inherit_before=":" in self.head[at - 1] or at >= len(self.head))
        self._put(0, at, [header])
        self.read()
        return at

    def verify(self) -> None:
        if not self.want:
            return
        self.read()
        bad = [f"{d} {h}" for (d, h), x in self.want.items()
               if d not in self.dates or h not in self.head or not _same(self.get(d, self.head.index(h)), x)]
        if bad:
            raise HealthSyncError(f"{self.tab}: weryfikacja zapisu nie powiodła się ({', '.join(bad[:5])})")


def _show(head: str, x) -> str:
    if isinstance(x, float) and x < 2 and re.match(r"sen |zaśnięcie|trening: czas", head.lower()):
        m = int(x * 1440 + 1e-6)
        return f"{m // 60}:{m % 60:02d}"
    return f"{x:g}" if isinstance(x, float) else str(x)


def write_bio(sh: Sheet, days: dict[dt.date, dict], today: dt.date) -> None:
    cols = {k: sh.col(p) for k, p in COLS.items()}
    first = min(sh.dates, default=dt.date.min)
    for d, v in sorted(days.items()):
        if d < first:   # przed początkiem zakładki nic nie dopisujemy
            continue
        recent = d >= today - RECENT_DAYS * DAY
        if NO_SLEEP in v["note"] and cols["sleep"] >= 0 and sh.get(d, cols["sleep"]) != "":
            # sen jest już w arkuszu, tylko nie mamy jego pliku: średnie z 0:00–6:00 byłyby gorsze od wpisanych
            v = {k: x for k, x in v.items() if k not in ("hrv", "spo2")} | {"note": [n for n in v["note"] if n != NO_SLEEP]}
        cells = {}
        for k, c in cols.items():
            if c < 0:
                continue
            old = sh.get(d, c)
            if k == "note":   # ostatnia w COLS: w starszym dniu piszemy ją tylko razem z nowymi danymi
                new = merge_note(str(old), v) if recent or (old == "" and cells) else old
            else:
                new = v.get(k, "")
                if new == "" or (old != "" and not recent):
                    continue
            if not _same(old, new):
                cells[c] = new
        sh.write(d, cells)


def write_cardio(sh: Sheet, data: Data, days: list[dt.date], today: dt.date) -> None:
    """Czas bieżni i roweru z zegarka do kolumn „Kardio: …”. Wpisanej komórki nie zmieniamy, chyba że to nasz wpis
    z tego samego dnia i doszedł kolejny trening („20 min” → „20 min, 15 min”)."""
    for d in days:
        by = defaultdict(list)
        for _, a in data.activities(d):
            minutes = int(_half_up(_float(a["Elapsed time"]) / 60))
            if (name := cardio(a)) and minutes:
                by[name].append(f"{minutes} min")
        for name, parts in by.items():
            text = ", ".join(parts)
            c = next((i for i, h in enumerate(sh.head) if h.lower().startswith("kardio:") and name.lower() in h.lower()), -1)
            old = str(sh.get(d, c)).strip() if c >= 0 else ""
            if old and not (d >= today - RECENT_DAYS * DAY and text.startswith(old + ", ")):
                continue
            if c < 0:
                last = max((i for i, h in enumerate(sh.head) if h.lower().startswith("kardio:")), default=-1)
                if last < 0:
                    last = max((i for i, h in enumerate(sh.head) if h.lower() in ("data", "zmęczenie", "komentarz")), default=0)
                c = sh.add_column(f"Kardio: {name}", last + 1)
            sh.write(d, {c: text})


# ───────── przebieg ─────────

_lock = threading.Lock()


def run(dry: bool = False, now: dt.datetime | None = None) -> dict:
    """Jeden przebieg; zwraca raport (i zapisuje go w STATE_FILE, chyba że dry)."""
    now = now or dt.datetime.now(TZ)
    rep = {"at": now.isoformat(timespec="minutes"), "ok": False, "error": "", "warnings": [], "changes": [], "archived": 0}
    with _lock:
        try:
            _run(dry, now.date(), rep)
            rep["ok"] = True
        except Exception as e:
            log.exception("health sync")
            rep["error"] = str(e) or type(e).__name__
        if not dry:
            _save(rep)
    return rep


def _mark_indoor(data: Data, files: list[File]) -> None:
    """Zegarek zapisuje bieżnię jako zwykły „WALKING”/„RUNNING”; w pomieszczeniu ślad TCX tego treningu nie ma pozycji GPS."""
    for t, a in data.acts.items():
        if not re.search(r"walk|run", a["Activity type"], re.I):
            continue
        tcx = next((f for f in files if f.name.lower().endswith(".tcx") and f.name.startswith(f"{t:%Y.%m.%d %H.%M}-")), None)
        if not tcx:
            continue
        try:
            text = google.drive_text(tcx.id)
        except google.GoogleError as e:
            if not _gone(e):
                raise
            continue
        a["indoor"] = "<Trackpoint" in text and "<Position" not in text


def _gone(e: Exception) -> bool:
    """Health Sync podmienia pliki (kasuje i tworzy nowe z innym id), więc plik z listy może zniknąć w trakcie przebiegu."""
    return "Google API 404" in str(e)


def _run(dry: bool, today: dt.date, rep: dict) -> None:
    files = list_files()
    spans = newest_spans(files)
    source = [f for f in files if f.readable and (not f.span or spans[f.kind].id == f.id)]
    data, broken = Data(), set()
    for f in sorted(source, key=lambda f: f.modified, reverse=True):
        try:
            data.add(f, google.drive_text(f.id))
        except google.GoogleError as e:
            if not _gone(e):
                raise
        except (ValueError, IndexError, KeyError) as e:   # jeden zły plik nie zatrzymuje reszty; zostaje na miejscu
            broken.add(f.id)
            rep["warnings"].append(f"Nie umiem odczytać pliku „{f.name}” ({e}).")
    _mark_indoor(data, files)
    newest = max((f.modified for f in files), default="")
    if newest and dt.datetime.fromisoformat(newest.replace("Z", "+00:00")).astimezone(TZ).date() < today - SILENT_DAYS * DAY:
        rep["warnings"].append(f"Brak nowych plików z Health Sync od {newest[:10]}.")

    first = min([f.start for f in source if not f.span] + [today - RECENT_DAYS * DAY])
    days = [first + i * DAY for i in range((today - first).days + 1)]
    sheets = []
    try:
        sheets.append(sh := Sheet(TAB_BIO, dry))
        write_bio(sh, bio_days(data, days), today)
        sheets.append(sh := Sheet(TAB_TRAIN, dry))
        write_cardio(sh, data, days, today)
        for sh in sheets:
            sh.verify()
    finally:
        rep["changes"] = [c for sh in sheets for c in sh.changes]
        if rep["changes"] and not dry:
            google.refresh_sheet(SHEET_ID)

    old = [f for f in to_archive(files, today) if f.id not in broken]
    if dry:
        rep["archived"] = len(old)
        return
    folders: dict[str, str] = {}
    root = google.drive_folder(ARCHIVE, ROOT) if old else ""
    for f in old:
        month = f"{f.end:%Y-%m}"
        if month not in folders:
            folders[month] = google.drive_folder(month, root)
        try:
            google.drive_move(f.id, folders[month], f.parent)
        except google.GoogleError as e:
            if not _gone(e):
                raise
            continue
        rep["archived"] += 1


def _save(rep: dict) -> None:
    try:
        STATE_FILE.parent.mkdir(exist_ok=True)
        STATE_FILE.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        log.exception("zapis stanu health sync")


def status() -> dict | None:
    """Raport ostatniego przebiegu (dla stron BIO i Treningi)."""
    try:
        rep = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        rep["when"] = f"{dt.datetime.fromisoformat(rep['at']):%d.%m %H:%M}"
        return rep
    except (OSError, ValueError, KeyError):
        return None


def due(now: dt.datetime, last: dict | None) -> bool:
    """Czy trzeba uruchomić: od ostatniej pełnej godziny z SLOTS nie było udanego przebiegu (po błędzie próba co RETRY)."""
    if not last:
        return True
    slot = max(s for d in (now.date() - DAY, now.date()) for h in SLOTS
               if (s := dt.datetime.combine(d, dt.time(h), tzinfo=now.tzinfo)) <= now)
    at = dt.datetime.fromisoformat(last["at"])
    return at < slot or (not last["ok"] and now - at >= RETRY)


_stop = threading.Event()
_thread: threading.Thread | None = None


def _loop() -> None:
    while not _stop.wait(60):
        try:
            if google.TOKEN_FILE.exists() and due(dt.datetime.now(TZ), status()):
                run()
        except Exception:
            log.exception("health sync: pętla")


def start_worker() -> None:
    global _thread
    if _thread and _thread.is_alive():
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="health-sync", daemon=True)
    _thread.start()


def stop_worker() -> None:
    _stop.set()
