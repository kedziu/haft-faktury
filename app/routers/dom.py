"""Dom: vault-dom z Google Sheets (tylko odczyt)."""
from decimal import Decimal

from fastapi import APIRouter, Depends, Request

from ..auth import require_user
from ..services import dom as svc, google, liczniki as lic
from ..templating import templates
from .common import pop_flash

router = APIRouter(prefix="/dom", dependencies=[Depends(require_user)])
TABS = [("rachunki", "Rachunki"), ("liczniki", "Liczniki"), ("umowy", "Umowy i polisy"), ("auto", "Auto"),
        ("todo", "To-Do"), ("tobuy", "To-Buy")]


@router.get("")
def index(request: Request, tab: str = "rachunki", prop: str = "", show: str = "active", q: str = "", refresh: int = 0):
    r = bool(refresh)
    if tab not in dict(TABS):
        tab = "rachunki"
    ctx = {"tab": tab, "tabs": TABS, "prop": prop, "show": show, "q": q, "error": None, "flashes": pop_flash(request),
           "title": dict(TABS)[tab]}
    try:
        if tab == "rachunki":
            items = svc.bills(r)
            ctx["props"] = sorted({b.prop for b in items if b.prop})
            if prop:
                items = [b for b in items if b.prop == prop]
            if q:
                items = [b for b in items if q.lower() in f"{b.vendor} {b.number}".lower()]
            unpaid = [b for b in items if not b.paid]
            ctx.update(items=items, unpaid=len(unpaid), unpaid_sum=sum((b.value for b in unpaid), Decimal("0")))
        elif tab in ("umowy", "auto"):
            items = svc.docs("Umowy i polisy" if tab == "umowy" else "Auto", r)
            if q:
                items = [d for d in items if q.lower() in f"{d.name} {d.area}".lower()]
            ctx["items"] = items
        elif tab in ("todo", "tobuy"):
            items = svc.lists("To-Do" if tab == "todo" else "To-Buy", r)
            if show == "active":
                items = [i for i in items if i.active]
            elif show == "done":
                items = [i for i in items if not i.active]
            if q:
                items = [i for i in items if q.lower() in f"{i.text} {i.details}".lower()]
            ctx["items"] = items
        else:
            ctx["items"] = []
            ctx["lc"] = lic.stats(lic.parse(r))
    except google.GoogleError as e:
        ctx.update(error=str(e), items=[])
    return templates.TemplateResponse(request, "dom/index.html", ctx)
