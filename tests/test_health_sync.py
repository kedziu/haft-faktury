"""Health Sync → BIO i Treningi na wirtualnym Google (zmyślone dane)."""
import datetime as dt

import pytest

import vmock
from app.services import health_sync as hs
from app.services.osobiste import SHEET_ID

D = dt.date
NOW = dt.datetime(2026, 12, 24, 21, 0, tzinfo=hs.TZ)
HEAD_ACT = "Source app,Activity type,Activity name,Date,Time,Elapsed time,Average heart rate,Max heart rate\n"
BIO = ["Data", "Masa ciała (kg)", "Sen razem", "Sen głęboki", "Sen REM", "Zaśnięcie", "Tętno spoczynkowe", "HRV (ms)", "SpO₂ (%)",
       "Kroki", "Trening: czas", "Trening: średnie tętno", "Trening: maks. tętno", "Uwagi"]


def points(day, name, vals):
    return f"Date,Time,{name}\n" + "".join(f"{day} {t},{t},{x}\n" for t, x in vals)


def sleep(*rows):
    return "Date,Time,Duration in seconds,Sleep stage\n" + "".join(f"{s},{s[11:]},{q},{st}\n" for s, q, st in rows)


NIGHT_24 = [("2026.12.23 23:00:00", 600, "awake"), ("2026.12.23 23:10:00", 7200, "deep"), ("2026.12.24 01:10:00", 3600, "rem"),
            ("2026.12.24 02:10:00", 10800, "light")]


@pytest.fixture
def g(monkeypatch, tmp_path):
    v = vmock.VirtualGoogle().install(monkeypatch)
    monkeypatch.setattr(hs, "STATE_FILE", tmp_path / "hs.json")
    v.nodes[hs.ROOT] = {"id": hs.ROOT, "name": "Health Sync", "parent": None, "mimeType": hs.FOLDER_MIME}
    tabs = v.books[SHEET_ID].tabs
    tabs["BIO"] = vmock.Tab("BIO", 90, [BIO, [{"date": "2026-12-20"}, "", 0.3], [{"date": "2026-12-23"}, 82.4, "", "", "", "", "", "", "", 100]], {})
    tabs["Treningi"] = vmock.Tab("Treningi", 91, [["Data", "Zmęczenie", "Komentarz", "Kardio: Bieżnia pod górę", "Klatka: Pompki"],
                                                  [{"date": "2026-12-22"}, 4, "", "35 min", "12/10"]], {})
    return v


def put(g, folder, name, text, modified="2026-12-24T14:00:00Z"):
    fid = g.drive_upload(name, text.encode(), "text/csv", g.drive_folder("Health Sync " + folder, hs.ROOT))["id"]
    g.nodes[fid]["modifiedTime"] = modified
    return fid


def rows(g, tab="BIO"):
    vals = g.sheet_values(SHEET_ID, f"{tab}!A1:Z99", formatted=False)
    return {hs._day(r[0]): dict(zip(vals[0], r)) for r in vals[1:]}


def run(**kw):
    rep = hs.run(now=NOW, **kw)
    assert rep["ok"], rep["error"]
    return rep


def test_names():
    assert hs.parse_name("Sleep 2026.12.23 00.00 Health Connect.csv") == ("Sleep", D(2026, 12, 23), D(2026, 12, 23))
    assert hs.parse_name("Steps 2026.11.23-2026.12.23 Health Connect.csv") == ("Steps", D(2026, 11, 23), D(2026, 12, 23))
    assert hs.parse_name("Heart rate 51-2026 Health Connect.csv") == ("Heart rate", D(2026, 12, 14), D(2026, 12, 20))
    assert hs.parse_name("TRAINING 2026.12.24 11.50.csv")[0] == hs.parse_name("2026.12.24 11.50-TRAINING.fit")[0] == "activity"
    assert hs.parse_name("notatki.txt") is None


