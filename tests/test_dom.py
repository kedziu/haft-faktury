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
