"""Gotowość i trening kontra regeneracja: odczyt komórek i strona Zdrowie. Pełny scenariusz: test_verify.py."""
from datetime import date

import pytest

from app.services import google, osobiste, trening


@pytest.mark.parametrize("text,want", [
    ("45×10/10/8/6", (1530, 0)), ("20×8/7/5, 15×5", (475, 0)), ("2,5x10/10, 5×8", (90, 0)), ("5×30/30/30 s", (0, 0)),
    ("45/45/45 s", (0, 0)), ("35 min", (0, 35)), ("25/10 min", (0, 35)), ("", (0, 0))])
def test_cell(text, want):
    assert trening.cell(text) == want


def test_new_exercise_column_and_skipped_elbow():
    rows = [["Data", "Zmęczenie", "Komentarz", "NOGI", "Przysiad", "RDL", "ŁOKIEĆ – REHABILITACJA", "Nadgarstek"],
            ["2026-12-01", "4", "x", "", "", "50×10", "", "5×15"], ["2026-12-02", "", "", "", "", "", "", "5×15"], []]
    assert trening.sessions(rows) == [{"date": date(2026, 12, 1), "groups": ["Nogi"], "volume": 500, "cardio": 0, "fatigue": 4}]


def test_stale_data_uses_last_night_and_31_day_window():
    days = [{"date": date(2026, 12, d), "sleepMin": 420, "hrv": 80, "rhr": 50, "cut": False} for d in range(1, 24)]
    r = trening.stats(days, [], date(2027, 1, 10))
    assert (r["late"], r["ready"]["date"], r["from"], len(r["days"])) == (18, "2026-12-23", "2026-12-11", 31)
    assert trening.stats([], [], date(2027, 1, 10)) is None


def _page(client, monkeypatch, gym):
    def values(sid, rng, formatted=True):
        tab = rng.split("!")[0]
        return gym(tab) if tab in ("BIO", "Treningi") else [["Data", "Kategoria", "Badanie", "Plik"], ["2020-11-02", "lab", "Morfologia", "a.pdf"]]
    monkeypatch.setattr(google, "sheet_values", values)
    monkeypatch.setattr(google, "sheet_links", lambda s, r: values(s, r))
    osobiste._cache.clear()
    html = client.get("/osobiste?tab=zdrowie").text
    osobiste._cache.clear()
    assert "Morfologia" in html   # tabela badań zawsze zostaje
    return html


def test_page_shows_cards(logged_in, monkeypatch):
    today = date.today().isoformat()
    tabs = {"BIO": [["Data", "Sen razem", "HRV (ms)"], [today, "7:30", "80"]], "Treningi": [["Data", "NOGI", "Przysiad"], [today, "", "50×10"]]}
    html = _page(logged_in, monkeypatch, tabs.get)
    assert 'id="gymBox"' in html and '"volume": 500' in html


@pytest.mark.parametrize("msg,shown", [("Google API 400: Unable to parse range: BIO!A1:Z3000", False), ("Google API 503", True)])
def test_page_survives_missing_tabs_and_errors(logged_in, monkeypatch, msg, shown):
    def boom(tab):
        raise google.GoogleError(msg)
    html = _page(logged_in, monkeypatch, boom)
    assert 'id="gymBox"' not in html and ("Nie udało się odczytać zakładek BIO" in html) == shown
