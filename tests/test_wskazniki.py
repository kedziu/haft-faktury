"""Giełda › Wskaźniki: obliczenia na sztucznych danych (bez sieci), API i zakładka."""
import datetime as dt
import math

import pytest

from app.services import wskazniki as w


@pytest.fixture
def wdb(tmp_path, monkeypatch):
    monkeypatch.setattr(w, "DB", str(tmp_path / "w.db"))
    c = w.db()
    start = dt.date(2023, 1, 2)
    base = {"EFFR": 4.3, "IORB": 4.4, "SOFR": 4.31, "SRFTSYD": 4.5, "WALCL": 7e6, "WRESBAL": 3.2e6, "WTREGEN": 6e5,
            "DGS2": 4.0, "DGS10": 4.2, "BAMLH0A0HYM2": 3.0, "M2SL": 21000, "BOGMBASE": 5.5e6, "PCEPILFE": 124,
            "VIXCLS": 16, "NFCI": -0.4, "SOFRVOL": 1500, "WSHOMCB": 2.3e6}
    ybase = {"^NDX": 15000, "^RUT": 1800, "DX-Y.NYB": 103, "^MOVE": 100, "HYG": 75, "IEF": 95, "LQD": 105, "^VIX": 16, "JPY=X": 140}
    rows = []
    for n in range(900):
        d = start + dt.timedelta(days=n)
        if d.weekday() >= 5:
            continue
        for s, b in base.items():
            rows.append((s, d.isoformat(), b * (1 + 0.02 * math.sin(n / 40 + len(s))) + (0.001 * n if b < 100 else 0)))
        for s, b in ybase.items():
            rows.append(("Y:" + s, d.isoformat(), b * (1 + 0.05 * math.sin(n / 30 + len(s)))))
    c.executemany("insert or replace into obs values(?,?,?)", rows)
    c.commit(); c.close()
    return tmp_path


def test_all_panels_compute(wdb):
    for p in w.panel_list():
        d = w.panel(p["id"])
        assert "error" not in d, (p["id"], d.get("error"))
        assert d["dates"] and d["series"], p["id"]


def test_status_and_missing_key(wdb, monkeypatch):
    monkeypatch.setattr(w.settings, "fred_api_key", "")
    assert w.status()["key_set"] is False and w.status()["observations"] > 0
    def offline(c, s):
        raise RuntimeError("offline")
    monkeypatch.setattr(w, "fetch_yahoo", offline)
    w.fetch_all()                       # bez klucza i bez sieci: błędy w meta, bez wyjątku
    errs = {r["series"]: r["error"] for r in w.status()["series"]}
    assert errs["EFFR"] == "brak FRED_API_KEY" and errs["Y:^NDX"] == "offline"


def test_unknown_panel(wdb):
    assert w.panel("nie-ma") == {"error": "nieznany panel"}


def test_routes_and_tab(logged_in, wdb, monkeypatch):
    assert logged_in.get("/gielda/wskazniki/api/panels").json()
    assert logged_in.get("/gielda/wskazniki/api/indicators").status_code == 404   # karty usunięte
    assert logged_in.get("/gielda/wskazniki/api/status").json()["key_set"] in (True, False)
    r = logged_in.get("/gielda?tab=wskazniki")
    assert r.status_code == 200 and 'id="wsk"' in r.text and "wskazniki.js" in r.text and "Wskaźniki" in r.text
    assert logged_in.get("/static/wskazniki.js").status_code == 200
    monkeypatch.setattr(w, "refresh_now", lambda: {"ok": True})
    assert logged_in.post("/gielda/wskazniki/api/refresh").json() == {"ok": True}


def test_api_requires_login(client):
    assert client.get("/gielda/wskazniki/api/panels", follow_redirects=False).status_code in (302, 303, 307, 401)


def test_panels_carry_detailed_description(wdb):
    d = w.panel("carry")
    desc = d["info"]["desc"]
    assert desc and desc.get("what") and desc.get("meaning")
    assert w.panel("curve")["info"]["desc"]
    assert any(h["label"] == "30: status aktywny" for h in d["hlines"])


def test_snapshot(wdb):
    snap = w.snapshot()
    assert set(snap["panels"]) == {p["id"] for p in w.panel_list()}
    assert snap["raw"]["EFFR"]["last"] and snap["raw"]["Y:^VIX"]["m20"]
    assert all(not p["err"] for p in snap["panels"].values())


