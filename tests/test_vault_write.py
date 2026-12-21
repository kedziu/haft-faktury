"""Dodaj z plikiem (vault_write) — na atrapie arkusza i Dysku: plan, odnowienie, uzupełnienie, zapis, kosz przy błędzie."""
import re

import pytest

from app.services import vault_write as vw


def _a1(cell: str) -> tuple[int, int]:
    m = re.match(r"^([A-Z]+)(\d+)$", cell)
    c = 0
    for ch in m.group(1):
        c = c * 26 + ord(ch) - 64
    return int(m.group(2)) - 1, c - 1


class Fake:
    """Arkusze (zakładka → wiersze) z formułami; `pl=True` udaje polskie ustawienia (przecinek w formule → #ERROR!)."""

    def __init__(self, tabs: dict, pl: bool = True):
        self.tabs = {k: [list(r) for r in v] for k, v in tabs.items()}
        self.fml = {k: {} for k in tabs}
        self.pl, self.files, self.trashed, self.folders, self.ins, self.fmt = pl, [], [], [], [], []
        self.fail_write = None

    def _grid(self, tab):
        return self.tabs[tab]

    def _disp(self, tab, r, c):
        f = self.fml[tab].get((r, c))
        if f is not None:
            if self.pl and re.search(r'"\s*,|\),|\(\w+\d+=""\s*,', f):
                return "#ERROR!"
            links = vw.parse_links(f)
            return " | ".join(l["label"] for l in links) if links else "123"
        row = self.tabs[tab][r] if r < len(self.tabs[tab]) else []
        return row[c] if c < len(row) else ""

    def values(self, sid, rng, formatted=True):
        tab, a = rng.split("!")
        if ":" not in a:
            r, c = _a1(a)
            return [[self._disp(tab, r, c)]]
        g = self.tabs[tab]
        out = []
        for r in range(len(g)):
            w = max([len(g[r])] + [c + 1 for (rr, c) in self.fml[tab] if rr == r])
            out.append([self._disp(tab, r, c) for c in range(w)])
        return out

    def links(self, sid, rng):
        tab = rng.split("!")[0]
        g = self.tabs[tab]
        return [[self.fml[tab].get((r, c), g[r][c] if c < len(g[r]) else "") for c in range(max(len(g[r]), 12))] for r in range(len(g))]

    def update(self, sid, rng, vals, raw=True):
        tab, a = rng.split("!")
        r, c = _a1(a)
        x = vals[0][0]
        if self.fail_write and self.fail_write(tab, r, c, x):
            raise vw.google.GoogleError("awaria")
        g = self.tabs[tab]
        while len(g) <= r:
            g.append([])
        while len(g[r]) <= c:
            g[r].append("")
        if not raw and isinstance(x, str) and x.startswith("="):
            self.fml[tab][(r, c)] = x
            g[r][c] = ""
        else:
            self.fml[tab].pop((r, c), None)
            g[r][c] = x

    def insert(self, sid, gid, idx0):
        tab = self._gid_tab[gid]
        self.ins.append((tab, idx0))
        self.tabs[tab].insert(idx0, [])
        self.fml[tab] = {((r + 1 if r >= idx0 else r), c): f for (r, c), f in self.fml[tab].items()}

    def gid(self, sid, tab):
        self._gid_tab = getattr(self, "_gid_tab", {})
        g = 100 + sorted(self.tabs).index(tab)
        self._gid_tab[g] = tab
        return g

    def copy(self, sid, gid, src, dst, c1, c2, paste="PASTE_FORMULA"):
        self.fmt.append((src, dst, paste))

    def folder(self, name, parent):
        self.folders.append(name)
        return f"{parent}/{name}"

    def upload(self, name, data, mime, parent):
        fid = f"FILE{len(self.files) + 1:08d}xyz"
        self.files.append({"id": fid, "name": name, "parent": parent, "mime": mime})
        return {"id": fid, "name": name}

    def trash(self, fid):
        self.trashed.append(fid)


