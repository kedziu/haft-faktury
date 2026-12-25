"""Testy weryfikacyjne: kontener na wspólnej atrapie vault (tests/fixtures/vault-mock), te same scenariusze co
w aplikacji vault (google-vault: tests/verify.test.js). Nic nie idzie do prawdziwego Google."""
from __future__ import annotations

import datetime as dt
import json
from types import SimpleNamespace

import pytest

from tests.test_wskazniki import wdb  # noqa: F401 — dane wskaźników dla eksportu
from tests.vmock import VirtualGoogle, scenarios

S = scenarios()
TODAY = dt.date(2026, 12, 20)
DOM = "vault-dom"


class _FakeDate(dt.date):
    @classmethod
    def today(cls):
        return TODAY


@pytest.fixture
def vg(monkeypatch):
    from app.services import dom, osobiste, vault_write
    osobiste._cache.clear()
    monkeypatch.setattr(vault_write, "_today", lambda: TODAY.isoformat())
    monkeypatch.setattr(dom, "_date", _FakeDate)
    g = VirtualGoogle().install(monkeypatch)
    yield g
    osobiste._cache.clear()


def pick(d: dict, keys) -> dict:
    return {k: d.get(k) for k in keys}


def has(items, sub: str) -> bool:
    return any(sub in str(x) for x in items or [])


def test_fixture_version():
    assert VirtualGoogle().fx["wersja"] == 6 and S["wersja"] == 6 and VirtualGoogle().today == TODAY.isoformat()


# ───────────────────────────── Firma: podatki do zapłaty ─────────────────────────────

def test_firma_przeglad_podatki_do_zaplaty(vg):
    from app.services import overview
    want = S["podatki_do_zaplaty"]["okresy"]
    r = overview.firma(TODAY.isoformat())
    items = r["lists"][0]["items"]
    assert [i["text"].split(" · ")[0] for i in items] == [f"Podatki za {w['okres']}" for w in want]
    for i, w in zip(items, want):
        assert i["right"].startswith(f"termin {w['termin']}")
    assert r["tiles"][1]["value"] == str(len(want))


def test_pulpit_karta_firma_podatki_do_zaplaty(vg, db):
    from app.services import dashboard, taxes
    want = S["podatki_do_zaplaty"]["okresy"]
    f = dashboard.firma(db, today=TODAY, sheet=taxes.sheet_periods(refresh=True))
    got = [{"okres": x["period"], "termin": x["due"].isoformat(), "termin_vat": x["due_vat"].isoformat(), "suma": float(x["sum"])} for x in f["tax_due"]]
    assert got == want


@pytest.mark.parametrize("area", ["dom", "firma", "osobiste"])
def test_przeglady(vg, area):
    """Kafelki i listy Dom / Firma / Osobiste › Przegląd (rozjazd firma-przeglad-faktury: Faktury były nieczytane)."""
    from app.services import overview
    r, e = getattr(overview, area)(TODAY.isoformat()), S["przeglady"][area]
    tiles = {t["label"]: t["value"] for t in r["tiles"]}
    assert {k: tiles.get(k) for k in e["kafelki"]} == e["kafelki"]
    lists = {li["title"]: li["items"] for li in r["lists"]}
    assert {k: [i["text"].split(" · ")[0] for i in lists.get(k, [])] for k in e["listy"]} == e["listy"]
    if "obszary_dokumentow" in e:
        assert [i["sub"] for i in lists["Dokumenty — terminy"]] == e["obszary_dokumentow"]


# ───────────────────────────── Poczekalnia ─────────────────────────────

def _status(it) -> str:
    return "error" if it.errors else "ok"


