from app.services import gielda, osobiste


def _fake(monkeypatch):
    shown = {
        "otwarte": [["data kupna", "bank", "nazwa", "ticker", "waluta", "cena kupna", "ilość", "cena bieżąca", "P/L (waluta pozycji)", "dziś %", "grupa"],
                    ["2025-01-25", "s", "Bayer", "VIE:BAYN", "EUR", "38,78", "58", "52,40", "789,96", "-0,6%"],
                    ["2026-10-29", "a", "Cat", "NYSE:CAT", "USD", "659,64", "6", "575,93", "-502,26", "2,5%"],
                    ["2025-06-01", "s", "Bayer", "VIE:BAYN", "EUR", "40,00", "42", "52,40", "520,80", "-0,6%"]],
        "obligacje": [["obligacja", "bank", "koszt PLN"], ["PEO1027", "a", "100 000,00 zł"], [], ["RAZEM", "", "300 000,00 zł"]],
        "alokacja": [[], ["", "", "waluta", "zainwestowane", "wolne srodki"], ["", "Alior", "pln", "1", "2"], ["", "Saxo", "usd", "3", "4"]],
        "kursy": [["bank"], ["", "", "", "", "USD", "4,00"], ["", "", "", "", "EUR", "4,30"], [], ["", "", "", "", "krypto", "USD", "zmiana 24h"],
                  ["", "", "", "", "BTC", "58 360", "-1,77%"], ["", "", "", "", "ETH", "1 633", ""]],
    }
    monkeypatch.setattr(osobiste.google, "sheet_values", lambda s, r, formatted=True: shown[r.split("!")[0]])
    monkeypatch.setattr(osobiste.google, "sheet_links", lambda s, r: shown[r.split("!")[0]])
    monkeypatch.setattr(gielda.google, "sheet_values", lambda s, r, formatted=True: shown[r.split("!")[0]])
    osobiste._cache.clear()


def test_table_and_summary(monkeypatch):
    _fake(monkeypatch)
    rows = gielda.table("otwarte")
    assert rows[0]["nazwa"] == "Cat" and rows[1]["bank"] == "S" and rows[1]["bank_name"] == "Saxo"
    s = {x["cur"]: x for x in gielda.summary()}
    assert s["EUR"]["n"] == 2
    assert [r["obligacja"] for r in gielda.table("obligacje")] == ["PEO1027", "RAZEM"]


def test_accounts_crypto(monkeypatch):
    _fake(monkeypatch)
    assert [b["bank"] for b in gielda.accounts()] == ["Alior", "Saxo"]
    assert [c["sym"] for c in gielda.crypto()] == ["BTC", "ETH"]


def test_pages(logged_in, monkeypatch):
    _fake(monkeypatch)
    assert "EUR" in logged_in.get("/gielda").text
    assert "Bayer" in logged_in.get("/gielda?tab=otwarte").text


def test_portfolio_like_vault(monkeypatch):
    _fake(monkeypatch)
    pf = gielda.portfolio()
    labels = {k[0]: k for k in pf["kpis"]}
    # alior 1+2 PLN; saxo 3+4 USD * 4 = 28 PLN → razem 31, gotówka 2 + 16 = 18
    assert labels["Portfel razem"][1] == "31,00 PLN" and labels["Wolne środki"][1] == "18,00 PLN"
    assert [b["label"] for b in pf["banks"]] == ["Alior", "Saxo"] and pf["banks"][1]["currencies"][0]["cur"] == "USD"
    g = {c["cur"]: c for c in pf["groups"][0]["currencies"]}
    assert g["EUR"]["pl_txt"].startswith("+1 311") and g["USD"]["pl_cls"] == "loss"
    assert pf["bond"]["count"] == 1 and pf["bond"]["cost"] == 100000


def test_amt_parsing():
    assert gielda.amt("1 234,56 zł") == 1234.56 and gielda.amt("-0,6%") == -0.6 and gielda.amt("") is None
    assert gielda.money(1234.5, "PLN", True) == "+1 234,50 PLN"


def test_open_groups_merge_lots(monkeypatch):
    _fake(monkeypatch)
    gs = gielda.open_groups()
    items = [p for g in gs for p in g["items"]]
    bayer = next(p for p in items if p["ticker"] == "VIE:BAYN")
    assert bayer["multi"] and len(bayer["lots"]) == 2 and bayer["qty_txt"] == "100"
    assert bayer["avg_txt"] == "39,29"            # (58*38,78 + 42*40) / 100
    assert bayer["pl_txt"].startswith("+1 310,76") and bayer["pl_cls"] == "gain"
    assert not next(p for p in items if p["ticker"] == "NYSE:CAT")["multi"]
    assert [p["ticker"] for g in gielda.open_groups("cat") for p in g["items"]] == ["NYSE:CAT"]


def test_open_page_foldable(logged_in, monkeypatch):
    _fake(monkeypatch)
    html = logged_in.get("/gielda?tab=otwarte").text
    assert "2 transze" in html and 'class="lot"' in html and "openfold.js" in html


def test_bank_letters():
    assert gielda.BANKS["a"] == "Alior" and gielda.BANKS["s"] == "Saxo" and gielda.BANKS["x"] == "OKX"


def test_mny_rounds_like_vault():
    assert gielda.mny(1763849.01, "PLN") == "1 763 849 PLN" and gielda.mny(-892.36, "USD", True) == "-892,36 USD"


def test_crypto_block_from_kursy(monkeypatch):
    _fake(monkeypatch)
    c = {x["sym"]: x for x in gielda.crypto()}
    assert c["BTC"]["usd"] == "58 360,00" and c["BTC"]["chg_txt"] == "−1,77%" and c["BTC"]["chg_cls"] == "loss"
    assert c["BTC"]["pln"].startswith("233 440")           # 58 360 × 4,00
    assert c["ETH"]["chg_txt"] == "" and c["ETH"]["chg"] is None   # brak formuły → brak zmiany, nie 0
    r = gielda.rates()
    assert r["USD"] == 4.0 and r["EUR"] == 4.3 and r["BTC"] == 58360 * 4 and "krypto" not in r