def test_bio_values_weight_and_idempotence(g):
    put(g, "Sleep", "Sleep 2026.12.23 00.00 Health Connect.csv", sleep(*NIGHT_24))
    put(g, "Heart rate", "HRV 2026.12.24 Health Connect.csv", points("2026.12.24", "heart rate variability", [("01:00:00", 80), ("02:00:00", 91), ("09:00:00", 10)]))
    put(g, "Heart rate", "RHR 2026.12.23 Health Connect.csv", points("2026.12.23", "Heart rate", [("00:00:00", 52)]))
    put(g, "Heart rate", "Heart rate 2026.12.23 Health Connect.csv", points("2026.12.23", "Heart rate", [("00:00:00", 199)]))
    put(g, "Steps", "Steps 2026.12.23 Health Connect.csv", points("2026.12.23", "Steps", [("10:00:00", 4000), ("11:00:00", 640)]))
    put(g, "Activities", "TRAINING 2026.12.24 11.50.csv", HEAD_ACT + "Health Sync,TRAINING,null,2026.12.24 11:50:25,11:50:25,3578,107,147\n")
    run()
    r = rows(g)
    assert list(r) == [D(2026, 12, 20), D(2026, 12, 23), D(2026, 12, 24)]
    d23, d24 = r[D(2026, 12, 23)], r[D(2026, 12, 24)]
    assert (d23["Masa ciała (kg)"], d23["Kroki"], d23["Tętno spoczynkowe"], d23["Sen razem"]) == (82.4, 4640, 52, "")
    assert [round(d24[k] * 1440) for k in ("Sen razem", "Sen głęboki", "Sen REM", "Zaśnięcie")] == [360, 120, 60, 23 * 60 + 10]
    assert (d24["HRV (ms)"], round(d24["Trening: czas"] * 86400), d24["Trening: maks. tętno"]) == (86, 3578, 147)
    assert d24["Uwagi"] == "Treningi: TRAINING 11:50 (59 min)."
    assert rows(g, "Treningi").keys() == {D(2026, 12, 22)}   # siła z zegarka nie trafia do Treningów
    assert run()["changes"] == []


def test_older_days_only_fill_blanks(g):
    put(g, "Steps", "Steps 2026.12.20 Health Connect.csv", points("2026.12.20", "Steps", [("10:00:00", 700)]))
    put(g, "Sleep", "Sleep 2026.12.19 00.00 Health Connect.csv", sleep(("2026.12.19 23:00:00", 3600, "light")))
    run()
    d = rows(g)[D(2026, 12, 20)]
    assert (d["Kroki"], d["Sen razem"]) == (700, 0.3)


def test_sleep_already_in_sheet_is_not_reported_missing(g):
    put(g, "Sleep", "Sleep 2026.11.23-2026.12.23 Health Connect.csv", sleep(("2026.12.18 23:00:00", 3600, "light"), *NIGHT_24))
    put(g, "Heart rate", "HRV 2026.12.20 Health Connect.csv", points("2026.12.20", "HRV", [("01:00:00", 80)]))
    run()
    d = rows(g)[D(2026, 12, 20)]
    assert (d["Sen razem"], d.get("HRV (ms)", ""), d.get("Uwagi", "")) == (0.3, "", "")


def test_row_inserted_in_date_order_and_nothing_before_first_day(g):
    put(g, "Steps", "Steps 2026.12.21 Health Connect.csv", points("2026.12.21", "Steps", [("10:00:00", 5)]))
    put(g, "Steps", "Steps 2026.12.19 Health Connect.csv", points("2026.12.19", "Steps", [("10:00:00", 5)]))
    run()
    assert list(rows(g)) == [D(2026, 12, 20), D(2026, 12, 21), D(2026, 12, 23)]


