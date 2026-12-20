"""Dodaj lot (flight_write) — na atrapie arkuszy LOGBOOK (+ Settings) i JourneyBook: plan, zapis, weryfikacja, cofnięcie."""
import re

import pytest

from app.services import flight_write as fw, google, poczekalnia as pcz

LB_HEAD = ["No.", "Date", "Model", "Reg", "Place", "Time", "Place2", "Time2", "Block Time", "LDGs", "Aircraft Cat",
           "Flight Condition", "Flight Type", "Pilot Function", "Commander Name", "Remarks"]


def _a1(a):
    m = re.match(r"^([A-Z]+)(\d+)$", a)
    c = 0
    for ch in m.group(1):
        c = c * 26 + ord(ch) - 64
    return int(m.group(2)), c


class Sheets:
    def __init__(self):
        d1 = fw.serial("2026-11-28")
        self.tabs = {
            "LOGBOOK": [LB_HEAD,
                        [101, d1, "Extra 300", "SP-AOX", "EPGD", 10 * 60 / 1440, "EPGD", 10.5 * 60 / 1440, 30 / 1440, 1, "SE", "Day", "Acro", "PIC", "Kędzierski Grzegorz", ""],
                        [102, "", "=VLOOKUP(D3;Settings!G:H;2;0)"], [103, "", "=VLOOKUP(D4;Settings!G:H;2;0)"]],
            "Settings": [["Listy"], [""], ["", "Cat", "Cond", "Type", "Func", "", "Model", "Reg"],
                         ["", "SE", "Day", "Acro", "PIC", "", "Extra 300", "SP-AOX"], ["", "ME", "Night", "Local", "Dual", "", "C152", "SP-KAD"],
                         ["", "", "", "Training"]],
            "JourneyBook": [["SP-AOX JourneyBook"], ["", "", "", "=SUM(D5:D212)"], [""],
                            ["Column 1", "dep", "arr", "time", "fuel", "oil", "total Time", "", "notatki"],
                            [d1, 600 / 1440, 630 / 1440, "=C5-B5", "", "", 1000 + 30 / 1440, "", "x"],
                            ["", "", "", "", "", "", "", "", "stare"]],
        }
        self.sid = {fw.LOGBOOK_ID: ("LOGBOOK", "Settings"), fw.POT_ID: ("JourneyBook",)}
        self.writes, self.fail = [], None

    def _eval(self, tab, r, c, depth=0):
        g = self.tabs[tab]
        x = g[r - 1][c - 1] if r <= len(g) and c <= len(g[r - 1]) else ""
        if isinstance(x, str) and x.startswith("="):
            m = re.match(r"^=([A-Z])(\d+)([-+])([A-Z])(\d+)$", x)
            if not m or depth > 50:
                return "Extra 300" if "VLOOKUP" in x else 0
            a = self._eval(tab, int(m.group(2)), ord(m.group(1)) - 64, depth + 1) or 0
            b = self._eval(tab, int(m.group(5)), ord(m.group(4)) - 64, depth + 1) or 0
            return a - b if m.group(3) == "-" else a + b
        return x

    def _rng(self, rng):
        tab, a = rng.split("!")
        p, q = a.split(":")
        (r1, c1), (r2, c2) = _a1(p), _a1(q)
        return tab, r1, c1, r2, c2

    def values(self, sid, rng, formatted=True):
        tab, r1, c1, r2, c2 = self._rng(rng)
        g = self.tabs[tab]
        out = []
        for r in range(r1, min(r2, len(g)) + 1):
            row = [self._eval(tab, r, c) for c in range(c1, min(c2, max(len(g[r - 1]), 1)) + 1)]
            if formatted:
                row = ["" if x == "" else (fw.fmt_hh(round(x * 1440)) if isinstance(x, float) and x < 1 else str(x)) for x in row]
            out.append(row)
        return out

    def links(self, sid, rng):
        tab, r1, c1, r2, c2 = self._rng(rng)
        return [list(r) for r in self.tabs[tab][r1 - 1:r2]]

    def update(self, sid, rng, vals, raw=True):
        tab, a = rng.split("!")
        r, c = _a1(a)
        x = vals[0][0]
        if self.fail and self.fail(tab, r, c, x):
            raise google.GoogleError("awaria")
        g = self.tabs[tab]
        while len(g) < r:
            g.append([])
        while len(g[r - 1]) < c:
            g[r - 1].append("")
        g[r - 1][c - 1] = x
        self.writes.append((tab, r, c, x))


