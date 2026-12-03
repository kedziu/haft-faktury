"""Wskaźniki makro (portowane z repo kedziu/gielda): dane FRED + Yahoo Finance w SQLite, panele jak z lekcji.

Dane trafiają do osobnej bazy data/wskazniki.db (nie ruszamy bazy faktur). Klucz FRED w INVOICE_FRED_API_KEY.
Odświeżanie w tle: o 7:00 i 19:00 (Europe/Warsaw) oraz po starcie, gdy dane są starsze niż 12 h.
"""
from __future__ import annotations

import datetime as dt
import logging
import sqlite3
import statistics  # noqa: F401  (używane przez panele)
import threading
from zoneinfo import ZoneInfo

import requests

from ...config import BASE_DIR, settings
from .panels import PANELS

log = logging.getLogger("wskazniki")
DB = str(BASE_DIR / "data" / "wskazniki.db")
FRED = "https://api.stlouisfed.org/fred/series/observations"

# id serii FRED -> opis (zrodlo: lekcje 1-9; ID do weryfikacji po pierwszym pobraniu)
SERIES = {
    "EFFR": "Effective Fed Funds Rate", "IORB": "Interest on Reserve Balances",
    "SOFR": "Secured Overnight Financing Rate", "SRFTSYD": "Stawka Standing Repo (SRF)", "WALCL": "Bilans Fed (mln USD)",
    "WRESBAL": "Rezerwy bankow (mln USD)", "WTREGEN": "TGA (mln USD)",
    "DGS2": "Rentownosc 2Y", "DGS10": "Rentownosc 10Y",
    "BAMLH0A0HYM2": "Spread HY OAS", "M2SL": "M2 (mld USD)", "BOGMBASE": "Baza monetarna (mln USD)", "PCEPILFE": "Core PCE (indeks)", "VIXCLS": "VIX", "NFCI": "NFCI",
    "SOFRVOL": "Wolumen SOFR (mld USD)", "WSHOMCB": "MBS w bilansie Fed (mln USD)",
}
# progi z lekcji 7 (EFFR vs IORB, w bp) - wartosci prowadzacego, nie standard rynkowy
T_IORB = (7, 4, 2)

# Poziomy i reguly z lekcji. lo/hi = zakres wartosci (lo wlacznie, hi wylacznie). Skale sa autorskie (prowadzacego).
META = {
 "iorb_effr": {"src": "Lekcja 7", "rule": "Gdy brakuje rezerw, EFFR rosnie ku IORB i roznica maleje; 0 = zrownanie, stan krytyczny. Skala czterostopniowa wg prowadzacego (2–3 bp i 0–1 bp; luka 1–2 bp zaliczona do alarmu).",
   "levels": [{"t": "≥ 7 bp: super", "s": "ok", "lo": 7}, {"t": "4–7 bp: jeszcze okej", "s": "watch", "lo": 4, "hi": 7},
              {"t": "2–4 bp: wystarczająco", "s": "warn", "lo": 2, "hi": 4}, {"t": "< 2 bp: alarmująco (≤ 0 krytyczne)", "s": "alert", "hi": 2}]},
 "sofr_effr": {"src": "Lekcja 6", "rule": "Spadek SOFR sam w sobie nie jest problemem. Problem, gdy SOFR rosnie i przekracza FFR: finansowanie zabezpieczen drozeje, shadow banking ma klopot. Brak progu w bp.",
   "levels": [{"t": "≤ 0: SOFR nie przekracza FFR", "s": "ok", "hi": 0.0001}, {"t": "> 0: SOFR powyżej FFR, napięcie", "s": "warn", "lo": 0.0001}]},
 "curve": {"src": "Lekcja 5", "rule": "Krytyczne zero: krotkoterminowe obligacje maja wyzsze oczekiwania niz 10-latki (odwrocenie krzywej). Wyzej = spowolnienie, ale jeszcze daleko od zera.",
   "levels": [{"t": "≥ 0: krzywa normalna", "s": "ok", "lo": 0}, {"t": "< 0: odwrócona, krytyczne", "s": "alert", "hi": 0}]},
 "wresbal": {"src": "Lekcja dodatkowa", "rule": "Liczy sie kierunek i dynamika, nie poziom (wartosc nie mowi, jak daleko do dna). Brak progu liczbowego.", "levels": []},
 "walcl": {"src": "Lekcja dodatkowa", "rule": "Liczy sie intencja Fed: bilans rosnie = luzuje, spada = zacieśnia. Ilosc nie ma znaczenia. Brak progu liczbowego.", "levels": []},
 "tga": {"src": "Lekcje 1 i dodatkowa", "rule": "Patrzymy na skrajnosci oraz na uklad z WALCL (warianty z lekcji 1). Prog liczbowy nie padl; status 'skrajnosc' to moje przyblizenie (percentyl 10/90 w oknie).", "levels": []},
 "y10": {"src": "Lekcja dodatkowa", "rule": "Sentyment z macierzy rentownosci i akcji: oba w gore = silny wzrost, pozytywny; rentownosci w gore i akcje w dol = strach przed stopami; oba w dol = obawa recesji; rentownosci w dol i akcje w gore = oczekiwanie obnizek. Wymaga danych o akcjach (etap Yahoo).", "levels": []},
 "hy": {"src": "Lekcja 7", "rule": "Spread kredytowy pokazuje zaufanie do gospodarki: im nizej, tym lepiej. Brak progu liczbowego.", "levels": []},
 "vix": {"src": "—", "rule": "W transkrypcjach brak progow dla VIX; w GT Macro Engine to tylko skladowa z-score (waga 10%).", "levels": []},
 "nfci": {"src": "—", "rule": "W lekcjach brak progow; w GT Macro Engine skladowa z-score (waga 20%). Zero jako granica to konwencja NFCI, nie z lekcji.", "levels": []},
}


