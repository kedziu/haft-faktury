"""Dodaj z plikiem do vault — port `plan_` / `commitApi` z aplikacji Apps Script (google-vault, `src/Code.gs`).

Zakładki i kolumny jak w `TABS` aplikacji vault: kolumny szukane po nagłówkach, plik do folderu obszaru (podfoldery
zakładane w locie), link formułą HYPERLINK (separator `,`, a przy `#ERROR!` — `;`, bo arkusze mają polskie ustawienia).
Zapis zawsze: plan → zgoda → upload → wiersz → weryfikacja odczytem; przy błędzie wgrane pliki idą do kosza.
Odnowienie (Dokumenty, Umowy i polisy, Auto): ten sam dokument z nowym plikiem aktualizuje istniejący wiersz.
Uzupełnienie: ten sam wpis, a nowe dane wypełniają jego puste komórki — piszemy tylko je, pliku nie wgrywamy.
"""
from __future__ import annotations

import re
import threading
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import Callable

from . import google

# arkusze i foldery obszarów (vault na Drive) — jak `VN` w Code.gs
DOM = ("1VTjEkj5hRNc_rn6B7opvae1oYmdkMWiT3lz9AhhUrfM", "1kPyoC021pecq7jMB5gRIYkWBPPoYwAav")
OSOBISTE = ("13lAg_GuDJ1JihevnGfZyenWDGw8R6Z85zvI9UOEen-M", "1_JdTLluBWxHurOpHckMkMXUHYgPXVJ9U")
FIRMA = ("1Zie1KZGWrYctc_BXBGi_vrAxGLZ-hjm68ibRoDNKk4Y", "1bClM8Tde46oDjwWyftRwt1VLNcVEpGk4")
SAMOLOT = ("1OKJuov3A4SdlLQ3K-Q7VDmMZQZ7c9PrGfRg6I0sv96Q", "1ym5LESkpRbGT5gHsegAIXfJj1Yl3IZEm")
OBJECTS = ["kaszubska-25", "wielkokacka", "auto-berlingo", "inne"]
ZDROWIE_CAT = {"wyniki laboratoryjne": "badania-lab", "badania obrazowe": "obrazowe", "inne": "inne"}
FILE_MIME = re.compile(r"^(application/pdf|image/(jpeg|png))$")
_lock = threading.Lock()


class VaultError(Exception):
    pass


@dataclass
class F:
    key: str
    label: str
    header: tuple = ()
    type: str = "text"          # text | date | month | number | select | file | formula | proof (link do potwierdzenia przelewu)
    required: bool = False
    required_with_file: bool = False
    options: tuple = ()
    form_only: bool = False
    multiple: bool = False
    as_text: bool = False
    suggest: bool = False
    default: str = ""
    default_today: bool = False
    formula: Callable | None = None   # (wiersz, kolumny {klucz: litera}, separator) -> formuła
    proof: str = ""             # type proof: rodzaj przelewu (zus | pit | vat)
    optional: bool = False      # brak kolumny w arkuszu nie jest błędem


@dataclass
class Tab:
    name: str
    icon: str
    area: str
    sheet: tuple                # (id arkusza, id folderu obszaru)
    anchor: tuple
    sort: str
    sort_key: Callable
    fields: list
    folder: Callable            # v -> lista podfolderów w folderze obszaru
    file_name: Callable         # (v, ext, i, n) -> nazwa pliku
    dup_key: Callable
    renew_key: Callable | None = None
    root: Callable | None = None   # v -> (obszar, id folderu), gdy folder zależy od wartości, a nie od arkusza

    @property
    def sheet_fields(self) -> list:
        return [f for f in self.fields if not f.form_only]

    def field(self, key: str) -> F | None:
        return next((f for f in self.fields if f.key == key), None)


# ─────────────────────────── pomocnicze (jak w Code.gs) ───────────────────────────

def norm(x) -> str:
    return " ".join(str("" if x is None else x).lower().split())


def norm_header(x) -> str:
    return norm(re.sub(r"[:：]\s*$", "", str("" if x is None else x)))


_PL = str.maketrans("ąćęłńóśźż", "acelnoszz")


def slug(s) -> str:
    t = unicodedata.normalize("NFD", str(s or "").lower().translate(_PL))
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-") or "dokument"


def doc_name_key(x) -> str:
    """Nazwa dokumentu do dopasowania odnowień: bez dopisków w [ ] i znaków specjalnych („SEP(L) [ SP ]” = „SEP(L)”)."""
    return re.sub(r"[^a-z0-9ąćęłńóśźż]", "", re.sub(r"\[[^\]]*\]", "", str(x or "").lower()))


def sanitize_file_name(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|]+', "-", str(s))).strip()


def ext_of(name: str, mime: str = "") -> str:
    m = re.search(r"\.([a-z0-9]{2,5})$", str(name or ""), re.I)
    if m:
        e = m.group(1).lower()
        return "jpg" if e == "jpeg" else e
    return {"image/jpeg": "jpg", "image/png": "png"}.get(mime, "pdf")


def parse_any_date(s) -> str | None:
    """RRRR-MM-DD, DD-MM-RRRR, DD.MM.RRRR, DD/MM/RRRR → RRRR-MM-DD albo None."""
    s = str(s or "").strip()
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.match(r"^(\d{1,2})[-./](\d{1,2})[-./](\d{4})$", s)
        if not m:
            return None
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        return None


def parse_num(x):
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        return float(x)
    s = re.sub(r"[^\d,.\-]", "", str("" if x is None else x))
    if not s:
        return None
    s = s.replace(".", "").replace(",", ".", 1) if "," in s and "." in s else s.replace(",", ".", 1)
    try:
        return float(s)
    except ValueError:
        return None


