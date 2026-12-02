from datetime import date, timedelta

from app.services import dashboard, dom, gielda, osobiste, samolot


def _sheets(monkeypatch):
    soon = (date.today() + timedelta(days=10)).isoformat()
    old = (date.today() - timedelta(days=400)).isoformat()
    shown = {
        "Dokumenty": [["Obszar", "Dokument", "Ważne do", "Pozostało", "Plik"], ["samolot", "Licencja PPL", soon, "", "l.pdf"],
                      ["osobiste", "Dowód", old, "", "d.pdf"]],
        "Umowy i polisy": [["Obiekt", "Dokument", "Ważne do", "Pozostało", "Plik"]],
        "Auto": [["Dokument", "Ważne do", "Pozostało", "Plik"], ["OC", (date.today() + timedelta(days=200)).isoformat(), "", "oc.pdf"]],
        "Ubezpieczenie": [["Numer polisy", "Ważne do", "Plik"]],
        "Rachunki": [["Nieruchomość", "Kontrahent", "Data wystawienia", "Numer faktury", "Kwota", "Opłacone", "Plik"],
                     ["k25", "ORLEN", "2026-11-24", "P1", "28,78", "DO ZAPŁATY", "x.pdf"],
                     ["k25", "ENERGA", "2026-11-02", "E1", "39,89", "OPŁACONE", "e.pdf"]],
        "To-Do": [["#", "task", "details", "compleated"], ["1", "pilne", "", "high"], ["2", "zrobione", "", "2026-10-01"]],
        "To-Buy": [["#", "item", "details", "compleated"], ["1", "mleko", "", ""]],
        "otwarte": [["data kupna", "bank", "nazwa", "ticker", "waluta", "cena kupna", "ilość", "cena bieżąca", "P/L (waluta pozycji)", "dziś %"],
                    ["2026-01-01", "s", "Bayer", "VIE:BAYN", "EUR", "38", "10", "52", "140", "2%"]],
        "watchlist": [["nazwa", "ticker", "waluta", "cena", "dziś %", "alert low", "alert high"],
                      ["Nvidia", "NASDAQ:NVDA", "USD", "100", "3%", "", "102"], ["Intel", "NASDAQ:INTC", "USD", "20", "-4%", "", ""]],
        "kursy": [["x"], ["krypto"], ["BTC", "58 000", "238 000"], ["ETH", "1 620", "6 640"]],
    }
    monkeypatch.setattr(osobiste.google, "sheet_values", lambda s, r, formatted=True: shown[r.split("!")[0]])
    monkeypatch.setattr(osobiste.google, "sheet_links", lambda s, r: shown[r.split("!")[0]])
    monkeypatch.setattr(gielda.google, "sheet_values", lambda s, r, formatted=True: shown[r.split("!")[0]])
    monkeypatch.setattr(samolot, "maintenance", lambda: None)
    monkeypatch.setattr(dashboard, "coingecko", lambda: {"BTC": {"price": 59564.0, "chg24": -1.77}, "ETH": {"price": 1664.53, "chg24": 0.4}})
    osobiste._cache.clear()


def test_documents_bills_todo(monkeypatch):
    _sheets(monkeypatch)
    d = dashboard.documents()
    assert [x["name"] for x in d["soon"]] == ["Licencja PPL"] and d["soon"][0]["level"] == "expired"   # 10 dni → czerwony
    assert [x["name"] for x in d["old"]] == ["Dowód"]
    b = dashboard.bills()
    assert [x.vendor for x in b["rows"]] == ["ORLEN"] and b["total"].startswith("28,78")
    t = {l["key"]: l for l in dashboard.todo()}
    assert [i.text for i in t["todo"]["items"]] == ["pilne"] and [i.text for i in t["tobuy"]["items"]] == ["mleko"]


