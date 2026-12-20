from datetime import date, timedelta

from app.services import dom, osobiste


def _fake(monkeypatch):
    soon = (date.today() + timedelta(days=10)).isoformat()
    shown = {
        "Rachunki": [["Nieruchomość", "Kontrahent", "Data wystawienia", "Numer faktury", "Kwota", "Opłacone", "Plik"],
                     ["k25", "ORLEN", "2026-11-24", "P1", "28,78", "DO ZAPŁATY", "PDF"],
                     ["k25", "ENERGA", "2026-11-02", "E1", "39,89", "OPŁACONE", "e.pdf"]],
        "Auto": [["Dokument", "Ważne do", "Pozostało", "Plik"], ["OC", soon, "x", "oc.pdf"]],
        "To-Do": [["#", "task", "details", "compleated"], ["1", "stare", "", "2026-10-11"], ["2", "nisk", "", "low"],
                  ["3", "wys", "", "high"], ["4", "norm", "", ""]],
    }
    monkeypatch.setattr(osobiste.google, "sheet_values", lambda s, r, formatted=True: shown[r.split("!")[0]])
    monkeypatch.setattr(osobiste.google, "sheet_links", lambda s, r: shown[r.split("!")[0]])
    osobiste._cache.clear()


def test_bills(monkeypatch):
    _fake(monkeypatch)
    b = dom.bills()
    assert [x.vendor for x in b] == ["ORLEN", "ENERGA"] and not b[0].paid and b[1].paid
    assert b[0].value == dom.num("28,78")


def test_lists_priority_order(monkeypatch):
    _fake(monkeypatch)
    assert [i.text for i in dom.lists("To-Do")] == ["wys", "norm", "nisk", "stare"]


def test_auto_days_left(monkeypatch):
    _fake(monkeypatch)
    assert dom.docs("Auto")[0].days_left == 10


def test_pages(logged_in, monkeypatch):
    _fake(monkeypatch)
    assert "ORLEN" in logged_in.get("/dom").text
    assert "wys" in logged_in.get("/dom?tab=todo").text and "stare" not in logged_in.get("/dom?tab=todo").text
    assert "OC" in logged_in.get("/dom?tab=auto").text


def test_dom_filter_chips(logged_in, monkeypatch):
    html = logged_in.get("/dom?tab=rachunki").text
    assert "chipfilter.js" in html and "prop" not in html.split("<table")[0].replace("Nieruchomość", "")


def _fake_liczniki(monkeypatch):
    head = ["Medium", "Obiekt", "Okres od", "Okres do", "Zużycie", "Jednostka", "Oddane do sieci (kWh)", "Magazyn po (kWh)", "Faktura", "Uwagi"]
    shown = {"Liczniki": [head,
        ["Prąd", "Kaszubska 25", "2026-03-01", "2026-03-31", "250", "kWh", "500", "800", "F1", ""],
        ["Prąd", "Kaszubska 25", "2026-04-01", "2026-04-30", "240", "kWh", "720", "1 600", "F2", ""],
        ["Prąd", "Wielkokacka 4/73", "2026-01-01", "2026-01-31", "50", "kWh", "", "", "G1", ""],
        ["Woda", "Kaszubska 25", "2026-02-01", "2026-02-28", "3,5", "m³", "", "", "W1", ""],
        ["Gaz", "Kaszubska 25", "2026-03-01", "2026-03-31", "0", "m³", "", "", "GZ1", ""],
        ["", "", "", "", "", "", "", "", "", ""]]}
    monkeypatch.setattr(osobiste.google, "sheet_values", lambda s, r, formatted=True: shown[r.split("!")[0]])
    monkeypatch.setattr(osobiste.google, "sheet_links", lambda s, r: shown[r.split("!")[0]])
    osobiste._cache.clear()


