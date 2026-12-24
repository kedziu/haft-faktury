"""Dostęp do Google Drive i Sheets (vault właściciela) przez OAuth „Desktop app”.

Pliki w secrets/ (poza repozytorium): google_client.json (klient OAuth) i google_token.json
(refresh token, tworzony przez `python -m app.cli google-auth-code`). Źródłem prawdy zostaje Google;
moduł tylko czyta (zapis dodamy osobno, po zasadach vault).
"""
import json
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import requests

from ..config import BASE_DIR

SECRETS = BASE_DIR / "secrets"
CLIENT_FILE = SECRETS / "google_client.json"
TOKEN_FILE = SECRETS / "google_token.json"
SCOPES = ["https://www.googleapis.com/auth/drive", "https://www.googleapis.com/auth/spreadsheets"]
REDIRECT = "http://localhost"
TIMEOUT = 30


class GoogleError(Exception):
    pass


def _client() -> dict:
    if not CLIENT_FILE.exists():
        raise GoogleError(f"Brak {CLIENT_FILE}")
    return json.loads(CLIENT_FILE.read_text(encoding="utf-8"))["installed"]


def auth_url() -> str:
    c = _client()
    q = {"client_id": c["client_id"], "redirect_uri": REDIRECT, "response_type": "code",
         "scope": " ".join(SCOPES), "access_type": "offline", "prompt": "consent"}
    return c["auth_uri"] + "?" + urlencode(q)


_mem: dict = {}   # odświeżony access token trzymany w pamięci procesu


def _save_token(tok: dict) -> None:
    """Zapis tokenu na dysku; usługa systemd (ProtectSystem=strict) może nie mieć prawa zapisu do secrets/ —
    wtedy zostaje w pamięci, a przy restarcie token odświeżymy z refresh_token (ten się nie zmienia)."""
    _mem.update(tok)
    try:
        SECRETS.mkdir(mode=0o700, exist_ok=True)
        TOKEN_FILE.write_text(json.dumps(tok), encoding="utf-8")
        TOKEN_FILE.chmod(0o600)
    except OSError:
        pass


def exchange_code(redirected: str) -> None:
    """Przyjmuje cały adres z paska (http://localhost/?code=…) albo sam kod."""
    code = redirected.strip()
    if "code=" in code:
        code = parse_qs(urlparse(code).query).get("code", [""])[0]
    if not code:
        raise GoogleError("Nie znaleziono kodu w podanym adresie")
    c = _client()
    r = requests.post(c["token_uri"], timeout=TIMEOUT, data={
        "code": code, "client_id": c["client_id"], "client_secret": c["client_secret"],
        "redirect_uri": REDIRECT, "grant_type": "authorization_code"})
    d = r.json()
    if r.status_code != 200 or "refresh_token" not in d:
        raise GoogleError(f"Logowanie nieudane: {d.get('error_description') or d.get('error') or r.text[:200]}")
    _save_token({"refresh_token": d["refresh_token"], "access_token": d["access_token"],
                 "expires_at": time.time() + int(d.get("expires_in", 3600)) - 60})


def access_token() -> str:
    if not TOKEN_FILE.exists():
        raise GoogleError("Brak tokenu Google — uruchom logowanie (google-auth-url / google-auth-code)")
    t = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
    if _mem.get("expires_at", 0) > t.get("expires_at", 0):
        t.update(_mem)
    if t.get("access_token") and t.get("expires_at", 0) > time.time():
        return t["access_token"]
    c = _client()
    r = requests.post(c["token_uri"], timeout=TIMEOUT, data={
        "client_id": c["client_id"], "client_secret": c["client_secret"],
        "refresh_token": t["refresh_token"], "grant_type": "refresh_token"})
    d = r.json()
    if r.status_code != 200:
        raise GoogleError(f"Odświeżenie tokenu nieudane: {d.get('error_description') or d.get('error')}")
    t["access_token"] = d["access_token"]
    t["expires_at"] = time.time() + int(d.get("expires_in", 3600)) - 60
    _save_token(t)
    return t["access_token"]


def _get(url: str, **params) -> dict:
    r = requests.get(url, params=params, headers={"Authorization": f"Bearer {access_token()}"}, timeout=TIMEOUT)
    if r.status_code != 200:
        raise GoogleError(f"Google API {r.status_code}: {r.text[:300]}")
    return r.json()


def sheet_titles(spreadsheet_id: str) -> list[str]:
    d = _get(f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}", fields="properties.title,sheets.properties.title")
    return [s["properties"]["title"] for s in d.get("sheets", [])]


