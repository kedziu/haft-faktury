"""Poczekalnia (00-inbox w folderze vault na Dysku): wpisy od agentów (Grok, Gemini) czekające na zatwierdzenie.

To ta sama skrzynka, którą obsługuje aplikacja vault (Apps Script, `src/Poczekalnia.gs`). Zestaw = `<baza>.json` (+ załączniki
z pola `pliki`, domyślnie `<baza>.pdf`, + opcjonalna notatka `<baza>.md`). Nic nie trafia do arkusza bez zgody:
„Zatwierdź ✓” zapisuje wpis i przenosi zestaw do `00-inbox/przetworzone`, „Odrzuć” — do `00-inbox/odrzucone` (nic się nie kasuje).

Kontener zatwierdza To-Do i To-Buy (zapis jak `todoAddApi` w Apps Script: pierwszy wiersz bez treści, priorytet w kolumnie
„compleated”, „#” tylko gdy pusty, weryfikacja świeżym odczytem). Pozostałe typy (rachunki, faktury, dokumenty, loty, memo…)
pokazujemy z informacją, że zatwierdza się je w aplikacji vault; odrzucić można każdy.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from . import google
from .dom import SHEET_ID as DOM_ID

VAULT_ROOT = "1AUJwfruiF41I4yg2E_TvsnkFU38HsVVR"   # folder „vault” (VN.ROOT w Apps Script)
FOLDER, DONE, REJECTED = "00-inbox", "przetworzone", "odrzucone"
FOLDER_MIME = "application/vnd.google-apps.folder"

# typy jak w PCZ.TYPES (Apps Script); kind todo = zatwierdzane tutaj
LISTS = {"to-do": ("To-Do", "task", "To-Do"), "to-buy": ("To-Buy", "item", "To-Buy")}
LABELS = {"rachunek": "Rachunek", "umowa": "Umowa / polisa", "auto": "Auto", "faktura-wystawiona": "Faktura wystawiona",
          "faktura-firmowa": "Faktura kosztowa firmy", "podatki": "Podatki", "licznik": "Licznik", "zdrowie": "Zdrowie",
          "dokument": "Dokument", "crs": "CRS", "ubezpieczenie": "Ubezpieczenie", "lot": "Lot", "memo": "Memo",
          "to-do": "To-Do", "to-buy": "To-Buy", "sp-aox": "SP-AOX", "certyfikat": "Dokument", "uprawnienie": "Dokument",
          "licencja": "Dokument"}
ALIASES = {"liczniki": "licznik", "odczyt": "licznik", "zuzycie": "licznik", "flight": "lot", "loty": "lot", "todo": "to-do",
           "tobuy": "to-buy", "faktura-kosztowa": "rachunek", "rachunki": "rachunek", "polisa": "umowa", "umowy": "umowa",
           "podatek": "podatki", "faktura-kosztowa-firma": "faktura-firmowa", "faktura-firmy": "faktura-firmowa"}
WITH_FILES = {"rachunek", "umowa", "auto", "faktura-wystawiona", "faktura-firmowa", "podatki", "zdrowie", "dokument", "crs",
              "ubezpieczenie", "sp-aox", "certyfikat", "uprawnienie", "licencja"}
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
    here: bool = False   # zatwierdzane w kontenerze (To-Do / To-Buy)
    row: int | None = None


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
            items.append(_item(f, names))
        except Exception as e:   # noqa: BLE001 — zestaw z błędem pokazujemy z „Odrzuć”
            items.append(Item(f["id"], base_name(f["name"]), title=base_name(f["name"]), errors=[str(e)]))
    lists_cache: dict = {}
    for it in items:
        if it.here and not it.errors:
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
    typ = type_key(doc.get("typ"))
    it.typ, it.label = typ, LABELS.get(typ, "")
    if typ not in LABELS:
        it.errors = [f"Nieznany typ „{_s(doc.get('typ'))}”"]
        return it
    if typ in LISTS:
        v, errs = todo_values(doc)
        it.title, it.meta, it.prio, it.errors, it.here = v["text"] or base, v["details"], v["prio"], errs, True
        return it
    it.title = _s(doc.get("text") or doc.get("title") or doc.get("opis") or doc.get("dokument") or doc.get("kontrahent")) or base
    missing = [n for n in files_of(doc, base, typ) if n not in names]
    if missing:
        it.warnings.append("Brak pliku: " + ", ".join(missing))
    it.warnings.append("Ten typ zatwierdzasz w aplikacji vault (Apps Script).")
    return it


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
        extra = files_of(doc or {}, base, type_key((doc or {}).get("typ")))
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


def approve(item_id: str) -> dict:
    folder, j, group = _set(item_id)
    doc, errs = parse(google.drive_text(j["id"], j.get("mimeType", "")))
    if errs:
        raise ValueError(errs[0])
    typ = type_key(doc.get("typ"))
    if typ not in LISTS:
        raise ValueError(f"Typ „{LABELS.get(typ, typ)}” zatwierdzasz w aplikacji vault (Apps Script).")
    v, errs = todo_values(doc)
    if errs:
        raise ValueError(errs[0])
    res = add_to_list(typ, v)
    _move(folder, DONE, group)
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
