from app.services import google, poczekalnia as pcz
from app.services.dom import SHEET_ID as DOM


class FakeDrive:
    """Atrapa Dysku (00-inbox + podfoldery) i zakładek vault-dom."""

    def __init__(self, files, sheets):
        self.files = files          # id → {id, name, mimeType, parent, text}
        self.sheets = sheets        # zakładka → wiersze
        self.updates = []

    def install(self, mp):
        mp.setattr(google, "drive_folder", self.folder)
        mp.setattr(google, "drive_children", lambda p: [f for f in self.files.values() if f["parent"] == p])
        mp.setattr(google, "drive_text", lambda i, m="": self.files[i]["text"])
        mp.setattr(google, "drive_move", self.move)
        mp.setattr(google, "sheet_values", lambda s, r, formatted=True: [list(x) for x in self.sheets[r.split("!")[0]]])
        mp.setattr(google, "sheet_update", self.update)
        mp.setattr(google, "refresh_sheet", lambda s: None)

    def folder(self, name, parent):
        for f in self.files.values():
            if f["name"] == name and f["parent"] == parent and f["mimeType"] == pcz.FOLDER_MIME:
                return f["id"]
        fid = "dir-" + name
        self.files[fid] = {"id": fid, "name": name, "mimeType": pcz.FOLDER_MIME, "parent": parent, "text": ""}
        return fid

    def move(self, fid, add, remove):
        assert self.files[fid]["parent"] == remove
        self.files[fid]["parent"] = add

    def update(self, sid, rng, values, raw=True):
        assert sid == DOM and raw
        tab, cell = rng.split("!")
        col, row = ord(cell[0]) - 64, int(cell[1:])
        rows = self.sheets[tab]
        while len(rows) < row:
            rows.append([])
        r = rows[row - 1]
        while len(r) < col:
            r.append("")
        r[col - 1] = str(values[0][0])
        self.updates.append((rng, values[0][0]))


def _setup(mp, files):
    inbox = {"id": "inbox", "name": "00-inbox", "mimeType": pcz.FOLDER_MIME, "parent": pcz.VAULT_ROOT, "text": ""}
    fs = {"inbox": inbox}
    for i, (name, text) in enumerate(files):
        fs[f"f{i}"] = {"id": f"f{i}", "name": name, "mimeType": "application/json" if name.endswith(".json") else "text/plain",
                       "parent": "inbox", "text": text}
    d = FakeDrive(fs, {"To-Do": [["#", "task", "details", "compleated"], ["1", "stare", "", "2026-10-01"], ["", "", "", ""],
                                 ["3", "pilne", "", "high"]],
                       "To-Buy": [["#", "item", "details", "compleated"]]})
    d.install(mp)
    return d


GEMINI = '{  \n "typ": "to-do",  \n "text": "Zamontuj termostat na Vitavie",  \n "prio": "normal"  \n}'


def test_parse_and_types():
    assert pcz.parse("\ufeff```json\n{\"typ\": \"todo\"}\n```")[0] == {"typ": "todo"}
    assert pcz.parse("[1]")[1] and pcz.parse("{x")[1]
    assert pcz.type_key("TODO") == "to-do" and pcz.type_key("faktura_kosztowa") == "rachunek"
    v, e = pcz.todo_values({"text": "  a   b ", "prio": "HIGH"})
    assert v == {"text": "a b", "details": "", "prio": "high"} and not e
    assert pcz.todo_values({"text": "x", "prio": "pilne"})[1]


def test_scan_shows_gemini_todo(monkeypatch):
    _setup(monkeypatch, [("todo_2026-12-20_termostat-vitavia.json", GEMINI), ("instrukcje-poczekalnia.md", "x"),
                         ("rachunek_x.json", '{"typ": "rachunek", "kontrahent": "ORLEN"}'), ("zly.json", "{"),
                         ("lot_x.json", '{"typ": "lot", "date": "2026-12-01"}')])
    r = pcz.scan()
    by = {i.base: i for i in r["items"]}
    t = by["todo_2026-12-20_termostat-vitavia"]
    assert t.here and not t.errors and t.title == "Zamontuj termostat na Vitavie" and t.row == 3   # pierwszy wolny wiersz
    assert by["rachunek_x"].here and "Brak pola „data”" in by["rachunek_x"].errors   # rachunek zatwierdzany tutaj
    assert by["lot_x"].lot and not by["lot_x"].here and any(w.startswith("Do uzupełnienia:") for w in by["lot_x"].warnings)
    assert by["zly"].errors


