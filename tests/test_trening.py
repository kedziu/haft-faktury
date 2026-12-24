"""Gotowość i trening kontra regeneracja: odczyt komórek i strona Zdrowie. Pełny scenariusz: test_verify.py."""
from datetime import date

import pytest

from app.services import google, osobiste, trening


@pytest.mark.parametrize("text,want", [
    ("45×10/10/8/6", (4, True, 1530, 0)), ("20×8/7/5, 15×5", (4, True, 475, 0)), ("2,5x10/10, 5×8", (3, True, 90, 0)),
    ("12/10/8", (3, False, 0, 0)), ("12", (1, False, 0, 0)), ("+10×8/8, 6", (3, True, 160, 0)), ("5×30/30/30 s", (3, False, 0, 0)),
    ("45/45/45 s", (3, False, 0, 0)), ("35 min", (0, False, 0, 35)), ("25/10 min", (0, False, 0, 35)), ("", (0, False, 0, 0))])
def test_cell(text, want):
    assert trening.cell(text) == want


def test_any_exercise_set_prefix_and_bodyweight():
    rows = [["Data", "Zmęczenie", "Komentarz", "Nogi: RDL", "Rehabilitacja: Nadgarstek", "Plecy: Podciąganie", "Burpees"],
            ["2026-12-01", "4", "x", "50×10", "5×15"], ["2026-12-02", "", "", "", "5×15"], ["2026-12-03", "", "", "", "", "8/7/6", "15"], []]
    assert trening.sessions(rows) == [
        {"date": date(2026, 12, 1), "groups": ["Nogi"], "sets": 1, "volume": 500, "cardio": 0, "fatigue": 4},
        {"date": date(2026, 12, 3), "groups": ["Plecy", "Inne"], "sets": 4, "volume": None, "cardio": 0, "fatigue": None}]


def test_stale_data_uses_last_night_and_31_day_window():
    days = [{"date": date(2026, 12, d), "sleepMin": 420, "hrv": 80, "rhr": 50, "cut": False} for d in range(1, 24)]
    r = trening.stats(days, [], date(2027, 1, 10))
    assert (r["late"], r["ready"]["date"], r["from"], len(r["days"])) == (18, "2026-12-23", "2026-12-11", 31)
    assert trening.stats([], [], date(2027, 1, 10)) is None


def _page(client, monkeypatch, gym, tab):
    def values(sid, rng, formatted=True):
        name = rng.split("!")[0]
        return gym(name) if name in ("BIO", "Treningi") else [["Data", "Kategoria", "Badanie", "Plik"], ["2020-11-02", "lab", "Morfologia", "a.pdf"]]
    monkeypatch.setattr(google, "sheet_values", values)
    monkeypatch.setattr(google, "sheet_links", lambda s, r: values(s, r))
    osobiste._cache.clear()
    html = client.get(f"/osobiste?tab={tab}").text
    osobiste._cache.clear()
    return html


@pytest.mark.parametrize("tab", ["bio", "treningi"])
def test_own_tabs_show_charts(logged_in, monkeypatch, tab):
    today = date.today().isoformat()
    tabs = {"BIO": [["Data", "Sen razem", "HRV (ms)"], [today, "7:30", "80"]], "Treningi": [["Data", "Nogi: Przysiad"], [today, "50×10"]]}
    html = _page(logged_in, monkeypatch, tabs.get, tab)
    assert f'id="gymBox" data-view="{tab}"' in html and '"volume": 500' in html and "Morfologia" not in html


def test_health_tab_has_only_medical_tests(logged_in, monkeypatch):
    def boom(tab):
        raise AssertionError("Zdrowie nie czyta zakładek BIO i Treningi")
    html = _page(logged_in, monkeypatch, boom, "zdrowie")
    assert "Morfologia" in html and "gymBox" not in html
    assert '?tab=bio"' in html and '?tab=treningi"' in html


@pytest.mark.parametrize("msg,shown", [("Google API 400: Unable to parse range: BIO!A1:Z3000", False), ("Google API 503", True)])
def test_page_survives_missing_tabs_and_errors(logged_in, monkeypatch, msg, shown):
    def boom(tab):
        raise google.GoogleError(msg)
    html = _page(logged_in, monkeypatch, boom, "bio")
    assert ("Nie udało się odczytać z Google" in html) == shown and ('id="gymBox"' in html) != shown
