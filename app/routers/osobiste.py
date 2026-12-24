"""Osobiste: Dokumenty, Zdrowie, BIO i Treningi z vault-osobiste (Google Sheets, tylko odczyt)."""
from fastapi import APIRouter, Depends, Request

from ..auth import require_user
from ..services import google, health_sync, osobiste as svc, trening
from ..templating import templates
from .common import pop_flash

router = APIRouter(prefix="/osobiste", dependencies=[Depends(require_user)])


@router.get("")
def index(request: Request, tab: str = "dokumenty", area: str = "", q: str = "", refresh: int = 0):
    ctx = {"tab": tab, "area": area, "q": q, "error": None, "docs": [], "items": [], "areas": [], "gym": None, "watch": None,
           "flashes": pop_flash(request)}
    try:
        if tab == "zdrowie":
            items = svc.health(bool(refresh))
            if q:
                items = [h for h in items if q.lower() in f"{h.title} {h.category}".lower()]
            ctx["items"] = items
        elif tab in ("bio", "treningi"):
            ctx["watch"] = health_sync.status()
            try:
                ctx["gym"] = trening.load(bool(refresh))
            except google.GoogleError as e:
                if "Unable to parse range" not in str(e):   # brak zakładki w arkuszu = „Brak danych”, nie błąd
                    raise
        else:
            docs = svc.documents(bool(refresh))
            ctx["areas"] = sorted({d.area for d in docs if d.area})
            if area:
                docs = [d for d in docs if d.area == area]
            if q:
                docs = [d for d in docs if q.lower() in f"{d.name} {d.area}".lower()]
            docs.sort(key=lambda d: (d.valid_to is None, d.valid_to))
            ctx["docs"] = docs
    except google.GoogleError as e:
        ctx["error"] = str(e)
    return templates.TemplateResponse(request, "osobiste/index.html", ctx)