def test_missing_sleep_only_when_later_night_exists(g):
    data = hs.Data()
    night = lambda a: (dt.datetime.fromisoformat(a), 3600, "light")
    data.sleep = [night("2026-12-21T23:00"), night("2026-12-23T23:00")]
    data.points["hrv"] = {D(2026, 12, 23): {dt.datetime(2026, 12, 23, 1): 70.0}, D(2026, 12, 25): {dt.datetime(2026, 12, 25, 1): 70.0}}
    r = hs.bio_days(data, [D(2026, 12, 23), D(2026, 12, 25)])
    assert r[D(2026, 12, 23)] == {"hrv": 70, "note": [hs.NO_SLEEP]}
    assert D(2026, 12, 25) not in r   # plik snu mógł jeszcze nie dojść


def test_newer_sleep_file_wins_over_overlapping_older():
    f = lambda m: hs.File("x", "x", "p", m, "Sleep", D(2026, 12, 23), D(2026, 12, 23))
    data = hs.Data()
    data.add(f("2"), sleep(*NIGHT_24))
    data.add(f("1"), sleep(("2026.12.23 23:05:00", 20000, "light")))
    assert len(data.sleep) == 4


def test_awake_and_active_calories(g):
    g.books[SHEET_ID].tabs["BIO"].rows[0] += [vmock.cell_from("Wybudzenia (min)"), vmock.cell_from("Wybudzenia (liczba)"), vmock.cell_from("Aktywne kalorie (kcal)")]
    a = "2026.12.24 05:"
    put(g, "Sleep", "Sleep 2026.12.23 00.00 Health Connect.csv",
        sleep(*NIGHT_24, (a + "10:00", 720, "awake"), (a + "22:00", 60, "awake"), (a + "23:00", 540, "light"), (a + "32:00", 900, "awake")))
    for day, kcal in (("23", "488.13"), ("24", "605.7")):
        put(g, "Energy burned", f"Energy burned 2026.12.{day} Health Connect.csv",
            "Date,Time,Active calories,Resting calories,Total calories\n" f'2026.12.{day} 00:00:00,00:00:00,"{kcal}","0.0","394.0"\n')
    run()
    r = rows(g)
    assert (r[D(2026, 12, 24)]["Wybudzenia (min)"], r[D(2026, 12, 24)]["Wybudzenia (liczba)"],
            r[D(2026, 12, 24)]["Aktywne kalorie (kcal)"]) == (13, 1, 606)
    assert (r[D(2026, 12, 23)].get("Wybudzenia (min)", ""), r[D(2026, 12, 23)]["Aktywne kalorie (kcal)"]) == ("", 488)


def test_note_keeps_owner_text():
    old = "Dzień niepełny: kroki do 13:58, tętno spoczynkowe pojawi się 25.12. Trening od 11:50. Ból głowy."
    v = {"train": 0.04, "note": ["Treningi: TRAINING 11:50 (59 min)."]}
    assert hs.merge_note(old, v) == "Ból głowy. Treningi: TRAINING 11:50 (59 min)."
    assert hs.merge_note("Sen w dwóch częściach: do 5:15 i 6:31–7:08.", {"note": []}).startswith("Sen w")


def test_cardio_columns(g):
    act = "Health Sync,{},null,2026.12.{} {}:00:00,x,{},120,150\n"
    put(g, "Activities", "a 2026.12.22 10.00.csv", HEAD_ACT + act.format("RUNNING_TREADMILL", 22, 10, 1200))
    put(g, "Activities", "a 2026.12.23 10.00.csv", HEAD_ACT + act.format("RUNNING_TREADMILL", 23, 10, 1200))
    put(g, "Activities", "b 2026.12.23 12.00.csv", HEAD_ACT + act.format("BIKING_STATIONARY", 23, 12, 1830))
    run()
    t = rows(g, "Treningi")
    assert t[D(2026, 12, 22)]["Kardio: Bieżnia pod górę"] == "35 min"   # wpisane zostaje
    assert (t[D(2026, 12, 23)]["Kardio: Bieżnia pod górę"], t[D(2026, 12, 23)]["Kardio: Rower"]) == ("20 min", "31 min")
    assert t[D(2026, 12, 22)]["Klatka: Pompki"] == "12/10"
    put(g, "Activities", "a 2026.12.23 18.00.csv", HEAD_ACT + act.format("RUNNING_TREADMILL", 23, 18, 900))
    run()
    assert rows(g, "Treningi")[D(2026, 12, 23)]["Kardio: Bieżnia pod górę"] == "20 min, 15 min"
    assert hs.cardio({"Activity type": "RUNNING"}) is None