def col_letter(n: int) -> str:
    """Numer kolumny 1-based → litera (1 → A)."""
    s = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


_LINK = re.compile(r'HYPERLINK\(\s*"([^"]+)"\s*[;,]\s*"([^"]*)"\s*\)', re.I)


def parse_links(formula) -> list[dict]:
    out = []
    for m in _LINK.finditer(str(formula or "")):
        fid = re.search(r"/d/([A-Za-z0-9_-]{10,})", m.group(1)) or re.search(r"[?&]id=([A-Za-z0-9_-]{10,})", m.group(1))
        out.append({"url": m.group(1), "label": m.group(2), "id": fid.group(1) if fid else ""})
    return out


def drive_url(fid: str) -> str:
    return f"https://drive.google.com/file/d/{fid}/view"


def _today() -> str:
    return date.today().isoformat()


def _days_formula(guard: bool):
    """„Pozostało” = Ważne do − dziś; guard: pusta, gdy brak daty (Auto, Ubezpieczenie)."""
    def f(row: int, cols: dict, sep: str) -> str:
        d = f"{cols['wazneDo']}{row}"
        return f'=IF({d}=""{sep}""{sep}{d}-TODAY())' if guard else f"={d}-TODAY()"
    return f


def _year(x) -> str:
    return str(x or "")[:4]


def _doc_folder(v: dict) -> tuple[str, str, list[str]]:
    """Folder dokumentu wg obszaru (jak docFolder_): (obszar, id folderu obszaru, podfoldery)."""
    o = norm(v.get("obszar"))
    if o == "firma":
        return "firma", FIRMA[1], ["certyfikaty"]
    if o == "samolot":
        return "samolot", SAMOLOT[1], ["uprawnienia"]
    return "osobiste", OSOBISTE[1], ["dokumenty"]


# ─────────────────────────── zakładki (jak TABS w Code.gs) ───────────────────────────