@pytest.fixture
def sh(monkeypatch):
    s = Sheets()
    monkeypatch.setattr(google, "sheet_values", s.values)
    monkeypatch.setattr(google, "sheet_links", s.links)
    monkeypatch.setattr(google, "sheet_update", s.update)
    monkeypatch.setattr(google, "sheet_gid", lambda sid, t: 5)
    monkeypatch.setattr(google, "sheet_copy_formulas", lambda *a, **k: s.writes.append(("fmt",) + a[2:4]))
    monkeypatch.setattr(google, "refresh_sheet", lambda sid: None)
    return s


AOX = {"date": "2026-12-05", "reg": "SP-AOX", "place": "EPGD", "time": "9:40", "time2": "10:25", "ldgs": "3", "func": "PIC",
       "journey": True, "fuel": "40", "oil": ""}


def test_helpers():
    assert fw.from_serial(fw.serial("2026-12-05")) == "2026-12-05" and fw.serial("1899-12-31") == 1
    assert fw.parse_hm("9:05") == 545 and fw.parse_hm("24:00") is None and fw.fmt_hh(545) == "09:05" and fw.fmt_hm(605) == "10:05"
    assert fw.cell_iso(fw.serial("2026-01-02")) == "2026-01-02" and fw.cell_iso("", "02.01.2026") == "2026-01-02"
    assert fw.cell_min(0.5) == 720 and fw.cell_min("", "07:30") == 450
    assert fw.defaults({"reg": "sp-aox"})["type"] == "Acro" and fw.defaults({"reg": "SP-KAD"}).get("type") is None


def test_plan_defaults_journey_and_position(sh):
    p = fw.plan(AOX)
    assert p["errors"] == [] and p["logbook"]["row"] == 3 and p["logbook"]["no"] == "102" and p["logbook"]["has_model_formula"]
    v = p["values"]
    assert v["cat"] == "SE" and v["cond"] == "Day" and v["type"] == "Acro" and v["cmd"] == "Kędzierski Grzegorz" and v["block"] == 45
    assert p["logbook"]["preview"][1:9] == ["2026-12-05", "Extra 300", "SP-AOX", "EPGD", "09:40", "EPGD", "10:25", "0:45"]
    j = p["journey"]
    assert j["row"] == 6 and j["preview"][:7] == ["05-12-2026", "09:40", "10:25", "0:45", "40", "", "(formuła)"]
    assert sh.writes == []


def test_plan_errors_and_duplicate(sh):
    p = fw.plan({"date": "2026-02-30", "reg": "SP-XXX", "time": "25:00", "ldgs": "x", "cat": "ZZ"})
    assert "Data: podaj poprawną datę." in p["errors"] and any("SP-XXX" in e for e in p["errors"])
    assert "Start: podaj godzinę w formacie GG:MM." in p["errors"] and "Lądowania: podaj liczbę 0–99." in p["errors"]
    assert any("„ZZ” nie jest na liście" in e for e in p["errors"])
    d = fw.plan({**AOX, "date": "2026-11-28", "time": "10:00"})
    assert d["errors"] == ["Taki lot już jest w LOGBOOK (wiersz 2: 2026-11-28, SP-AOX, start 10:00)."]
    old = fw.plan({**AOX, "date": "2026-11-01"})
    assert any("starszy niż ostatni wpis" in w for w in old["warnings"])


def test_commit_writes_logbook_and_journey(sh):
    r = fw.commit(AOX)
    assert r["ok"] and r["logbook_row"] == 3 and r["journey_row"] == 6
    lb = sh.tabs["LOGBOOK"][2]
    assert lb[0] == 102 and lb[1] == fw.serial("2026-12-05") and lb[2].startswith("=VLOOKUP")   # No. i Model nietknięte
    assert lb[3:6] == ["SP-AOX", "EPGD", 580 / 1440] and lb[8] == 45 / 1440 and lb[9] == 3 and lb[12] == "Acro"
    jb = sh.tabs["JourneyBook"][5]
    assert jb[0] == fw.serial("2026-12-05") and jb[3] == "=C6-B6" and jb[4] == 40.0 and jb[6] == "=G5+D6" and jb[8] == "stare"
    assert ("fmt", 5, 6) in sh.writes   # format z poprzedniego wpisu