RACH = [["Nieruchomość", "Kontrahent", "Data wystawienia", "Numer faktury", "Kwota", "Opłacone", "Plik"],
        ["kaszubska-25", "ENERGA", "2026-11-20", "E/11/1", 210.5, "OPŁACONE", ""],
        ["kaszubska-25", "ORLEN", "2026-10-03", "O/10/7", 99, "DO ZAPŁATY", ""]]
DOK = [["Obszar", "Dokument", "Ważne do", "Pozostało", "Plik"],
       ["osobiste", "Dowód osobisty", "2027-03-01", "", ""],
       ["samolot", "SEP(L) [ SP ]", "2027-05-31", "", ""]]
POD = [["Okres", "ZUS (PLN)", "PIT-28 (PLN)", "VAT (PLN)", "Status", "Plik"],
       ["2026-10", 1800, "", 900, "zapłacone", ""]]


@pytest.fixture
def fake(monkeypatch):
    f = Fake({"Rachunki": RACH, "Dokumenty": DOK, "Podatki": POD})
    f.fml["Rachunki"][(1, 6)] = '=HYPERLINK("https://drive.google.com/file/d/OLDFILE00001/view";"PDF")'
    f.fml["Dokumenty"][(2, 4)] = '=HYPERLINK("https://drive.google.com/file/d/OLDFILE00002/view";"PDF")'
    g = vw.google
    monkeypatch.setattr(g, "sheet_values", f.values)
    monkeypatch.setattr(g, "sheet_links", f.links)
    monkeypatch.setattr(g, "sheet_update", f.update)
    monkeypatch.setattr(g, "sheet_insert_row", f.insert)
    monkeypatch.setattr(g, "sheet_gid", f.gid)
    monkeypatch.setattr(g, "sheet_copy_formulas", f.copy)
    monkeypatch.setattr(g, "drive_folder", f.folder)
    monkeypatch.setattr(g, "drive_upload", f.upload)
    monkeypatch.setattr(g, "drive_trash", f.trash)
    monkeypatch.setattr(g, "refresh_sheet", lambda sid: None)
    return f


PDF = [{"name": "skan.PDF", "mime": "application/pdf", "data": b"%PDF-1.4"}]


def test_helpers_match_apps_script():
    assert vw.slug("Żółć Gęślą / ENERGA S.A.") == "zolc-gesla-energa-s-a"
    assert vw.doc_name_key("SEP(L) [ SP ]") == vw.doc_name_key("sep(l)") == "sepl"
    assert vw.parse_any_date("5.3.2027") == "2027-03-05" and vw.parse_any_date("31.02.2027") is None
    assert vw.parse_num("1 234,50 zł") == 1234.5 and vw.parse_num("1.234,5") == 1234.5
    assert vw.col_letter(1) == "A" and vw.col_letter(27) == "AA"


def test_plan_bill_insert_position_and_file_name(fake):
    p = vw.plan("Rachunki", {"nieruchomosc": "kaszubska-25", "kontrahent": "wodkan", "data": "15.11.2026",
                             "numer": "W 11/2026", "kwota": "120,40", "oplacone": "DO ZAPŁATY"}, PDF)
    assert p["errors"] == [] and p["action"] == "insert" and p["row"] == 3   # daty malejąco: między 20.11 a 03.10
    assert p["values"]["kontrahent"] == "WODKAN" and p["values"]["kwota"] == 120.4
    assert p["file_names"] == ["2026-11-15_rachunek_wodkan_w-11-2026.pdf"]
    assert p["folder"] == "dom/kaszubska-25/rachunki/2026" and p["preview"][-1] == "PDF"
    assert fake.files == [] and fake.ins == []   # plan niczego nie zapisuje