def test_stock_panel(monkeypatch):
    _sheets(monkeypatch)
    s = dashboard.stock()
    assert s["rows"][0]["cur"] == "EUR" and s["rows"][0]["cls"] == "gain"
    assert [w["name"] for w in s["gainers"]] == ["Nvidia"] and [w["name"] for w in s["losers"]] == ["Intel"]
    assert s["alerts"][0]["ticker"] == "NASDAQ:NVDA" and not s["alerts"][0]["crossed"]   # 100 vs alert high 102 → 2% < 3%


def test_dashboard_page(logged_in, monkeypatch):
    _sheets(monkeypatch)
    html = logged_in.get("/pulpit").text
    assert "Terminy dokumentów" in html and "Licencja PPL" in html and "ORLEN" in html and "pilne" in html and "Giełda · dziś" in html
    assert "Rachunki do zapłaty" in html and "Firma" in html


def test_mark_paid_and_done_write_cells(monkeypatch):
    _sheets(monkeypatch)
    writes = []
    monkeypatch.setattr(dom.google, "sheet_update", lambda sid, rng, vals, raw=True: writes.append((rng, vals, raw)))
    b = dashboard.bills()["rows"][0]
    dom.mark_paid(b.row, b.number)
    assert writes[-1][0] == "Rachunki!F%d" % b.row and writes[-1][1] == [["OPŁACONE"]]
    item = dashboard.todo()[0]["items"][0]
    dom.list_done("To-Do", item.row, item.text)
    assert writes[-1][0] == "To-Do!D%d" % item.row and writes[-1][1] == [[date.today().isoformat()]]


def test_write_refuses_shifted_row(monkeypatch):
    _sheets(monkeypatch)
    monkeypatch.setattr(dom.google, "sheet_update", lambda *a, **k: (_ for _ in ()).throw(AssertionError("zapis")))
    import pytest
    with pytest.raises(ValueError):
        dom.mark_paid(3, "P1")       # w wierszu 3 jest inna faktura
    with pytest.raises(ValueError):
        dom.list_done("Inna", 2, "x")


def test_tv_url_like_vault():
    from app.templating import tv_url
    assert tv_url("NASDAQ:NVDA").endswith("symbol=NASDAQ%3ANVDA") and tv_url("WSE:CDR").endswith("GPW%3ACDR")
    assert tv_url("swx:abc-chf").endswith("SIX%3AABC") and tv_url("CURRENCY:BTCUSD").endswith("FX_IDC%3ABTCUSD") and tv_url("") == ""


def test_dashboard_links_to_tradingview(logged_in, monkeypatch):
    _sheets(monkeypatch)
    html = logged_in.get("/pulpit").text
    assert "tradingview.com/chart/?symbol=NASDAQ%3ANVDA" in html and 'target="_blank"' in html


def test_formats_like_vault():
    assert dashboard.pc(0.1012) == "+10,12%" and dashboard.pc(-0.04) == "−4%" and dashboard.pct2(0.0069) == "+0,69%"
    assert dashboard.nf(1763.4) == "1 763" and dashboard.nf(102) == "102" and dashboard.nf(0.5) == "0,5"


def test_crypto_24h_from_coingecko(monkeypatch):
    _sheets(monkeypatch)
    rows = {r["sym"]: r for r in dashboard.stock()["crypto"]}
    assert rows["BTC"]["chg"] == "−1,77%" and rows["BTC"]["cls"] == "loss" and rows["BTC"]["usd"] == "59 564,00"
    assert rows["ETH"]["chg"] == "+0,40%" and rows["ETH"]["cls"] == "gain"


def test_coingecko_failure_keeps_sheet_price(monkeypatch):
    _sheets(monkeypatch)
    monkeypatch.setattr(dashboard, "coingecko", lambda: {})
    r = dashboard.stock()["crypto"][0]
    assert r["chg"] == "" and r["usd"] == "58 000"


def test_currency_order_like_vault(monkeypatch):
    assert gielda.CUR_ORDER[:3] == ["PLN", "USD", "EUR"]
