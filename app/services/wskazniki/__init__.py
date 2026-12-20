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
        _export_to_vault()
    return status()


def _export_to_vault() -> None:
    """Po odświeżeniu: gielda-wskazniki.json w vault/99-system dla Apps Script (w tle, błąd tylko w logu)."""
    from .. import google, vault_export
    if google.TOKEN_FILE.exists():
        threading.Thread(target=vault_export.export_wskazniki, daemon=True).start()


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


def snapshot(bars: int = 400) -> dict:
    """Bieżące wartości paneli (ostatnia, sprzed 5/20/60/120 sesji) i surowych serii — do opisu sytuacji rynkowej."""
    def back(v, n):
        return v[-1 - n] if len(v) > n else None

    panels = {}
    for p in panel_list():
        d = panel(p["id"], bars)
        ser = []
        for s in d.get("series", []):
            v = s["vals"]
            nn = [x for x in v if x is not None]
            ser.append({"n": s["name"], "last": nn[-1] if nn else None, "m5": back(v, 5), "m20": back(v, 20),
                        "m60": back(v, 60), "m120": back(v, 120)})
        panels[p["id"]] = {"t": d.get("title"), "err": d.get("error"), "date": (d.get("dates") or [None])[-1], "s": ser,
                           "lab": (d.get("label") or {}).get("text"),
                           "tab": [[c[0] for c in r] for r in (d.get("table") or {}).get("rows", [])],
                           "hl": [(h["y"], h["label"]) for h in d.get("hlines", [])]}
    raw = {}
    c = db()
    for (s,) in c.execute("select distinct s from obs order by s").fetchall():
        rows = c.execute("select d,v from obs where s=? order by d desc limit 130", (s,)).fetchall()
        if rows:
            raw[s] = {"d": rows[0][0], "last": rows[0][1], "m5": back([r[1] for r in rows[::-1]], 5),
                      "m20": back([r[1] for r in rows[::-1]], 20), "m60": back([r[1] for r in rows[::-1]], 60),
                      "m120": back([r[1] for r in rows[::-1]], 120)}
    c.close()
    return {"panels": panels, "raw": raw}


# --- opis sytuacji rynkowej napisany przez asystenta AI — Gemini/Grok (plik .md lub Dokument Google na Dysku, vault-new/99-system) ---------
OPIS_FOLDER = "1JzBJnvVCMyCh0aYiD9htTHrlJZ6Yw73k"
OPIS_PREFIX = "gielda-wskazniki-opis"
OPIS_TTL = 300
_opis_cache: dict = {"t": 0.0, "v": None}


def _parse_opis(raw: str) -> tuple[dict, str]:
    """Rozdziela frontmatter (proste pary klucz: wartość) i treść."""
    meta: dict = {}
    body = raw.replace("\r\n", "\n").lstrip("\ufeff")
    if body.startswith("---\n"):
        end = body.find("\n---", 4)
        if end > 0:
            for line in body[4:end].split("\n"):
                k, _, v = line.partition(":")
                if k.strip() and _:
                    meta[k.strip()] = v.strip()
            body = body[end + 4:].lstrip("\n")
    return meta, body.strip()


def opis(fresh: bool = False) -> dict:
    """Najnowszy plik gielda-wskazniki-opis*.md z Dysku. Nigdy nie rzuca: błąd wraca w polu `error`."""
    import time
    if not fresh and _opis_cache["v"] is not None and time.time() - _opis_cache["t"] < OPIS_TTL:
        return _opis_cache["v"]
    from .. import google
    try:
        files = google.drive_newest(OPIS_PREFIX, OPIS_FOLDER, limit=5)
        if not files:
            res = {"empty": True, "reason": "Brak pliku z opisem na Dysku."}
        else:
            res = None
            for f in files:   # od najnowszego; szablon/pusty plik pomijamy i bierzemy następny
                meta, body = _parse_opis(google.drive_text(f["id"], f.get("mimeType", "")))
                placeholder = meta.get("dane_z") == "brak" or len(body) < 400   # szablon albo pusty; brak frontmatteru (np. Dokument Google) to nie szablon
                if not placeholder:
                    res = {"empty": False, "name": f["name"], "modified": f.get("modifiedTime"), "url": f.get("webViewLink"),
                           "dane_z": meta.get("dane_z"), "zapisano": meta.get("zapisano"), "body": body, "reason": ""}
                    break
            if res is None:
                f = files[0]
                res = {"empty": True, "name": f["name"], "modified": f.get("modifiedTime"), "url": f.get("webViewLink"),
                       "body": "", "reason": "Asystent AI jeszcze nie zapisał opisu."}
    except Exception as e:   # brak tokenu, sieć, Google — karta pokazuje komunikat, reszta strony działa
        return {"error": f"{type(e).__name__}: {e}"}
    _opis_cache.update(t=time.time(), v=res)
    return res