# --- cache odczytu (stale-while-revalidate, zapisywany na dysku) -----------------------------------
# Strony ładują się z pamięci: świeże (<FRESH_S) zwracamy od razu, starsze też od razu, a odświeżamy w tle;
# bez wpisu (pierwszy raz) czytamy z Google. Cache przeżywa restart (data/gcache.json) i jest odświeżany po starcie.
# „↻ Odśwież” (fresh) i odczyty kontrolne po zapisie omijają cache.
FRESH_S = 60
MAX_AGE_S = 7 * 86400
CACHE_FILE = BASE_DIR / "data" / "gcache.json"
_lock = threading.Lock()
_cmem: dict[str, dict] = {}
_busy: set[str] = set()
_local = threading.local()
_last_save = 0.0


def _load_cache() -> None:
    try:
        d = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            _cmem.update({k: v for k, v in d.items() if isinstance(v, dict) and {"t", "v", "a"} <= v.keys()})
    except (OSError, ValueError):
        pass


def _save_cache(force: bool = False) -> None:
    global _last_save
    now = time.time()
    if not force and now - _last_save < 3:
        return
    _last_save = now
    try:
        with _lock:
            blob = json.dumps(_cmem, ensure_ascii=False)
        tmp = CACHE_FILE.with_suffix(".tmp")
        tmp.write_text(blob, encoding="utf-8")
        os.replace(tmp, CACHE_FILE)
    except OSError:
        pass   # np. brak katalogu data/ — cache działa tylko w pamięci


@contextmanager
def fresh(flag: bool = True):
    """W tym bloku odczyty omijają cache (np. „↻ Odśwież” albo weryfikacja po zapisie)."""
    prev = getattr(_local, "fresh", False)
    _local.fresh = bool(flag) or prev
    try:
        yield
    finally:
        _local.fresh = prev


def _fetch(args: list):
    kind, sid, rng, formatted = args
    if kind == "t":
        d = _get(f"https://sheets.googleapis.com/v4/spreadsheets/{sid}", fields="sheets.properties(sheetId,title)")
        return [[s["properties"]["title"], s["properties"]["sheetId"]] for s in d.get("sheets", [])]
    if kind == "l":
        return _get(f"https://sheets.googleapis.com/v4/spreadsheets/{sid}/values/{rng}", valueRenderOption="FORMULA").get("values", [])
    return _get(f"https://sheets.googleapis.com/v4/spreadsheets/{sid}/values/{rng}",
                valueRenderOption="FORMATTED_VALUE" if formatted else "UNFORMATTED_VALUE").get("values", [])


def _put(key: str, args: list, value, force_save: bool = False) -> None:
    with _lock:
        _cmem[key] = {"t": time.time(), "v": value, "a": args}
    _save_cache(force_save)


def _bg_refresh(key: str, args: list) -> None:
    with _lock:
        if key in _busy:
            return
        _busy.add(key)

    def run():
        try:
            _put(key, args, _fetch(args))
        except Exception:   # chwilowy błąd Google: zostaje poprzednia wartość
            pass
        finally:
            with _lock:
                _busy.discard(key)
    threading.Thread(target=run, daemon=True).start()


def _cached(args: list):
    key = "|".join(str(x) for x in args)
    force = getattr(_local, "fresh", False)
    with _lock:
        e = _cmem.get(key)
    if e and not force:
        age = time.time() - e["t"]
        if age < FRESH_S:
            return e["v"]
        if age < MAX_AGE_S:
            _bg_refresh(key, args)
            return e["v"]
    v = _fetch(args)
    _put(key, args, v)
    return v


def refresh_sheet(spreadsheet_id: str) -> None:
    """Po zapisie: od razu odczytuje na nowo wszystko, co mamy w cache z tego arkusza (żeby kolejny widok był aktualny)."""
    with _lock:
        todo = [(k, v["a"]) for k, v in _cmem.items() if v["a"][1] == spreadsheet_id]
    for k, a in todo:
        try:
            _put(k, a, _fetch(a))
        except Exception:
            with _lock:
                _cmem.pop(k, None)   # lepiej odczytać na żywo przy następnym wejściu niż pokazać nieaktualne
    _save_cache(True)


def warm() -> None:
    """Po starcie: w tle odśwież wszystkie wpisy z dysku (strony od razu działają ze starym stanem)."""
    with _lock:
        todo = [(k, v["a"]) for k, v in _cmem.items()]
    for k, a in todo:
        _bg_refresh(k, a)