def test_export_files(wdb):
    from app.services.wskazniki import export as ex
    files = ex.build_all()
    assert set(files) == set(ex.FILES)
    data, know, instr = (files[n] for n in ex.FILES)
    assert "Stan wg progów:" in data and "## Surowe serie" in data and "`EFFR`" in data
    assert "Uwagi o danych" in data and "Brak migawki" in data          # pierwszy tydzień
    assert "### " in know and "Czym jest" in know and "Słownik" in know and "autorskie" in know
    import re as _re
    for name, body in files.items():
        assert not _re.search(ex.BANNED, body), (name, _re.search(ex.BANNED, body).group(0))
    assert "Struktura odpowiedzi" in instr and "Własna analiza (poza plikami)" in instr and "tylko z pliku danych" in instr
    assert "gielda-wskazniki-opis" in instr and "Zapis odpowiedzi" in instr and "Dokumentu Google" in instr
    # druga generacja w tym samym tygodniu nie dubluje migawki, a poprzedniego tygodnia jeszcze nie ma
    assert ex.build_data().count("Brak migawki") == 1


def test_export_compares_with_previous_week(wdb):
    import datetime as dt
    from app.services.wskazniki import export as ex
    ex.build_data(dt.datetime(2026, 11, 26, 8, 0, tzinfo=ex.TZ))        # migawka tygodnia W48
    md = ex.build_data(dt.datetime(2026, 12, 3, 8, 0, tzinfo=ex.TZ))    # tydzień W49 — porównanie z W48
    assert "Porównanie z migawką 2026-W48" in md and "Stan zmienił się?" in md


def test_state_bands():
    from app.services.wskazniki.export import _state
    def d(last, name="x", lab=None, tab=None, extra=None):
        return {"series": [{"n": name, "last": last, "m20": last}] + (extra or []), "lab": lab, "tab": tab or []}
    assert "alarmująco" in _state("effr_iorb", d(1.0))[0]
    assert "1,0 bp poniżej progu alarmowego 2 bp" in _state("effr_iorb", d(1.0))[1]
    assert "super" in _state("effr_iorb", d(9.0))[0]
    assert "kryzys" in _state("move", d(160))[0] and "okej" in _state("move", d(70))[0]
    assert "krytyczna" in _state("credit_destr", d(85, extra=[{"n": "s", "last": 70, "m20": 70}]))[0]
    assert "odwrócona" in _state("curve", d(-0.1))[0]
    assert "unwind" in _state("carry", d(-36))[0]


def test_opis_groka(monkeypatch, logged_in):
    from app.services import google
    raw = "---\ndane_z: 2026-12-03 19:20\nzapisano: 2026-12-04 07:05\n---\n\n# Giełda\n" + "tekst " * 100
    meta, body = w._parse_opis(raw)
    assert meta["dane_z"] == "2026-12-03 19:20" and body.startswith("# Giełda")
    monkeypatch.setattr(google, "drive_newest", lambda p, parent, limit=1: [{"id": "x", "name": "gielda-wskazniki-opis.md", "modifiedTime": "2026-12-04T06:05:00Z", "webViewLink": "https://d/x"}][0] if limit == 1 else [{"id": "x", "name": "gielda-wskazniki-opis.md", "modifiedTime": "2026-12-04T06:05:00Z", "webViewLink": "https://d/x"}])
    monkeypatch.setattr(google, "drive_text", lambda i, m="": raw)
    r = logged_in.get("/gielda/wskazniki/api/opis?fresh=1").json()
    assert not r["empty"] and r["zapisano"] == "2026-12-04 07:05" and r["body"].startswith("# Giełda")
    # szablon bez opisu (dane_z: brak) → pusty
    monkeypatch.setattr(google, "drive_text", lambda i, m="": "---\ndane_z: brak\n---\n# x\nkrótko")
    assert logged_in.get("/gielda/wskazniki/api/opis?fresh=1").json()["empty"] is True
    # błąd Google nie wywala strony
    def boom(*a): raise google.GoogleError("brak tokenu")
    monkeypatch.setattr(google, "drive_newest", boom)
    assert "error" in logged_in.get("/gielda/wskazniki/api/opis?fresh=1").json()
    w._opis_cache.update(t=0.0, v=None)
