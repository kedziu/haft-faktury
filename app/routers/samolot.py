"""Samolot: Logbook, POT SP-AOX, CRS, Ubezpieczenie (Google Sheets, tylko odczyt)."""
from fastapi import APIRouter, Depends, Request

from ..auth import require_user
from ..services import google, samolot as svc
from ..templating import templates
from .common import pop_flash

router = APIRouter(prefix="/samolot", dependencies=[Depends(require_user)])
TABS = [("przeglad", "Przegląd"), ("logbook", "Logbook"), ("pot", "POT SP-AOX"), ("crs", "CRS"), ("ubezp", "Ubezpieczenie")]
LIMIT = 200
SHEETS = {"przeglad": ("Logbook", svc.LOGBOOK_ID, 0), "logbook": ("Logbook", svc.LOGBOOK_ID, 0),
          "pot": ("POT SP-AOX", svc.POT_ID, 1704385927),     # zakładka JourneyBook
          "crs": ("CRS", svc.VAULT_ID, 2), "ubezp": ("Ubezpieczenie", svc.VAULT_ID, 0)}


@router.get("")
def index(request: Request, tab: str = "przeglad", reg: str = "", q: str = "", refresh: int = 0):
    r = bool(refresh)
    if tab not in dict(TABS):
        tab = "przeglad"
    ctx = {"tab": tab, "tabs": TABS, "reg": reg, "q": q, "error": None, "sheet": SHEETS[tab], "sheet_base": "https://docs.google.com/spreadsheets/d/", "flashes": pop_flash(request), "limit": LIMIT}
    try:
        if tab == "przeglad":
            fl = svc.flights(r)
            ctx.update(st=svc.stats(fl), recent=fl[:5], pies=[("Rodzaj lotu", svc.pie(svc.stats(fl)["by_type"])), ("Samolot", svc.pie(svc.stats(fl)["by_reg"]))], maint=_safe(svc.maintenance), jb=_safe(lambda: svc.journey(r)))
        elif tab == "logbook":
            fl = svc.flights(r)
            ctx["regs"] = sorted({f.reg for f in fl if f.reg})
            if reg:
                fl = [f for f in fl if f.reg == reg]
            if q:
                fl = [f for f in fl if q.lower() in f"{f.dep} {f.arr} {f.remarks} {f.ftype}".lower()]
            ctx.update(total=len(fl), items=fl[:LIMIT])
        elif tab == "pot":
            jb = svc.journey(r)
            ctx.update(jb=jb, items=jb["rows"][:LIMIT], maint=_safe(svc.maintenance))
        elif tab == "crs":
            ctx["items"] = svc.crs(r)
        else:
            ctx["items"] = svc.insurance(r)
    except google.GoogleError as e:
        ctx.update(error=str(e), items=[])
    return templates.TemplateResponse(request, "samolot/index.html", ctx)


def _safe(fn):
    try:
        return fn()
    except Exception:  # brak jednego arkusza nie psuje przeglądu
        return None