def test_poczekalnia_lista(vg):
    from app.services import poczekalnia as pcz
    items = {it.base + ".json": it for it in pcz.scan()["items"]}
    for e0 in S["poczekalnia"]:
        e = {**e0, **e0.get("kontener", {})}
        it, tag = items.get(e["plik"]), e["plik"]
        if e["status"] == "ukryty":
            assert it is None, f"{tag}: powinien czekać na załączniki"
            continue
        assert it is not None, f"{tag}: brak na liście"
        assert _status(it) == e["status"], (tag, it.errors)
        if "typ" in e:
            assert it.typ == e["typ"], tag
        if "pliki" in e:
            assert it.file_names == e["pliki"], tag
        if "wiersz" in e:
            assert it.row == e["wiersz"], tag
        if "tytul" in e:
            assert it.title == e["tytul"], tag
        if "blad" in e:
            assert has(it.errors, e["blad"]), (tag, it.errors)
        if "ostrzezenie" in e:
            assert has(it.warnings, e["ostrzezenie"]), (tag, it.warnings)
        if "notatka" in e:
            assert e["notatka"] in it.note, (tag, it.note)
        if "tutaj" in e:
            assert it.here is e["tutaj"], tag
    known = {e["plik"] for e in S["poczekalnia"]}
    assert set(items) <= known, set(items) - known


@pytest.mark.parametrize("e", S["poczekalnia_zatwierdz"], ids=lambda e: e["plik"])
def test_poczekalnia_zatwierdz(vg, e):
    from app.services import poczekalnia as pcz
    pcz.approve(vg.file(e["plik"])["id"])
    row = vg.display_row(e["arkusz"], e["zakladka"], e["wiersz"])
    assert pick(row, e["komorki"]) == e["komorki"]
    for p in e.get("utworzone", []):
        assert p in vg.created, (p, vg.created)
    assert f"/00-inbox/{e['przeniesione_do']}/" in vg.file(e["plik"])["path"]


def test_trening_plan(vg):
    from app.services import poczekalnia as pcz
    e = S["trening_poczekalnia"]["plan"]
    it = next(i for i in pcz.scan()["items"] if i.base + ".json" == e["plik"])
    assert it.here
    ex, fields = it.trening["exercises"], it.trening["fields"]
    assert {**{x["name"]: [x["state"], x["target"]] for x in ex}, **{f["name"]: [f["state"], ""] for f in fields}} == e["stany"]
    for k, want in e["podobne"].items():
        assert next(x for x in ex if x["name"] == k)["similar"] == want


@pytest.mark.parametrize("c", S["trening_poczekalnia"]["zapis"], ids=range(len(S["trening_poczekalnia"]["zapis"])))
def test_trening_zapis(vg, c):
    from app.services import poczekalnia as pcz
    t = vg.book("vault-osobiste").tabs["Treningi"]
    fid, before = vg.file(c["plik"])["id"], json.dumps(t.rows)
    if "blad" in c:
        with pytest.raises(ValueError, match=c["blad"]):
            pcz.approve(fid, c["wybory"])
        assert json.dumps(t.rows) == before and "przetworzone" not in vg.file(c["plik"])["path"]
        return
    r = pcz.approve(fid, c["wybory"])
    row = vg.display_row("vault-osobiste", "Treningi", c["wiersz"])
    assert r["row"] == c["wiersz"] and r["skipped"] == c["pominiete"] and pick(row, c["komorki"]) == c["komorki"]
    if "naglowki" in c:
        assert [x["v"] for x in t.rows[0]] == c["naglowki"]
    if "nastepny" in c:
        assert vg.display_row("vault-osobiste", "Treningi", c["wiersz"] + 1)["Data"] == c["nastepny"]
    assert "/przetworzone/" in vg.file(c["plik"])["path"]


def test_plan_treningu(vg):
    """Odczyt planów z poczekalni: cele serii, przerwy, ostatni wpis z arkusza, błędy."""
    from app.services import plan_treningu, poczekalnia as pcz
    e, r = S["plan_treningu"], plan_treningu.plans()
    of = {p["base"] + ".json": p for p in r["plans"]}
    got = [{**{k: v for k, v in x.items() if k != "last"}, "ostatnio": x["last"] and [x["last"]["date"], x["last"]["text"]]} for x in of[e["plik"]]["exercises"]]
    assert got == e["cwiczenia"] and of[e["plik"]]["errors"] == []
    assert "Brzuch: Plank" in r["columns"] and "Data" not in r["columns"]
    for f, want in e["bledy"].items():
        assert all(x.startswith(w) for x, w in zip(of[f]["errors"], want, strict=True)), of[f]["errors"]
    with pytest.raises(ValueError, match="wykonujesz"):
        pcz.approve(vg.file(e["plik"])["id"])


