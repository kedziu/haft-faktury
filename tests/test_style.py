"""Wspólny wygląd obu aplikacji: szerokie tabele przewijają się zamiast tracić kolumny, kolory etykiet są zdefiniowane w obu motywach."""
import re
from pathlib import Path

APP = Path(__file__).parent.parent / "app"
CSS = (APP / "static/style.css").read_text(encoding="utf-8")


def test_no_hidden_columns_and_system_font():
    assert "nth-child" not in CSS   # kiedyś na telefonie znikała druga kolumna każdej tabeli (np. treść zadania)
    assert "url(" not in CSS and "system-ui" in CSS   # krój systemowy, nic z zewnątrz


def test_list_tables_scroll_on_phone():
    for p in (APP / "templates").rglob("*.html"):
        s = p.read_text(encoding="utf-8")
        assert len(re.findall(r'<table class="list', s)) == len(re.findall(r'<div class="tablewrap"><table class="list', s)), p.name


def test_css_variables_defined():
    known = set(re.findall(r"(--[a-z0-9-]+)\s*:", CSS))
    for name in ("style.css", "zdrowie.css", "wskazniki.css"):
        s = (APP / "static" / name).read_text(encoding="utf-8")
        used = set(re.findall(r"var\((--[a-z0-9-]+)", s))
        assert used <= known | set(re.findall(r"(--[a-z0-9-]+)\s*:", s)), name


def test_tag_colors_in_both_themes():
    for i in range(8):
        assert len(re.findall(rf"--t{i}:", CSS)) == len(re.findall(rf"--t{i}i:", CSS)) == 2
