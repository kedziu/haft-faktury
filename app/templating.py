import re
from urllib.parse import quote

from markupsafe import Markup, escape
from pathlib import Path

from fastapi.templating import Jinja2Templates

from .services.calc import VAT_RATES, format_money, format_pln
from .services.validators import format_nrb

TEMPLATES_DIR = Path(__file__).parent / "templates"
STATIC_DIR = Path(__file__).parent / "static"
templates = Jinja2Templates(directory=TEMPLATES_DIR)

PAYMENT_STATUS = {
    "paid": ("Opłacona", "ok"),
    "unpaid": ("Nieopłacona", "muted"),
    "overdue": ("Po terminie", "bad"),
}
INVOICE_STATUS = {"draft": "Szkic", "issued": "Wystawiona", "cancelled": "Anulowana"}


def _qty(v):
    s = f"{v:f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


_TAG_FIXED = {"osobiste": 0, "firma": 1, "samolot": 2, "dom": 3, "auto": 4, "inne": 7, "alior": 4, "alior obligacje": 4}


def _tagn(text) -> int:
    """Numer koloru chipa: znane obszary mają własny, stały kolor; reszta wg sumy znaków (stabilnie)."""
    t = str(text).strip().lower()
    return _TAG_FIXED.get(t, sum(ord(c) for c in t) % 8)


_TV_EX = {"WSE": "GPW", "LON": "LSE", "ETR": "XETR", "FRA": "FWB", "EPA": "EURONEXT", "AMS": "EURONEXT", "EBR": "EURONEXT",
          "ELI": "EURONEXT", "BIT": "MIL", "SWX": "SIX", "STO": "OMXSTO", "CPH": "OMXCOPH", "HEL": "OMXHEX", "TSE": "TSX",
          "NYSEARCA": "AMEX", "NYSEAMERICAN": "AMEX", "CURRENCY": "FX_IDC"}   # jak TV_EX w aplikacji vault


def tv_url(ticker) -> str:
    """Adres wykresu w TradingView dla tickera GIEŁDA:SYMBOL (jak tvUrl w aplikacji vault); pusty, gdy brak tickera."""
    s = str(ticker or "").strip().upper()
    if not s:
        return ""
    if ":" in s:
        ex, sym = s.split(":", 1)
        if ex == "SWX":
            sym = re.sub(r"-[A-Z]{3}$", "", sym)
        s = f"{_TV_EX.get(ex, ex)}:{sym}"
    return "https://www.tradingview.com/chart/?symbol=" + quote(s, safe="")


templates.env.filters["tvurl"] = tv_url
templates.env.filters["tagn"] = _tagn
templates.env.filters["pln"] = format_pln
templates.env.filters["money"] = format_money


def _amt(value, currency: str = "PLN"):
    """Kwota z walutą w stałej szerokości — separatory dziesiętne w kolumnie wypadają w jednej linii."""
    text = format_money(value, currency)
    num, _, cur = text.rpartition(" ")
    return Markup(f'<span class="amt">{escape(num)}</span><span class="cur">{escape(cur)}</span>') if num else text


templates.env.filters["amt"] = _amt
templates.env.filters["nrb"] = format_nrb
templates.env.filters["qty"] = _qty
templates.env.filters["vat_label"] = lambda code: VAT_RATES.get(code, (None, code))[1]
# wersja plików statycznych = najnowszy czas modyfikacji w static/ → przeglądarka pobiera nowy CSS i JS po wdrożeniu
templates.env.globals["static_v"] = int(max(f.stat().st_mtime for f in STATIC_DIR.rglob("*") if f.is_file()))
templates.env.globals.update(PAYMENT_STATUS=PAYMENT_STATUS, INVOICE_STATUS=INVOICE_STATUS, VAT_RATES=VAT_RATES)


# Linki „Arkusz … ↗” na stronach: (nazwa, id arkusza Google, gid zakładki). Gid-y odczytane z arkuszy.
_G = "https://docs.google.com/spreadsheets/d/"
_OSOB, _DOM, _FIRMA = ("13lAg_GuDJ1JihevnGfZyenWDGw8R6Z85zvI9UOEen-M", "1VTjEkj5hRNc_rn6B7opvae1oYmdkMWiT3lz9AhhUrfM",
                       "1Zie1KZGWrYctc_BXBGi_vrAxGLZ-hjm68ibRoDNKk4Y")
_GIEL = "1YVfcx87DkbQu17iW3GczCDXclUzTdlCqYip2ek9XObs"
SHEET_TABS = {
    "osobiste:dokumenty": ("Dokumenty", _OSOB, 1), "osobiste:zdrowie": ("Zdrowie", _OSOB, 0),
    "osobiste:bio": ("BIO", _OSOB, 1202), "osobiste:treningi": ("Treningi", _OSOB, 1201),
    "dom:rachunki": ("Rachunki", _DOM, 0), "dom:umowy": ("Umowy i polisy", _DOM, 1), "dom:auto": ("Auto", _DOM, 2),
    "dom:liczniki": ("Liczniki", _DOM, 273723920), "dom:todo": ("To-Do", _DOM, 4), "dom:tobuy": ("To-Buy", _DOM, 5),
    "gielda:podsumowanie": ("alokacja", _GIEL, 740892958), "gielda:otwarte": ("otwarte", _GIEL, 659575295),
    "gielda:watchlist": ("watchlist", _GIEL, 1845552336), "gielda:obligacje": ("obligacje", _GIEL, 1002),
    "gielda:zamkniete:2026": ("zamknięte 2026", _GIEL, 135689084), "gielda:zamkniete:2025": ("zamknięte 2025", _GIEL, 165987707),
    "firma:faktury": ("Faktury", _FIRMA, 0), "firma:zakupowe": ("Faktury kosztowe", _FIRMA, 1), "firma:podatki": ("Podatki", _FIRMA, 2),
}


def sheet_link(key: str) -> Markup:
    """Link „Arkusz X ↗” do właściwej zakładki arkusza w Google (pusty, gdy nie ma takiej zakładki)."""
    hit = SHEET_TABS.get(key)
    if not hit:
        return Markup("")
    name, sid, gid = hit
    return Markup(f'<a href="{_G}{sid}/edit#gid={gid}" target="_blank" rel="noopener">Arkusz {escape(name)} ↗</a>')


templates.env.globals["sheet_link"] = sheet_link
