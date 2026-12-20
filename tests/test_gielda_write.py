"""Giełda: zapis (nowa pozycja, zamknięcie, watchlista, wolne środki) na atrapie arkusza w pamięci."""
import re

import pytest

from app.services import gielda_write as wr, google, osobiste

OPEN_HEAD = ["data kupna", "bank", "nazwa", "ticker", "waluta", "cena kupna", "ilość", "cena bieżąca"]


class Fake:
    """Siatki wartości i formuł (formuła = napis zaczynający się od „=”) + minimalne API google.*"""

    def __init__(self):
        self.grid = {
            "otwarte": [OPEN_HEAD,
                        ["2026-10-29", "s", "Caterpilar", "NYSE:CAT", "USD", 659.64, 6, 575.0],
                        ["2026-11-04", "s", "Alphabet", "NASDAQ:GOOGL", "USD", 290.0, 40, "=GOOGLEFINANCE(D3)"]],
            "zamkniete2026": [["data kupna", "data sprzedaży", "bank", "nazwa", "ticker", "waluta", "cena kupna", "ilość kupiona", "cena sprzedaży", "ilość sprzedana", "p/l"],
                              ["", "", "", "NexGen", "NYSE:NXE", "USD", 7.1, 600, 6.3, 600, "=(I2-G2)*J2"]],
            "watchlist": [["nazwa", "ticker", "waluta", "cena"], ["Tesla", "NASDAQ:TSLA", "USD", 400.0]],
            "alokacja": [[], ["", "", "waluta", "zainwestowane", "wolne srodki"], ["", "Alior", "pln", 1.0, 2000.0],
                         ["", "Saxo", "usd", 3.0, 47000.0], ["", "Alior Obligacje", "pln", 5.0, 0.0], ["", "OKX ", "btc", 1.0, "=A1"]],
        }
        self.copies = []

    def parse(self, rng):
        tab, a = rng.split("!")
        m = re.match(r"^([A-Z]+)(\d+)(?::([A-Z]+)(\d+))?$", a)
        c1, r1, c2, r2 = m.group(1), int(m.group(2)), m.group(3) or m.group(1), int(m.group(4) or m.group(2))
        num = lambda s: sum((ord(ch) - 64) * 26 ** i for i, ch in enumerate(reversed(s)))
        return tab, num(c1), r1, num(c2), r2

    def read(self, rng, formulas=False):
        tab, c1, r1, c2, r2 = self.parse(rng)
        g = self.grid[tab]
        out = []
        for r in range(r1, min(r2, len(g)) + 1):
            row = [g[r - 1][c - 1] if c - 1 < len(g[r - 1]) else "" for c in range(c1, c2 + 1)]
            if not formulas:
                row = ["" if (isinstance(v, str) and v.startswith("=")) else v for v in row]
            while row and row[-1] == "":
                row.pop()
            out.append(row)
        while out and not out[-1]:
            out.pop()
        return out

    def update(self, sid, rng, values, raw=True):
        tab, c1, r1, c2, r2 = self.parse(rng)
        g = self.grid[tab]
        for i, row in enumerate(values):
            r = r1 + i
            while len(g) < r:
                g.append([])
            for j, v in enumerate(row):
                if v is None:
                    continue
                while len(g[r - 1]) < c1 + j:
                    g[r - 1].append("")
                g[r - 1][c1 + j - 1] = v


@pytest.fixture
def fk(monkeypatch):
    f = Fake()
    monkeypatch.setattr(google, "sheet_values", lambda s, r, formatted=True: f.read(r))
    monkeypatch.setattr(google, "sheet_links", lambda s, r: f.read(r, formulas=True))
    monkeypatch.setattr(google, "sheet_update", f.update)
    monkeypatch.setattr(google, "sheet_gid", lambda s, t: 1)

    def copy(sid, gid, src, dst, c1, c2):
        g = f.grid["otwarte"]
        f.copies.append((src, dst, c1, c2))
        while len(g) < dst:
            g.append([])
        while len(g[dst - 1]) < c2:
            g[dst - 1].append("")
        for c in range(c1, c2 + 1):
            v = g[src - 1][c - 1] if c - 1 < len(g[src - 1]) else ""
            g[dst - 1][c - 1] = v if isinstance(v, str) and v.startswith("=") else ""
    monkeypatch.setattr(google, "sheet_copy_formulas", copy)
    monkeypatch.setattr(google, "refresh_sheet", lambda s: None)
    monkeypatch.setattr(wr.time, "sleep", lambda s: None)
    osobiste._cache.clear()
    return f


BUY = {"date": "2026-12-07", "bank": "s", "name": "Strategy Inc", "ticker": "nasdaq:mstr", "cur": "usd", "buy": "64,74", "qty": "200", "cash": True}