TABS: dict[str, Tab] = {t.name: t for t in [
    Tab("Dokumenty", "🪪", "Osobiste", OSOBISTE, ("dokument",), "asc", lambda v: v.get("wazneDo") or "", [
        F("obszar", "Obszar", ("obszar",), suggest=True),
        F("nazwa", "Dokument", ("dokument",), required=True),
        F("wazneDo", "Ważne do", ("ważne do",), "date", required=True),
        F("pozostalo", "Pozostało (dni)", ("pozostało",), "formula", formula=_days_formula(False)),
        F("plik", "Plik", ("plik",), "file"),
        F("dataPliku", "Data dokumentu (do nazwy pliku)", type="date", form_only=True, default_today=True),
    ], lambda v: _doc_folder(v)[2], lambda v, ext, i, n: f"{v.get('dataPliku') or _today()}_{slug(v['nazwa'])}{ext}",
        lambda v: f"{norm(v.get('nazwa'))}|{v.get('wazneDo') or ''}", lambda v: doc_name_key(v.get("nazwa")),
        root=lambda v: _doc_folder(v)[:2]),
    Tab("Zdrowie", "🩺", "Osobiste", OSOBISTE, ("data",), "asc", lambda v: v.get("data") or "", [
        F("data", "Data", ("data",), "date", required=True),
        F("kategoria", "Kategoria", ("kategoria",), "select", required=True, options=("badania-lab", "obrazowe", "inne")),
        F("badanie", "Badanie", ("badanie",), required=True),
        F("plik", "Plik(i)", ("plik",), "file", multiple=True),
    ], lambda v: ["zdrowie", v["kategoria"], _year(v["data"])],
        lambda v, ext, i, n: f"{v['data']}_{slug(v['kategoria'])}_{slug(v['badanie'])}{'_' + str(i + 1) if n > 1 else ''}{ext}",
        lambda v: f"{v.get('data') or ''}|{norm(v.get('badanie'))}"),
    Tab("Rachunki", "🧾", "Dom", DOM, ("nieruchomość",), "desc", lambda v: v.get("data") or "", [
        F("nieruchomosc", "Nieruchomość", ("nieruchomość",), "select", required=True, options=("kaszubska-25", "wielkokacka", "inne")),
        F("kontrahent", "Kontrahent", ("kontrahent",), "select", required=True, options=("ENERGA", "ORLEN", "WODKAN", "INNE")),
        F("data", "Data wystawienia", ("data wystawienia",), "date", required=True),
        F("numer", "Numer faktury", ("numer faktury",), required=True),
        F("kwota", "Kwota do zapłaty (zł)", ("kwota",), "number", required=True),
        F("oplacone", "Opłacone", ("opłacone",), "select", required=True, options=("DO ZAPŁATY", "OPŁACONE"), default="DO ZAPŁATY"),
        F("plik", "Plik", ("plik",), "file"),
    ], lambda v: [v["nieruchomosc"], "rachunki", _year(v["data"])],
        lambda v, ext, i, n: f"{v['data']}_rachunek_{slug(v['kontrahent'])}_{slug(v['numer'])}{ext}",
        lambda v: norm(v.get("numer"))),
    Tab("Umowy i polisy", "📄", "Dom", DOM, ("dokument",), "asc", lambda v: v.get("wazneDo") or "", [
        F("obiekt", "Obiekt", ("obiekt",), "select", required=True, options=tuple(OBJECTS)),
        F("dokument", "Dokument", ("dokument",), required=True),
        F("wazneDo", "Ważne do", ("ważne do",), "date", required=True),
        F("pozostalo", "Pozostało (dni)", ("pozostało",), "formula", formula=_days_formula(False)),
        F("plik", "Plik", ("plik",), "file"),
        F("dataPliku", "Data dokumentu (do nazwy pliku)", type="date", form_only=True),
    ], lambda v: [v["obiekt"], "umowy"],
        lambda v, ext, i, n: f"{v.get('dataPliku') or v.get('wazneDo') or _today()}_umowa_{slug(v['obiekt'])}_{slug(v['dokument'])}{ext}",
        lambda v: f"{norm(v.get('obiekt'))}|{norm(v.get('dokument'))}|{v.get('wazneDo') or ''}",
        lambda v: f"{norm(v.get('obiekt'))}|{doc_name_key(v.get('dokument'))}"),
    Tab("Auto", "🚗", "Dom", DOM, ("dokument",), "asc", lambda v: v.get("wazneDo") or "", [
        F("dokument", "Dokument", ("dokument",), required=True),
        F("wazneDo", "Ważne do", ("ważne do",), "date", required=True),
        F("pozostalo", "Pozostało (dni)", ("pozostało",), "formula", formula=_days_formula(True)),
        F("plik", "Plik", ("plik",), "file"),
        F("dataPliku", "Data dokumentu (do nazwy pliku)", type="date", form_only=True),
    ], lambda v: ["auto-berlingo"],
        lambda v, ext, i, n: f"{v.get('dataPliku') or v.get('wazneDo') or _today()}_auto-berlingo_{slug(v['dokument'])}{ext}",
        lambda v: f"{norm(v.get('dokument'))}|{v.get('wazneDo') or ''}", lambda v: doc_name_key(v.get("dokument"))),
    Tab("CRS", "🔧", "Samolot", SAMOLOT, ("data wystawienia",), "asc", lambda v: v.get("data") or "", [
        F("data", "Data wystawienia", ("data wystawienia",), "date", required=True),
        F("numer", "Numer", ("numer",), required=True),
        F("zakres", "Zakres", ("zakres",), suggest=True),
        F("plik", "Plik", ("plik",), "file"),
    ], lambda v: ["sp-aox", "crs"], lambda v, ext, i, n: f"{v['data']}_crs_sp-aox_{slug(v['numer'])}{ext}",
        lambda v: norm(v.get("numer"))),
    Tab("Ubezpieczenie", "🛡️", "Samolot", SAMOLOT, ("numer polisy",), "asc", lambda v: v.get("wazneDo") or "", [
        F("numer", "Numer polisy", ("numer polisy", "numer"), required=True),
        F("wazneDo", "Ważne do", ("ważne do",), "date", required=True),
        F("pozostalo", "Pozostało (dni)", ("pozostało",), "formula", formula=_days_formula(True)),
        F("plik", "Plik", ("plik",), "file"),
        F("dataPliku", "Data wystawienia polisy (do nazwy pliku)", type="date", form_only=True, default_today=True),
    ], lambda v: ["sp-aox", "ubezpieczenie"],
        lambda v, ext, i, n: f"{v.get('dataPliku') or _today()}_ubezpieczenie_sp-aox_{slug(v['numer'])}{ext}",
        lambda v: norm(v.get("numer"))),
    Tab("Podatki", "🏛️", "Firma", FIRMA, ("okres",), "asc", lambda v: v.get("okres") or "", [
        F("okres", "Okres (RRRR-MM)", ("okres",), "month", required=True),
        F("zus", "ZUS (PLN)", ("zus (pln)", "zus"), "number"),
        F("pit", "PIT-28 (PLN)", ("pit-28 (pln)", "pit-28", "podatek / pit-28 (pln)"), "number"),
        F("vat", "VAT (PLN)", ("vat (pln)", "vat"), "number"),
        F("status", "Status", ("status",), "select", options=("do zapłaty", "zapłacone"), default="do zapłaty"),
        # potwierdzenia przelewów (HYPERLINK do PDF w 02-firma/rozliczenia/RRRR) — zapis tylko przez tax_proof_commit
        F("plikZus", "Plik ZUS", ("plik zus",), "proof", proof="zus", optional=True),
        F("plikPit", "Plik PIT", ("plik pit", "plik pit-28"), "proof", proof="pit", optional=True),
        F("plikVat", "Plik VAT", ("plik vat",), "proof", proof="vat", optional=True),
    ], lambda v: [], lambda v, ext, i, n: f"{v['okres']}_podatki{ext}",
        lambda v: v.get("okres") or ""),
    Tab("Faktury kosztowe", "📑", "Firma", FIRMA, ("okres",), "desc", lambda v: v.get("okres") or "", [
        F("okres", "Okres (RRRR-MM)", ("okres",), "month", required=True),
        F("kontrahent", "Kontrahent", ("kontrahent",), required=True, suggest=True),
        F("waluta", "Waluta", ("waluta",), "select", required=True, options=("PLN", "EUR", "USD", "GBP"), default="PLN"),
        F("kwota", "Kwota (waluta oryg.)", ("kwota",), "number", required=True),
        F("vat", "VAT (PLN)", ("vat",), "number"),
        F("numer", "Numer faktury", ("numer",), required=True),
        F("oplacone", "Opłacone", ("opłacone",), "select", options=("DO ZAPŁATY", "OPŁACONE"), default="DO ZAPŁATY"),
        F("plik", "Plik", ("plik",), "file"),
        F("dataWyst", "Data wystawienia faktury (do nazwy pliku)", type="date", form_only=True, required_with_file=True),
    ], lambda v: ["faktury-kosztowe", _year(v.get("dataWyst") or v["okres"])],
        lambda v, ext, i, n: f"{v.get('dataWyst') or v['okres'] + '-01'}_fv-kosztowa_{slug(v['kontrahent'])}_{slug(v['numer'])}{ext}",
        lambda v: f"{norm(v.get('kontrahent'))}|{norm(v.get('numer'))}"),
]}