def test_plan_errors_and_duplicate(fake):
    p = vw.plan("Rachunki", {"nieruchomosc": "gdzies", "data": "jutro", "kwota": "x"})
    assert "Nieruchomość: wartość spoza listy" in p["errors"] and "Data wystawienia: nieprawidłowa data" in p["errors"]
    assert "Kwota do zapłaty (zł): to nie liczba" in p["errors"] and "Brak pola: Numer faktury" in p["errors"]
    d = vw.plan("Rachunki", {"nieruchomosc": "kaszubska-25", "kontrahent": "ENERGA", "data": "2026-11-20", "numer": "e/11/1",
                             "kwota": "210,5", "oplacone": "OPŁACONE"}, PDF)
    assert d["errors"] == ["Taki wpis już istnieje (wiersz 2, z plikiem)."]


def test_commit_bill_uploads_inserts_and_verifies(fake):
    r = vw.commit("Rachunki", {"nieruchomosc": "kaszubska-25", "kontrahent": "WODKAN", "data": "2026-11-15",
                               "numer": "W/11", "kwota": "120,40", "oplacone": "DO ZAPŁATY"}, PDF)
    assert r["ok"] and r["row"] == 3 and r["action"] == "insert"
    assert fake.folders == ["kaszubska-25", "rachunki", "2026"] and fake.files[0]["name"] == "2026-11-15_rachunek_wodkan_w-11.pdf"
    assert fake.ins == [("Rachunki", 2)] and fake.fmt == [(4, 3, "PASTE_FORMAT")]   # format z wiersza poniżej
    row = fake.tabs["Rachunki"][2]
    assert row[:6] == ["kaszubska-25", "WODKAN", "2026-11-15", "W/11", 120.4, "DO ZAPŁATY"]
    assert fake.fml["Rachunki"][(2, 6)] == '=HYPERLINK("https://drive.google.com/file/d/FILE00000001xyz/view";"PDF")'   # PL: średnik
    assert fake.trashed == []


def test_commit_failure_trashes_uploaded_file(fake):
    fake.fail_write = lambda tab, r, c, x: c == 4   # zapis kwoty się wywala
    with pytest.raises(vw.google.GoogleError):
        vw.commit("Rachunki", {"nieruchomosc": "inne", "kontrahent": "INNE", "data": "2026-12-01", "numer": "X1",
                               "kwota": "10", "oplacone": "DO ZAPŁATY"}, PDF)
    assert fake.trashed == ["FILE00000001xyz"]


def test_document_renewal_updates_row_and_rejects_older(fake):
    p = vw.plan("Dokumenty", {"obszar": "samolot", "nazwa": "SEP(L)", "wazneDo": "2028-05-31", "dataPliku": "2026-12-20"}, PDF)
    assert p["action"] == "update" and p["row"] == 3 and p["warnings"][0].startswith("Odnowienie: wiersz 3")
    r = vw.commit("Dokumenty", {"obszar": "samolot", "nazwa": "SEP(L)", "wazneDo": "2028-05-31", "dataPliku": "2026-12-20"}, PDF)
    assert r["row"] == 3 and fake.ins == [] and fake.tabs["Dokumenty"][2][2] == "2028-05-31"
    assert "FILE00000001xyz" in fake.fml["Dokumenty"][(2, 4)] and fake.files[0]["name"] == "2026-12-20_sep-l.pdf"
    old = vw.plan("Dokumenty", {"obszar": "samolot", "nazwa": "SEP(L)", "wazneDo": "2027-01-01"}, PDF)
    assert old["errors"] and "późniejszą ważność" in old["errors"][0]


def test_new_document_gets_days_formula_with_polish_fallback(fake):
    r = vw.commit("Dokumenty", {"obszar": "osobiste", "nazwa": "Paszport", "wazneDo": "2030-01-01", "dataPliku": "2026-12-20"}, PDF)
    assert r["row"] == 4   # rosnąco po „Ważne do”: na końcu
    assert fake.fml["Dokumenty"][(3, 3)] == "=C4-TODAY()"


