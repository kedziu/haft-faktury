"""Giełda: portfel z Google Sheets (tylko odczyt)."""
from fastapi import APIRouter, Depends, Request

from ..auth import require_user
from ..services import gielda as svc, google
from ..templating import templates
from .common import pop_flash

router = APIRouter(prefix="/gielda", dependencies=[Depends(require_user)])
TABS = [("podsumowanie", "Podsumowanie"), ("otwarte", "Otwarte"), ("watchlist", "Watchlist"),
        ("zamkniete", "Zamknięte"), ("obligacje", "Obligacje"), ("wskazniki", "Wskaźniki")]


def _safe(fn):
    try:
        return fn()
    except Exception:
        return None


@router.get("")
def index(request: Request, tab: str = "podsumowanie", year: int = 2026, q: str = "", refresh: int = 0):
    r = bool(refresh)
    if tab not in dict(TABS):
        tab = "podsumowanie"
    year = year if year in (2025, 2026) else 2026
    ctx = {"tab": tab, "year": year, "q": q, "error": None, "flashes": pop_flash(request), "svc": svc}
    try:
        if tab == "podsumowanie":
            ctx.update(pf=svc.portfolio(r), crypto=_safe(svc.crypto) or [])
        elif tab == "wskazniki":
            pass   # dane ładuje JS z /gielda/wskazniki/api/*
        elif tab == "otwarte":
            ctx.update(groups=svc.open_groups(q, r))
        else:
            rows = svc.table(tab, year, r)
            if q:
                rows = [x for x in rows if q.lower() in " ".join(str(v) for v in x.values()).lower()]
            ctx.update(rows=rows, cols=svc.COLS[tab])
    except google.GoogleError as e:
        ctx.update(error=str(e), rows=[], cols=[], pf=None, crypto=[], groups=[])
    return templates.TemplateResponse(request, "gielda/index.html", ctx)
