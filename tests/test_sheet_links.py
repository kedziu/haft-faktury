"""Linki „Arkusz … ↗” na stronach z danymi z Google — wskazują właściwą zakładkę (gid)."""


def test_sheet_links(logged_in, monkeypatch):
    from app.services import google, osobiste
    monkeypatch.setattr(google, "sheet_values", lambda *a, **k: [])
    monkeypatch.setattr(google, "sheet_links", lambda *a, **k: [])
    monkeypatch.setattr(google, "sheet_tabs", lambda *a: [["zamkniete2026", 135689084], ["zamkniete2025", 165987707]])
    osobiste._cache.clear()
    for url, frag in [("/dom?tab=umowy", "gid=1"), ("/dom?tab=liczniki", "gid=273723920"), ("/osobiste?tab=zdrowie", "gid=0"),
                      ("/osobiste?tab=dokumenty", "gid=1"), ("/osobiste?tab=bio", "gid=1202"),
                      ("/osobiste?tab=treningi", "gid=1201"), ("/gielda?tab=otwarte", "gid=659575295"),
                      ("/gielda?tab=zamkniete&year=2025", "gid=165987707"), ("/purchases", "gid=1"), ("/", "gid=0")]:
        r = logged_in.get(url)
        assert r.status_code == 200 and "Arkusz " in r.text and frag in r.text, url


def test_watchlist_name_links_to_tradingview(logged_in, monkeypatch):
    from app.services import gielda
    monkeypatch.setattr(gielda, "table", lambda kind, year=2026, refresh=False: [
        {"nazwa": "Apple", "ticker": "NASDAQ:AAPL", "cena bieżąca": "250"}])
    r = logged_in.get("/gielda?tab=watchlist")
    assert r.status_code == 200 and 'class="tvl"' in r.text and "tradingview.com" in r.text and ">Apple</a>" in r.text
