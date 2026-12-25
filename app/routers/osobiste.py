"""Osobiste: Dokumenty i Zdrowie (Badania, BIO, Trening, Wyniki) z vault-osobiste (Google Sheets)."""
from typing import Any

from fastapi import APIRouter, Body, Depends, Request
from fastapi.responses import JSONResponse

from ..auth import require_user
from ..services import google, health_sync, osobiste as svc, plan_treningu, trening
from ..templating import templates
from .common import pop_flash

router = APIRouter(prefix="/osobiste", dependencies=[Depends(require_user)])


@router.get("")
def index(request: Request, tab: str = "dokumenty", area: str = "", q: str = "", refresh: int = 0):
    if tab == "treningi":   # adres sprzed podziału na Trening i Wyniki
        tab = "trening"
    ctx = {"tab": tab, "area": area, "q": q, "error": None, "docs": [], "items": [], "areas": [], "gym": None, "watch": None,
           "flashes": pop_flash(request)}
    try:
        if tab == "zdrowie":
            items = svc.health(bool(refresh))
            if q:
                items = [h for h in items if q.lower() in f"{h.title} {h.category}".lower()]
            ctx["items"] = items
        elif tab == "trening":
            pass   # plany pobiera strona (plan.js), więc trwający trening działa też bez arkusza
        elif tab in ("bio", "wyniki"):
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


# wołane z app/static/plan.js; nazwy jak w Apps Script, bo blok <plan> jest wspólny
PLAN_API = {"planyApi": plan_treningu.plans, "planCheckApi": plan_treningu.check, "planFinishApi": plan_treningu.finish, "pczRejectApi": plan_treningu.reject}


@router.post("/plan/{name}")
def plan_api(name: str, args: list[Any] = Body([])):
    """Plan treningu: argumenty jako lista JSON, wynik {"ok": …} albo {"error": …}."""
    if name not in PLAN_API:
        return JSONResponse({"error": "Nieznane polecenie"}, status_code=404)
    try:
        return {"ok": PLAN_API[name](*args)}
    except Exception as e:   # noqa: BLE001 — komunikat pokazuje strona
        return JSONResponse({"error": str(e)}, status_code=400)
