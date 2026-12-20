"""Memo: parsowanie, dodanie, edycja, kolor, Gotowe/Przywróć i strona — na zapisywalnej atrapie zakładki."""
import re

import pytest

from app.services import google, memo, osobiste

HEAD = ["#", "title", "message", "compleated"]


@pytest.fixture
def grid(monkeypatch):
    g = [list(HEAD), ["1", "Zakupy", "- mleko\n- **chleb**", ""], ["2", "Stare", "x", "2026-10-01"],
         ["3", "Kolorowa", "y", "zielony"], ["", "", "", "pink"], ["5", "", "", ""]]

    def values(sid, rng, formatted=True):
        tab = rng.split("!")[0]
        if tab == "Memo":
            m = re.match(r".*!([A-Z]+)(\d+):([A-Z]+)(\d+)$", rng)
            if m and m.group(2) == m.group(4) and m.group(2) != "1":
                r, c = int(m.group(2)), ord(m.group(1)) - 65
                return [[g[r - 1][c]]] if r <= len(g) and g[r - 1][c] != "" else []
            return [list(x) for x in g]
        return [["#", "task", "details", "compleated"], ["1", "pilne", "", "high"], ["2", "zwykłe", "", ""]]

    def update(sid, rng, vals, raw=True):
        assert raw is True
        cell = rng.split("!")[1]
        c, r = ord(cell[0]) - 65, int(cell[1:])
        while len(g) < r:
            g.append(["", "", "", ""])
        g[r - 1][c] = vals[0][0]

    monkeypatch.setattr(google, "sheet_values", values)
    monkeypatch.setattr(google, "sheet_links", values)
    monkeypatch.setattr(google, "sheet_update", update)
    monkeypatch.setattr(google, "refresh_sheet", lambda s: None)
    osobiste._cache.clear()
    return g


def test_parse_colors_done_and_free_row(grid):
    p = memo.parse(grid)
    assert [(i.title, i.done, i.color) for i in p["items"]] == [("Zakupy", "", ""), ("Stare", "2026-10-01", ""), ("Kolorowa", "", "green")]
    assert p["free"] == 5   # wiersz z samym kolorem jest wolny
    assert p["items"][2].css == "n3" and p["items"][0].css == "n" + str(2 % 6 + 1)


def test_add_writes_first_free_row_and_number(grid):
    n = memo.add("  Nowa   karteczka ", "=SUMA(A1)", "blue")
    assert n.row == 5 and grid[4] == [4, "Nowa karteczka", "=SUMA(A1)", "blue"]   # RAW: „=” zostaje tekstem
    n = memo.add("Druga", "", "")
    assert n.row == 6 and grid[5][0] == "5"   # „#” już był wpisany — nie nadpisujemy


def test_add_validation(grid):
    for args, msg in ((("", "", ""), "Wpisz"), (("x" * 101, "", ""), "za długi"), (("a", "", "red"), "Nieznany kolor")):
        with pytest.raises(ValueError, match=msg):
            memo.add(*args)


def test_edit_and_color_rules(grid):
    memo.edit(2, "Zakupy", "Zakupy!", "nowa treść", "orange")
    assert grid[1][1:] == ["Zakupy!", "nowa treść", "orange"]
    memo.edit(3, "Stare", "Stare", "z", "pink")   # zrobiona: kolor się nie zmienia (komórka trzyma datę)
    assert grid[2][3] == "2026-10-01"
    memo.edit(4, "Kolorowa", "Kolorowa", "y", None)   # bez pola koloru = bez zmiany
    assert grid[3][3] == "zielony"
    with pytest.raises(ValueError, match="Nie znaleziono"):
        memo.edit(2, "Inna", "x", "y")


def test_done_and_undo(grid):
    memo.set_done(4, "Kolorowa")
    assert re.match(r"\d{4}-\d{2}-\d{2}$", grid[3][3])
    memo.set_done(3, "Stare", undo=True)
    assert grid[2][3] == ""
    with pytest.raises(ValueError, match="Nie znaleziono"):
        memo.set_done(2, "Zakupy", undo=True)   # aktywnej nie da się „przywrócić”


def test_page_and_routes(grid, logged_in):
    html = logged_in.get("/memo").text
    assert 'action="/memo/add"' in html and "Zakupy" in html and "Stare" not in html and "☑ To-Do" in html and "md.js" in html
    assert "Stare" in logged_in.get("/memo?show=done").text
    r = logged_in.post("/memo/add", data={"title": "Z trasy", "message": "m", "color": ""}, follow_redirects=False)
    assert r.status_code == 303 and grid[4][1] == "Z trasy"
    logged_in.post("/memo/edit", data={"row": 5, "old_title": "Z trasy", "title": "Po edycji", "message": "m"})
    assert grid[4][1] == "Po edycji"
    logged_in.post("/memo/done", data={"row": 5, "title": "Po edycji"})
    assert grid[4][3] and logged_in.get("/memo").text.count('data-row="5"') == 0
    r = logged_in.post("/memo/add", data={"title": "", "message": ""}, follow_redirects=False)
    assert r.status_code == 303   # błąd walidacji = komunikat, nie wyjątek
