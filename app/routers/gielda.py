"""Giełda: portfel z Google Sheets (odczyt) oraz zapis: nowa pozycja, zamknięcie, watchlista (jak w aplikacji Vault)."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from ..auth import require_user
from ..services import gielda as svc, gielda_write as wr, google
from ..templating import templates
from .common import flash, pop_flash, redirect

router = APIRouter(prefix="/gielda", dependencies=[Depends(require_user)])
TABS = [("podsumowanie", "Podsumowanie"), ("otwarte", "Otwarte"), ("watchlist", "Watchlist"),
        ("zamkniete", "Zamknięte"), ("obligacje", "Obligacje"), ("wskazniki", "Wskaźniki")]


def _safe(fn):
    try:
        return fn()
    except Exception:
        return None


@router.get("")
def index(request: Request, tab: str = "podsumowanie", year: int = 0, q: str = "", refresh: int = 0):
    r = bool(refresh)
    if tab not in dict(TABS):
        tab = "podsumowanie"
    ctx = {"tab": tab, "year": year, "years": {}, "q": q, "error": None, "flashes": pop_flash(request), "svc": svc}
    try:
        if tab == "podsumowanie":
            ctx.update(pf=svc.portfolio(r), crypto=_safe(svc.crypto) or [])
        elif tab == "wskazniki":
            pass   # dane ładuje JS z /gielda/wskazniki/api/*
        elif tab == "otwarte":
            ctx.update(groups=svc.open_groups(q, r))
        else:
            if tab == "zamkniete":
                years = svc.closed_tabs(r)
                year = year if year in years else next(iter(years), 0)
                ctx.update(years=years, year=year)
            rows = svc.table(tab, year, r) if year or tab != "zamkniete" else []
            if q:
                rows = [x for x in rows if q.lower() in " ".join(str(v) for k, v in x.items() if not k.startswith("_")).lower()]
            ctx.update(rows=rows, cols=svc.COLS[tab])
    except google.GoogleError as e:
        ctx.update(error=str(e), rows=[], cols=[], pf=None, crypto=[], groups=[])
    return templates.TemplateResponse(request, "gielda/index.html", ctx)


def _do(request: Request, tab: str, fn, ok_msg):
    """Wykonuje zapis, ustawia komunikat i wraca na kartę. ok_msg(result) → (tekst, [(rodzaj, tekst), ...])."""
    try:
        res = fn()
    except wr.WriteError as e:
        flash(request, str(e), "bad")
    except Exception as e:
        flash(request, f"Zapis do arkusza nie powiódł się: {e}", "bad")
    else:
        msg, extra = ok_msg(res)
        flash(request, msg)
        for kind, text in extra:
            flash(request, text, kind)
    return redirect(f"/gielda?tab={tab}")


def _cash_flash(res: dict) -> list:
    kind, text = wr.cash_summary(res.get("cash"))
    return [(kind, text)] if text else []


def _form(f) -> dict:
    d = {k: v for k, v in f.items()}
    d["cash"] = bool(f.get("cash"))
    return d


@router.post("/otwarte/add")
async def otwarte_add(request: Request):
    p = _form(await request.form())
    def msg(r):
        warn = [] if r["price_ok"] else [("warn", "Arkusz nie podał jeszcze ceny bieżącej — odśwież za chwilę.")]
        return f"Dodano pozycję {r['name']} (wiersz {r['row']} w „otwarte”).", _cash_flash(r) + warn
    return _do(request, "otwarte", lambda: wr.add_position(p), msg)


@router.post("/otwarte/close")
async def otwarte_close(request: Request):
    p = _form(await request.form())
    def msg(r):
        rest = "pozycja zamknięta w całości" if r["remaining"] <= 0 else f"zostało {r['remaining']:g} szt."
        pl = f", P/L {r['pl']:,.2f} {r['cur']}".replace(",", " ").replace(".", ",") if r["pl"] is not None else ""
        return f"Zapisano sprzedaż {r['name']} (wiersz {r['closed_row']} w „{r['closed_tab']}”{', nowa zakładka' if r['tab_created'] else ''}): {rest}{pl}.", _cash_flash(r)
    return _do(request, "otwarte", lambda: wr.close_position(p), msg)


@router.post("/watchlist/add")
async def watchlist_add(request: Request):
    p = _form(await request.form())
    def msg(r):
        warn = [] if r["price_ok"] else [("warn", "Cena pojawi się, gdy arkusz ją pobierze — odśwież za chwilę.")]
        return f"Dodano {r['name']} do watchlisty (wiersz {r['row']}).", warn
    return _do(request, "watchlist", lambda: wr.watch_add(p), msg)


@router.post("/watchlist/remove")
async def watchlist_remove(request: Request):
    p = _form(await request.form())
    return _do(request, "watchlist", lambda: wr.watch_remove(p), lambda r: ("Usunięto z watchlisty.", []))


@router.post("/cash")
async def cash(request: Request):
    """Ręczna zmiana wolnych środków na karcie konta (wpłata, wypłata, ustaw saldo)."""
    p = {k: v for k, v in (await request.form()).items()}
    def msg(r):
        txt = f"Wolne środki {r['bank'].capitalize()} {r['cur']}: {r['before']:,.2f} → {r['after']:,.2f}".replace(",", " ").replace(".", ",")
        return txt + (" (nowy wiersz w alokacji)." if r["created"] else "."), []
    return _do(request, "podsumowanie", lambda: wr.set_cash(p), msg)


@router.get("/quote")
def quote(ticker: str = ""):
    """Sprawdzenie tickera w formularzu: notowanie z portfela lub watchlisty."""
    try:
        return JSONResponse(wr.quote(ticker))
    except wr.WriteError as e:
        return JSONResponse({"status": "error", "message": str(e)})
    except Exception as e:
        return JSONResponse({"status": "error", "message": f"Nie udało się odczytać arkusza: {e}"})