# Zakładki tylko do odczytu (przeglądy): nie ma ich w „＋ Dodaj”, bo faktury sprzedażowe wystawia i zapisuje kontener
# (gdrive_sync). Układ jak `TABS.Faktury` w Code.gs: data wystawienia jako tekst RRRR-MM-DD (stary nagłówek „Okres”).
READ_TABS = {t.name: t for t in [
    Tab("Faktury", "💶", "Firma", FIRMA, ("data wystawienia", "okres"), "desc", lambda v: v.get("dataWyst") or "", [
        F("dataWyst", "Data wystawienia", ("data wystawienia", "okres"), "date", required=True, as_text=True),
        F("kontrahent", "Kontrahent", ("kontrahent",), required=True),
        F("waluta", "Waluta", ("waluta",), "select", required=True, options=("EUR", "PLN", "USD", "GBP"), default="EUR"),
        F("przychod", "Przychód (waluta oryg.)", ("przychód (waluta oryg.)", "przychód"), "number", required=True),
        F("numer", "Numer faktury", ("numer",)),
        F("plik", "Plik", ("plik",), "file"),
    ], lambda v: ["faktury-wystawione", _year(v["dataWyst"])],
        lambda v, ext, i, n: f"{v['dataWyst']}_fv_{slug(v['kontrahent'])}_{slug(v.get('numer') or v['dataWyst'])}{ext}",
        lambda v: f"{v.get('dataWyst')}|{norm(v.get('kontrahent'))}|{norm(v.get('numer'))}"),
]}


# ─────────────────────────── odczyt tabeli ───────────────────────────

@dataclass
class Table:
    tab: Tab
    header_row: int                 # 1-based
    cols: dict                      # klucz → numer kolumny 1-based
    rows: list = field(default_factory=list)   # [{"row", "v", "links", "display"}]

    @property
    def letters(self) -> dict:
        return {k: col_letter(c) for k, c in self.cols.items()}

    @property
    def fields(self) -> list:
        """Pola zakładki, których kolumny są w arkuszu (opcjonalne bez kolumny pomijamy)."""
        return [f for f in self.tab.sheet_fields if f.key in self.cols]

    @property
    def columns(self) -> list[str]:
        return [f.label for f in sorted(self.fields, key=lambda f: self.cols[f.key])]


def _cell(g: list, r: int, c: int):
    return g[r][c] if r < len(g) and c < len(g[r]) else ""


def _norm_value(f: F, raw, disp: str):
    if f.type == "date":
        return parse_any_date(disp) or str(disp or "").strip()
    if f.type == "month":
        return str(disp or "").strip()[:7] if re.match(r"^\d{4}-\d{2}", str(disp or "").strip()) else str(disp or "").strip()
    if f.type == "number":
        n = parse_num(raw)
        return "" if n is None else n
    return str(disp if f.type in ("file", "formula", "proof") else raw if raw is not None else "").strip()


def read_table(name: str, fresh: bool = True) -> Table:
    t = TABS.get(name) or READ_TABS.get(name)
    if not t:
        raise VaultError(f"Nieznana zakładka: {name}")
    sid, rng = t.sheet[0], f"{name}!A1:Z3000"
    with google.fresh(fresh):
        disp = google.sheet_values(sid, rng)
        raw = google.sheet_values(sid, rng, formatted=False)
        fml = google.sheet_links(sid, rng)
    head = next((r for r in range(min(len(disp), 60)) if any(norm_header(_cell(disp, r, c)) in t.anchor for c in range(3))), -1)
    if head < 0:
        raise VaultError(f"Nie znaleziono nagłówka tabeli ({t.anchor[0]}) w zakładce {name}")
    hdr = [norm_header(x) for x in disp[head]]
    cols = {}
    for f in t.sheet_fields:
        idx = next((hdr.index(h) for h in f.header if h in hdr), -1)
        if idx < 0:
            idx = next((i for i, x in enumerate(hdr) if any(x.startswith(h) for h in f.header)), -1)
        if idx < 0 and f.optional:
            continue
        if idx < 0:
            raise VaultError(f"Brak kolumny „{f.header[0]}” w zakładce {name}")
        cols[f.key] = idx + 1
    tbl = Table(t, head + 1, cols)
    present = tbl.fields
    order = sorted(present, key=lambda f: cols[f.key])
    for r in range(head + 1, len(disp)):
        if not any(str(_cell(disp, r, cols[f.key] - 1)).strip() for f in present if f.type != "formula"):
            break
        v = {f.key: _norm_value(f, _cell(raw, r, cols[f.key] - 1), _cell(disp, r, cols[f.key] - 1)) for f in present}
        proofs = {f.proof: parse_links(_cell(fml, r, cols[f.key] - 1)) for f in present if f.type == "proof"}
        links = parse_links(_cell(fml, r, cols["plik"] - 1)) if "plik" in cols else [l for k in proofs for l in proofs[k]]
        tbl.rows.append({"row": r + 1, "v": v, "links": links, "proofs": proofs,
                         "display": [str(_cell(disp, r, cols[f.key] - 1)) for f in order]})
    return tbl


# ─────────────────────────── plan ───────────────────────────

def _fill_keys(t: Tab, dup: dict, v: dict) -> list[str]:
    empty = lambda x: x == "" or x is None  # noqa: E731
    return [f.key for f in t.fields if not f.form_only and f.type not in ("file", "formula", "proof")
            and not empty(v.get(f.key)) and empty(dup["v"].get(f.key))]


def _insert_position(t: Tab, rows: list, v: dict, header_row: int) -> int:
    k = t.sort_key(v)
    for r in rows:
        rk = t.sort_key(r["v"])
        if (rk < k) if t.sort == "desc" else (rk > k):
            return r["row"]
    return rows[-1]["row"] + 1 if rows else header_row + 1


