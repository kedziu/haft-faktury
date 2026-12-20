"""Przeglądy obszarów (Dom, Firma, Osobiste) i Uprawnienia (Dokumenty wg obszaru) — jak w aplikacji vault."""
from fastapi import APIRouter, Depends, Request

from ..auth import require_user
from ..services import google, osobiste, overview as svc
from ..templating import templates
from .common import pop_flash

router = APIRouter(dependencies=[Depends(require_user)])
AREAS = {"dom": svc.dom, "firma": svc.firma, "osobiste": svc.osobiste}
ADD = {"dom": "Rachunki", "firma": "Faktury kosztowe", "osobiste": "Dokumenty"}


def _overview(request: Request, area: str, refresh: int):
    ctx = {"area": area, "o": None, "error": None, "flashes": pop_flash(request), "add": ADD[area]}
    try:
        if refresh:
            from ..services import vault_write
            for t in vault_write.TABS.values():
                google.refresh_sheet(t.sheet[0])
        ctx["o"] = AREAS[area]()
    except google.GoogleError as e:
        ctx["error"] = str(e)
    return templates.TemplateResponse(request, "przeglad.html", ctx)


@router.get("/dom/przeglad")
def dom(request: Request, refresh: int = 0):
    return _overview(request, "dom", refresh)


@router.get("/firma/przeglad")
def firma(request: Request, refresh: int = 0):
    return _overview(request, "firma", refresh)


@router.get("/osobiste/przeglad")
def osob(request: Request, refresh: int = 0):
    return _overview(request, "osobiste", refresh)


def _rights(request: Request, obszar: str, refresh: int):
    ctx = {"obszar": obszar, "docs": [], "error": None, "flashes": pop_flash(request)}
    try:
        docs = [d for d in osobiste.documents(bool(refresh)) if (d.area or "").strip().lower() == obszar]
        docs.sort(key=lambda d: (d.valid_to is None, d.valid_to))
        ctx["docs"] = docs
    except google.GoogleError as e:
        ctx["error"] = str(e)
    return templates.TemplateResponse(request, "uprawnienia.html", ctx)


@router.get("/samolot/uprawnienia")
def rights_plane(request: Request, refresh: int = 0):
    return _rights(request, "samolot", refresh)


@router.get("/firma/uprawnienia")
def rights_firma(request: Request, refresh: int = 0):
    return _rights(request, "firma", refresh)
