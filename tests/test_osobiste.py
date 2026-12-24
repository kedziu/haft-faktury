from datetime import date, timedelta

from app.services import osobiste


def _fake(monkeypatch, exp):
    shown = {"Dokumenty": [["Obszar", "Dokument", "Ważne do", "Pozostało", "Plik"],
                           ["osobiste", "Paszport", exp, "x", "pasz.pdf"], ["firma", "", "", "", ""]],
             "Zdrowie": [["Data", "Kategoria", "Badanie", "Plik"],
                         ["2021-09-13", "lab", "B", "b.pdf"], ["2020-11-02", "lab", "A", "a.pdf"]]}
    forms = {"Dokumenty": [shown["Dokumenty"][0], ["osobiste", "Paszport", exp, "=D2-TODAY()", '=HYPERLINK("https://drive.google.com/file/d/ABC/view";"pasz.pdf")']],
             "Zdrowie": shown["Zdrowie"]}
    monkeypatch.setattr(osobiste.google, "sheet_values", lambda s, r, formatted=True: shown.get(r.split("!")[0], []))
    monkeypatch.setattr(osobiste.google, "sheet_links", lambda s, r: forms[r.split("!")[0]])
    osobiste._cache.clear()


def test_documents_days_left_computed_by_app(monkeypatch):
    _fake(monkeypatch, (date.today() + timedelta(days=30)).isoformat())
    d = osobiste.documents()
    assert len(d) == 1 and d[0].days_left == 30 and d[0].level == "bad"
    assert d[0].url == "https://drive.google.com/file/d/ABC/view"


def test_health_sorted_ascending(monkeypatch):
    _fake(monkeypatch, "2030-01-01")
    assert [h.title for h in osobiste.health()] == ["A", "B"]


def test_page(logged_in, monkeypatch):
    _fake(monkeypatch, "2030-01-01")
    assert "Paszport" in logged_in.get("/osobiste").text
    assert "2020-11-02" in logged_in.get("/osobiste?tab=zdrowie").text


def test_parse_links_multiple_and_semicolon():
    f = '=HYPERLINK("https://d/1";"a.pdf")\n=HYPERLINK("https://d/2","b.jpg")'
    assert osobiste.parse_links(f) == [("https://d/1", "a.pdf"), ("https://d/2", "b.jpg")]
    assert osobiste.parse_links("a.pdf") == []


def test_page_has_file_button(logged_in, monkeypatch):
    _fake(monkeypatch, "2030-01-01")
    html = logged_in.get("/osobiste").text
    assert 'class="fbtn"' in html and "PDF</a>" in html
    assert 'class="tag"' in html and "--h:" in html


def test_tag_colors_distinct_for_areas():
    from app.templating import _taghue
    assert len({_taghue(a) for a in ("osobiste", "firma", "samolot", "dom")}) == 4
    assert _taghue("Samolot") == _taghue("samolot")
    # te same kolory co tag() w aplikacji Apps Script (wartości policzone tam)
    assert (_taghue("OPŁACONE"), _taghue("inne"), _taghue("kaszubska-25"), _taghue("Łódź")) == ("--h:140", "--h:0;--s:0%", "--h:255", "--h:121")


def test_page_has_filter_chips(logged_in, monkeypatch):
    _fake(monkeypatch, "2030-01-01")
    html = logged_in.get("/osobiste").text
    assert "chipf" in html and "data-k=" in html


def test_token_refresh_survives_readonly_secrets(monkeypatch, tmp_path):
    import json, time
    from app.services import google
    tf = tmp_path / "t.json"
    tf.write_text(json.dumps({"refresh_token": "r", "access_token": "old", "expires_at": 0}))
    monkeypatch.setattr(google, "TOKEN_FILE", tf)
    monkeypatch.setattr(google, "SECRETS", tmp_path)
    monkeypatch.setattr(google, "_client", lambda: {"client_id": "c", "client_secret": "s", "token_uri": "https://x"})
    google._mem.clear()

    class R:
        status_code = 200
        def json(self): return {"access_token": "new", "expires_in": 3600}
    monkeypatch.setattr(google.requests, "post", lambda *a, **k: R())
    monkeypatch.setattr(type(tf), "write_text", lambda *a, **k: (_ for _ in ()).throw(OSError(30, "Read-only file system")), raising=False)
    assert google.access_token() == "new"
    assert google.access_token() == "new"   # z pamięci, bez drugiego odświeżania


def test_theme_toggle_present(logged_in):
    html = logged_in.get("/osobiste").text
    assert 'id="theme"' in html and "theme.js" in html and 'localStorage.getItem("theme")' in html


def test_tablesort_script_and_logic():
    import shutil, subprocess
    from pathlib import Path
    js = Path(__file__).parent.parent / "app" / "static" / "tablesort.js"
    assert js.exists()
    if shutil.which("node"):
        code = ('const {keyOf,cmp}=require(process.argv[1]);const t=(a,b)=>cmp(keyOf(a),keyOf(b));'
                'const ok=t("2026-01-02","2026-03-01")<0&&t("15.11.2026","14.10.2026")>0&&t("1 042:02","999:59")>0&&t("1 234,50 zł","999,00 zł")>0'
                '&&t("-0,6%","2,5%")<0&&t("152 dni","20 dni")>0&&t("Bayer","Cat")<0&&t("—","5")>0;process.exit(ok?0:1)')
        assert subprocess.run(["node", "-e", code, str(js)]).returncode == 0


def test_pages_load_tablesort(logged_in):
    assert "tablesort.js" in logged_in.get("/osobiste").text


def test_level_thresholds():
    from datetime import timedelta
    from app.services.osobiste import DocRow
    lv = lambda n: DocRow("", "x", date.today() + timedelta(days=n), "", "", "").level  # noqa: E731
    assert [lv(-1), lv(0), lv(30), lv(31), lv(90), lv(91)] == ["gone", "bad", "bad", "warn", "warn", "ok"]
