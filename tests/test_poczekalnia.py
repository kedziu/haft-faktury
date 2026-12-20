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
                         ("rachunek_x.json", '{"typ": "rachunek", "kontrahent": "ORLEN"}'), ("zly.json", "{")])
    r = pcz.scan()
    by = {i.base: i for i in r["items"]}
    t = by["todo_2026-12-20_termostat-vitavia"]
    assert t.here and not t.errors and t.title == "Zamontuj termostat na Vitavie" and t.row == 3   # pierwszy wolny wiersz
    assert not by["rachunek_x"].here and any("Apps Script" in w for w in by["rachunek_x"].warnings)
    assert any("Brak pliku" in w for w in by["rachunek_x"].warnings)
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
    d = _setup(monkeypatch, [("r.json", '{"typ": "rachunek"}'), ("r.pdf", "")])
    import pytest
    with pytest.raises(ValueError, match="Apps Script"):
        pcz.approve("f0")
    pcz.reject("f0")
    assert d.files["f0"]["parent"] == d.files["f1"]["parent"] == "dir-odrzucone" and not d.updates


def test_dashboard_panel(logged_in, monkeypatch):
    _setup(monkeypatch, [("todo_a.json", GEMINI)])
    html = logged_in.get("/pulpit").text
    assert "Do zatwierdzenia" in html and "Zamontuj termostat na Vitavie" in html and "Zatwierdź ✓" in html
    r = logged_in.post("/pulpit/pcz", data={"id": "f0", "action": "ok"}, follow_redirects=False)
    assert r.status_code in (302, 303)
