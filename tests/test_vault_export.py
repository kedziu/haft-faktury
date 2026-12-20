"""Eksport danych kontenera do vault/99-system (JSON dla Apps Script)."""
import json

from app.services import google, vault_export
from tests.test_wskazniki import wdb  # noqa: F401 — fixture z danymi wskaźników


class FakeDrive:
    def __init__(self):
        self.files = {}

    def list(self, name, parent):
        return [{"id": fid, "name": n} for fid, (n, p, _) in self.files.items() if n == name and p == parent]

    def upload(self, name, data, mime, parent):
        fid = f"f{len(self.files) + 1}"
        self.files[fid] = (name, parent, data)
        return {"id": fid}

    def update(self, fid, data, mime):
        n, p, _ = self.files[fid]
        self.files[fid] = (n, p, data)
        return {"id": fid}


def _fake(monkeypatch):
    d = FakeDrive()
    monkeypatch.setattr(google, "drive_list", d.list)
    monkeypatch.setattr(google, "drive_upload", d.upload)
    monkeypatch.setattr(google, "drive_update", d.update)
    return d


def test_contractors_json(db, company, monkeypatch):
    from app.models import Contractor
    db.add_all([Contractor(name="Alfa Sp. z o.o.", short_name="ALFA", nip="5260250274", city="Warszawa", split_payment=True),
                Contractor(name="Beta", active=False)])
    db.commit()
    drive = _fake(monkeypatch)
    r1 = vault_export.export_contractors(db)
    r2 = vault_export.export_contractors(db)        # drugi raz: ten sam plik, podmieniona treść
    assert r1["id"] == r2["id"] and len(drive.files) == 1
    name, parent, raw = drive.files[r1["id"]]
    assert name == "kontrahenci.json" and parent == vault_export.FOLDER
    data = json.loads(raw)
    alfa = next(c for c in data["contractors"] if c["name"].startswith("Alfa"))
    assert alfa["short"] == "ALFA" and alfa["mpp"] is True and alfa["invoices"] == 0 and alfa["active"] is True
    assert any(c["active"] is False for c in data["contractors"])


def test_export_never_raises(monkeypatch, db):
    def boom(*a, **k):
        raise RuntimeError("brak sieci")
    monkeypatch.setattr(google, "drive_list", boom)
    assert vault_export.export_contractors(db) == {"error": "brak sieci"}


def test_wskazniki_json(wdb, monkeypatch):  # noqa: F811
    drive = _fake(monkeypatch)
    res = vault_export.export_wskazniki()
    data = json.loads(drive.files[res["id"]][2])
    assert drive.files[res["id"]][0] == "gielda-wskazniki.json"
    assert {r["s"] for r in data["raw"]} >= {"EFFR", "Y:^VIX"}
    effr = next(r for r in data["raw"] if r["s"] == "EFFR")
    assert effr["date"] and effr["last"] is not None and set(effr["ch"]) == {"5", "20", "60", "120"}
    ok = [p for p in data["panels"] if "error" not in p]
    assert ok and all(p["state"] and p["series"] for p in ok)
    assert isinstance(data["flags"], list)


def test_contractor_save_triggers_export(logged_in, monkeypatch):
    calls = []
    monkeypatch.setattr(vault_export, "contractors_in_background", lambda: calls.append(1))
    r = logged_in.post("/contractors/new", data={"name": "Gamma", "country_code": "PL"}, follow_redirects=False)
    assert r.status_code in (302, 303) and calls == [1]
