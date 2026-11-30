"""Dostęp do Google Drive i Sheets (vault właściciela) przez OAuth „Desktop app”.

Pliki w secrets/ (poza repozytorium): google_client.json (klient OAuth) i google_token.json
(refresh token, tworzony przez `python -m app.cli google-auth-code`). Źródłem prawdy zostaje Google;
moduł tylko czyta (zapis dodamy osobno, po zasadach vault).
"""
import json
import time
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


def sheet_values(spreadsheet_id: str, rng: str, formatted: bool = True) -> list[list]:
    """Wartości zakresu; formatted=True daje teksty jak w arkuszu (daty, liczby po polsku)."""
    d = _get(f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}/values/{rng}",
             valueRenderOption="FORMATTED_VALUE" if formatted else "UNFORMATTED_VALUE")
    return d.get("values", [])


def sheet_links(spreadsheet_id: str, rng: str) -> list[list]:
    """Formuły (np. HYPERLINK) zakresu — do wyciągania linków do plików."""
    d = _get(f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}/values/{rng}", valueRenderOption="FORMULA")
    return d.get("values", [])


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


def sheet_insert_row(spreadsheet_id: str, gid: int, index0: int) -> None:
    """Wstawia pusty wiersz przed wierszem o indeksie 0-based index0."""
    _req("POST", f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}:batchUpdate", json={"requests": [
        {"insertDimension": {"range": {"sheetId": gid, "dimension": "ROWS", "startIndex": index0, "endIndex": index0 + 1},
                             "inheritFromBefore": False}}]})


def sheet_update(spreadsheet_id: str, rng: str, values: list[list], raw: bool = True) -> None:
    from urllib.parse import quote
    _req("PUT", f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}/values/{quote(rng)}"
                f"?valueInputOption={'RAW' if raw else 'USER_ENTERED'}", json={"values": values})


def drive_update(file_id: str, data: bytes, mime: str) -> dict:
    """Podmienia zawartość pliku (ten sam id i link; poprzednia wersja zostaje w historii wersji Dysku)."""
    return _req("PATCH", f"https://www.googleapis.com/upload/drive/v3/files/{file_id}?uploadType=media&fields=id,size",
                data=data, headers={"Content-Type": mime})