def test_tax_fill_writes_only_empty_cells_without_file(fake):
    p = vw.plan("Podatki", {"okres": "2026-10", "zus": "1800", "pit": "350", "vat": "900"})
    assert p["action"] == "update" and p["fill"] == ["pit"] and p["skip_files"] and p["file_names"] == []
    r = vw.commit("Podatki", {"okres": "2026-10", "zus": "1800", "pit": "350", "vat": "900"})
    assert r["action"] == "update" and fake.files == [] and fake.tabs["Podatki"][1][:5] == ["2026-10", 1800, 350.0, 900, "zapłacone"]
    again = vw.plan("Podatki", {"okres": "2026-10", "pit": "350"})
    assert again["errors"] == ["Taki wpis już istnieje (wiersz 2)."]


def test_row_without_file_gets_the_file(fake):
    v = {"nieruchomosc": "kaszubska-25", "kontrahent": "ORLEN", "data": "2026-10-03", "numer": "O/10/7", "kwota": "99", "oplacone": "DO ZAPŁATY"}
    p = vw.plan("Rachunki", v, PDF)
    assert p["action"] == "update" and p["row"] == 3 and p["warnings"] == ["Wiersz 3 istnieje bez pliku — zostanie uzupełniony."]
    vw.commit("Rachunki", v, PDF)
    assert fake.files[0]["name"] == "2026-10-03_rachunek_orlen_o-10-7.pdf" and (2, 6) in fake.fml["Rachunki"]


def test_taxes_take_no_file(fake):
    p = vw.plan("Podatki", {"okres": "2026-12", "zus": "1800"}, PDF)
    assert "poczekalnię" in p["errors"][0] and p["folder"] == ""


POD_PROOF = [["Okres", "ZUS (PLN)", "PIT-28 (PLN)", "VAT (PLN)", "Status", "Plik ZUS", "Plik PIT", "Plik VAT"],
             ["2025-05", 2415.9, 2000, "", "zapłacone", "", "", ""],
             ["2026-11", 3283.33, 4601, 12924, "zapłacone", "", "", ""],
             ["2026-12", 3283.33, 4822, 13046.69, "", "", "", ""]]


def test_tax_proofs_plan_commit_and_auto_paid(fake):
    fake.tabs["Podatki"] = [list(r) for r in POD_PROOF]
    fake.fml["Podatki"] = {(2, 5): '=HYPERLINK("https://drive.google.com/file/d/PROOFZUS0001/view";"PDF")'}
    t = vw.read_table("Podatki")
    st = vw.proof_state(t.rows[1], t)
    assert st["required"] and st["missing"] == ["pit", "vat"] and not vw.proof_state(t.rows[0], t)["required"]
    assert [x["okres"] for x in vw.proof_missing(t, "2026-12")] == ["2026-11"]   # 2026-12 jeszcze niezapłacony
    p = vw.tax_proof_plan({"rodzaj": "PIT-28", "kwota": "4822", "data": "2027-01-19"})
    assert (p["errors"], p["okres"], p["rodzaj"], p["row"], p["file_name"], p["folder"], p["will_pay"]) == \
        ([], "2026-12", "pit", 4, "2026-12_przelew_pit.pdf", "firma/rozliczenia/2026", False)
    assert any("wyliczony z daty" in w for w in p["warnings"])
    assert any("różni się" in w for w in vw.tax_proof_plan({"okres": "2026-12", "rodzaj": "vat", "kwota": "13000"})["warnings"])
    assert "ma już potwierdzenie" in vw.tax_proof_plan({"okres": "2026-11", "rodzaj": "zus", "kwota": "1"})["errors"][0]
    assert "Brak okresu" in vw.tax_proof_plan({"okres": "2027-02", "rodzaj": "zus", "kwota": "1"})["errors"][0]
    assert "zus, pit albo vat" in vw.tax_proof_plan({"okres": "2026-12", "rodzaj": "cit", "kwota": "1"})["errors"][0]
    f = {"name": "potw.pdf", "mime": "application/pdf", "data": b"%PDF"}
    r = vw.tax_proof_commit({"okres": "2026-11", "rodzaj": "pit", "kwota": 4601}, f)
    assert r["row"] == 3 and not r["paid"] and fake.files[-1]["name"] == "2026-11_przelew_pit.pdf" and (2, 6) in fake.fml["Podatki"]
    r = vw.tax_proof_commit({"okres": "2026-11", "rodzaj": "vat", "kwota": 12924}, f)
    assert (2, 7) in fake.fml["Podatki"] and fake.tabs["Podatki"][2][4] == "zapłacone"
    for k in ("zus", "pit"):
        vw.tax_proof_commit({"okres": "2026-12", "rodzaj": k, "kwota": 1}, f)
    assert fake.tabs["Podatki"][3][4] == ""
    r = vw.tax_proof_commit({"okres": "2026-12", "rodzaj": "vat", "kwota": 13046.69}, f)
    assert r["paid"] and fake.tabs["Podatki"][3][4] == "zapłacone"
    n = len(fake.files)
    with pytest.raises(vw.VaultError, match="ma już potwierdzenie"):
        vw.tax_proof_commit({"okres": "2026-12", "rodzaj": "vat", "kwota": 1}, f)
    assert len(fake.files) == n


