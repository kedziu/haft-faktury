from datetime import date, timedelta

from app.services import osobiste, samolot


MAINT = [["", "", "", "", "stan 28/11/2026"],
         ["", "Element", "Całkowity nalot", "Od naprawy", "Przegląd przy", "FH do przeglądu", "Dni do przeglądu"],
         ["", "Płatowiec", "1042.03", "***", "1041:27", "-00:36", "-152"],
         ["", "Silnik", "1042:02", "90:02", "1066:27", "24:24", "***"],
         ["", "", "", "", "", "", ""],
         ["", "Po przerwie", "1", "", "", "", ""]]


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
    monkeypatch.setattr(samolot, "maintenance", lambda: samolot.maintenance_table(MAINT))
    assert "SP-AOX" in logged_in.get("/samolot").text
    assert "Extra 300" in logged_in.get("/samolot?tab=logbook").text
    assert "1013:21" in logged_in.get("/samolot?tab=pot").text


def test_maintenance_table():
    m = samolot.maintenance_table(MAINT)
    assert m["headers"][0] == "Element" and [r["element"] for r in m["rows"]] == ["Płatowiec", "Silnik"]
    p, e = m["rows"]
    assert p["cells"][0] == "1042:02" and p["cells"][1] == "" and p["warn"] and p["fh_neg"] and p["days_neg"]
    assert "termin minął 152 dni temu" in p["note"] and not e["warn"]
    assert samolot.maintenance_table([["nic"]]) is None


def test_pie():
    pi = samolot.pie([("Towing", "2:00"), ("Acro", "1:00"), ("Zero", "0:00")])
    assert pi["total"] == "3:00" and [g["key"] for g in pi["segs"]] == ["Towing", "Acro"] and pi["segs"][0]["pct"] == 67
    assert samolot.pie([])["total"] == "0:00"


def test_pot_page_like_vault(logged_in, monkeypatch):
    _fake(monkeypatch)
    monkeypatch.setattr(samolot, "maintenance", lambda: samolot.maintenance_table(MAINT))
    html = logged_in.get("/samolot?tab=pot").text
    assert "Status zgodności z POT SP-AOX" in html and "<th>Data</th>" in html and "rowfilter" in html
    assert "15-07-2025" in html and "1013:21" in html
