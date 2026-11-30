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


def _save_token(tok: dict) -> None:
    SECRETS.mkdir(mode=0o700, exist_ok=True)
    TOKEN_FILE.write_text(json.dumps(tok), encoding="utf-8")
    TOKEN_FILE.chmod(0o600)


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