_load_cache()


def sheet_values(spreadsheet_id: str, rng: str, formatted: bool = True) -> list[list]:
    """Wartości zakresu; formatted=True daje teksty jak w arkuszu (daty, liczby po polsku). Z cache (patrz wyżej)."""
    return _cached(["v", spreadsheet_id, rng, bool(formatted)])


def sheet_links(spreadsheet_id: str, rng: str) -> list[list]:
    """Formuły (np. HYPERLINK) zakresu — do wyciągania linków do plików. Z cache."""
    return _cached(["l", spreadsheet_id, rng, True])


def sheet_tabs(spreadsheet_id: str) -> list[list]:
    """Zakładki arkusza w kolejności: [[nazwa, gid], …]. Z cache."""
    return _cached(["t", spreadsheet_id, "", True])


# --- zapis (Drive + Sheets) ---------------------------------------------------

def _req(method: str, url: str, **kw) -> dict:
    r = requests.request(method, url, headers={"Authorization": f"Bearer {access_token()}", **kw.pop("headers", {})},
                         timeout=60, **kw)
    if r.status_code not in (200, 201):
        raise GoogleError(f"Google API {r.status_code}: {r.text[:300]}")
    return r.json() if r.text else {}


def drive_list(name: str, parent: str) -> list[dict]:
    q = "name = '%s' and '%s' in parents and trashed = false" % (name.replace("'", "\\'"), parent)
    return _get("https://www.googleapis.com/drive/v3/files", q=q, fields="files(id,name,size,mimeType)").get("files", [])


def drive_folder(name: str, parent: str) -> str:
    """Id podfolderu o danej nazwie (tworzy, gdy go brak)."""
    q = "name = '%s' and '%s' in parents and trashed = false and mimeType = 'application/vnd.google-apps.folder'" % (name, parent)
    found = _get("https://www.googleapis.com/drive/v3/files", q=q, fields="files(id)").get("files", [])
    if found:
        return found[0]["id"]
    d = _req("POST", "https://www.googleapis.com/drive/v3/files", json={
        "name": name, "parents": [parent], "mimeType": "application/vnd.google-apps.folder"})
    return d["id"]


def drive_upload(name: str, data: bytes, mime: str, parent: str) -> dict:
    boundary = "vaultkontener7f3a"
    meta = json.dumps({"name": name, "parents": [parent]})
    body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{meta}\r\n"
            f"--{boundary}\r\nContent-Type: {mime}\r\n\r\n").encode() + data + f"\r\n--{boundary}--".encode()
    return _req("POST", "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id,name,size",
                data=body, headers={"Content-Type": f"multipart/related; boundary={boundary}"})


def sheet_gid(spreadsheet_id: str, title: str) -> int:
    d = _get(f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}", fields="sheets.properties(sheetId,title)")
    for s in d.get("sheets", []):
        if s["properties"]["title"] == title:
            return s["properties"]["sheetId"]
    raise GoogleError(f"Brak zakładki {title}")


def sheet_batch(spreadsheet_id: str, requests_: list[dict]) -> None:
    """Kilka zmian w jednym zapisie: albo udają się wszystkie, albo żadna."""
    _req("POST", f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}:batchUpdate", json={"requests": requests_})


def sheet_insert_row(spreadsheet_id: str, gid: int, index0: int) -> None:
    """Wstawia pusty wiersz przed wierszem o indeksie 0-based index0."""
    _req("POST", f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}:batchUpdate", json={"requests": [
        {"insertDimension": {"range": {"sheetId": gid, "dimension": "ROWS", "startIndex": index0, "endIndex": index0 + 1},
                             "inheritFromBefore": False}}]})


def sheet_insert_col(spreadsheet_id: str, gid: int, index0: int, inherit_before: bool = True) -> None:
    """Wstawia pustą kolumnę przed kolumną o indeksie 0-based index0 (format z lewej albo z prawej strony)."""
    _req("POST", f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}:batchUpdate", json={"requests": [
        {"insertDimension": {"range": {"sheetId": gid, "dimension": "COLUMNS", "startIndex": index0, "endIndex": index0 + 1},
                             "inheritFromBefore": inherit_before}}]})


def sheet_update(spreadsheet_id: str, rng: str, values: list[list], raw: bool = True) -> None:
    from urllib.parse import quote
    _req("PUT", f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}/values/{quote(rng)}"
                f"?valueInputOption={'RAW' if raw else 'USER_ENTERED'}", json={"values": values})