def test_tax_proof_failed_verification_trashes_file(fake):
    fake.tabs["Podatki"] = [list(r) for r in POD_PROOF]
    fake.fml["Podatki"] = {}
    fake.fail_write = lambda tab, r, c, x: tab == "Podatki" and c == 6 and str(x).startswith("=")
    with pytest.raises(Exception):
        vw.tax_proof_commit({"okres": "2026-12", "rodzaj": "pit", "kwota": 4822}, {"name": "a.pdf", "mime": "application/pdf", "data": b"x"})
    assert fake.trashed == [fake.files[-1]["id"]]


def test_month_is_written_as_text_and_select_case_insensitive(fake):
    r = vw.commit("Podatki", {"okres": "2026-11", "zus": "1 900,00", "status": "Do Zapłaty"})
    assert r["row"] == 3 and fake.tabs["Podatki"][2][:5] == ["2026-11", 1900.0, "", "", "do zapłaty"]


def test_form_lists_fields_and_suggestions(fake):
    f = vw.form("Dokumenty")
    keys = [x["key"] for x in f["fields"]]
    assert "pozostalo" not in keys and keys[-1] == "dataPliku"
    assert next(x for x in f["fields"] if x["key"] == "obszar")["suggestions"] == ["osobiste", "samolot"]


def test_web_form_plan_and_commit(fake, logged_in):
    r = logged_in.get("/dodaj?tab=Dokumenty")
    assert r.status_code == 200 and 'name="nazwa"' in r.text and 'name="_files"' in r.text and "＋ Dodaj" in r.text
    data = {"_tab": "Rachunki", "nieruchomosc": "wielkokacka", "kontrahent": "ORLEN", "data": "2026-12-01", "numer": "O/12/1",
            "kwota": "55,10", "oplacone": "DO ZAPŁATY"}
    up = {"_files": ("fv.pdf", b"%PDF-1.4", "application/pdf")}
    p = logged_in.post("/dodaj/plan", data=data, files=up).json()
    assert p["errors"] == [] and p["row"] == 2 and p["file_names"] == ["2026-12-01_rachunek_orlen_o-12-1.pdf"] and fake.files == []
    c = logged_in.post("/dodaj/commit", data=data, files=up).json()
    assert c["ok"] and c["row"] == 2 and fake.files[0]["parent"].endswith("/wielkokacka/rachunki/2026")
    again = logged_in.post("/dodaj/commit", data=data, files=up).json()
    assert again["ok"] is False and "już istnieje" in again["error"]
