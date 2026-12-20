"""Status faktury (KSeF, termin, Zapłacono) w zakładce Faktury — na atrapie arkusza."""
import re
from datetime import date
from decimal import Decimal

from app.models import Invoice, InvoiceStatus
from app.services import sheet_status as st


class Grid:
    def __init__(self, rows):
        self.rows, self.writes = rows, []

    def values(self, sid, rng, formatted=True):
        a = rng.split("!")[1]
        m = re.match(r"^A(\d+):([A-Z]+)(\d+)$", a)
        r1, r2 = int(m.group(1)), int(m.group(3))
        return [list(r) for r in self.rows[r1 - 1:r2]]

    def update(self, sid, rng, vals, raw=True):
        m = re.match(r"^([A-Z]+)(\d+)$", rng.split("!")[1])
        c, r = ord(m.group(1)) - 65, int(m.group(2))
        row = self.rows[r - 1]
        while len(row) <= c:
            row.append("")
        row[c] = vals[0][0]
        self.writes.append(rng)


def _inv(db, paid=False, ksef=None):
    inv = Invoice(status=InvoiceStatus.issued, number="06/2026", issue_date=date(2026, 12, 15), sale_date=date(2026, 12, 15),
                  currency="EUR", total_net=Decimal("100"), total_vat=Decimal("23"), total_gross=Decimal("123"),
                  payment_due_date=date(2027, 1, 14), paid=paid, ksef_number=ksef,
                  buyer_snapshot={"name": "B"}, seller_snapshot={"name": "S", "nip": "1"})
    db.add(inv); db.commit()
    return inv


def _patch(monkeypatch, rows):
    g = Grid(rows)
    monkeypatch.setattr(st.google, "sheet_values", g.values)
    monkeypatch.setattr(st.google, "sheet_update", g.update)
    return g


def test_adds_headers_and_values(db, monkeypatch):
    g = _patch(monkeypatch, [["Data wystawienia", "Kontrahent", "Waluta", "Przychód", "Numer", "Plik"],
                             ["2026-12-15", "B", "EUR", "100", "06-2026", "PDF"], ["2026-11-16", "B", "EUR", "1", "05-2026", ""]])
    res = st.write(_inv(db, ksef="1234-ABC"))
    assert res == {"row": 2, "written": ["ksef", "termin", "zaplata"]}
    assert g.rows[0][6:] == ["KSeF", "Termin płatności", "Zapłacono"]
    assert g.rows[1][6:] == ["1234-ABC", "2027-01-14", "do zapłaty"] and g.rows[2][5] == ""


def test_existing_columns_only_changed_cells(db, monkeypatch):
    g = _patch(monkeypatch, [["Numer", "Zapłacono", "Plik", "Termin płatności", "KSeF"], ["06-2026", "do zapłaty", "", "2027-01-14", ""]])
    inv = _inv(db, paid=True)
    assert st.write(inv) == {"row": 2, "written": ["zaplata"]}
    assert g.rows[1] == ["06-2026", "zapłacona", "", "2027-01-14", ""] and len(g.rows[0]) == 5
    assert st.write(inv) == {"row": 2, "written": []}


def test_no_row_or_draft_is_skipped(db, monkeypatch):
    g = _patch(monkeypatch, [["Numer"], ["01-2026"]])
    d = _inv(db)
    assert "brak wiersza" in st.write(d)["skipped"] and g.writes == []
    d.status = InvoiceStatus.draft
    assert "skipped" in st.write(d)


def test_errors_do_not_raise(db, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("sieć")
    monkeypatch.setattr(st.google, "sheet_values", boom)
    assert st.write(_inv(db)) == {"error": "sieć"}