@pytest.mark.parametrize("c", S["plan_treningu"]["zapis"], ids=range(len(S["plan_treningu"]["zapis"])))
def test_plan_treningu_zapis(vg, c):
    from app.services import plan_treningu
    f = S["plan_treningu"]["plik"]
    t, fid = vg.book("vault-osobiste").tabs["Treningi"], vg.file(f)["id"]
    before = json.dumps(t.rows)
    if "blad" in c:
        with pytest.raises(ValueError, match=c["blad"]):
            plan_treningu.finish(fid, c["wynik"], c["wybory"])
        assert json.dumps(t.rows) == before and "przetworzone" not in vg.file(f)["path"]
        return
    assert plan_treningu.check(c["wynik"], c["wybory"])["errors"] == []
    r = plan_treningu.finish(fid, c["wynik"], c["wybory"])
    assert r["row"] == c["wiersz"] and r["skipped"] == c["pominiete"] and "note" not in r
    assert pick(vg.display_row("vault-osobiste", "Treningi", c["wiersz"]), c["komorki"]) == c["komorki"]
    assert "/przetworzone/" in vg.file(f)["path"]
    after = json.dumps(t.rows)
    assert plan_treningu.finish(fid, c["wynik"], c["wybory"])["row"] == c["wiersz"] and json.dumps(t.rows) == after


# ───────────────────────────── Dodaj z plikiem ─────────────────────────────

@pytest.mark.parametrize("c", S["dodaj"], ids=lambda c: c["nazwa"])
def test_dodaj_plan(vg, c):
    from app.services import vault_write as vw
    p = vw.plan(c["zakladka"], c["wartosci"], [{"name": f["name"], "mime": f["mime"]} for f in c["pliki"]])
    e = c["oczekiwane"]
    if "blad" in e:
        assert has(p["errors"], e["blad"]), p["errors"]
        return
    assert p["errors"] == []
    assert (p["action"], p["row"], "/".join(p["folder_parts"]), p["file_names"]) == (e["akcja"], e["wiersz"], e["folder"], e["pliki"])
    if "uzupelnia" in e:
        assert p["fill"] == e["uzupelnia"]
    if "ostrzezenie" in e:
        assert has(p["warnings"], e["ostrzezenie"]), p["warnings"]


@pytest.mark.parametrize("c", [c for c in S["dodaj"] if "zapis" in c], ids=lambda c: c["nazwa"])
def test_dodaj_zapis(vg, c):
    from app.services import vault_write as vw
    z = c["zapis"]
    r = vw.commit(c["zakladka"], c["wartosci"], [{"name": f["name"], "mime": f["mime"], "data": b"%PDF-"} for f in c["pliki"]])
    assert r["row"] == z["wiersz"]
    assert pick(vg.display_row(z["arkusz"], c["zakladka"], z["wiersz"]), z["komorki"]) == z["komorki"]
    assert vg.created == z["utworzone"]
    if "wiersz_ponizej" in z:
        assert pick(vg.display_row(z["arkusz"], c["zakladka"], z["wiersz"] + 1), z["wiersz_ponizej"]) == z["wiersz_ponizej"]


# ───────────────────────────── Loty ─────────────────────────────

@pytest.mark.parametrize("c", S["loty"], ids=lambda c: c["nazwa"])
def test_loty(vg, c):
    from app.services import flight_write as fw
    e = c["oczekiwane"]
    p = fw.plan(c["wartosci"])
    if "blad" in e:
        assert has(p["errors"], e["blad"]), p["errors"]
        return
    assert p["errors"] == []
    assert (p["logbook"]["row"], str(p["logbook"]["no"]), p["journey"]["row"]) == (e["logbook_wiersz"], str(e["no"]), e["journey_wiersz"])
    for k, v in e["domyslne"].items():
        assert p["values"][k] == v, k
    r = fw.commit(c["wartosci"])
    assert (r.get("logbook_row") or r.get("row"), r.get("journey_row")) == (e["logbook_wiersz"], e["journey_wiersz"]), r
    z = c["zapis"]
    assert pick(vg.display_row("vault-samolot-logbook", "LOGBOOK", e["logbook_wiersz"]), z["logbook"]) == z["logbook"]
    assert pick(vg.display_row("vault-samolot-pot-sp-aox", "JourneyBook", e["journey_wiersz"], 4), z["journey"]) == z["journey"]
    assert vg.formula("vault-samolot-pot-sp-aox", "JourneyBook", e["journey_wiersz"], 4) == z["journey_formuly"]["time"]
    assert vg.formula("vault-samolot-pot-sp-aox", "JourneyBook", e["journey_wiersz"], 7) == z["journey_formuly"]["total Time"]


