"""Linki „Arkusz … ↗” na stronach z danymi z Google — wskazują właściwą zakładkę (gid)."""


def test_sheet_links(logged_in, monkeypatch):
    from app.services import google, osobiste
    monkeypatch.setattr(google, "sheet_values", lambda *a, **k: [])
    monkeypatch.setattr(google, "sheet_links", lambda *a, **k: [])
    osobiste._cache.clear()
    for url, frag in [("/dom?tab=umowy", "gid=1"), ("/dom?tab=liczniki", "gid=273723920"), ("/osobiste?tab=zdrowie", "gid=0"),
                      ("/osobiste?tab=dokumenty", "gid=1"), ("/gielda?tab=otwarte", "gid=659575295"),
                      ("/gielda?tab=zamkniete&year=2025", "gid=165987707"), ("/purchases", "gid=1"), ("/", "gid=0")]:
        r = logged_in.get(url)
        assert r.status_code == 200 and "Arkusz " in r.text and frag in r.text, url