def test_other_plane_skips_journey_and_writes_model_without_formula(sh):
    sh.tabs["LOGBOOK"][2][2] = ""
    r = fw.commit({**AOX, "reg": "SP-KAD", "type": "Local"})
    assert r["journey_row"] is None and sh.tabs["LOGBOOK"][2][2] == "C152" and len(sh.tabs["JourneyBook"][5]) == 9 and sh.tabs["JourneyBook"][5][0] == ""


def test_failure_clears_written_cells(sh):
    sh.fail = lambda tab, r, c, x: tab == "JourneyBook" and c == 3
    with pytest.raises(google.GoogleError):
        fw.commit(AOX)
    assert all(x in ("", 102) or (isinstance(x, str) and x.startswith("=VLOOKUP")) for x in sh.tabs["LOGBOOK"][2])
    assert sh.tabs["JourneyBook"][5][:3] == ["", "", ""]


def test_inbox_lot_form_and_missing():
    f = fw.from_inbox({"date": "2026-12-05", "reg": "sp-aox", "time": "9:40", "flightType": "", "journey": "tak"})
    assert f["reg"] == "SP-AOX" and f["type"] == "Acro" and f["time"] == "09:40" and f["journey"] is True and f["cat"] == "SE"
    assert fw.missing(f) == ["skąd", "lądowanie", "funkcja"]


class _Drive:
    def __init__(self, files):
        self.files = {"inbox": {"id": "inbox", "name": "00-inbox", "mimeType": pcz.FOLDER_MIME, "parent": pcz.VAULT_ROOT, "text": ""}}
        for i, (n, t) in enumerate(files):
            self.files[f"f{i}"] = {"id": f"f{i}", "name": n, "mimeType": "application/json", "parent": "inbox", "text": t}

    def folder(self, name, parent):
        for f in self.files.values():
            if f["name"] == name and f["parent"] == parent:
                return f["id"]
        self.files["dir-" + name] = {"id": "dir-" + name, "name": name, "mimeType": pcz.FOLDER_MIME, "parent": parent, "text": ""}
        return "dir-" + name

    def move(self, fid, add, remove):
        self.files[fid]["parent"] = add


def _inbox(monkeypatch, files):
    d = _Drive(files)
    monkeypatch.setattr(google, "drive_folder", d.folder)
    monkeypatch.setattr(google, "drive_children", lambda p: [f for f in d.files.values() if f["parent"] == p])
    monkeypatch.setattr(google, "drive_text", lambda i, m="": d.files[i]["text"])
    monkeypatch.setattr(google, "drive_move", d.move)
    return d


def test_inbox_lot_card_and_approve(sh, monkeypatch, logged_in):
    d = _inbox(monkeypatch, [("lot_1.json", '{"typ": "lot", "date": "2026-12-05", "reg": "SP-AOX", "place": "EPGD", "time": "9:40"}')])
    it = pcz.scan()["items"][0]
    assert it.lot and not it.here and it.warnings == ["Do uzupełnienia: lądowanie, funkcja"] and it.title == "2026-12-05 · SP-AOX · EPGD"
    html = logged_in.get("/pulpit").text
    assert "/dodaj/lot?pcz=f0" in html
    page = logged_in.get("/dodaj/lot?pcz=f0").text
    assert 'name="_pcz" value="f0"' in page and "do uzupełnienia: lądowanie, funkcja" in page and 'value="09:40"' in page
    res = logged_in.post("/dodaj/lot/commit", data={**{k: v for k, v in AOX.items() if k != "journey"}, "journey": "on", "_pcz": "f0"}).json()
    assert res["ok"] and res["pcz"] and res["journey_row"] == 6 and d.files["f0"]["parent"] == "dir-przetworzone"