def clean_values(t: Tab, values: dict, n_files: int, errors: list) -> dict:
    v = {}
    for f in t.fields:
        if f.type in ("formula", "file", "proof"):
            continue
        x = str(values.get(f.key) or "").strip()
        if t.name == "Zdrowie" and f.key == "kategoria" and norm(x) in ZDROWIE_CAT:
            x = ZDROWIE_CAT[norm(x)]
        if f.type == "date" and x:
            d = parse_any_date(x)
            if not d:
                errors.append(f"{f.label}: nieprawidłowa data")
            else:
                x = d
        if f.type == "month" and x and not re.match(r"^\d{4}-\d{2}$", x):
            errors.append(f"{f.label}: format RRRR-MM")
        if f.type == "number" and x != "":
            n = parse_num(x)
            if n is None:
                errors.append(f"{f.label}: to nie liczba")
            else:
                x = n
        if f.type == "select" and x and x not in f.options:
            hit = next((o for o in f.options if norm(o) == norm(x)), None)
            if hit:
                x = hit
            else:
                errors.append(f"{f.label}: wartość spoza listy")
        if f.key == "kontrahent" and t.name == "Rachunki":
            x = str(x).upper()
        if x == "" and (f.required or (f.required_with_file and n_files)):
            errors.append(f"Brak pola: {f.label}")
        v[f.key] = x
    return v


def plan(name: str, values: dict, files: list[dict] | None = None, fresh: bool = True) -> dict:
    """Walidacja i plan: akcja (insert / update), wiersz, folder, nazwy plików, podgląd. Nic nie zapisuje.
    files: [{"name", "mime", "data"?}]."""
    t = TABS.get(name)
    if not t:
        raise VaultError(f"Nieznana zakładka: {name}")
    files = files or []
    errors, warnings = [], []
    v = clean_values(t, values, len(files), errors)
    has_file = any(f.type == "file" for f in t.fields)
    if files and not has_file:
        errors.append("Podatki nie przyjmują pliku — potwierdzenia przelewów dodaje się przez poczekalnię (typ „przelew”)."
                      if name == "Podatki" else "Ta zakładka nie przyjmuje plików")
    elif not any(f.multiple for f in t.fields if f.type == "file") and len(files) > 1:
        errors.append("Ta zakładka przyjmuje jeden plik na wiersz")
    if any(not FILE_MIME.match(f.get("mime") or "") for f in files):
        warnings.append("Konwencja zakłada PDF lub JPG/PNG")
    tbl = read_table(name, fresh)
    action, row, fill, skip_files = "insert", None, [], False
    if not errors:
        k = t.dup_key(v)
        dup = next((r for r in tbl.rows if t.dup_key(r["v"]) == k), None)
        dup_links = dup["links"] if dup and has_file else []   # Podatki: linki to potwierdzenia przelewów, nie plik wiersza
        renewal = None
        if t.renew_key and files:
            nk = t.renew_key(v)
            same = sorted((r for r in tbl.rows if t.renew_key(r["v"]) == nk and r["links"]),
                          key=lambda r: str(r["v"].get("wazneDo") or ""), reverse=True)
            cur = dup or (same[0] if same else None)
            if cur and cur["links"]:
                old = str(cur["v"].get("wazneDo") or "")
                if old and v.get("wazneDo") and str(v["wazneDo"]) < old:
                    errors.append(f"Wiersz {cur['row']} ma późniejszą ważność ({old}) niż nowy dokument ({v['wazneDo']}).")
                else:
                    renewal = cur
        if renewal:
            action, row = "update", renewal["row"]
            warnings.append(f"Odnowienie: wiersz {row} — ważne do {renewal['v'].get('wazneDo') or '—'} → {v['wazneDo']}, "
                            "link do pliku zostanie zastąpiony (stary plik zostaje na Drive).")
        elif errors:
            pass
        elif dup and (dup_links or not files) and (fill := _fill_keys(t, dup, v)):
            action, row, skip_files = "update", dup["row"], True
            warnings.append(f"Uzupełnienie wiersza {row}: " + ", ".join(f"{t.field(x).label} = {v[x]}" for x in fill)
                            + (" (plik już jest w wierszu — nie wgrywam ponownie)." if files else "."))
        elif dup:
            if dup_links or not files:
                errors.append(f"Taki wpis już istnieje (wiersz {dup['row']}{', z plikiem' if dup_links else ''}).")
            else:
                action, row = "update", dup["row"]
                warnings.append(f"Wiersz {row} istnieje bez pliku — zostanie uzupełniony.")
        if action == "insert" and not errors:
            row = _insert_position(t, tbl.rows, v, tbl.header_row)
    fv = v
    if name == "Dokumenty" and action == "update" and not v.get("obszar"):   # odnowienie bez obszaru: obszar (i folder) z wiersza
        fv = {**v, "obszar": next((r["v"].get("obszar") for r in tbl.rows if r["row"] == row), "")}
    folder = [] if errors else t.folder(fv)
    area, root = t.root(fv) if t.root else (t.area.lower(), t.sheet[1])
    names = [] if errors or skip_files else [
        sanitize_file_name(t.file_name(v, "." + ext_of(f.get("name"), f.get("mime") or ""), i, len(files))) for i, f in enumerate(files)]
    neighbours = []
    if row:
        neighbours = [{"row": r["row"], "display": r["display"]} for r in tbl.rows
                      if abs(r["row"] - row) <= 1 or (action == "insert" and r["row"] == row - 1)]
    order = sorted(tbl.fields, key=lambda f: tbl.cols[f.key])
    n_up = 0 if skip_files else len(files)
    preview = ["(formuła)" if f.type == "formula" else (f"{n_up} pliki" if n_up > 1 else "PDF" if n_up else "") if f.type == "file"
               else "" if f.type == "proof" else ("" if v.get(f.key) in ("", None) else _show(v[f.key])) for f in order]
    return {"tab": name, "action": action, "row": row, "values": v, "fill": fill, "skip_files": skip_files,
            "errors": errors, "warnings": warnings, "folder": "/".join([area] + folder) if folder else "",
            "folder_root": root, "folder_parts": folder, "file_names": names, "columns": tbl.columns, "preview": preview, "neighbours": neighbours}