# ───────────────────────────── To-Do, To-Buy ─────────────────────────────

def test_listy(vg):
    from app.services import dom, poczekalnia as pcz
    from app.services import google
    e = S["listy"]
    roz = next(x for x in S["rozjazdy"] if x["id"] == "todo-status-tekst")
    todo = [i.text for i in dom.lists("To-Do", refresh=True) if i.active]
    assert [x for x in todo if x != "Zgłosić stan licznika"] == e["todo_aktywne"]
    assert ("Zgłosić stan licznika" in todo) is roz["kontener"]["aktywna"], "rozjazd " + roz["id"]
    assert [i.text for i in dom.lists("To-Buy", refresh=True) if i.active] == e["tobuy_aktywne"]
    assert pcz.todo_layout(google.sheet_values(pcz.DOM_ID, "To-Do!A1:L2000"), "task")["free"] == e["todo_wolny_wiersz"]
    assert pcz.todo_layout(google.sheet_values(pcz.DOM_ID, "To-Buy!A1:L2000"), "item")["free"] == e["tobuy_wolny_wiersz"]
    d = e["dodaj"]
    r = dom.list_add(d["lista"], d["text"], "", d["prio"])
    assert r["row"] == d["wiersz"]
    assert vg.display_row(DOM, d["lista"], d["wiersz"]) == d["komorki"]
    z = e["zrobione"]
    dom.list_done(z["lista"], z["wiersz"], z["text"])
    assert vg.display_row(DOM, z["lista"], z["wiersz"])["compleated"] == z["compleated"]


# ───────────────────────────── Giełda: wolne środki ─────────────────────────────

def test_gielda_wolne_srodki(vg):
    from app.services import gielda_write as gw
    for c in S["gielda_wolne_srodki"]:   # po kolei na jednym arkuszu (jak w Apps Script)
        if "blad" in c:
            with pytest.raises(gw.WriteError, match=c["blad"].split("(")[0]):
                gw.set_cash(c["op"])
            continue
        r = gw.set_cash(c["op"])
        assert pick(r, c["wynik"]) == c["wynik"], c["op"]
        if "wiersz" in c:
            assert pick(vg.display_row("vault-gielda", "alokacja", r["row"], 2), c["wiersz"]) == c["wiersz"]


# ───────────────────────────── Faktury: status z kontenera ─────────────────────────────

def test_faktury_status_trafia_do_arkusza_tak_jak_czyta_go_apps_script(vg):
    """Kontener dopisuje kolumny KSeF / Termin płatności / Zapłacono (tu: zakładka bez nich) — wynik ma być taki,
    jaki Apps Script czyta z atrapy (scenariusz `faktury_status`)."""
    from app.models import InvoiceStatus
    from app.services import sheet_status
    t = vg.book("vault-firma").tabs["Faktury"]
    for row in t.rows:
        del row[6:]
    for e in S["faktury_status"]:
        f = e.get("faktura")
        if not f:
            continue
        inv = SimpleNamespace(status=InvoiceStatus.issued, number=f["numer"], issue_date=dt.date.fromisoformat(f["data"]),
                              ksef_number=e["ksef"], payment_due_date=dt.date.fromisoformat(f["termin"]), paid=f["zaplacona"])
        res = sheet_status.write(inv)
        assert "error" not in res and "skipped" not in res, res
    head = vg.display_row("vault-firma", "Faktury", 1)
    assert list(head)[6:9] == ["KSeF", "Termin płatności", "Zapłacono"]
    for n, e in enumerate(S["faktury_status"], start=2):
        r = vg.display_row("vault-firma", "Faktury", n)
        assert r["Numer"] == e["numer"]
        assert (r.get("KSeF", ""), r.get("Termin płatności", ""), r.get("Zapłacono", "")) == (e["ksef"], e["termin"], e["zaplacono"])


