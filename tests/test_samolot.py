from datetime import date, timedelta

from app.services import osobiste, samolot


def _fake(monkeypatch):
    d1 = (date.today() - timedelta(days=5)).isoformat()
    d2 = (date.today() - timedelta(days=400)).isoformat()
    head = ["No.", "Date", "Model", "Reg", "Place", "Time", "Place2", "Time2", "Block Time", "LDGs", "Aircraft Cat",
            "Flight Condition", "Flight Type", "Pilot Function", "Commander Name", "Remarks"]
    shown = {
        "LOGBOOK": [head, ["1", d2, "Cessna 152", "SP-NIC", "EPPK", "14:00", "EPPK", "14:33", "0:33", "1", "SE", "Day", "Training", "Dual", "X", ""],
                    ["2", d1, "Extra 300", "SP-AOX", "EPOK", "10:00", "EPOK", "11:10", "1:10", "2", "SE", "Day", "Acro", "PIC", "X", ""]],
        "JourneyBook": [["", "", "", "Total time"], ["Column 1", "dep", "arr", "time", "fuel", "oil", "total Time"],
                        ["16-06-2025", "CRS 54/2025", "Airframe"], ["15-07-2025", "15:00", "15:06", "0:06", "", "", "1013:21"]],
    }
    monkeypatch.setattr(osobiste.google, "sheet_values", lambda s, r, formatted=True: shown[r.split("!")[0]])
    monkeypatch.setattr(osobiste.google, "sheet_links", lambda s, r: shown[r.split("!")[0]])
    osobiste._cache.clear()


def test_stats(monkeypatch):
    _fake(monkeypatch)
    fl = samolot.flights()
    assert fl[0].reg == "SP-AOX"
    st = samolot.stats(fl)
    assert st["total"]["h"] == "1:43" and st["d30"]["flights"] == 1 and st["d365"]["flights"] == 1
    assert st["aox"] == "1:10" and st["last_days"] == 5


def test_journey_header_offset(monkeypatch):
    _fake(monkeypatch)
    jb = samolot.journey()
    assert jb["total"] == "1013:21" and jb["rows"][0]["time"] == "0:06"


def test_pages(logged_in, monkeypatch):
    _fake(monkeypatch)
    monkeypatch.setattr(samolot, "maintenance", lambda: [["Płatowiec", "1042.03"]])
    assert "SP-AOX" in logged_in.get("/samolot").text
    assert "Extra 300" in logged_in.get("/samolot?tab=logbook").text
    assert "1013:21" in logged_in.get("/samolot?tab=pot").text