def _show(x) -> str:
    if isinstance(x, float):
        return (f"{x:.2f}".rstrip("0").rstrip(".") if x != int(x) else str(int(x))).replace(".", ",")
    return str(x)


# ─────────────────────────── zapis ───────────────────────────

def _bad(shown) -> bool:
    s = str(shown or "")
    return bool(re.match(r"^#(ERROR|NAME)", s, re.I)) or "parse error" in s.lower()


def _set_formula(sid: str, cell: str, build: Callable) -> None:
    """Formuła z separatorem `,`, a gdy arkusz (polskie ustawienia) pokaże #ERROR! — ta sama z `;`."""
    for sep in (",", ";"):
        google.sheet_update(sid, cell, [[build(sep)]], raw=False)
        with google.fresh():
            shown = google.sheet_values(sid, cell)
        if not _bad(shown[0][0] if shown and shown[0] else ""):
            return
    raise VaultError(f"Nie udało się wpisać formuły w {cell} (#ERROR!).")


def _write_row(t: Tab, tbl: Table, row: int, v: dict, links: list, is_update: bool) -> None:
    sid, L = t.sheet[0], tbl.letters
    for f in tbl.fields:
        if f.type == "proof":
            continue   # potwierdzenia przelewów pisze tylko tax_proof_commit
        cell = f"{t.name}!{L[f.key]}{row}"
        if f.type == "formula":
            if not is_update:
                _set_formula(sid, cell, lambda sep, f=f: f.formula(row, L, sep))
            continue
        if f.type == "file":
            if links:
                _set_formula(sid, cell, lambda sep: "=" + '&" | "&'.join(
                    f'HYPERLINK("{drive_url(l["id"])}"{sep}"{l["label"]}")' for l in links))
            continue
        if f.key not in v:
            continue
        x = v[f.key]
        if is_update and x in ("", None):
            continue   # nie kasujemy istniejących danych pustym polem
        if f.type == "date" and not f.as_text and x:
            google.sheet_update(sid, cell, [[x]], raw=False)   # RRRR-MM-DD → data w arkuszu
        else:
            google.sheet_update(sid, cell, [[x]], raw=True)    # tekst (też z „=”), liczba, okres RRRR-MM jako tekst


def _diff(t: Tab, got: dict, want: dict) -> list[str]:
    """Pola zapisane przez nas, które po odczycie różnią się od planu (etykiety)."""
    out = []
    for f in t.sheet_fields:
        if f.type in ("file", "formula", "proof") or want.get(f.key) in ("", None):
            continue
        a, b = got.get(f.key), want[f.key]
        same = (isinstance(a, float) and abs(a - float(b)) < 0.005) if f.type == "number" else norm(a) == norm(b)
        if not same:
            out.append(f.label)
    return out


def _folder_id(root: str, parts: list[str]) -> str:
    fid = root
    for p in parts:
        fid = google.drive_folder(p, fid)
    return fid


def commit(name: str, values: dict, files: list[dict] | None = None) -> dict:
    """Upload → wiersz (wstawiony albo uzupełniony) → weryfikacja odczytem. Przy błędzie wgrane pliki idą do kosza.
    files: [{"name", "mime", "data": bytes}]."""
    t = TABS.get(name)
    if not t:
        raise VaultError(f"Nieznana zakładka: {name}")
    files = files or []
    created: list[str] = []
    with _lock:
        try:
            p = plan(name, values, files)   # ponownie, na świeżym stanie arkusza
            if p["errors"]:
                raise VaultError("\n".join(p["errors"]))
            v, sid = p["values"], t.sheet[0]
            up = [] if p["skip_files"] else files
            links, folder = [], ""
            if up:
                folder = _folder_id(p["folder_root"], p["folder_parts"])
                for i, (f, fname) in enumerate(zip(up, p["file_names"])):
                    d = google.drive_upload(fname, f["data"], f.get("mime") or "application/octet-stream", folder)
                    created.append(d["id"])
                    e = ext_of(f.get("name"), f.get("mime") or "").upper()
                    links.append({"id": d["id"], "label": f"{e} {i + 1}" if len(up) > 1 else e})
            tbl = read_table(name)
            row = p["row"]
            if p["action"] == "insert":
                gid = google.sheet_gid(sid, name)
                google.sheet_insert_row(sid, gid, row - 1)
                below = any(r["row"] == row for r in tbl.rows)       # przesunął się na row+1
                above = any(r["row"] == row - 1 for r in tbl.rows)
                src = row + 1 if below else row - 1 if above else None
                if src:   # format z sąsiedniego wiersza danych (nie z nagłówka)
                    google.sheet_copy_formulas(sid, gid, src, row, 1, max(tbl.cols.values()), paste="PASTE_FORMAT")
            vw = {k: v[k] for k in p["fill"]} if p["fill"] else v
            _write_row(t, tbl, row, vw, links, p["action"] == "update")
            check = next((r for r in read_table(name).rows if r["row"] == row), None)
            if not check or t.dup_key(check["v"]) != t.dup_key(v) or _diff(t, check["v"], vw):
                bad = _diff(t, check["v"], vw) if check else []
                raise VaultError(f"Weryfikacja nie powiodła się — wiersz {row} nie zawiera oczekiwanych danych"
                                 + (f" ({', '.join(bad)})." if bad else "."))
            if links and len(check["links"]) != len(links):
                raise VaultError(f"Weryfikacja: link do pliku nie zapisał się poprawnie w wierszu {row}.")
        except Exception:
            for fid in created:
                try:
                    google.drive_trash(fid)
                except Exception:
                    pass
            raise
    _invalidate(sid, name)
    return {"ok": True, "tab": name, "row": row, "action": p["action"], "folder": p["folder"], "folder_id": folder,
            "files": [{"name": n, "url": drive_url(l["id"])} for n, l in zip(p["file_names"], links)],
            "sheet_url": f"https://docs.google.com/spreadsheets/d/{sid}/edit#gid={google.sheet_gid(sid, name)}&range=A{row}"}


