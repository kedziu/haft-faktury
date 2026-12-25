"""BIO i Treningi: odczyt komórek, postęp i strony. Pełny scenariusz: test_verify.py."""
from datetime import date

import pytest

from app.services import google, osobiste, trening


@pytest.mark.parametrize("text,want", [
    ("45×10/10/8/6", (4, 0)), ("20×8/7/5, 15×5", (4, 0)), ("12", (1, 0)), ("+10×8/8, 6", (3, 0)), ("45/45/45 s", (3, 0)), ("25/10 min", (0, 35)), ("", (0, 0))])
def test_cell(text, want):
    assert trening.cell(text) == want


@pytest.mark.parametrize("text,want", [
    ("45×16/12, 50×6", {"kg": (50, 6, "50×6")}), ("45×10/16/12", {"kg": (45, 16, "45×16")}), ("2,5x10, 5×1", {"kg": (5, 1, "5×1")}), ("12/10/8", {"reps": (12, 0, "")}), ("+10×8/6", {"reps": (8, 0, "+10×8")}),
    ("5×30/45 s", {"s": (45, 0, "")}), ("25/10 min", {"min": (35, 0, "")}), ("notatka", {})])
def test_best(text, want):
    assert trening.best(text) == want


HEAD = ["Data", "Zmęczenie", "Komentarz", "Nogi: RDL", "Rehabilitacja: Nadgarstek", "Plecy: Podciąganie", "Burpees", "Nogi: Hack"]
ROW = ["2026-12-21", "4", "x", "50×10", "5×15", "8/7"]


def test_progress_any_exercise_set():
    r = trening.progress([HEAD, ROW, ["2026-12-01", "", "", "40×10"], ["2026-10-01", "", "", "20×10", "", "", "", "80×5"],
                          ["2026-12-23", "3", "", "", "5×15", "", "15"], ["2026-12-30", "", "", "90×10"], []], date(2026, 12, 24))
    assert [(g["name"], g["sets"], g["prevSets"]) for g in r["groups"]] == [("Nogi", 1, 0), ("Plecy", 2, 0), ("Inne", 1, 0)]
    rdl, hack = r["groups"][0]["items"]
    assert ([p["value"] for p in rdl["points"]], rdl["change"], rdl["old"]) == ([40, 50], 25, False)   # 1.10 poza oknem 56 dni
    assert [x["date"] for x in rdl["recent"]] == ["2026-12-21", "2026-12-01", "2026-10-01"]
    assert (hack["old"], hack["change"]) == (True, None)


def test_record_from_all_trainings():
    def rec(*rows):
        return trening.progress([["Data", "Klatka: Wyciskanie"], *rows], date(2026, 12, 24))["groups"][0]["items"][0]["record"]
    assert rec(["2026-01-10", "60×3"], ["2026-12-20", "50×10"]) == {"date": "2026-01-10", "value": 60, "set": "60×3"}
    assert rec(["2026-12-01", "45×10"], ["2026-12-10", "45×16"], ["2026-12-20", "45×16"]) == {"date": "2026-12-10", "value": 45, "set": "45×16"}


def test_progress_first_week_has_no_previous():
    assert trening.progress([HEAD, ROW], date(2026, 12, 27))["groups"][0]["prevSets"] is None
    g = trening.progress([HEAD, ROW], date(2026, 12, 28))["groups"][0]
    assert (g["sets"], g["prevSets"]) == (0, 1)
    assert trening.progress([HEAD], date(2026, 12, 24)) is None and trening.progress([], date(2026, 12, 24)) is None


def test_days_window():
    row = {"sleepMin": 420, "deep": 90, "rem": 90, "light": 240, "awake": 10, "awakeN": 1, "steps": 5000, "kcal": 500, "train": 60, "weight": None, "cut": False}
    r = trening.days([{**row, "date": date(2026, 12, d)} for d in (20, 22)], date(2026, 12, 23))
    assert [d["steps"] for d in r] == [5000, None, 5000, None]
    assert len(trening.days([{**row, "date": date(2026, 11, 1)}], date(2026, 12, 23))) == 31 and trening.days([], date(2026, 12, 23)) == []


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


@pytest.mark.parametrize("tab", ["bio", "wyniki"])
def test_own_tabs_show_charts(logged_in, monkeypatch, tab):
    today = date.today().isoformat()
    tabs = {"BIO": [["Data", "Sen razem", "HRV (ms)"], [today, "7:30", "80"]], "Treningi": [["Data", "Nogi: Przysiad"], [today, "50×10"]]}
    html = _page(logged_in, monkeypatch, tabs.get, tab)
    assert f'id="gymBox" data-view="{tab}"' in html and '"record": ' in html and "Morfologia" not in html
    assert '<a class="chip on" href="/osobiste?tab=zdrowie">Zdrowie</a>' in html and f'<a class="chip on" href="/osobiste?tab={tab}">' in html


def test_health_tab_has_only_medical_tests(logged_in, monkeypatch):
    def boom(tab):
        raise AssertionError("Zdrowie nie czyta zakładek BIO i Treningi")
    html = _page(logged_in, monkeypatch, boom, "zdrowie")
    assert "Morfologia" in html and "gymBox" not in html
    assert '?tab=bio"' in html and '?tab=trening"' in html and '?tab=wyniki"' in html
    assert '<a class="chip on" href="/osobiste?tab=zdrowie">Zdrowie</a>' in html and '<a class="chip on" href="/osobiste?tab=zdrowie">Badania</a>' in html


@pytest.mark.parametrize("msg,shown", [("Google API 400: Unable to parse range: BIO!A1:Z3000", False), ("Google API 503", True)])
def test_page_survives_missing_tabs_and_errors(logged_in, monkeypatch, msg, shown):
    def boom(tab):
        raise google.GoogleError(msg)
    html = _page(logged_in, monkeypatch, boom, "bio")
    assert ("Nie udało się odczytać z Google" in html) == shown and ('id="gymBox"' in html) != shown
