"""Memo: karteczki z zakładki „Memo” w vault-dom (jak widok Memo w aplikacji vault)."""
from fastapi import APIRouter, Depends, Form, Request

from ..auth import require_user
from ..services import dom, google, memo as svc
from ..templating import templates
from .common import flash, pop_flash, redirect

router = APIRouter(prefix="/memo", dependencies=[Depends(require_user)])
PRIO = {"high": 0, "normal": 1, "low": 2}


@router.get("")
def index(request: Request, show: str = "active", q: str = "", refresh: int = 0):
    show = show if show in ("active", "done", "all") else "active"
    ctx = {"show": show, "q": q, "error": None, "flashes": pop_flash(request), "notes": [], "lists": [],
           "colors": [(c, svc.COLOR_HEX[c], svc.COLOR_PL[c]) for c in svc.COLORS], "has_done": False,
           "sheet_url": f"https://docs.google.com/spreadsheets/d/{svc.SHEET_ID}/edit"}
    try:
        p = svc.notes(bool(refresh))
        if not p["cols"]:
            ctx["error"] = "W zakładce Memo nie znaleziono kolumny „title”."
        items = [i for i in p["items"] if show == "all" or (show == "done") == bool(i.done)]
        if q:
            items = [i for i in items if q.lower() in f"{i.title} {i.message}".lower()]
        ctx.update(notes=list(reversed(items)), has_done=bool(p["cols"] and p["cols"]["done"]), total=len(p["items"]))
        if show == "active" and not q:   # karteczki list To-Do / To-Buy, jak w aplikacji vault
            for key, tab in (("todo", "To-Do"), ("tobuy", "To-Buy")):
                try:
                    act = sorted((i for i in dom.lists(tab) if i.active), key=lambda i: PRIO[i.priority])
                    ctx["lists"].append({"key": key, "title": "☑ To-Do" if key == "todo" else "🛒 To-Buy", "items": act})
                except Exception:
                    pass   # brak listy nie psuje tablicy Memo
    except google.GoogleError as e:
        ctx["error"] = f"Nie udało się odczytać z Google: {e}"
    return templates.TemplateResponse(request, "memo/index.html", ctx)


def _back(show: str) -> str:
    return f"/memo?show={show if show in ('active', 'done', 'all') else 'active'}"


@router.post("/add")
def add(request: Request, title: str = Form(""), message: str = Form(""), color: str = Form(""), show: str = Form("active")):
    try:
        n = svc.add(title, message, color)
        flash(request, f"Dodano karteczkę (wiersz {n.row})")
    except Exception as e:
        flash(request, f"Nie zapisano: {e}", "error")
    return redirect(_back(show))


@router.post("/edit")
def edit(request: Request, row: int = Form(...), old_title: str = Form(""), title: str = Form(""), message: str = Form(""),
         color: str | None = Form(None), show: str = Form("active")):
    try:
        svc.edit(row, old_title, title, message, color)
        flash(request, "Zapisano karteczkę")
    except Exception as e:
        flash(request, f"Nie zapisano: {e}", "error")
    return redirect(_back(show))


@router.post("/{action}")
def status(request: Request, action: str, row: int = Form(...), title: str = Form(""), show: str = Form("active")):
    if action not in ("done", "undo"):
        return redirect("/memo")
    try:
        svc.set_done(row, title, undo=action == "undo")
        flash(request, "Karteczka oznaczona jako gotowa" if action == "done" else "Przywrócono karteczkę")
    except Exception as e:
        flash(request, f"Nie zapisano: {e}", "error")
    return redirect(_back(show))