def test_add_position_writes_inputs_and_deducts_cash(fk):
    r = wr.add_position(BUY)
    assert r["row"] == 4
    row = fk.grid["otwarte"][3]
    assert row[:7] == ["2026-12-07", "s", "Strategy Inc", "NASDAQ:MSTR", "USD", 64.74, 200.0]
    assert fk.copies == [(3, 4, 8, 19)]   # formuły skopiowane z wiersza wyżej
    assert r["cash"]["applied"] and r["cash"]["before"] == 47000.0 and abs(r["cash"]["after"] - (47000 - 64.74 * 200)) < 1e-6
    assert fk.grid["alokacja"][3][4] == r["cash"]["after"]


def test_add_position_without_cash_and_unknown_bank(fk):
    r = wr.add_position({**BUY, "cash": False})
    assert r["cash"] is None and fk.grid["alokacja"][3][4] == 47000.0
    r = wr.add_position({**BUY, "bank": "x", "ticker": "CURRENCY:BTCUSD", "name": "Bitcoin", "cur": "USD", "buy": "1", "qty": "1"})
    assert not r["cash"]["applied"] and "brak wiersza" in r["cash"]["reason"]
    assert fk.grid["otwarte"][4][7] == "=IFERROR(GOOGLEFINANCE(D5))"   # para walutowa dostaje własny kurs


def test_add_position_validation(fk):
    for bad, msg in ({"ticker": "MSTR"}, "ticker"), ({"name": "=HYPERLINK()"}, "Nazwa"), ({"qty": "0"}, "Ilość"), ({"bank": "z"}, "bank"), ({"bank": "e"}, "bank"), ({"date": "07.12.2026"}, "Data"), ({"cur": "usdd"}, "Waluta"):
        with pytest.raises(wr.WriteError, match="(?i)" + msg):
            wr.add_position({**BUY, **bad})
    assert len(fk.grid["otwarte"]) == 3   # nic nie zapisano


def test_formula_cells_are_not_overwritten(fk):
    fk.grid["otwarte"].append(["", "", "", "", "", "", "", "=A1"])   # wolny wiersz 4 z formułą w H
    r = wr.add_position({**BUY, "cash": False})
    assert r["row"] == 4 and fk.grid["otwarte"][3][7] == "=A1" and fk.copies == []


def test_close_partial_and_full(fk):
    r = wr.close_position({"row": 2, "ticker": "NYSE:CAT", "qty": "2", "price": "700", "date": "2026-12-07", "cash": True})
    assert r["remaining"] == 4.0 and fk.grid["otwarte"][1][6] == 4.0
    closed = fk.grid["zamkniete2026"][2]
    assert closed[:10] == ["2026-10-29", "2026-12-07", "s", "Caterpilar", "NYSE:CAT", "USD", 659.64, 2.0, 700.0, 2.0]
    assert r["cash"]["after"] == 47000 + 1400
    r = wr.close_position({"row": 2, "ticker": "NYSE:CAT", "qty": "4", "price": "710", "date": "2026-12-08", "cash": False})
    assert r["remaining"] == 0 and fk.grid["otwarte"][1][:7] == [""] * 7 and r["cash"] is None


def test_close_checks(fk):
    with pytest.raises(wr.WriteError, match="zmienił"):
        wr.close_position({"row": 2, "ticker": "NYSE:GS", "qty": "1", "price": "1"})
    with pytest.raises(wr.WriteError, match="więcej niż"):
        wr.close_position({"row": 2, "ticker": "NYSE:CAT", "qty": "7", "price": "1"})
    assert len(fk.grid["zamkniete2026"]) == 2


def test_cash_skips_formula_and_missing_rows(fk):
    c = wr.adjust_cash("a", "EUR", -10)
    assert not c["applied"] and "brak wiersza" in c["reason"]
    fk.grid["alokacja"][3][4] = "=A1"
    c = wr.adjust_cash("s", "USD", -10)
    assert not c["applied"] and "formułę" in c["reason"]
    assert wr.adjust_cash("a", "PLN", -500)["after"] == 1500.0   # wiersz „Alior Obligacje” się nie liczy


def test_watch_add_remove(fk):
    with pytest.raises(wr.WriteError, match="już na watchliście"):
        wr.watch_add({"name": "Tesla", "ticker": "nasdaq:tsla"})
    r = wr.watch_add({"name": "Caterpilar", "ticker": "NYSE:CAT", "group": "przemysł"})
    assert r["row"] == 3 and fk.grid["watchlist"][2][:2] == ["Caterpilar", "NYSE:CAT"]
    with pytest.raises(wr.WriteError, match="zmienił"):
        wr.watch_remove({"row": 3, "ticker": "NYSE:XXX"})
    wr.watch_remove({"row": 3, "ticker": "NYSE:CAT"})
    assert fk.grid["watchlist"][2][:2] == ["", ""]


