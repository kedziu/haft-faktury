from datetime import date
from decimal import Decimal

from app.models import Invoice, InvoiceItem, InvoiceStatus
from app.services import gdrive_sync as gs


class FakeGoogle:
    """Atrapa Drive + Sheets: pliki w słowniku, arkusz jako lista wierszy."""
    def __init__(self):
        self.files, self.grid, self.ops = {}, [["Data wystawienia", "Kontrahent", "Waluta", "Przychód (waluta oryg.)", "Numer", "Plik"],
                                               ["2026-10-20", "Baltic Power", "EUR", "12750", "04-2026", "x.pdf"]], []

    def drive_folder(self, name, parent): return "F" + name
    def drive_list(self, name, parent): return [self.files[name]] if name in self.files else []
    def drive_upload(self, name, data, mime, parent):
        self.files[name] = {"id": "ID" + name, "name": name, "size": str(len(data))}; self.ops.append(("up", name)); return self.files[name]
    def _get(self, *a, **k): return {"files": [{"id": "F2026"}]}
    def sheet_values(self, sid, rng, formatted=True):
        if "!A1:L" in rng: return [r[:] for r in self.grid]
        row = int(''.join(c for c in rng.split("!")[1].split(":")[0] if c.isdigit()))
        r = self.grid[row - 1]
        return [[r[5]]] if rng.count(":") == 0 else [r]
    def sheet_gid(self, sid, title): return 7
    def sheet_insert_row(self, sid, gid, idx): self.grid.insert(idx, [""] * 6); self.ops.append(("ins", idx))
    def sheet_update(self, sid, rng, values, raw=True):
        row = int(''.join(c for c in rng.split("!")[1].split(":")[0] if c.isdigit()))
        r = self.grid[row - 1]
        if ":" in rng:
            for i, v in enumerate(values[0]): r[i] = v
        else:
            r[5] = values[0][0]


def _inv(db, number="05/2026", day=date(2026, 11, 16)):
    inv = Invoice(status=InvoiceStatus.issued, number=number, issue_date=day, sale_date=day, currency="EUR",
                  total_net=Decimal("12750"), total_vat=Decimal("2932.5"), total_gross=Decimal("15682.5"),
                  buyer_snapshot={"name": "Brunel Polska Sp. z o.o.", "country_code": "PL"}, seller_snapshot={"name": "JDG", "nip": "1"})
    inv.items.append(InvoiceItem(position=1, name="WTG consulting", unit="dzień", quantity=Decimal("15"),
                                 unit_price_net=Decimal("850"), vat_rate="23", net=Decimal("12750"), vat=Decimal("2932.5"), gross=Decimal("15682.5")))
    db.add(inv); db.commit()
    return inv


def test_names():
    assert gs.slug("Tennet Borwin Epsilon") == "tennet-borwin-epsilon"
    assert gs.slug("Zażółć gęślą") == "zazolc-gesla"


def test_sync_creates_pdf_note_row_idempotent(db, monkeypatch):
    fake = FakeGoogle()
    for n in ("drive_folder", "drive_list", "drive_upload", "_get", "sheet_values", "sheet_gid", "sheet_insert_row", "sheet_update"):
        monkeypatch.setattr(gs.google, n, getattr(fake, n))
    monkeypatch.setattr(gs, "make_pdf", lambda db, inv: b"%PDF-fake")
    inv = _inv(db)
    inv.buyer_snapshot["short_name"] = "Baltic Power"
    rep = gs.sync_invoice(db, inv)
    assert not rep.error, rep.error
    assert "2026-11-16_fv_baltic-power_05-2026.pdf" in fake.files and "2026-11-16_fv_baltic-power_05-2026.md" in fake.files
    assert fake.grid[1][4] == "05-2026" and fake.grid[1][0] == "2026-11-16" and fake.grid[1][5].startswith("=HYPERLINK(")
    assert inv.gdrive_synced_at and inv.gdrive_pdf_id
    n = len(fake.ops)
    rep2 = gs.sync_invoice(db, inv)
    assert not rep2.error and len(fake.ops) == n  # nic nowego


def test_eligible(db):
    assert gs.eligible(_inv(db))
    assert not gs.eligible(_inv(db, "01/2025", date(2025, 1, 1)))


def test_replaces_existing_pdf_with_ksef_version(db, monkeypatch):
    fake = FakeGoogle()
    updates = []
    fake.drive_update = lambda fid, data, mime: updates.append(fid) or fake.files.update(
        {"2026-11-16_fv_baltic-power_05-2026.pdf": {"id": fid, "name": "2026-11-16_fv_baltic-power_05-2026.pdf", "size": str(len(data))}})
    for n in ("drive_folder", "drive_list", "drive_upload", "_get", "sheet_values", "sheet_gid", "sheet_insert_row", "sheet_update", "drive_update"):
        monkeypatch.setattr(gs.google, n, getattr(fake, n))
    monkeypatch.setattr(gs, "make_pdf", lambda db, inv: b"%PDF-with-qr")
    inv = _inv(db)
    inv.buyer_snapshot["short_name"] = "Baltic Power"
    fake.files["2026-11-16_fv_baltic-power_05-2026.pdf"] = {"id": "OLD", "name": "2026-11-16_fv_baltic-power_05-2026.pdf", "size": "5"}
    inv.ksef_number, inv.ksef_xml = "123-KSEF", "<xml/>"
    rep = gs.sync_invoice(db, inv)
    assert not rep.error, rep.error
    assert updates == ["OLD"] and inv.gdrive_with_qr, rep.actions
    gs.sync_invoice(db, inv)
    assert updates == ["OLD"]  # drugi raz nie podmienia
