"""Dom: vault-dom z Google Sheets (odczyt; To-Do / To-Buy także zapis)."""
from decimal import Decimal

from fastapi import APIRouter, Depends, Form, Request

from ..auth import require_user
from ..services import dom as svc, google, liczniki as lic
from ..templating import templates
from .common import flash, pop_flash, redirect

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


LIST_TABS = {"todo": "To-Do", "tobuy": "To-Buy"}


def _back(tab: str, show: str = "active") -> str:
    return f"/dom?tab={tab}&show={show if show in ('active', 'done', 'all') else 'active'}"


@router.post("/list/add")
def list_add(request: Request, tab: str = Form(...), text: str = Form(""), details: str = Form(""),
             prio: str = Form("normal"), show: str = Form("active")):
    if tab not in LIST_TABS:
        return redirect("/dom")
    try:
        r = svc.list_add(LIST_TABS[tab], text, details, prio)
        flash(request, f"Dodano do {r['tab']} (wiersz {r['row']})")
    except Exception as e:
        flash(request, f"Nie zapisano: {e}", "error")
    return redirect(_back(tab, show))


@router.post("/list/{action}")
def list_status(request: Request, action: str, tab: str = Form(...), row: int = Form(...), text: str = Form(""),
                show: str = Form("active")):
    if tab not in LIST_TABS or action not in ("done", "undo"):
        return redirect("/dom")
    try:
        (svc.list_done if action == "done" else svc.list_undo)(LIST_TABS[tab], row, text)
        flash(request, "Oznaczono jako zrobione" if action == "done" else "Przywrócono do aktywnych")
    except Exception as e:
        flash(request, f"Nie zapisano: {e}", "error")
    return redirect(_back(tab, show))