def test_liczniki_stats(monkeypatch):
    from app.services import liczniki
    _fake_liczniki(monkeypatch)
    st = liczniki.stats(liczniki.parse())
    t = {x["label"]: x for x in st["tiles"]}
    assert t["Magazyn energii"]["value"] == "1 600 kWh" and "+800 kWh" in t["Magazyn energii"]["sub"]
    assert t["Oddane do sieci"]["value"] == "1 220 kWh"
    assert t["Pobór z sieci · Kaszubska"]["value"] == "490 kWh"
    assert t["Woda"]["value"] == "4 m³" and t["Gaz"]["value"] == "0 m³"   # zerowe zużycie gazu to dane, nie brak
    assert len(st["charts"]) == 4 and "<svg" in st["storage"] and "<rect" in st["charts"][0]["svg"]


def test_liczniki_empty_cell_is_no_data(monkeypatch):
    from app.services import liczniki
    _fake_liczniki(monkeypatch)
    rows = liczniki.parse()
    assert [r.value for r in rows if r.medium == "Gaz"] == [0.0]
    assert [r.out for r in rows if r.obiekt == "Wielkokacka 4/73"] == [None]


def test_liczniki_page(logged_in, monkeypatch):
    _fake_liczniki(monkeypatch)
    html = logged_in.get("/dom?tab=liczniki").text
    assert "Magazyn energii" in html and "lc-svg" in html and "Kaszubska 25 (kWh na dobę)" in html


def _writable(monkeypatch):
    """Zapisywalna atrapa zakładki To-Do (sheet_values / sheet_update)."""
    from app.services import google, poczekalnia
    grid = [["#", "task", "details", "compleated"], ["1", "stare", "", "2026-10-11"], ["2", "mleko", "", "high"], ["", "", "", ""]]
    calls = []

    def values(s, r, formatted=True):
        return [list(x) for x in grid]

    def update(s, rng, vals, raw=True):
        calls.append((rng, vals))
        cell = rng.split("!")[1]
        col, row = ord(cell[0]) - 65, int(cell[1:])
        while len(grid) < row:
            grid.append(["", "", "", ""])
        grid[row - 1][col] = vals[0][0]

    monkeypatch.setattr(google, "sheet_values", values)
    monkeypatch.setattr(google, "sheet_links", values)
    monkeypatch.setattr(google, "sheet_update", update)
    monkeypatch.setattr(google, "refresh_sheet", lambda s: None)
    osobiste._cache.clear()
    return grid, calls


def test_list_add_first_free_row(monkeypatch):
    grid, _ = _writable(monkeypatch)
    r = dom.list_add("To-Do", "  chleb  razowy ", "piekarnia", "low")
    assert r == {"tab": "To-Do", "row": 4} and grid[3] == [3, "chleb razowy", "piekarnia", "low"]


def test_list_add_rejects_active_duplicate_and_bad_prio(monkeypatch):
    import pytest
    _writable(monkeypatch)
    with pytest.raises(ValueError, match="już jest"):
        dom.list_add("To-Do", "Mleko")
    with pytest.raises(ValueError, match="priorytet"):
        dom.list_add("To-Do", "nowe", prio="pilne")
    dom.list_add("To-Do", "stare")   # zrobiona pozycja nie jest duplikatem


def test_list_undo_clears_date(monkeypatch):
    grid, _ = _writable(monkeypatch)
    dom.list_undo("To-Do", 2, "stare")
    assert grid[1][3] == ""
    import pytest
    with pytest.raises(ValueError, match="zmienił"):
        dom.list_undo("To-Do", 3, "stare")


def test_list_routes(logged_in, monkeypatch):
    grid, _ = _writable(monkeypatch)
    r = logged_in.post("/dom/list/add", data={"tab": "tobuy", "text": "x"}, follow_redirects=False)
    assert r.status_code == 303   # brak tabeli To-Buy w atrapie → komunikat błędu, nie wyjątek
    r = logged_in.post("/dom/list/add", data={"tab": "todo", "text": "kawa", "prio": "high"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/dom?tab=todo") and grid[3][1] == "kawa"
    logged_in.post("/dom/list/done", data={"tab": "todo", "row": 4, "text": "kawa"})
    assert grid[3][3] != "high"
    logged_in.post("/dom/list/undo", data={"tab": "todo", "row": 4, "text": "kawa", "show": "all"})
    assert grid[3][3] == ""
    html = logged_in.get("/dom?tab=todo").text
    assert 'action="/dom/list/add"' in html and "Zrobione ✓" in html