def test_approve_writes_row_and_moves(monkeypatch):
    d = _setup(monkeypatch, [("todo_a.json", GEMINI), ("todo_a.md", "notatka")])
    res = pcz.approve("f0")
    assert res == {"tab": "To-Do", "row": 3}
    assert d.sheets["To-Do"][2] == ["2", "Zamontuj termostat na Vitavie", "", "normal"]
    assert d.files["f0"]["parent"] == d.files["f1"]["parent"] == "dir-przetworzone"
    assert pcz.scan()["items"] == []


def test_approve_tobuy_formula_as_text(monkeypatch):
    d = _setup(monkeypatch, [("b.json", '{"typ": "to-buy", "text": "=mleko", "details": "2 l", "prio": "low"}')])
    pcz.approve("f0")
    assert d.sheets["To-Buy"][1] == ["1", "=mleko", "2 l", "low"]


def test_reject_and_other_types(monkeypatch):
    d = _setup(monkeypatch, [("r.json", '{"typ": "lot", "date": "2026-12-01"}'), ("r.md", "")])
    import pytest
    with pytest.raises(ValueError, match="✈ Lot"):
        pcz.approve("f0")
    pcz.reject("f0")
    assert d.files["f0"]["parent"] == d.files["f1"]["parent"] == "dir-odrzucone" and not d.updates


def test_dashboard_panel(logged_in, monkeypatch):
    _setup(monkeypatch, [("todo_a.json", GEMINI)])
    html = logged_in.get("/pulpit").text
    assert "Do zatwierdzenia" in html and "Zamontuj termostat na Vitavie" in html and "Zatwierdź ✓" in html
    r = logged_in.post("/pulpit/pcz", data={"id": "f0", "action": "ok"}, follow_redirects=False)
    assert r.status_code in (302, 303)


RACH = ('{"typ": "faktura-kosztowa", "kontrahent": "energa", "odbiorca": "Kaszubska 25", "data": "2026-12-03", '
        '"numer": "E/12/9", "kwota": 170.95}')


def _stub_vault(monkeypatch, d):
    from app.services import vault_write as vw
    calls = {}

    def plan(tab, values, files, fresh=True):
        calls["plan"] = (tab, dict(values), files)
        return {"errors": [], "warnings": ["Uwaga testowa"], "row": 7, "file_names": ["2026-12-03_rachunek_energa_e-12-9.pdf"]}

    def commit(tab, values, files):
        calls["commit"] = (tab, dict(values), files)
        return {"ok": True, "tab": tab, "row": 7, "folder_id": "vault-dir",
                "files": [{"name": "2026-12-03_rachunek_energa_e-12-9.pdf", "url": "https://drive.google.com/file/d/X/view"}]}
    monkeypatch.setattr(vw, "plan", plan)
    monkeypatch.setattr(vw, "commit", commit)
    monkeypatch.setattr(google, "drive_bytes", lambda i: b"%PDF " + i.encode())
    monkeypatch.setattr(google, "drive_list", lambda n, p: [f for f in d.files.values() if f["name"] == n and f["parent"] == p])

    def upload(name, data, mime, parent):
        d.files["up-" + name] = {"id": "up-" + name, "name": name, "mimeType": mime, "parent": parent, "text": data.decode()}
        return {"id": "up-" + name}
    monkeypatch.setattr(google, "drive_upload", upload)
    return calls


def test_bill_from_grok_is_planned_and_approved_with_note(monkeypatch):
    md = "---\ndescription: Rachunek za prąd\ntags: [dom]\n---\n# Energa grudzień\n- 170,95 zł"
    d = _setup(monkeypatch, [("r.json", RACH), ("r.pdf", "pdf"), ("r.md", md)])
    calls = _stub_vault(monkeypatch, d)
    it = pcz.scan()["items"][0]
    assert it.here and not it.errors and it.row == 7 and it.title == "ENERGA · kaszubska-25" and it.amount == "170,95 zł"
    assert it.note == "Rachunek za prąd\n- 170,95 zł" and it.file_names and it.warnings == ["Uwaga testowa"]
    tab, v, files = calls["plan"]
    assert tab == "Rachunki" and v["kontrahent"] == "ENERGA" and v["nieruchomosc"] == "kaszubska-25" and v["oplacone"] == "DO ZAPŁATY"
    assert files == [{"name": "r.pdf", "mime": "application/pdf"}]
    res = pcz.approve("f0")
    assert res["row"] == 7 and calls["commit"][2][0]["data"] == b"%PDF f1"
    note = d.files["up-2026-12-03_rachunek_energa_e-12-9.md"]
    assert note["parent"] == "vault-dir" and note["text"] == md and res["note"].endswith(".md")
    assert {d.files[i]["parent"] for i in ("f0", "f1", "f2")} == {"dir-przetworzone"}


