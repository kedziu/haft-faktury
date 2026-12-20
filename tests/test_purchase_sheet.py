"""Faktury zakupowe KSeF → zakładka Faktury kosztowe — na atrapie arkusza."""
import re
from datetime import date
from decimal import Decimal

import pytest

from app.models import PurchaseInvoice
from app.services import purchase_sheet as ps

HEAD = ["Okres", "Kontrahent", "Waluta", "Kwota", "VAT", "Numer", "Plik", "Opłacone"]


class Grid:
    def __init__(self, rows):
        self.rows, self.ins = rows, []

    def values(self, sid, rng, formatted=True):
        m = re.match(r"^A(\d+):([A-Z]+)(\d+)$", rng.split("!")[1])
        return [list(r) for r in self.rows[int(m.group(1)) - 1:int(m.group(3))]]

    def update(self, sid, rng, vals, raw=True):
        assert raw is True
        m = re.match(r"^([A-Z]+)(\d+)$", rng.split("!")[1])
        c, r = ord(m.group(1)) - 65, int(m.group(2))
        while len(self.rows) < r:
            self.rows.append([])
        row = self.rows[r - 1]
        while len(row) <= c:
            row.append("")
        row[c] = vals[0][0]

    def insert(self, sid, gid, idx0):
        self.ins.append(idx0)
        self.rows.insert(idx0, [])


@pytest.fixture
def grid(monkeypatch):
    g = Grid([list(HEAD), ["2026-11", "Hotel Gdynia", "PLN", 820, 153.33, "FV 12/2026", "PDF", "OPŁACONE"],
              ["2026-09", "Ryanair", "EUR", 1450, "", "R-1", "", "DO ZAPŁATY"]])
    monkeypatch.setattr(ps.google, "sheet_values", g.values)
    monkeypatch.setattr(ps.google, "sheet_update", g.update)
    monkeypatch.setattr(ps.google, "sheet_insert_row", g.insert)
    monkeypatch.setattr(ps.google, "sheet_gid", lambda s, t: 3)
    monkeypatch.setattr(ps.google, "refresh_sheet", lambda s: None)
    return g


def _p(db, **kw):
    d = dict(ksef_number="5260-20261015-ABC", number="F/10/2026", issue_date=date(2026, 10, 15), currency="PLN",
             seller_name="Orlen S.A.", total_net=Decimal("100"), total_vat=Decimal("23"), total_gross=Decimal("123"))
    d.update(kw)
    p = PurchaseInvoice(**d)
    db.add(p); db.commit()
    return p


def test_insert_in_descending_period_order_with_ksef_column(db, grid):
    p = _p(db)
    r = ps.write(p)
    assert r["action"] == "insert" and r["row"] == 3 and grid.ins == [2]
    assert grid.rows[0][8] == "KSeF"
    assert grid.rows[2] == ["2026-10", "Orlen S.A.", "PLN", 123.0, 23.0, "F/10/2026", "", "DO ZAPŁATY", "5260-20261015-ABC"]
    assert ps.write(p)["action"] == "none"   # drugi raz nic nie dubluje


def test_existing_row_by_number_is_completed_not_duplicated(db, grid):
    p = _p(db, number="R-1", seller_name="Ryanair", currency="EUR", total_gross=Decimal("1450"), paid=True, ksef_number="K2")
    r = ps.write(p)
    assert r["action"] == "update" and r["row"] == 3 and set(r["cells"]) == {"ksef", "oplacone"} and grid.ins == []
    assert grid.rows[2][7] == "OPŁACONE" and grid.rows[2][8] == "K2" and grid.rows[2][4] == ""   # VAT w EUR pomijamy


def test_oldest_goes_to_the_end_and_dry_run_writes_nothing(db, grid):
    p = _p(db, issue_date=date(2026, 1, 5), ksef_number="K3")
    r = ps.write(p, dry_run=True)
    assert r == {"action": "insert", "row": 4, "cells": r["cells"]} and len(grid.rows) == 3 and grid.ins == []
    ps.write(p)
    assert grid.rows[3][0] == "2026-01"


def test_missing_required_column(db, grid):
    grid.rows[0] = ["Okres", "Kontrahent"]
    with pytest.raises(ValueError, match="brak kolumn"):
        ps.write(_p(db))


def test_route(db, grid, logged_in):
    p = _p(db)
    r = logged_in.post(f"/purchases/{p.id}/vault", follow_redirects=False)
    assert r.status_code == 303 and grid.rows[2][8] == p.ksef_number
