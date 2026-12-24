"""Wspólny wygląd obu aplikacji: szerokie tabele przewijają się zamiast tracić kolumny, krój pisma jest w repo."""
import re
from pathlib import Path

APP = Path(__file__).parent.parent / "app"
CSS = (APP / "static/style.css").read_text(encoding="utf-8")


def test_no_hidden_columns_and_fonts_present():
    assert "nth-child" not in CSS   # kiedyś na telefonie znikała druga kolumna każdej tabeli (np. treść zadania)
    for f in re.findall(r"url\(fonts/([^)]+)\)", CSS):
        assert (APP / "static/fonts" / f).is_file(), f


def test_list_tables_scroll_on_phone():
    for p in (APP / "templates").rglob("*.html"):
        s = p.read_text(encoding="utf-8")
        assert len(re.findall(r'<table class="list', s)) == len(re.findall(r'<div class="tablewrap"><table class="list', s)), p.name


def test_css_variables_defined():
    known = set(re.findall(r"(--[a-z0-9-]+)\s*:", CSS))
    for name in ("style.css", "zdrowie.css", "wskazniki.css"):
        s = (APP / "static" / name).read_text(encoding="utf-8")
        used = set(re.findall(r"var\((--[a-z0-9-]+)", s))
        assert used <= known | set(re.findall(r"(--[a-z0-9-]+)\s*:", s)) | {"--h", "--s"}, name