def test_legacy_sp_aox_and_missing_pdf(monkeypatch):
    d = _setup(monkeypatch, [("c.json", '{"typ": "sp-aox", "dokument": "CRS", "data": "2026-11-02", "numer": "CRS-7", "opis": "100h"}')])
    d.files["f0"]["modifiedTime"] = "2020-01-01T00:00:00Z"
    _stub_vault(monkeypatch, d)
    it = pcz.scan()["items"][0]
    assert it.typ == "crs" and it.title == "CRS · CRS-7" and it.meta == "2026-11-02 · 100h"
    assert it.errors == ["Brak pliku „c.pdf” w poczekalni"]
    d.files["f0"]["modifiedTime"] = "2999-01-01T00:00:00Z"   # świeży JSON: czekamy na PDF, karta go nie pokazuje
    assert pcz.scan()["items"] == []


def test_validate_rules():
    typ, v, files, e = pcz.validate({"typ": "rachunek", "kontrahent": "x", "data": "2026-01-01", "numer": "1", "kwota": "12 zł",
                                     "waluta": "EUR", "pliki": ["a.pdf", "b.pdf"]}, "r")
    assert "„kwota” musi być liczbą (np. 170.95), bez waluty i spacji" in e and any("PLN" in x for x in e)
    assert "Ten typ przyjmuje jeden plik" in e
    typ, v, files, e = pcz.validate(pcz.legacy({"typ": "certyfikat", "certyfikat": "ISO 9001", "wazneDo": "2027-01-01"}), "c")
    assert typ == "dokument" and v["obszar"] == "firma" and v["nazwa"] == "ISO 9001" and files == ["c.pdf"] and not e
    typ, v, files, e = pcz.validate({"typ": "zdrowie", "data": "2026-01-01", "kategoria": "Wyniki laboratoryjne", "badanie": "Morfologia",
                                     "pliki": ["a.jpg", "b.png"]}, "z")
    assert files == ["a.jpg", "b.png"] and not e


def test_memo_and_meter_are_approved_here(monkeypatch):
    from app.services import liczniki, memo
    d = _setup(monkeypatch, [("m.json", '{"typ": "memo", "title": "Kod do bramy", "message": "1234", "color": "Yellow"}'),
                             ("l.json", '{"typ": "licznik", "medium": "prąd", "obiekt": "kaszubska", "od": "2026-10-01", '
                                        '"do": "2026-11-30", "zuzycie": "312,5", "faktura": "E/11/1"}')])
    got = {}
    monkeypatch.setattr(memo, "add", lambda t, m, c="": got.setdefault("memo", (t, m, c)) and type("N", (), {"row": 9})())
    monkeypatch.setattr(liczniki, "plan", lambda v, fresh=True: {"errors": [], "warnings": [], "row": 4})
    monkeypatch.setattr(liczniki, "add", lambda v: got.setdefault("licz", v) and {"tab": "Liczniki", "row": 4})
    items = {i.base: i for i in pcz.scan()["items"]}
    assert items["m"].here and not items["m"].errors and items["l"].row == 4 and items["l"].title == "prąd · kaszubska"
    assert pcz.approve("f0") == {"tab": "Memo", "row": 9} and got["memo"] == ("Kod do bramy", "1234", "yellow")
    assert pcz.approve("f1") == {"tab": "Liczniki", "row": 4} and got["licz"]["zuzycie"] == "312,5"


def test_dashboard_shows_bill_with_note_and_approve(logged_in, monkeypatch):
    d = _setup(monkeypatch, [("r.json", RACH), ("r.pdf", "pdf"), ("r.md", "---\ndescription: Prąd XII\n---\n# T\n- fakt")])
    _stub_vault(monkeypatch, d)
    html = logged_in.get("/pulpit").text
    assert "ENERGA · kaszubska-25" in html and "170,95 zł" in html and "Prąd XII" in html and "Zatwierdź ✓" in html
    assert "2026-12-03_rachunek_energa_e-12-9.pdf" in html
