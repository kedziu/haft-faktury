"""Przeglądy Dom / Firma / Osobiste i Uprawnienia — na wierszach z atrapy read_table."""
from types import SimpleNamespace

import pytest

from app.services import overview as ov, vault_write as vw

L = [{"url": "https://drive.google.com/file/d/ABCDEFGHIJKL/view", "label": "PDF", "id": "ABCDEFGHIJKL"}]
ROWS = {
    "Rachunki": [{"v": {"kontrahent": "ENERGA", "nieruchomosc": "kaszubska-25", "kwota": 210.5, "data": "2026-12-01", "oplacone": "DO ZAPŁATY"}, "links": L},
                 {"v": {"kontrahent": "ORLEN", "nieruchomosc": "inne", "kwota": 99, "data": "2026-11-01", "oplacone": "OPŁACONE"}, "links": []}],
    "Umowy i polisy": [{"v": {"dokument": "OC dom", "obiekt": "kaszubska-25", "wazneDo": "2027-01-10"}, "links": []},
                       {"v": {"dokument": "Stara umowa", "obiekt": "inne", "wazneDo": "2025-01-01"}, "links": []}],
    "Auto": [{"v": {"dokument": "Przegląd", "wazneDo": "2026-12-25"}, "links": []}],
    "Faktury": [{"v": {"dataWyst": "2026-11-30", "kontrahent": "West Frost", "waluta": "EUR", "przychod": 4000, "numer": "11-2026"}, "links": L},
                {"v": {"dataWyst": "2026-10-31", "kontrahent": "West Frost", "waluta": "EUR", "przychod": 3500, "numer": "10-2026"}, "links": []},
                {"v": {"dataWyst": "2025-12-31", "kontrahent": "X", "waluta": "PLN", "przychod": 100, "numer": "1"}, "links": []}],
    "Podatki": [{"v": {"okres": "2026-11", "zus": 1800, "pit": 400, "vat": "", "status": ""}, "links": []},
                {"v": {"okres": "2026-10", "zus": 1800, "pit": 300, "vat": "", "status": "zapłacone"}, "links": []},
                {"v": {"okres": "2027-01", "zus": 1900, "pit": "", "vat": "", "status": ""}, "links": []}],
    "Faktury kosztowe": [{"v": {"okres": "2026-11", "kwota": 123, "waluta": "PLN"}, "links": []}],
    "Dokumenty": [{"v": {"obszar": "firma", "nazwa": "ISO 9001", "wazneDo": "2027-02-01"}, "links": []},
                  {"v": {"obszar": "osobiste", "nazwa": "Dowód", "wazneDo": "2026-12-30"}, "links": []}],
    "Zdrowie": [{"v": {"data": "2026-05-01", "kategoria": "badania-lab", "badanie": "Morfologia"}, "links": []},
                {"v": {"data": "2025-03-01", "kategoria": "obrazowe", "badanie": "RTG"}, "links": []}],
}


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    monkeypatch.setattr(vw, "read_table", lambda name, fresh=True: SimpleNamespace(rows=ROWS.get(name, [])))
    from app.services import dom
    monkeypatch.setattr(dom, "lists", lambda tab, refresh=False: [SimpleNamespace(active=True), SimpleNamespace(active=False)])


def test_money_and_tax_rules():
    assert ov.money(1234.5) == "1 234,50" and ov.pln(0) == "0,00 zł"
    assert ov.tax_due("2026-12") == "2027-01-20"
    assert ov.tax_unpaid({"okres": "2026-11", "zus": 1, "status": ""}, "2026-12")
    assert not ov.tax_unpaid({"okres": "2027-01", "zus": 1}, "2026-12") and not ov.tax_unpaid({"okres": "2026-11", "zus": 0}, "2026-12")


def test_dom():
    o = ov.dom("2026-12-20")
    t = {x["label"]: x for x in o["tiles"]}
    assert t["Rachunki do zapłaty"]["value"] == "1" and t["Rachunki do zapłaty"]["sub"] == "210,50 zł"
    assert t["Najbliższy termin"]["value"] == "2026-12-25" and t["Najbliższy termin"]["level"] == "urgent"
    assert t["Zadania do zrobienia"]["value"] == "1"
    assert [i["text"] for i in o["lists"][1]["items"]] == ["Przegląd", "OC dom"]   # dawno wygasła umowa pominięta


def test_firma():
    o = ov.firma("2026-12-20")
    t = {x["label"]: x for x in o["tiles"]}
    assert t["Przychód 2026"]["value"] == "7 500,00 EUR" and t["Przychód 2026"]["sub"] == "2 faktur"
    assert t["Podatki do zapłaty"]["value"] == "1" and "2 200,00 zł · termin 2026-12-20" == t["Podatki do zapłaty"]["sub"]
    assert t["Koszty 2026"]["value"] == "123,00 PLN" and t["Najbliższy certyfikat"]["value"] == "2027-02-01"
    assert o["lists"][1]["items"][0]["text"] == "West Frost · 2026-11-30" and o["lists"][1]["items"][0]["links"][0][1] == "plik.pdf"


def test_osobiste():
    o = ov.osobiste("2026-12-20")
    t = {x["label"]: x for x in o["tiles"]}
    assert t["Ostatnie badanie"]["value"] == "2026-05-01" and t["Badania w 2026"]["value"] == "1"
    assert t["Dokumenty ważne"]["value"] == "2 / 2" and t["Najbliższy termin dokumentu"]["sub"] == "Dowód · 10 dni"


def test_pages(logged_in, monkeypatch):
    from datetime import date
    from app.services import osobiste
    for url, text in (("/dom/przeglad", "Rachunki do zapłaty"), ("/firma/przeglad", "Podatki do zapłaty"), ("/osobiste/przeglad", "Ostatnie badania")):
        r = logged_in.get(url)
        assert r.status_code == 200 and text in r.text and "Przegląd" in r.text
    docs = [osobiste.DocRow("samolot", "SEP(L)", date(2027, 5, 31), "2027-05-31", "", ""), osobiste.DocRow("firma", "ISO", None, "", "", "")]
    monkeypatch.setattr(osobiste, "documents", lambda refresh=False: docs)
    r = logged_in.get("/samolot/uprawnienia").text
    assert "SEP(L)" in r and "ISO" not in r and "Samolot · Uprawnienia" in r
    assert "ISO" in logged_in.get("/firma/uprawnienia").text