def db():
    c = sqlite3.connect(DB, timeout=30)
    c.execute("create table if not exists obs(s text, d text, v real, primary key(s,d))")
    c.execute("create table if not exists meta(s text primary key, fetched text, err text)")
    return c


YAHOO = ["^NDX", "^RUT", "DX-Y.NYB", "^MOVE", "HYG", "IEF", "LQD", "^VIX", "JPY=X"]
YURL = "https://query1.finance.yahoo.com/v8/finance/chart/"


def fetch_yahoo(c, sym):
    r = requests.get(YURL + requests.utils.quote(sym, safe=""), params={"range": "10y", "interval": "1d"},
                     headers={"User-Agent": "Mozilla/5.0"}, timeout=40)
    r.raise_for_status()
    res = r.json()["chart"]["result"][0]
    off = res["meta"].get("gmtoffset", 0)
    cl = res["indicators"]["quote"][0]["close"]
    rows = [("Y:" + sym, dt.datetime.fromtimestamp(t + off, dt.timezone.utc).date().isoformat(), v)
            for t, v in zip(res["timestamp"], cl) if v is not None]
    c.executemany("insert or replace into obs values(?,?,?)", rows)


def fetch_all():
    c = db()
    start = (dt.date.today() - dt.timedelta(days=3400)).isoformat()
    for s in SERIES:
        if not key():
            c.execute("insert or replace into meta values(?,?,?)", (s, None, "brak FRED_API_KEY"))
            continue
        try:
            r = requests.get(FRED, params={"series_id": s, "api_key": key(), "file_type": "json",
                                           "observation_start": start}, timeout=30)
            r.raise_for_status()
            rows = [(s, o["date"], float(o["value"])) for o in r.json()["observations"] if o["value"] != "."]
            c.executemany("insert or replace into obs values(?,?,?)", rows)
            c.execute("insert or replace into meta values(?,?,?)", (s, dt.datetime.now().isoformat(timespec="minutes"), None))
        except Exception as e:
            c.execute("insert or replace into meta values(?,?,?)", (s, None, str(e)[:200]))
    for y in YAHOO:
        k = "Y:" + y
        try:
            fetch_yahoo(c, y)
            c.execute("insert or replace into meta values(?,?,?)", (k, dt.datetime.now().isoformat(timespec="minutes"), None))
        except Exception as e:
            c.execute("insert or replace into meta values(?,?,?)", (k, None, str(e)[:200]))
    c.commit(); c.close()


def series(c, s, n=250):
    rows = c.execute("select d,v from obs where s=? order by d desc limit ?", (s, n)).fetchall()
    return rows[::-1]


def diff(c, a, b, mult=1.0):
    A, B = dict(series(c, a, 600)), dict(series(c, b, 600))
    return [(d, (A[d] - B[d]) * mult) for d in sorted(A) if d in B]


def trend(h, k):
    """zmiana % z k obserwacji"""
    if len(h) <= k or not h[-1 - k][1]:
        return None
    return (h[-1][1] / h[-1 - k][1] - 1) * 100


def pctile(h):
    v = [x for _, x in h]
    return sum(1 for x in v if x <= v[-1]) / len(v) * 100 if v else None


