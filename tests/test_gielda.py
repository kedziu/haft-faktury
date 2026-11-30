from app.services import gielda, osobiste


def _fake(monkeypatch):
    shown = {
        "otwarte": [["data kupna", "bank", "nazwa", "ticker", "waluta", "cena kupna", "ilość", "cena bieżąca", "P/L (waluta pozycji)", "dziś %"],
                    ["2025-01-25", "s", "Bayer", "VIE:BAYN", "EUR", "38,78", "58", "52,40", "789,96", "-0,6%"],
                    ["2026-10-29", "a", "Cat", "NYSE:CAT", "USD", "659,64", "6", "575,93", "-502,26", "2,5%"]],
        "obligacje": [["obligacja", "bank", "koszt PLN"], ["PEO1027", "a", "100 000,00 zł"], [], ["RAZEM", "", "300 000,00 zł"]],
        "alokacja": [[], ["", "", "waluta", "zainwestowane", "wolne srodki"], ["", "Alior", "pln", "1", "2"], ["", "Saxo", "usd", "3", "4"]],
        "kursy": [["bank"], ["krypto", "USD", "PLN", "", "USD", "4,00"], ["BTC", "58 360", "239 430", "", "EUR", "4,30"], ["ETH", "1 633", "6 699"]],
    }
    monkeypatch.setattr(osobiste.google, "sheet_values", lambda s, r, formatted=True: shown[r.split("!")[0]])
    monkeypatch.setattr(osobiste.google, "sheet_links", lambda s, r: shown[r.split("!")[0]])
    monkeypatch.setattr(gielda.google, "sheet_values", lambda s, r, formatted=True: shown[r.split("!")[0]])
    osobiste._cache.clear()


def test_table_and_summary(monkeypatch):
    _fake(monkeypatch)
    rows = gielda.table("otwarte")
    assert rows[0]["nazwa"] == "Cat" and rows[1]["bank"] == "Saxo"
    s = {x["cur"]: x for x in gielda.summary()}
    assert round(s["EUR"]["pl"], 2) == round((58 * (gielda.num("52,40") - gielda.num("38,78"))), 2)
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
    assert g["EUR"]["pl_txt"].startswith("+789,96") and g["USD"]["pl_cls"] == "loss"
    assert pf["bond"]["count"] == 1 and pf["bond"]["cost"] == 100000


def test_amt_parsing():
    assert gielda.amt("1 234,56 zł") == 1234.56 and gielda.amt("-0,6%") == -0.6 and gielda.amt("") is None
    assert gielda.money(1234.5, "PLN", True) == "+1 234,50 PLN"
