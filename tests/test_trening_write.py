"""Trening z poczekalni (services/trening_write.py). Zapis na atrapie: scenariusz `trening_poczekalnia` w test_verify.py."""
import pytest

from app.services import trening_write as tw


def test_set_text():
    ok = {"45x10/10/8": "45×10/10/8", "45 kg × 10 / 8, 50kg*6": "45×10/8, 50×6", "7.5X12": "7,5×12", "12/10/8": "12/10/8", "+10x8/8; 6": "+10×8/8, 6",
          "45/45s": "45/45 s", "30 MIN": "30 min", "2,5×30/30 sek": "2,5×30/30 s"}
    assert {k: tw.set_text(k) for k in ok} == ok
    assert not any(map(tw.set_text, ["", "3 serie po 10", "3x10x45", "+8/8", "=1+1", "45×", "1:30 min", "45×10,50×8", None]))


@pytest.mark.parametrize("a,b,want", [
    ("Klatka: Wyciskanie na płaskiej", "Klatka: Wyciskanie płasko", True), ("Plecy: Low Row", "Plecy: Low Row (maszyna)", True),
    ("Kardio: Marsz na bieżni", "Kardio: Bieżnia pod górę", True), ("Core: Plank bokiem", "Brzuch: Plank", True),
    ("Plecy: Lower Back (maszyna)", "Plecy: Low Row (maszyna)", False), ("Nogi: Leg Curl (maszyna)", "Nogi: Hack (maszyna)", False),
    ("Barki: Wyciskanie nad głowę", "Klatka: Wyciskanie płasko", False)])
def test_similar(a, b, want):
    assert tw.similar(a, b) is want


def test_clean_errors():
    def e(**d):
        return "|".join(tw.clean({"data": "2026-12-24", "cwiczenia": [{"cwiczenie": "Nogi: RDL", "serie": "50×10"}], **d})[1])
    assert e() == ""
    assert "„data”" in e(data="2026-02-30") and "„data”" in e(data="") and "zmeczenie" in e(zmeczenie=11)
    assert "listą" in e(cwiczenia=[]) and "listą" in e(cwiczenia="x")
    assert "nazwa" in e(cwiczenia=[{"serie": "5"}, None]) and "nazwa" in e(cwiczenia=[{"cwiczenie": "=A1", "serie": "5"}])


def test_plan_warnings_and_errors():
    rows = [["Data", "Zmęczenie", "Komentarz", "Kardio: Bieżnia", "Nogi: RDL", "Burpees"], ["2026-12-23", "", "", "30 min"]]

    def p(*ex, day="2026-12-23", ch=None):
        return tw.plan_rows(rows, {"data": day, "zmeczenie": "", "komentarz": "", "cwiczenia": [{"name": n, "text": t} for n, t in ex]}, "2026-12-24", ch)
    assert "partia" in p(("Dipy", "8"))["errors"][0]
    assert "przyszłości" in p(("Nogi: RDL", "8"), day="2026-12-25")["errors"][0]
    assert p(("RDL", "50×8"))["exercises"][0]["target"] == "Nogi: RDL"
    assert p(("Inne: burpees", "8"))["exercises"][0]["target"] == "Burpees"
    assert "nie liczba serii" in p(("Nogi: RDL", "3×10"))["warnings"][0]
    assert "zegarka" in p(("Kardio: Rower", "30 min"))["warnings"][0]
    assert "tej samej kolumny" in p(("Nogi: RDL", "50×8"), ("Nogi: RDL na jednej", "20×8"), ch=["", "Nogi: RDL"])["errors"][0]
    assert p(("nogi: hack", "80×5"))["exercises"][0]["target"] == "Nogi: hack"
    assert "Nowa partia" in p(("Kalistenika: Dipy", "8"))["warnings"][0]


def test_card_and_approve_form(logged_in, monkeypatch):
    """Karta na pulpicie: wybór kolumny tylko przy nowych ćwiczeniach; formularz oddaje wybory w kolejności ćwiczeń."""
    import re

    from tests.vmock import VirtualGoogle
    vg = VirtualGoogle().install(monkeypatch)
    fid = vg.file("trening_2026-12-19.json")["id"]
    html = logged_in.get("/pulpit").text
    kol = re.findall(rf'<(select|input)[^>]*name="kol"[^>]*form="pcz-{fid}"', html)
    assert kol == ["input"] * 3 + ["select"] * 3 and "wybierz…" in html and "Podobna kolumna już jest" in html
    page = logged_in.post("/pulpit/pcz", data={"id": fid, "action": "ok", "kol": ["", "", "", "Nogi: Przysiad", "+", "+"]}).text
    assert "Dodano do Treningi (wiersz 12). Bez zmian, bo w arkuszu jest inny wpis: Brzuch: Plank" in page
    assert vg.display_row("vault-osobiste", "Treningi", 12)["Nogi: Przysiad"] == "12×10/10"
