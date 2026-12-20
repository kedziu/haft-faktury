"""Zapis odczytu licznika (z poczekalni) — port licznikiClean_/PlanApi/AddApi, na atrapie zakładki Liczniki."""
import pytest

from app.services import google, liczniki

HEAD = ["Medium", "Obiekt", "Okres od", "Okres do", "Zużycie", "Jednostka", "Oddane do sieci (kWh)", "Magazyn po (kWh)", "Faktura", "Uwagi"]


@pytest.fixture
def sheet(monkeypatch):
    rows = [list(HEAD), ["Prąd", "Kaszubska 25", "2026-08-01", "2026-09-30", 410, "kWh", 120, 80, "E/09/1", ""], ["", "", "", ""]]

    def values(sid, rng, formatted=True):
        a = rng.split("!")[1]
        if a.startswith("A1:"):
            return [list(r) for r in rows]
        r = int(a.split(":")[0][1:])
        return [[str(x).replace(".", ",") if isinstance(x, float) else str(x) for x in rows[r - 1]]] if r <= len(rows) else []

    def update(sid, rng, vals, raw=True):
        a = rng.split("!")[1]
        c, r = ord(a[0]) - 65, int(a[1:])
        while len(rows) < r:
            rows.append([])
        while len(rows[r - 1]) <= c:
            rows[r - 1].append("")
        rows[r - 1][c] = vals[0][0]
    monkeypatch.setattr(google, "sheet_values", values)
    monkeypatch.setattr(google, "sheet_update", update)
    monkeypatch.setattr(google, "refresh_sheet", lambda s: None)
    return rows


def test_clean_rules():
    c = liczniki.clean({"medium": "woda", "obiekt": "wielkokacka", "od": "2026-10-01", "do": "2026-09-01", "zuzycie": "-1",
                        "oddane": "3", "faktura": ""})
    assert c["values"]["medium"] == "Woda" and c["values"]["obiekt"] == "Wielkokacka 4/73" and c["values"]["jednostka"] == "m³"
    assert "„od” jest późniejsze niż „do”" in c["errors"] and "„zuzycie” nie może być ujemne" in c["errors"]
    assert any("faktura" in e for e in c["errors"]) and c["warnings"]


def test_add_first_free_row_and_duplicate(sheet):
    req = {"medium": "Prąd", "obiekt": "Kaszubska 25", "od": "2026-10-01", "do": "2026-11-30", "zuzycie": "312,5", "faktura": "E/11/1"}
    assert liczniki.add(req) == {"tab": "Liczniki", "row": 3}
    assert sheet[2][:6] == ["Prąd", "Kaszubska 25", "2026-10-01", "2026-11-30", 312.5, "kWh"] and sheet[2][8] == "E/11/1"
    assert liczniki.plan(req)["errors"] == ["Odczyt z faktury E/11/1 już istnieje w arkuszu."]