def _invalidate(sid: str, name: str) -> None:
    try:
        from .osobiste import _cache
        _cache.pop((sid, name), None)
        google.refresh_sheet(sid)
    except Exception:
        pass


# ─────────────────────────── formularz ───────────────────────────

def form(name: str) -> dict:
    """Pola formularza Dodaj (bez formuł), z podpowiedziami z istniejących wierszy."""
    t = TABS[name]
    sugg = {}
    try:
        rows = read_table(name, fresh=False).rows
        for f in t.fields:
            if f.suggest:
                sugg[f.key] = sorted({str(r["v"].get(f.key)) for r in rows if r["v"].get(f.key)})
    except Exception:
        pass
    return {"name": name, "icon": t.icon, "area": t.area, "fields": [
        {"key": f.key, "label": f.label, "type": f.type, "required": f.required, "required_with_file": f.required_with_file,
         "options": list(f.options), "multiple": f.multiple, "form_only": f.form_only,
         "default": _today() if f.default_today else f.default, "suggestions": sugg.get(f.key, [])}
        for f in t.fields if f.type != "formula"]}


# ─────────────────────────── Podatki: potwierdzenia przelewów (jak taxProof* w Code.gs) ───────────────────────────
# Każdy przelew ZUS / PIT-28 / VAT ma PDF z banku: kolumny „Plik ZUS”, „Plik PIT”, „Plik VAT” w zakładce Podatki, pliki
# w 02-firma/rozliczenia/RRRR jako `RRRR-MM_przelew_{zus|pit|vat}.pdf`. Okres dostaje status „zapłacone”, gdy każda kwota
# > 0 ma swoje potwierdzenie. Od okresu PROOF_FROM brak PDF przy zapłaconej kwocie to ostrzeżenie. Pliki przychodzą przez
# poczekalnię (typ „przelew”).

PROOF_FROM = "2026-01"
PROOF_KINDS = ("zus", "pit", "vat")
PROOF_LABEL = {"zus": "ZUS", "pit": "PIT-28", "vat": "VAT"}
PERIOD_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def proof_key(kind: str) -> str:
    return "plik" + kind.capitalize()


def proof_kind(x) -> str:
    """Rodzaj przelewu z tekstu („ZUS”, „PIT-28”, „VAT-7”, „JPK”) → zus | pit | vat albo ''."""
    k = re.sub(r"[\s_]", "-", norm(x))
    return "zus" if k.startswith("zus") else "pit" if k.startswith("pit") else "vat" if k.startswith(("vat", "jpk")) else ""


def proof_period_from_date(d: str) -> str:
    """Okres, za który zapłacono przelewem z dnia `d`: miesiąc poprzedni."""
    m = re.match(r"^(\d{4})-(\d{2})", str(d or ""))
    if not m:
        return ""
    y, mo = int(m.group(1)), int(m.group(2)) - 1
    if mo < 1:
        y, mo = y - 1, 12
    return f"{y}-{mo:02d}"


def _num(x) -> float:
    return x if isinstance(x, float) else 0.0


def proof_state(r: dict, tbl: Table | None = None) -> dict:
    """Stan potwierdzeń wiersza Podatków: need, have, missing, complete, required."""
    okres, pr = str(r["v"].get("okres") or "")[:7], r.get("proofs") or {}
    need = [k for k in PROOF_KINDS if _num(r["v"].get(k)) > 0]
    have = [k for k in PROOF_KINDS if pr.get(k)]
    missing = [k for k in need if k not in have]
    cols = tbl is None or all(proof_key(k) in (getattr(tbl, "cols", None) or {}) for k in PROOF_KINDS)
    return {"need": need, "have": have, "missing": missing, "complete": bool(need) and not missing,
            "required": cols and bool(re.match(r"^\d{4}-\d{2}$", okres)) and okres >= PROOF_FROM}


def _paid(status) -> bool:
    return norm(status).startswith(("zapłac", "zaplac", "opłac", "oplac"))


def proof_missing(tbl: Table, ym: str) -> list[dict]:
    """Okresy od PROOF_FROM (nie późniejsze niż `ym`) oznaczone jako zapłacone, w których kwocie brakuje PDF przelewu."""
    out = []
    if not getattr(tbl, "cols", None):
        return out
    for r in tbl.rows:
        st, okres = proof_state(r, tbl), str(r["v"].get("okres") or "")[:7]
        if st["required"] and st["missing"] and okres <= ym and _paid(r["v"].get("status")):
            out.append({"okres": okres, "missing": st["missing"], "labels": [PROOF_LABEL[k] for k in st["missing"]]})
    return out


def _money_pl(x: float) -> str:
    return f"{x:,.2f}".replace(",", " ").replace(".", ",")


