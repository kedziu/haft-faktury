"""Poczekalnia (00-inbox w folderze vault na Dysku): wpisy od agentów (Grok, Gemini) czekające na zatwierdzenie.

To ta sama skrzynka, którą obsługuje aplikacja vault (Apps Script, `src/Poczekalnia.gs`). Zestaw = `<baza>.json` (+ załączniki
z pola `pliki`, domyślnie `<baza>.pdf`, + opcjonalna notatka `<baza>.md`). Nic nie trafia do arkusza bez zgody:
„Zatwierdź ✓” zapisuje wpis i przenosi zestaw do `00-inbox/przetworzone`, „Odrzuć” — do `00-inbox/odrzucone` (nic się nie kasuje).

Kontener zatwierdza (jak `pczApproveApi` w Apps Script):
- To-Do i To-Buy (zapis jak `todoAddApi`: pierwszy wiersz bez treści, priorytet w „compleated”, „#” tylko gdy pusty),
- typy z plikiem (rachunek, umowa, auto, faktura-firmowa, zdrowie, dokument, crs, ubezpieczenie) i podatki (same kwoty)
  przez silnik „＋ Dodaj” (`vault_write`: plan → upload → wiersz → weryfikacja); notatka `<baza>.md` trafia obok zapisanego PDF,
- przelew: PDF potwierdzenia przelewu ZUS/PIT/VAT → kolumna „Plik ZUS/PIT/VAT” w Podatkach (`vault_write.tax_proof_commit`),
- licznik (`liczniki.add`),
- trening: zakładka Treningi, tylko puste komórki (`trening_write`); kolumnę dla nowego ćwiczenia wybiera się na karcie.
- plan-treningu: bez zatwierdzania, wykonuje się go w Osobiste › Zdrowie › Treningi (`plan_treningu`).
- lot: formularz „＋ Dodaj → ✈ Lot” z wartościami od agenta (braki do uzupełnienia), zapis przez `flight_write`.
Faktury wystawione nadal zatwierdza się w aplikacji vault; odrzucić można każdy zestaw.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from datetime import datetime, timezone

from . import google
from .dom import SHEET_ID as DOM_ID

VAULT_ROOT = "1AUJwfruiF41I4yg2E_TvsnkFU38HsVVR"   # folder „vault” (VN.ROOT w Apps Script)
FOLDER, DONE, REJECTED = "00-inbox", "przetworzone", "odrzucone"
FOLDER_MIME = "application/vnd.google-apps.folder"

# typy jak w PCZ.TYPES (Apps Script); kind todo = zatwierdzane tutaj
LISTS = {"to-do": ("To-Do", "task", "To-Do"), "to-buy": ("To-Buy", "item", "To-Buy")}
LABELS = {"rachunek": "Rachunek", "umowa": "Umowa / polisa", "auto": "Auto", "faktura-wystawiona": "Faktura wystawiona",
          "faktura-firmowa": "Faktura kosztowa firmy", "podatki": "Podatki", "przelew": "Potwierdzenie przelewu",
          "licznik": "Licznik", "trening": "Trening", "plan-treningu": "Plan treningu", "zdrowie": "Zdrowie",
          "dokument": "Dokument", "crs": "CRS", "ubezpieczenie": "Ubezpieczenie", "lot": "Lot",
          "to-do": "To-Do", "to-buy": "To-Buy", "sp-aox": "SP-AOX", "certyfikat": "Dokument", "uprawnienie": "Dokument",
          "licencja": "Dokument"}
ALIASES = {"liczniki": "licznik", "odczyt": "licznik", "zuzycie": "licznik", "flight": "lot", "loty": "lot", "todo": "to-do",
           "tobuy": "to-buy", "faktura-kosztowa": "rachunek", "rachunki": "rachunek", "polisa": "umowa", "umowy": "umowa",
           "podatek": "podatki", "faktura-kosztowa-firma": "faktura-firmowa", "faktura-firmy": "faktura-firmowa",
           "przelewy": "przelew", "potwierdzenie": "przelew", "potwierdzenie-przelewu": "przelew",
           "treningi": "trening", "silownia": "trening", "siłownia": "trening",
           "plan": "plan-treningu", "plan-treningowy": "plan-treningu"}
WITH_FILES = {"rachunek", "umowa", "auto", "faktura-wystawiona", "faktura-firmowa", "przelew", "zdrowie", "dokument", "crs",
              "ubezpieczenie", "sp-aox", "certyfikat", "uprawnienie", "licencja"}
# typy zapisywane przez silnik „＋ Dodaj”: typ → (zakładka, pola JSON, wymagane) — jak PCZ.TYPES (kind tab) w Apps Script
TAB_TYPES = {
    "rachunek": ("Rachunki", ("nieruchomosc", "kontrahent", "odbiorca", "data", "numer", "kwota", "oplacone"), ("kontrahent", "data", "numer", "kwota")),
    "umowa": ("Umowy i polisy", ("obiekt", "dokument", "wazneDo", "dataPliku"), ("obiekt", "dokument", "wazneDo")),
    "auto": ("Auto", ("dokument", "wazneDo", "dataPliku"), ("dokument", "wazneDo")),
    "faktura-firmowa": ("Faktury kosztowe", ("okres", "kontrahent", "waluta", "kwota", "vat", "numer", "dataWyst", "oplacone"),
                        ("okres", "kontrahent", "waluta", "kwota", "numer", "dataWyst")),
    "podatki": ("Podatki", ("okres", "zus", "pit", "vat", "status"), ("okres",)),
    "zdrowie": ("Zdrowie", ("data", "kategoria", "badanie"), ("data", "kategoria", "badanie")),
    "dokument": ("Dokumenty", ("obszar", "nazwa", "wazneDo", "dataPliku"), ("nazwa", "wazneDo")),
    "crs": ("CRS", ("data", "numer", "zakres"), ("data", "numer")),
    "ubezpieczenie": ("Ubezpieczenie", ("numer", "wazneDo", "dataPliku"), ("numer", "wazneDo")),
}
PRZELEW_KEYS = ("okres", "rodzaj", "kwota", "data")
LICZNIK_KEYS = ("medium", "obiekt", "od", "do", "zuzycie", "jednostka", "oddane", "magazynPo", "faktura", "uwagi")
AS_ONLY = {"faktura-wystawiona": "Fakturę wystawioną zatwierdzasz w aplikacji vault."}
MIME = {"pdf": "application/pdf", "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png"}
WAIT_MIN = 5          # JSON z brakującym załącznikiem czeka tyle minut na plik, potem jest błędem
NOTE_MAX = 400
PRIOS = ("low", "normal", "high")
DONE_HEADERS = ("compleated", "completed", "done", "zrobione")
MAX_TEXT, MAX_DETAILS = 200, 500


@dataclass
class Item:
    id: str
    base: str
    typ: str = ""
    label: str = ""
    title: str = ""
    meta: str = ""
    prio: str = ""
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    here: bool = False   # zatwierdzane w kontenerze
    row: int | None = None
    note: str = ""
    file_names: list = field(default_factory=list)
    amount: str = ""
    trening: dict | None = None   # plan treningu (trening_write.plan): co trafi do której kolumny
    plan: bool = False   # plan treningu: otwiera się w Zdrowie › Treningi (plan_treningu)
    lot: bool = False   # lot: zatwierdzenie w formularzu Dodaj → ✈ Lot


# --- czyste (testowalne) -------------------------------------------------------------------------

def base_name(name: str) -> str:
    return re.sub(r"\.[^./]+$", "", name or "")


def parse(text: str) -> tuple[dict | None, list[str]]:
    """Tekst JSON → (obiekt, błędy). Toleruje BOM i otoczkę ```json (jak pczParse_)."""
    s = (text or "").lstrip("\ufeff").strip()
    m = re.match(r"^```(?:json)?\s*([\s\S]*?)\s*```$", s, re.I)
    if m:
        s = m.group(1)
    try:
        doc = json.loads(s)
    except ValueError as e:
        return None, [f"JSON nie daje się odczytać: {str(e)[:120]}"]
    if not isinstance(doc, dict):
        return None, ["JSON musi być obiektem {…}"]
    return doc, []


def type_key(typ) -> str:
    k = str(typ or "").strip().lower().replace("_", "-")
    return k if k in LABELS else ALIASES.get(k, k)


def legacy(doc: dict) -> dict:
    """Dawne typy (jak pczLegacy_): certyfikat/uprawnienie/licencja → dokument z obszarem, sp-aox → crs / ubezpieczenie."""
    k = _s(doc.get("typ")).lower().replace("_", "-")
    if re.match(r"^(certyfikat|certyfikaty|uprawnienie|uprawnienia|licencja|licencje)$", k):
        d, cert = dict(doc), k.startswith("certyfik")
        d["typ"] = "dokument"
        d.setdefault("obszar", "firma" if cert else "samolot")
        if not d.get("nazwa"):
            d["nazwa"] = d.get("certyfikat", "") if cert else (d.get("uprawnienie") or d.get("licencja") or "")
        if not d.get("dataPliku") and d.get("wystawione"):
            d["dataPliku"] = d["wystawione"]
        return d
    if k not in ("sp-aox", "spaox"):
        return doc
    d = dict(doc)
    crs = "crs" in _s(d.get("dokument")).lower()
    d["typ"] = "crs" if crs else "ubezpieczenie"
    if crs and d.get("opis") and not d.get("zakres"):
        d["zakres"] = d["opis"]
    return d


def _prop_from_recipient(odbiorca: str) -> str:
    n = _norm(odbiorca)
    return "kaszubska-25" if "kaszubsk" in n else "wielkokacka" if "wielkokack" in n else "inne"


def validate(doc: dict, base: str) -> tuple[str, dict, list[str], list[str]]:
    """(typ, wartości, nazwy załączników, błędy) dla typów zapisywanych tutaj poza listami (jak pczValidate_)."""
    from . import trening_write, vault_write
    typ = type_key(doc.get("typ"))
    errors: list[str] = []
    if typ == "trening":
        v, errors = trening_write.clean(doc)
        return typ, v, [], errors
    if typ == "licznik":
        return typ, {k: _s(doc.get(k)) for k in LICZNIK_KEYS}, [], errors
    if typ == "przelew":
        v = {k: _s(doc.get(k)) for k in PRZELEW_KEYS}
        k = vault_write.proof_kind(v["rodzaj"])
        if not v["rodzaj"]:
            errors.append("Brak pola „rodzaj”")
        elif not k:
            errors.append("„rodzaj” musi być zus, pit albo vat")
        v["rodzaj"] = k or v["rodzaj"]
        if not v["kwota"]:
            errors.append("Brak pola „kwota”")
        elif not isinstance(doc.get("kwota"), (int, float)) and not re.match(r"^\d+([.,]\d{1,2})?$", v["kwota"]):
            errors.append("„kwota” musi być liczbą (np. 3283.33), bez waluty i spacji")
        if not v["okres"] and not v["data"]:
            errors.append("Podaj „okres” (RRRR-MM, za który miesiąc) albo „data” przelewu")
        if v["okres"] and not vault_write.PERIOD_RE.match(v["okres"]):
            errors.append("„okres” musi mieć format RRRR-MM")
        if v["data"] and not re.match(r"^\d{4}-\d{2}-\d{2}$", v["data"]):
            errors.append("„data” musi mieć format RRRR-MM-DD")
        return typ, v, *_attachments(doc, base, typ, errors)
    tab, keys, req = TAB_TYPES[typ]
    v = {k: _s(doc.get(k)) for k in keys}
    t = vault_write.TABS[tab]
    if typ == "dokument":
        v["obszar"] = v["obszar"].lower()
    if typ == "ubezpieczenie" and not v["dataPliku"] and doc.get("data"):
        v["dataPliku"] = _s(doc.get("data"))
    for k in keys:   # select bez względu na wielkość liter
        f = t.field(k)
        if f and f.type == "select" and v[k]:
            v[k] = next((o for o in f.options if _norm(o) == _norm(v[k])), v[k])
    errors += [f"Brak pola „{k}”" for k in req if not v[k]]
    if typ == "rachunek":
        kw = doc.get("kwota")
        if kw is not None and not isinstance(kw, (int, float)) and not re.match(r"^-?\d+([.,]\d{1,2})?$", _s(kw)):
            errors.append("„kwota” musi być liczbą (np. 170.95), bez waluty i spacji")
        if isinstance(kw, (int, float)) and not kw > 0:
            errors.append("„kwota” musi być większa od zera")
        if doc.get("waluta") is not None and _s(doc.get("waluta")).upper() != "PLN":
            errors.append(f"Rachunki są w PLN — „waluta” = „{doc.get('waluta')}” nie jest obsługiwana")
        v["kontrahent"] = v["kontrahent"].upper()
        v["oplacone"] = v["oplacone"].upper() or "DO ZAPŁATY"
        if not v["nieruchomosc"] and v["odbiorca"]:
            v["nieruchomosc"] = _prop_from_recipient(v["odbiorca"])
    if typ == "faktura-firmowa":
        v["waluta"] = v["waluta"].upper()
        v["oplacone"] = v["oplacone"].upper() or "DO ZAPŁATY"
    return typ, v, *_attachments(doc, base, typ, errors)


def _attachments(doc: dict, base: str, typ: str, errors: list[str]) -> tuple[list[str], list[str]]:
    """(nazwy załączników, błędy): pole `pliki` albo `<baza>.pdf`; typy bez plików (np. podatki) — brak załączników."""
    if typ not in WITH_FILES:
        return [], errors
    p = doc.get("pliki")
    files: list[str] = []
    if p is not None and (not isinstance(p, list) or not p or any(not isinstance(x, str) or not x.strip() or re.search(r"[\\/]", x) for x in p)):
        errors.append("„pliki” musi być listą nazw plików, np. [\"baza.pdf\"]")
    else:
        files = [base + ".pdf"] if p is None else [x.strip() for x in p]
    if len(files) > 1 and typ != "zdrowie":
        errors.append("Ten typ przyjmuje jeden plik")
    errors += [f"Plik „{n}”: dozwolone .pdf, .jpg, .png" for n in files if _ext(n) not in MIME]
    return files, errors


def _ext(name: str) -> str:
    m = re.search(r"\.([^./]+)$", name or "")
    return m.group(1).lower() if m else ""


def _money(x, cur: str = "zł") -> str:
    try:
        return f"{float(str(x).replace(',', '.')):.2f}".replace(".", ",") + " " + (cur or "zł")
    except ValueError:
        return ""


def summary(typ: str, v: dict) -> tuple[str, str, str]:
    """(tytuł, opis, kwota) na kartę — jak pczSummary_."""
    j = lambda *a: " · ".join(x for x in a if x)  # noqa: E731
    cut = lambda x, n: (lambda t: t[:n] + "…" if len(t) > n else t)(" ".join(str(x or "").split()))  # noqa: E731
    g = lambda k: _s(v.get(k))  # noqa: E731
    if typ == "rachunek":
        return j(g("kontrahent"), g("nieruchomosc")), j(g("data"), g("numer")), _money(g("kwota")) if g("kwota") else ""
    if typ == "faktura-firmowa":
        return j(g("kontrahent"), g("okres")), j(g("dataWyst"), "FV " + g("numer") if g("numer") else ""), _money(g("kwota"), g("waluta")) if g("kwota") else ""
    if typ == "zdrowie":
        return g("badanie"), j(g("data"), g("kategoria")), ""
    if typ == "przelew":
        return ("Przelew " + {"zus": "ZUS", "pit": "PIT-28", "vat": "VAT"}.get(g("rodzaj"), g("rodzaj")) + (" za " + g("okres") if g("okres") else ""),
                "zapłacono " + g("data") if g("data") else "", _money(g("kwota")) if g("kwota") else "")
    if typ == "podatki":
        return "Podatki za " + g("okres"), j(*(f"{l} {g(k)}" for k, l in (("zus", "ZUS"), ("pit", "PIT-28"), ("vat", "VAT")) if g(k))), ""
    if typ == "crs":
        return j("CRS", g("numer")), j(g("data"), g("zakres")), ""
    if typ == "ubezpieczenie":
        return j("Polisa SP-AOX", g("numer")), "ważne do " + g("wazneDo") if g("wazneDo") else "", ""
    if typ in ("umowa", "auto", "dokument"):
        name = g("nazwa") if typ == "dokument" else g("dokument")
        return j(name, g("obiekt")), "ważne do " + g("wazneDo") if g("wazneDo") else "", ""
    if typ == "trening":
        return "Trening " + g("data"), "", ""
    if typ == "licznik":
        return (j(g("medium"), g("obiekt")), j(f"{g('od')} – {g('do')}" if g("od") and g("do") else "",
                (g("zuzycie") + " " + g("jednostka")).strip() if g("zuzycie") else "", g("faktura")), "")
    return g("text"), cut(g("details"), 120), ""


def note_text(text: str) -> str:
    """Notatka .md na kartę: `description` z frontmattera + treść bez frontmattera i pierwszego nagłówka (jak pczNote_)."""
    s = (text or "").lstrip("\ufeff").replace("\r", "").strip()
    desc = ""
    m = re.match(r"^---\n([\s\S]*?)\n---\s*(?:\n|$)", s)
    if m:
        d = re.search(r"^description:\s*(.+)$", m.group(1), re.M)
        if d:
            desc = d.group(1).strip().strip("\"'")
        s = s[m.end():].strip()
    s = re.sub(r"^#{1,6}\s+.*\n?", "", s).strip()
    s = "\n".join(x for x in (desc, s) if x)
    return s[:NOTE_MAX].strip() + "…" if len(s) > NOTE_MAX else s


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def todo_values(doc: dict) -> tuple[dict, list[str]]:
    """Pola To-Do / To-Buy po walidacji jak todoPlan_: treść (spacje scalone), szczegóły, priorytet."""
    text = " ".join(_s(doc.get("text")).split())
    details = _s(doc.get("details"))
    prio = _s(doc.get("prio")).lower() or "normal"
    errors = []
    if not text:
        errors.append("Brak pola „text”")
    if len(text) > MAX_TEXT:
        errors.append(f"Treść jest za długa (maks. {MAX_TEXT} znaków).")
    if len(details) > MAX_DETAILS:
        errors.append(f"Szczegóły są za długie (maks. {MAX_DETAILS} znaków).")
    if prio not in PRIOS:
        errors.append(f"Nieznany priorytet: {prio} (low, normal, high).")
    return {"text": text, "details": details, "prio": prio}, errors


def files_of(doc: dict, base: str, typ: str) -> list[str]:
    if typ not in WITH_FILES:
        return []
    p = doc.get("pliki")
    if isinstance(p, list) and p and all(isinstance(x, str) and x.strip() for x in p):
        return [x.strip() for x in p]
    return [base + ".pdf"]


def _norm(x) -> str:
    return " ".join(str(x or "").split()).lower()


def todo_layout(values: list[list], head_name: str) -> dict | None:
    """Układ listy z wartości zakładki (jak todoParse_): kolumny od 1, pierwszy wolny wiersz, aktywne pozycje."""
    head = [_norm(h) for h in (values[0] if values else [])]
    if head_name not in head:
        return None
    c = head.index(head_name)
    cell = lambda row, i: _s(row[i]) if 0 <= i < len(row) else ""  # noqa: E731
    has_num = c > 0 and head[c - 1] == "#"
    has_det = c + 1 < len(head) and head[c + 1] == "details"
    has_done = has_det and c + 2 < len(head) and head[c + 2] in DONE_HEADERS
    cols = {"num": c if has_num else 0, "text": c + 1, "det": c + 2 if has_det else 0, "done": c + 3 if has_done else 0}
    free, active = 0, []
    for r in range(1, len(values)):
        row = values[r] or []
        text, det = cell(row, c), cell(row, c + 1) if has_det else ""
        stat = cell(row, c + 2) if has_done else ""
        if text:
            if not stat or stat.lower() in ("low", "normal", "high", "niski", "wysoki", "normalny"):
                active.append(text)
        elif not free and not det:
            free = r + 1
    return {"cols": cols, "free": free or len(values) + 1, "active": active}


def _col(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


# --- Dysk -----------------------------------------------------------------------------------------

def inbox_id() -> str:
    return google.drive_folder(FOLDER, VAULT_ROOT)


def _files(folder: str) -> list[dict]:
    return [f for f in google.drive_children(folder) if f.get("mimeType") != FOLDER_MIME]


def scan() -> dict:
    """Lista zestawów w 00-inbox (bez podfolderów). Błąd jednego zestawu nie psuje reszty."""
    folder = inbox_id()
    files = _files(folder)
    names = {f["name"]: f for f in files}
    items = []
    for f in sorted((f for f in files if f["name"].lower().endswith(".json")), key=lambda f: f["name"]):
        try:
            it = _item(f, names)
            if it:
                items.append(it)
        except Exception as e:   # noqa: BLE001 — zestaw z błędem pokazujemy z „Odrzuć”
            items.append(Item(f["id"], base_name(f["name"]), title=base_name(f["name"]), errors=[str(e)]))
    lists_cache: dict = {}
    for it in items:
        if it.here and not it.errors and it.typ in LISTS:
            try:
                tab, head, _ = LISTS[it.typ]
                lay = lists_cache.get(tab) or lists_cache.setdefault(tab, todo_layout(google.sheet_values(DOM_ID, f"{tab}!A1:L2000"), head))
                if not lay:
                    it.errors.append(f"W zakładce „{tab}” nie ma tabeli (nagłówek „{head}”).")
                else:
                    it.row = lay["free"]
                    if any(_norm(a) == _norm(it.title) for a in lay["active"]):
                        it.warnings.append("Taka pozycja już jest na liście.")
            except Exception as e:   # noqa: BLE001
                it.warnings.append(f"Nie udało się sprawdzić listy: {e}")
    return {"url": f"https://drive.google.com/drive/folders/{folder}", "items": items}


def _item(f: dict, names: dict) -> Item:
    base = base_name(f["name"])
    it = Item(f["id"], base, title=base)
    doc, errs = parse(google.drive_text(f["id"], f.get("mimeType", "")))
    if errs:
        it.errors = errs
        return it
    doc = legacy(doc)
    typ = type_key(doc.get("typ"))
    it.typ, it.label = typ, LABELS.get(typ, "")
    if typ not in LABELS:
        it.errors = [f"Nieznany typ „{_s(doc.get('typ'))}”"]
        return it
    if typ in LISTS:
        v, errs = todo_values(doc)
        it.title, it.meta, it.prio, it.errors, it.here = v["text"] or base, v["details"], v["prio"], errs, True
        return it
    if typ == "lot":
        return _lot_item(it, doc, names)
    if typ == "plan-treningu":
        from . import plan_treningu
        v, it.errors = plan_treningu.clean(doc)
        it.plan, it.title, it.note = True, v["tytul"], v["uwagi"]
        it.meta = " · ".join(x for x in (v["data"], f"ćwiczenia: {len(v['cwiczenia'])}") if x)
        return it
    if typ in AS_ONLY:
        it.title = _s(doc.get("text") or doc.get("title") or doc.get("opis") or doc.get("dokument") or doc.get("kontrahent")) or base
        missing = [n for n in files_of(doc, base, typ) if n not in names]
        if missing:
            it.warnings.append("Brak pliku: " + ", ".join(missing))
        it.warnings.append(AS_ONLY[typ])
        return it
    from . import liczniki, trening_write, vault_write
    typ, v, files, errs = validate(doc, base)
    it.title, it.meta, it.amount = summary(typ, v)
    it.title = it.title or base
    it.here = True
    md = names.get(base + ".md")
    if md:
        try:
            it.note = note_text(google.drive_text(md["id"], md.get("mimeType", "")))
        except Exception:   # noqa: BLE001 — notatka jest tylko podglądem
            pass
    if doc.get("uwagi"):
        it.note = (_s(doc.get("uwagi")) + ("\n" + it.note if it.note else ""))[:NOTE_MAX * 2]
    if errs:
        it.errors = errs
        return it
    missing = [n for n in files if n not in names]
    if missing:
        if _age_min(f) < WAIT_MIN:
            return None   # załączniki jeszcze się wgrywają — nie pokazujemy
        it.errors = [f"Brak pliku „{n}” w poczekalni" for n in missing]
        return it
    if typ == "licznik":
        p = liczniki.plan(v, fresh=False)
        it.errors, it.warnings, it.row = p["errors"], p["warnings"], p["row"]
        return it
    if typ == "trening":
        p = it.trening = trening_write.plan(v, fresh=False)
        it.errors, it.warnings, it.row = p["errors"], p["warnings"], p["row"]
        return it
    if typ == "przelew":
        p = vault_write.tax_proof_plan(v, _ext(files[0]), fresh=False)
        it.errors, it.warnings, it.row = p["errors"], p["warnings"], p["row"]
        it.file_names = [p["file_name"]] if p["file_name"] else []
        if p["okres"]:
            it.title = summary(typ, {**v, "okres": p["okres"]})[0]
        return it
    p = vault_write.plan(TAB_TYPES[typ][0], v, [{"name": n, "mime": MIME[_ext(n)]} for n in files], fresh=False)
    it.errors, it.warnings, it.row, it.file_names = p["errors"], p["warnings"], p["row"], p["file_names"]
    return it


def _lot_item(it: Item, doc: dict, names: dict) -> Item:
    """Lot: na karcie podsumowanie i braki; zatwierdzenie w formularzu „＋ Dodaj → ✈ Lot” (uzupełnianie braków)."""
    from . import flight_write
    form = flight_write.from_inbox(doc)
    it.lot = True
    it.title = " · ".join(x for x in (form["date"], form["reg"], form["place"] + (f"→{form['place2']}" if form["place2"] and form["place2"] != form["place"] else "")) if x) or it.base
    it.meta = " · ".join(x for x in (f"{form['time']}–{form['time2']}" if form["time"] and form["time2"] else "", form["type"], form["func"],
                                    "JourneyBook" if form["journey"] else "") if x)
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", form["date"]):
        it.errors = ["„date” musi mieć format RRRR-MM-DD"]
        return it
    miss = flight_write.missing(form)
    if miss:
        it.warnings.append("Do uzupełnienia: " + ", ".join(miss))
    md = names.get(it.base + ".md")
    if md:
        try:
            it.note = note_text(google.drive_text(md["id"], md.get("mimeType", "")))
        except Exception:   # noqa: BLE001
            pass
    return it


def lot(item_id: str) -> dict:
    """Zestaw „lot” do formularza: wartości od agenta (z domyślnymi), braki, notatka."""
    from . import flight_write
    _, j, group = _set(item_id)
    doc, errs = parse(google.drive_text(j["id"], j.get("mimeType", "")))
    if errs:
        raise ValueError(errs[0])
    if type_key(doc.get("typ")) != "lot":
        raise ValueError("To nie jest zestaw „lot”.")
    form = flight_write.from_inbox(doc)
    md = next((f for f in group if f["name"].lower().endswith(".md")), None)
    note = ""
    if md:
        try:
            note = note_text(google.drive_text(md["id"], md.get("mimeType", "")))
        except Exception:   # noqa: BLE001
            pass
    return {"id": item_id, "base": base_name(j["name"]), "values": form, "missing": flight_write.missing(form), "note": note}


def approve_lot(item_id: str, values: dict) -> dict:
    """Lot z poczekalni zatwierdzony wartościami z formularza (po poprawkach): zapis, potem `przetworzone`.
    Błąd zapisu zostawia zestaw w poczekalni."""
    from . import flight_write
    folder, j, group = _set(item_id)
    doc, errs = parse(google.drive_text(j["id"], j.get("mimeType", "")))
    if errs or type_key((doc or {}).get("typ")) != "lot":
        raise ValueError("To nie jest zestaw „lot”.")
    res = flight_write.commit(values)
    _move(folder, DONE, group)
    return res


def _age_min(f: dict) -> float:
    try:
        t = datetime.fromisoformat(str(f.get("modifiedTime")).replace("Z", "+00:00"))
        return (datetime.now(timezone.utc) - t).total_seconds() / 60
    except ValueError:
        return 1e9


def _set(item_id: str) -> tuple[str, dict, list[dict]]:
    """(folder, plik JSON, cały zestaw: JSON + załączniki + notatka .md)."""
    folder = inbox_id()
    files = _files(folder)
    j = next((f for f in files if f["id"] == item_id and f["name"].lower().endswith(".json")), None)
    if not j:
        raise ValueError("Tego zestawu już nie ma w poczekalni (może został już obsłużony). Odśwież pulpit.")
    base = base_name(j["name"])
    names = {f["name"]: f for f in files}
    group = [j]
    try:
        doc, _ = parse(google.drive_text(j["id"], j.get("mimeType", "")))
        doc = legacy(doc or {})
        typ = type_key(doc.get("typ"))
        extra = validate(doc, base)[2] if typ in TAB_TYPES or typ == "przelew" else files_of(doc, base, typ)
    except Exception:   # noqa: BLE001
        extra = [base + ".pdf"]
    for n in extra + [base + ".md"]:
        if n in names and names[n] not in group:
            group.append(names[n])
    return folder, j, group


def _move(folder: str, sub: str, group: list[dict]) -> None:
    dest = google.drive_folder(sub, folder)
    for f in group:
        google.drive_move(f["id"], dest, folder)


def approve(item_id: str, choices: list[str] | None = None) -> dict:
    """Zapis zestawu, potem `przetworzone`. choices = kolumny wybrane na karcie treningu (wg kolejności ćwiczeń)."""
    folder, j, group = _set(item_id)
    doc, errs = parse(google.drive_text(j["id"], j.get("mimeType", "")))
    if errs:
        raise ValueError(errs[0])
    doc = legacy(doc)
    typ = type_key(doc.get("typ"))
    if typ in LISTS:
        v, errs = todo_values(doc)
        if errs:
            raise ValueError(errs[0])
        res = add_to_list(typ, v)
    elif typ == "lot":
        raise ValueError("Lot zatwierdzasz w „＋ Dodaj → ✈ Lot” (tam można uzupełnić braki).")
    elif typ == "plan-treningu":
        raise ValueError("Plan treningu wykonujesz w Osobiste › Zdrowie › Treningi.")
    elif typ in TAB_TYPES or typ in ("licznik", "przelew", "trening"):
        res = _approve_other(doc, j, group, choices)
    else:
        raise ValueError(AS_ONLY.get(typ) or f"Nieznany typ „{_s(doc.get('typ'))}”")
    _move(folder, DONE, group)
    return res


def _approve_other(doc: dict, j: dict, group: list[dict], choices: list[str] | None = None) -> dict:
    from . import liczniki, trening_write, vault_write
    base = base_name(j["name"])
    typ, v, files, errs = validate(doc, base)
    if errs:
        raise ValueError(errs[0])
    if typ == "licznik":
        return liczniki.add(v)
    if typ == "trening":
        return trening_write.commit(v, choices)
    by_name = {f["name"]: f for f in group}
    missing = [n for n in files if n not in by_name]
    if missing:
        raise ValueError(f"Brak pliku „{missing[0]}”")
    data = [{"name": n, "mime": MIME[_ext(n)], "data": google.drive_bytes(by_name[n]["id"])} for n in files]
    if typ == "przelew":
        res = vault_write.tax_proof_commit(v, data[0])   # plan powtarzany na świeżym stanie; drugie potwierdzenie → wyjątek
    else:
        res = vault_write.commit(TAB_TYPES[typ][0], v, data)   # plan powtarzany na świeżym stanie; duplikat → wyjątek
    md = by_name.get(base + ".md")
    if md and res.get("files") and res.get("folder_id"):
        try:   # notatka obok PDF w vault (ta sama nazwa bazowa); błąd tego kroku nie cofa zapisu
            name = base_name(res["files"][0]["name"]) + ".md"
            if not google.drive_list(name, res["folder_id"]):
                google.drive_upload(name, google.drive_text(md["id"], md.get("mimeType", "")).encode("utf-8"), "text/markdown", res["folder_id"])
                res["note"] = name
        except Exception:   # noqa: BLE001
            pass
    return res


def reject(item_id: str) -> None:
    folder, _, group = _set(item_id)
    _move(folder, REJECTED, group)


def add_to_list(typ: str, v: dict) -> dict:
    """Zapis jak todoAddApi: tekst, szczegóły i priorytet jako tekst (RAW, więc „=” nie robi formuły), „#” gdy pusty."""
    tab, head, label = LISTS[typ]
    with google.fresh():
        values = google.sheet_values(DOM_ID, f"{tab}!A1:L2000")
    lay = todo_layout(values, head)
    if not lay:
        raise ValueError(f"W zakładce „{tab}” nie ma tabeli (nagłówek „{head}”).")
    c, row = lay["cols"], lay["free"]
    if c["det"] == 0 and v["details"]:
        raise ValueError(f"Tabela „{label}” nie ma kolumny „details”.")
    google.sheet_update(DOM_ID, f"{tab}!{_col(c['text'])}{row}", [[v["text"]]])
    if c["det"] and v["details"]:
        google.sheet_update(DOM_ID, f"{tab}!{_col(c['det'])}{row}", [[v["details"]]])
    if c["done"]:
        google.sheet_update(DOM_ID, f"{tab}!{_col(c['done'])}{row}", [[v["prio"]]])
    if c["num"]:
        cur = values[row - 1] if row - 1 < len(values) else []
        if not _s(cur[c["num"] - 1] if c["num"] - 1 < len(cur) else ""):
            google.sheet_update(DOM_ID, f"{tab}!{_col(c['num'])}{row}", [[row - 1]])
    with google.fresh():
        back = google.sheet_values(DOM_ID, f"{tab}!A1:L2000")
    got = back[row - 1] if row - 1 < len(back) else []
    cell = lambda i: _s(got[i - 1]) if i and i - 1 < len(got) else ""  # noqa: E731
    if cell(c["text"]) != v["text"] or (c["det"] and v["details"] and cell(c["det"]) != v["details"]) or (c["done"] and cell(c["done"]).lower() != v["prio"]):
        raise ValueError(f"Weryfikacja nie powiodła się — wiersz {row} nie zawiera oczekiwanych danych.")
    from .osobiste import _cache
    _cache.pop((DOM_ID, tab), None)
    google.refresh_sheet(DOM_ID)
    return {"tab": tab, "row": row}
