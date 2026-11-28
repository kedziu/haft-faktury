from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from app.services.calc import format_pln, line_amounts, parse_decimal, summarize
from app.services.validators import format_nrb, is_valid_nip, normalize_nip
from app.services.words import amount_in_words


def test_sample_invoice_fv66():
    """Kwoty z faktury FV 66/2026: 761.00 netto, 23% → 175.03 VAT, 936.03 brutto."""
    a = line_amounts(D("1"), D("761.00"), "23")
    assert (a.net, a.vat, a.gross) == (D("761.00"), D("175.03"), D("936.03"))


def test_rounding_half_up():
    assert line_amounts(D("1"), D("0.10"), "23").vat == D("0.02")   # 0.023 → 0.02
    assert line_amounts(D("1"), D("0.50"), "23").vat == D("0.12")   # 0.115 → 0.12


def test_summary_vat_from_rate_totals():
    items = [SimpleNamespace(net=D("0.10"), vat_rate="23") for _ in range(10)]
    rows, net, vat, gross = summarize(items)
    assert net == D("1.00") and vat == D("0.23") and gross == D("1.23")  # nie 10 × 0.02


def test_summary_mixed_rates_order():
    items = [SimpleNamespace(net=D("100"), vat_rate="8"), SimpleNamespace(net=D("200"), vat_rate="23"),
             SimpleNamespace(net=D("50"), vat_rate="zw")]
    rows, net, vat, gross = summarize(items)
    assert [r.rate for r in rows] == ["23", "8", "zw"]
    assert vat == D("54.00") and gross == D("404.00")


def test_parse_decimal_polish_comma():
    assert parse_decimal("1 234,50") == D("1234.50")
    with pytest.raises(ValueError):
        parse_decimal("abc")


def test_amount_in_words_matches_sample():
    assert amount_in_words(D("936.03")) == "(PLN) dziewięćset trzydzieści sześć, 03/100"
    assert amount_in_words(D("0.50")) == "(PLN) zero, 50/100"


def test_format_pln():
    assert format_pln(D("1234567.5")) == "1 234 567.50 zł"


def test_nip():
    assert is_valid_nip("6221473941") and is_valid_nip("6222697335")
    assert not is_valid_nip("6221473940")
    assert normalize_nip("PL 622-147-39-41") == "6221473941"


def test_nrb_format():
    assert format_nrb("09114020040000350281297628") == "09 1140 2004 0000 3502 8129 7628"


def test_set_env_var(tmp_path):
    from app.cli import set_env_var
    env = tmp_path / ".env"
    env.write_text("A=1\nB=2\n")
    set_env_var("B", "scrypt$x/y+z$abc", env)
    set_env_var("C", "3", env)
    assert env.read_text() == "A=1\nB=scrypt$x/y+z$abc\nC=3\n"