# ───────────────────────────── Kontrahenci i wskaźniki (pliki dla Apps Script) ─────────────────────────────

def test_kontrahenci_json_taki_jak_czyta_apps_script(vg, db):
    from app.models import Contractor
    from app.services import vault_export
    for c in S["kontrahenci"]["baza"]:
        db.add(Contractor(**c))
    db.commit()
    got = vault_export.contractors_data(db)
    want = json.loads(vg.file("kontrahenci.json")["data"])
    assert set(got) >= set(want) - {"generated"}
    assert sorted(got["contractors"], key=lambda c: c["name"]) == sorted(want["contractors"], key=lambda c: c["name"])
    vault_export.export_contractors(db)   # podmiana pliku w 99-system (ten sam plik, nowa treść)
    assert len([n for n in vg.nodes.values() if n["name"] == "kontrahenci.json"]) == 1


def test_wskazniki_json_ma_ksztalt_czytany_przez_apps_script(vg, wdb):  # noqa: F811
    from app.services import vault_export
    got = vault_export.wskazniki_data(dt.datetime(2025, 6, 20, 7, 0, tzinfo=vault_export.TZ))
    want = json.loads(vg.file("gielda-wskazniki.json")["data"])
    assert set(got) >= set(want)
    ok_raw = next(r for r in want["raw"] if r.get("date"))
    assert all(set(r) >= set(ok_raw) for r in got["raw"] if r.get("date"))
    ok_panel = next(p for p in want["panels"] if "error" not in p)
    good = [p for p in got["panels"] if "error" not in p]
    assert good and all(set(p) >= set(ok_panel) for p in good)
    assert all(isinstance(p["state"], list) and all(isinstance(x, str) for x in p["state"]) for p in good)
    assert all(isinstance(v, str) for p in good for s in p["series"] for v in s["ch"].values() if v is not None)


# ───────────────────────────── BIO i Treningi ─────────────────────────────

def test_bio_i_treningi(vg):
    from app.services import trening
    r, e = trening.load(today=TODAY), S["bio_treningi"]
    assert {d["date"]: None if d["light"] is None else [d["deep"], d["rem"], d["light"]] for d in r["days"]} == e["fazy_snu"]
    assert {d["date"]: d["steps"] for d in r["days"]} == e["kroki"]
    assert {d["date"]: d["train"] for d in r["days"] if d["train"] is not None} == e["czas_treningu"]
    assert {d["date"]: d["weight"] for d in r["days"] if d["weight"] is not None} == e["masa_ciala"]
    for key, want in (("awake", "wybudzenia"), ("awakeN", "wybudzenia_liczba"), ("kcal", "aktywne_kalorie")):
        assert {d["date"]: d[key] for d in r["days"] if d[key] is not None} == e[want]
    assert [d["date"] for d in r["days"] if d["cut"]] == e["uciete"]
    assert len(r["log"]) == 7
    assert [{"data": x["date"], "zmeczenie": x["fatigue"], "komentarz": x["comment"], "serie": {f"{i['group']}: {i['name']}": i["text"] for i in x["items"]}}
            for x in r["log"][:len(e["ostatnie_treningi"])]] == e["ostatnie_treningi"]
    groups = r["training"]["groups"]
    assert {g["name"]: [g["min"], g["prevMin"]] if g["name"] == "Kardio" else [g["sets"], g["prevSets"]] for g in groups} == e["tydzien"]
    items = {x["name"]: x for g in groups for x in g["items"]}
    assert {k: {"miara": x["kind"], "wyniki": {p["date"]: p["value"] for p in x["points"]}, "zmiana": x["change"],
                "rekord": list(x["record"].values())} for k, x in items.items()} == e["postep"]
    assert {k: items[k]["points"][-1]["set"] for k in e["ostatnie_serie"]} == e["ostatnie_serie"]