def sheet_copy_formulas(spreadsheet_id: str, gid: int, src_row: int, dst_row: int, col1: int, col2: int,
                        paste: str = "PASTE_FORMULA") -> None:
    """Kopiuje same formuły (albo, z paste="PASTE_FORMAT", sam format) z wiersza src_row do dst_row
    (numery wierszy 1-based, kolumny col1..col2 włącznie, 1-based)."""
    def rng(row: int) -> dict:
        return {"sheetId": gid, "startRowIndex": row - 1, "endRowIndex": row, "startColumnIndex": col1 - 1, "endColumnIndex": col2}
    _req("POST", f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}:batchUpdate", json={"requests": [
        {"copyPaste": {"source": rng(src_row), "destination": rng(dst_row), "pasteType": paste}}]})


def drive_trash(file_id: str) -> None:
    """Przenosi plik do kosza (do przywrócenia przez 30 dni)."""
    _req("PATCH", f"https://www.googleapis.com/drive/v3/files/{file_id}?fields=id", json={"trashed": True})


def drive_update(file_id: str, data: bytes, mime: str) -> dict:
    """Podmienia zawartość pliku (ten sam id i link; poprzednia wersja zostaje w historii wersji Dysku)."""
    return _req("PATCH", f"https://www.googleapis.com/upload/drive/v3/files/{file_id}?uploadType=media&fields=id,size",
                data=data, headers={"Content-Type": mime})


def drive_newest(prefix: str, parent: str, limit: int = 1):
    """Pliki z folderu, których nazwa zaczyna się od prefix (poza koszem i folderami), od najnowszego wg modifiedTime.
    limit=1 zwraca najnowszy plik (dict) albo None; limit>1 — listę."""
    q = "name contains '%s' and '%s' in parents and trashed = false and mimeType != 'application/vnd.google-apps.folder'" % (
        prefix.replace("'", "\\'"), parent)
    files = _get("https://www.googleapis.com/drive/v3/files", q=q, orderBy="modifiedTime desc",
                 fields="files(id,name,mimeType,modifiedTime,webViewLink)").get("files", [])
    files = [f for f in files if f["name"].startswith(prefix)]
    if limit == 1:
        return files[0] if files else None
    return files[:limit]


def drive_text(file_id: str, mime: str = "") -> str:
    """Zawartość pliku tekstowego z Dysku (UTF-8). Dokument Google jest eksportowany do Markdown."""
    if mime == "application/vnd.google-apps.document":
        url, params = f"https://www.googleapis.com/drive/v3/files/{file_id}/export", {"mimeType": "text/markdown"}
    else:
        url, params = f"https://www.googleapis.com/drive/v3/files/{file_id}", {"alt": "media"}
    r = requests.get(url, params=params, headers={"Authorization": f"Bearer {access_token()}"}, timeout=TIMEOUT)
    if r.status_code != 200:
        raise GoogleError(f"Google API {r.status_code}: {r.text[:300]}")
    return r.content.decode("utf-8", errors="replace")


def drive_bytes(file_id: str) -> bytes:
    """Zawartość pliku z Dysku (np. PDF z poczekalni)."""
    r = requests.get(f"https://www.googleapis.com/drive/v3/files/{file_id}", params={"alt": "media"},
                     headers={"Authorization": f"Bearer {access_token()}"}, timeout=TIMEOUT)
    if r.status_code != 200:
        raise GoogleError(f"Google API {r.status_code}: {r.text[:300]}")
    return r.content


def drive_children(parent: str) -> list[dict]:
    """Pliki i foldery bezpośrednio w folderze (poza koszem), bez cache — poczekalnia musi widzieć stan na teraz."""
    out, token = [], None
    while True:
        params = {"q": "'%s' in parents and trashed = false" % parent, "fields": "nextPageToken,files(id,name,mimeType,modifiedTime)",
                  "pageSize": 200}
        if token:
            params["pageToken"] = token
        d = _get("https://www.googleapis.com/drive/v3/files", **params)
        out += d.get("files", [])
        token = d.get("nextPageToken")
        if not token:
            return out


def drive_move(file_id: str, add_parent: str, remove_parent: str) -> None:
    """Przenosi plik do innego folderu (ten sam id i link)."""
    _req("PATCH", f"https://www.googleapis.com/drive/v3/files/{file_id}?addParents={add_parent}&removeParents={remove_parent}&fields=id",
         json={})