def tax_proof_plan(values: dict, ext: str = "pdf", fresh: bool = True) -> dict:
    """Plan dołączenia potwierdzenia: values = {okres?, rodzaj, kwota, data?}. Nic nie zapisuje."""
    errors, warnings = [], []
    rodzaj = proof_kind(values.get("rodzaj"))
    data = str(values.get("data") or "").strip()
    okres = str(values.get("okres") or "").strip()[:7]
    if not okres and data:
        okres = proof_period_from_date(data)
        if okres:
            warnings.append(f"Okres {okres} wyliczony z daty przelewu ({data}).")
    if not rodzaj:
        errors.append("„rodzaj” musi być zus, pit albo vat")
    if not PERIOD_RE.match(okres):
        errors.append("Okres musi mieć format RRRR-MM (albo podaj datę przelewu)")
    if data and not re.match(r"^\d{4}-\d{2}-\d{2}$", data):
        errors.append("„data” musi mieć format RRRR-MM-DD")
    kw = str("" if values.get("kwota") is None else values.get("kwota")).strip()
    kwota = parse_num(kw) if kw else None
    if kw and kwota is None:
        errors.append("„kwota” musi być liczbą (np. 3283.33)")
    out = {"errors": errors, "warnings": warnings, "row": None, "okres": okres, "rodzaj": rodzaj, "file_name": "",
           "folder_parts": [], "folder": "", "will_pay": False}
    if errors:
        return out
    tbl = read_table("Podatki", fresh)
    key = proof_key(rodzaj)
    if key not in tbl.cols:
        errors.append(f"Brak kolumny „{TABS['Podatki'].field(key).label}” w zakładce Podatki")
        return out
    r = next((x for x in tbl.rows if str(x["v"].get("okres"))[:7] == okres), None)
    if not r:
        errors.append(f"Brak okresu {okres} w zakładce Podatki — najpierw wpisz kwoty.")
        return out
    out["row"] = r["row"]
    if r["proofs"].get(rodzaj):
        errors.append(f"Okres {okres} ma już potwierdzenie przelewu {PROOF_LABEL[rodzaj]} (wiersz {r['row']}).")
        return out
    in_sheet = _num(r["v"].get(rodzaj))
    if not in_sheet:
        warnings.append(f"W arkuszu nie ma kwoty {PROOF_LABEL[rodzaj]} za {okres}.")
    elif kwota is None:
        warnings.append(f"Brak kwoty przelewu — nie da się porównać z arkuszem ({_money_pl(in_sheet)} zł).")
    elif abs(kwota - in_sheet) >= 0.005:
        warnings.append(f"Kwota przelewu {_money_pl(kwota)} zł różni się od kwoty {PROOF_LABEL[rodzaj]} w arkuszu ({_money_pl(in_sheet)} zł).")
    after = dict(r, proofs={**r["proofs"], rodzaj: [{"url": "new"}]})
    st = proof_state(after, tbl)
    out["will_pay"] = st["complete"] and not _paid(r["v"].get("status"))
    if out["will_pay"]:
        warnings.append(f"To ostatnie brakujące potwierdzenie — okres {okres} zostanie oznaczony jako „zapłacone”.")
    elif st["missing"]:
        warnings.append("Po zapisie zostanie brak potwierdzenia: " + ", ".join(PROOF_LABEL[k] for k in st["missing"]) + ".")
    out["folder_parts"] = ["rozliczenia", okres[:4]]
    out["folder"] = "firma/rozliczenia/" + okres[:4]
    out["file_name"] = f"{okres}_przelew_{rodzaj}.{(ext or 'pdf').lower()}"
    return out


def tax_proof_commit(values: dict, file: dict) -> dict:
    """Plan → upload PDF → HYPERLINK w kolumnie „Plik …” → weryfikacja odczytem → status „zapłacone”, gdy komplet.
    file = {"name", "mime", "data": bytes}. Przy błędzie plik idzie do kosza, a komórka linku jest czyszczona."""
    t = TABS["Podatki"]
    sid = t.sheet[0]
    created, cell = None, None
    with _lock:
        try:
            p = tax_proof_plan(values, ext_of(file.get("name"), file.get("mime") or ""))
            if p["errors"]:
                raise VaultError("\n".join(p["errors"]))
            if not file.get("data"):
                raise VaultError("Brak pliku potwierdzenia.")
            folder = _folder_id(t.sheet[1], p["folder_parts"])
            d = google.drive_upload(sanitize_file_name(p["file_name"]), file["data"], file.get("mime") or "application/pdf", folder)
            created = d["id"]
            tbl = read_table("Podatki")
            L = tbl.letters
            cell = f"Podatki!{L[proof_key(p['rodzaj'])]}{p['row']}"
            _set_formula(sid, cell, lambda sep: f'=HYPERLINK("{drive_url(created)}"{sep}"PDF")')
            back = next((r for r in read_table("Podatki").rows if r["row"] == p["row"]), None)
            if not back or str(back["v"].get("okres"))[:7] != p["okres"] or not any(
                    l["url"] == drive_url(created) for l in back["proofs"].get(p["rodzaj"], [])):
                raise VaultError(f"Weryfikacja nie powiodła się — link w wierszu {p['row']} zakładki Podatki.")
            paid = False
            if p["will_pay"]:
                google.sheet_update(sid, f"Podatki!{L['status']}{p['row']}", [["zapłacone"]], raw=True)
                back = next((r for r in read_table("Podatki").rows if r["row"] == p["row"]), None)
                paid = bool(back) and norm(back["v"].get("status")) == "zapłacone"
        except Exception:
            if created:
                try:
                    google.drive_trash(created)
                except Exception:
                    pass
                if cell:
                    try:
                        google.sheet_update(sid, cell, [[""]], raw=True)
                    except Exception:
                        pass
            raise
    _invalidate(sid, "Podatki")
    return {"ok": True, "tab": "Podatki", "row": p["row"], "okres": p["okres"], "rodzaj": p["rodzaj"], "paid": paid,
            "warnings": p["warnings"], "folder": p["folder"], "folder_id": folder,
            "files": [{"name": p["file_name"], "url": drive_url(created)}],
            "sheet_url": f"https://docs.google.com/spreadsheets/d/{sid}/edit#gid={google.sheet_gid(sid, 'Podatki')}&range=A{p['row']}"}
