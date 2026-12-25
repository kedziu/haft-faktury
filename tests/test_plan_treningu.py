"""Plan treningu: czytanie pól i punkty wołane przez static/plan.js. Zapis na wspólnej atrapie: test_verify.py (scenariusz `plan_treningu`)."""
import pytest

from app.services import plan_treningu as pt


def test_rest():
    assert [pt.rest_s(x) for x in ("90 s", "2 min", "2,5min", 60, "", None)] == [90, 120, 150, 60, None, None]
    for bad in (2, "2", "chwila"):   # „2” bez jednostki: sekundy czy minuty?
        with pytest.raises(ValueError):
            pt.rest_s(bad)


def test_clean_reps_and_weight():
    def ex(**k):
        v, e = pt.clean({"data": "2026-12-25", "cwiczenia": [{"cwiczenie": "Nogi: Hack", "serie": 3, "powtorzenia": "8-10", **k}]})
        return v["cwiczenia"][0] if not e else e[0]
    assert (ex()["lo"], ex()["hi"], ex()["weight"], ex()["rest"]) == (8, 10, None, 90)
    assert ex(powtorzenia="30 do 45 sek")["unit"] == "s" and ex(powtorzenia="20 min")["unit"] == "min"
    assert (ex(ciezar="62,5 kg")["weight"], ex(ciezar="+10")["plus"], ex(ciezar=0)["weight"]) == (62.5, True, None)
    assert "ciezar" in ex(ciezar="lekko") and "powtorzenia" in ex(powtorzenia="do upadku") and "serie" in ex(serie=0)
    assert pt.clean({"data": "2026-02-30", "cwiczenia": []})[1][0].startswith("„data”")


def test_endpoints(logged_in, client, monkeypatch):
    from tests.vmock import VirtualGoogle
    vg = VirtualGoogle().install(monkeypatch)
    for tab in ("trening", "treningi"):   # drugi to adres sprzed podziału: otwarta na nim strona wraca tu po zapisie
        page = logged_in.get(f"/osobiste?tab={tab}").text
        assert 'id="planBox" data-view="trening"' in page and "plan.js" in page and "gymBox" not in page
        assert '<a class="chip on" href="/osobiste?tab=trening">Trening</a>' in page
    page = logged_in.get("/osobiste?tab=wyniki").text
    assert 'id="planBox"></div>' in page and "plan.js" in page and "gymBox" in page
    r = logged_in.post("/osobiste/plan/planyApi", json=[]).json()["ok"]
    assert [p["title"] for p in r["plans"] if not p["errors"]] == ["Dzień 4 – góra ciała"]
    bad = logged_in.post("/osobiste/plan/planCheckApi", json=[{"data": "x"}, []])
    assert bad.status_code == 400 and "RRRR-MM-DD" in bad.json()["error"]
    assert logged_in.post("/osobiste/plan/inne", json=[]).status_code == 404
    assert "Otwórz trening →" in logged_in.get("/pulpit").text
    f = "plan_2026-12-20.json"
    logged_in.post("/osobiste/plan/pczRejectApi", json=[vg.file(f)["id"]])
    assert "/odrzucone/" in vg.file(f)["path"]


def test_requires_login(client):
    assert client.post("/osobiste/plan/planyApi", json=[], follow_redirects=False).status_code == 303