def build():
    c = db(); out = []

    def add(sec, id_, name, h, status, note, unit=""):
        out.append({"section": sec, "id": id_, "name": name, "unit": unit, "status": status, "note": note,
                    "value": round(h[-1][1], 3) if h else None, "date": h[-1][0] if h else None,
                    "hist": [round(v, 3) for _, v in h[-180:]],
                    "rule": META.get(id_, {}).get("rule", ""), "src": META.get(id_, {}).get("src", ""),
                    "levels": META.get(id_, {}).get("levels", [])})

    h = diff(c, "IORB", "EFFR", 100)
    if h:
        v = h[-1][1]
        st = "ok" if v >= T_IORB[0] else "watch" if v >= T_IORB[1] else "warn" if v >= T_IORB[2] else "alert"
        add("Płynność systemowa", "iorb_effr", "IORB − EFFR", h, st, "Progi z lekcji 7: 7 / 4 / 2–3 / 0–1 bp; im mniej, tym większe napięcie", "bp")
    h = diff(c, "SOFR", "EFFR", 100)
    if h:
        add("Płynność systemowa", "sofr_effr", "SOFR − EFFR", h, "warn" if h[-1][1] > 0 else "ok", "Rynek repo; skoki w górę = stres (lekcja 6)", "bp")
    h = series(c, "WRESBAL")
    if h:
        t = trend(h, 4)
        add("Płynność systemowa", "wresbal", "Rezerwy (WRESBAL)", h,
            "info" if t is None else "ok" if t > 0 else "warn",
            f"Liczy się kierunek i dynamika; zmiana 4 obs.: {t:+.1f}%" if t is not None else "za mało danych", "mln USD")
    h = series(c, "WALCL")
    if h:
        t = trend(h, 4)
        add("Płynność systemowa", "walcl", "Bilans Fed (WALCL)", h, "info",
            ("Fed luzuje" if t and t > 0 else "Fed zacieśnia") + (f"; zmiana 4 obs.: {t:+.2f}%" if t is not None else ""), "mln USD")
    h = series(c, "WTREGEN")
    if h:
        p = pctile(h)
        add("Płynność systemowa", "tga", "TGA (WTREGEN)", h, "warn" if p > 90 or p < 10 else "ok",
            f"Patrzymy na skrajności; percentyl w oknie: {p:.0f}", "mln USD")
    h = diff(c, "DGS10", "DGS2")
    if h:
        v = h[-1][1]
        add("Sentyment", "curve", "Krzywa 10Y − 2Y", h, "alert" if v < 0 else "ok", "Krytyczne zero: odwrócenie krzywej", "pp")
    h = series(c, "DGS10")
    if h:
        add("Sentyment", "y10", "Rentowność 10Y", h, "info", f"Trend 20 obs.: {trend(h, 20):+.1f}%" if trend(h, 20) is not None else "", "%")
    h = series(c, "BAMLH0A0HYM2")
    if h:
        add("Sytuacja rynkowa", "hy", "Spread HY OAS", h, "info", "Rozszerzanie się spreadu = rosnąca awersja do ryzyka", "pp")
    h = series(c, "VIXCLS")
    if h:
        add("Sytuacja rynkowa", "vix", "VIX", h, "info", "", "")
    h = series(c, "NFCI")
    if h:
        add("Sytuacja rynkowa", "nfci", "NFCI", h, "ok" if h[-1][1] < 0 else "warn", "Powyżej 0 = warunki zacieśnione", "")
    c.close()
    return out


def key() -> str:
    return settings.fred_api_key


def status() -> dict:
    c = db()
    rows = [{"series": s, "name": SERIES.get(s, s), "fetched": f, "error": e} for s, f, e in c.execute("select * from meta")]
    n = c.execute("select count(*) from obs").fetchone()[0]
    c.close()
    return {"key_set": bool(key()), "observations": n, "series": rows}


def panel_list() -> list[dict]:
    return [{"id": i, "section": sec} for i, sec, _ in PANELS]


def panel(pid: str, bars: int = 1300) -> dict:
    for i, _, fn in PANELS:
        if i == pid:
            c = db()
            try:
                return fn(c, max(30, min(bars, 3000)))
            except Exception as e:
                return {"id": pid, "error": f"{type(e).__name__}: {e}"}
            finally:
                c.close()
    return {"error": "nieznany panel"}


# --- odświeżanie w tle -------------------------------------------------------------------------

_lock = threading.Lock()
_stop = threading.Event()
_thread: threading.Thread | None = None
TZ = ZoneInfo("Europe/Warsaw")
STALE_H = 12


def refresh_now() -> dict:
    """Pobiera wszystko od razu (jeden pobierający naraz); zwraca stan."""
    if _lock.acquire(blocking=False):
        try:
            fetch_all()
        finally:
            _lock.release()
    return status()


def _last_fetch() -> dt.datetime | None:
    try:
        c = db()
        v = c.execute("select max(fetched) from meta").fetchone()[0]
        c.close()
        return dt.datetime.fromisoformat(v) if v else None
    except Exception:
        return None


def _loop() -> None:
    last = _last_fetch()
    slot = None
    if key() and (last is None or (dt.datetime.now() - last) > dt.timedelta(hours=STALE_H)):
        _safe_refresh()
    while not _stop.wait(60):
        now = dt.datetime.now(TZ)
        cur = (now.date(), now.hour)
        if now.hour in (7, 19) and slot != cur and key():
            slot = cur
            _safe_refresh()


def _safe_refresh() -> None:
    try:
        refresh_now()
    except Exception:  # błąd pobierania nie zabija pętli
        log.exception("odświeżanie wskaźników nie powiodło się")


def start_worker() -> None:
    global _thread
    if _thread and _thread.is_alive():
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="wskazniki", daemon=True)
    _thread.start()


def stop_worker() -> None:
    _stop.set()