def test_routes(fk, logged_in):
    c = logged_in
    r = c.post("/gielda/otwarte/add", data={**{k: v for k, v in BUY.items() if k != "cash"}, "cash": "1"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/gielda?tab=otwarte"
    assert fk.grid["otwarte"][3][3] == "NASDAQ:MSTR" and fk.grid["alokacja"][3][4] < 47000
    r = c.post("/gielda/otwarte/add", data={**BUY, "ticker": "zle"}, follow_redirects=False)
    assert r.status_code == 303 and len(fk.grid["otwarte"]) == 4   # błąd walidacji = brak zapisu
    r = c.post("/gielda/watchlist/add", data={"name": "Cat", "ticker": "NYSE:CAT"}, follow_redirects=False)
    assert r.status_code == 303 and fk.grid["watchlist"][2][1] == "NYSE:CAT"


def test_pages_render_forms(fk, logged_in):
    c = logged_in
    t = c.get("/gielda?tab=otwarte").text
    assert "Nowa pozycja" in t and 'action="/gielda/otwarte/add"' in t and t.count('class="mini close-btn"') == 2 and "close-dlg" in t
    assert 'data-row="2"' in t and 'data-ticker="NYSE:CAT"' in t
    w = c.get("/gielda?tab=watchlist").text
    assert 'action="/gielda/watchlist/add"' in w and 'action="/gielda/watchlist/remove"' in w and 'name="row" value="2"' in w
    z = c.get("/gielda?tab=zamkniete").text
    assert "Nowa pozycja" not in z and "watchlist/remove" not in z


def test_set_cash_modes(fk):
    r = wr.set_cash({"mode": "add", "amount": "1 000,50", "cur": "usd", "bank": "saxo"})
    assert r["row"] == 4 and r["before"] == 47000.0 and r["after"] == 48000.5 and not r["created"]
    assert wr.set_cash({"mode": "sub", "amount": "500", "cur": "PLN", "bank": "alior"})["after"] == 1500.0   # nie „Alior Obligacje”
    assert wr.set_cash({"mode": "set", "amount": "0", "cur": "PLN", "bank": "alior"})["after"] == 0.0
    with pytest.raises(wr.WriteError, match="więcej niż saldo"):
        wr.set_cash({"mode": "sub", "amount": "1", "cur": "PLN", "bank": "alior"})
    with pytest.raises(wr.WriteError, match="formuła"):
        wr.set_cash({"mode": "add", "amount": "1", "cur": "BTC", "bank": "okx"})
    with pytest.raises(wr.WriteError, match="Brak wolnych"):
        wr.set_cash({"mode": "sub", "amount": "1", "cur": "EUR", "bank": "saxo"})
    for bad in ({"mode": "x"}, {"bank": "exante"}, {"cur": "1"}, {"amount": "-5"}):
        with pytest.raises(wr.WriteError):
            wr.set_cash({"mode": "add", "amount": "1", "cur": "PLN", "bank": "alior", **bad})


def test_set_cash_creates_currency_row(fk, monkeypatch):
    inserted = []

    def insert(sid, gid, index0):
        inserted.append(index0)
        fk.grid["alokacja"].insert(index0, [])
    monkeypatch.setattr(google, "sheet_insert_row", insert)
    monkeypatch.setattr(google, "sheet_copy_formulas", lambda *a: None)
    r = wr.set_cash({"mode": "add", "amount": "250", "cur": "eur", "bank": "saxo"})
    assert inserted == [4] and r["row"] == 5 and r["created"] and r["after"] == 250.0
    assert fk.grid["alokacja"][4][1:3] == ["Saxo", "eur"] and fk.grid["alokacja"][4][4] == 250.0


def test_quote_from_portfolio_and_watchlist(fk):
    assert wr.quote("nyse:cat") | {} == {"ticker": "NYSE:CAT", "status": "ok", "name": "Caterpilar", "cur": "USD", "price": 575.0, "source": "otwarte"}
    q = wr.quote("NASDAQ:TSLA")
    assert q["source"] == "watchlista" and q["price"] == 400.0
    q = wr.quote("CURRENCY:BTCPLN")
    assert q["status"] == "unknown" and q["cur"] == "PLN"
    with pytest.raises(wr.WriteError):
        wr.quote("CAT")


def test_cash_and_quote_routes(fk, logged_in):
    r = logged_in.post("/gielda/cash", data={"mode": "add", "amount": "10", "cur": "PLN", "bank": "alior"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/gielda?tab=podsumowanie" and fk.grid["alokacja"][2][4] == 2010.0
    assert logged_in.get("/gielda/quote?ticker=NYSE:CAT").json()["price"] == 575.0
    assert logged_in.get("/gielda/quote?ticker=zle").json()["status"] == "error"
    assert 'id="quote-btn"' in logged_in.get("/gielda?tab=otwarte").text