def test_walking_without_gps_is_treadmill(g):
    act = "Health Sync,WALKING,null,2026.12.{0} 10:40:54,x,3123,112,122\n"
    for day, track in (("23", "<Position><LatitudeDegrees>1</LatitudeDegrees></Position>"), ("24", "")):
        put(g, "Activities", f"WALKING 2026.12.{day} 10.40.csv", HEAD_ACT + act.format(day))
        put(g, "Activities", f"2026.12.{day} 10.40-WALKING.tcx", f"<Track><Trackpoint>{track}</Trackpoint></Track>")
    run()
    t = rows(g, "Treningi")
    assert t[D(2026, 12, 24)]["Kardio: Bieżnia pod górę"] == "52 min"
    assert D(2026, 12, 23) not in t   # spacer na dworze zostaje tylko w BIO


def test_archive(g):
    s = points("2026.12.18", "Steps", [("10:00:00", 5)])
    old = put(g, "Steps", "Steps 2026.12.18 Health Connect.csv", s)
    keep = put(g, "Steps", "Steps 2026.12.19 Health Connect.csv", s)
    prev = put(g, "Steps", "Steps 2026.11.22-2026.12.22 Health Connect.csv", s)
    last = put(g, "Steps", "Steps 2026.11.23-2026.12.23 Health Connect.csv", s)
    hr = put(g, "Heart rate", "Heart rate 2026.12.18 Health Connect.csv", "x")
    bad = put(g, "Sleep", "Sleep 2026.12.10 00.00 Health Connect.csv", "coś innego")
    other = put(g, "Steps", "notatki.txt", "x")
    assert run(dry=True)["archived"] == 3 and "archiwum" not in g.path_of(old)
    rep = run()
    assert {f for f in (old, keep, prev, last, hr, bad, other) if "/archiwum/2026-12/" in g.path_of(f)} == {old, prev, hr}
    assert "Sleep 2026.12.10" in rep["warnings"][0]
    assert not g.trashed


def test_file_replaced_during_run_is_skipped(g, monkeypatch):
    gone = put(g, "Steps", "Steps 2026.12.24 Health Connect.csv", "x")
    put(g, "Steps", "Steps 2026.12.23 Health Connect.csv", points("2026.12.23", "Steps", [("10:00:00", 9)]))
    read = g.drive_text

    def text(fid, mime=""):
        if fid == gone:
            raise hs.google.GoogleError("Google API 404: File not found")
        return read(fid)
    monkeypatch.setattr(hs.google, "drive_text", text)
    run()
    assert rows(g)[D(2026, 12, 23)]["Kroki"] == 9


def test_failed_write_archives_nothing(g, monkeypatch):
    old = put(g, "Steps", "Steps 2026.12.10 Health Connect.csv", points("2026.12.24", "Steps", [("10:00:00", 5)]))
    monkeypatch.setattr(hs.google, "sheet_update", lambda *a, **k: None)   # zapis, który się nie przyjął
    rep = hs.run(now=NOW)
    assert not rep["ok"] and rep["error"] and "archiwum" not in g.path_of(old)
    assert hs.status()["error"] == rep["error"]


def test_due():
    t = lambda h, d=24: dt.datetime(2026, 12, d, h, 30, tzinfo=hs.TZ)
    ok = lambda x: {"at": x.isoformat(), "ok": True}
    assert hs.due(t(12), None)
    assert not hs.due(t(12), ok(t(7)))
    assert hs.due(t(21), ok(t(12)))
    assert not hs.due(t(3), ok(t(21, 23)))
    assert hs.due(t(12), {"at": t(10).isoformat(), "ok": False})
    assert not hs.due(t(12), {"at": (t(12) - dt.timedelta(minutes=5)).isoformat(), "ok": False})
