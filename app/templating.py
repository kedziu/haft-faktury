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


# kolory etykiet jak TAG_FIXED i tag() w aplikacji Apps Script (google-vault, src/Index.html): znane wartości na stałe, reszta z hasha
_TAG_FIXED = {"licencje": (205,), "auto": (280,), "ubezpieczenia": (0, 0), "ubezpieczenie": (0, 0), "certyfikaty": (45,), "crs": (170,),
              "inne": (0, 0), "opłacone": (140,), "zapłacone": (140,), "zapłacona": (140,), "do zapłaty": (20,), "wyniki laboratoryjne": (160,),
              "badania obrazowe": (225,), "płatowiec": (195,), "silnik": (265,), "śmigło": (95,)}


def _taghue(text) -> str:
    """Kolor etykiety jako zmienne CSS (--h, opcjonalnie --s) — ten sam tekst ma ten sam kolor w obu aplikacjach."""
    t = str(text).strip().lower()
    hue = _TAG_FIXED.get(t)
    if hue is None:
        x = 0
        for c in t:
            x = (x * 31 + ord(c)) & 0xFFFFFFFF
        hue = ((x * 47) % 360,)
    return f"--h:{hue[0]}" + (f";--s:{hue[1]}%" if len(hue) > 1 else "")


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
templates.env.filters["taghue"] = _taghue
templates.env.filters["pln"] = lambda v: format_pln(v).replace(".", ",")   # na stronach przecinek dziesiętny; „money” (PDF faktury) bez zmian
templates.env.filters["money"] = format_money


def _amt(value, currency: str = "PLN"):
    """Kwota z walutą w stałej szerokości — separatory dziesiętne w kolumnie wypadają w jednej linii."""
    text = format_money(value, currency).replace(".", ",")
    num, _, cur = text.rpartition(" ")
    return Markup(f'<span class="amt">{escape(num)}</span><span class="cur">{escape(cur)}</span>') if num else text


templates.env.filters["amt"] = _amt
templates.env.filters["nrb"] = format_nrb
templates.env.filters["qty"] = _qty
templates.env.filters["vat_label"] = lambda code: VAT_RATES.get(code, (None, code))[1]
# wersja plików statycznych = najnowszy czas modyfikacji w static/ → przeglądarka pobiera nowy CSS i JS po wdrożeniu
templates.env.globals["static_v"] = int(max(f.stat().st_mtime for f in STATIC_DIR.rglob("*") if f.is_file()))
templates.env.globals.update(PAYMENT_STATUS=PAYMENT_STATUS, INVOICE_STATUS=INVOICE_STATUS, VAT_RATES=VAT_RATES)


# Przyciski „Otwórz arkusz ↗” na stronach: (nazwa, id arkusza Google, gid zakładki). Gid-y odczytane z arkuszy.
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
    "gielda:zamkniete": ("zamknięte", _GIEL, 135689084),   # gid podaje strona: osobna zakładka na każdy rok
    "firma:faktury": ("Faktury", _FIRMA, 0), "firma:zakupowe": ("Faktury kosztowe", _FIRMA, 1), "firma:podatki": ("Podatki", _FIRMA, 2),
}


def sheet_link(key: str, tab_gid: int | None = None) -> Markup:
    """Przycisk „Otwórz arkusz ↗” do właściwej zakładki arkusza w Google (pusty, gdy nie ma takiej zakładki)."""
    hit = SHEET_TABS.get(key)
    if not hit:
        return Markup("")
    name, sid, gid = hit
    gid = gid if tab_gid is None else tab_gid
    return Markup(f'<a class="btn" href="{_G}{sid}/edit#gid={gid}" target="_blank" rel="noopener" title="Arkusz {escape(name)} w Google">Otwórz arkusz ↗</a>')


templates.env.globals["sheet_link"] = sheet_link
