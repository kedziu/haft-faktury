"""Dodaj z plikiem do vault (jak „＋ Dodaj” w aplikacji vault): formularz → plan → zgoda → zapis z weryfikacją."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from ..auth import require_user
from ..services import google, vault_write as svc
from ..templating import templates
from .common import pop_flash

router = APIRouter(prefix="/dodaj", dependencies=[Depends(require_user)])
MAX_FILE = 25 * 1024 * 1024
AREAS = ["Osobiste", "Dom", "Samolot", "Firma"]


def _groups() -> list[tuple[str, list]]:
    return [(a, [t for t in svc.TABS.values() if t.area == a]) for a in AREAS]


@router.get("")
def index(request: Request, tab: str = "Rachunki"):
    tab = tab if tab in svc.TABS else "Rachunki"
    ctx = {"tab": tab, "groups": _groups(), "form": None, "error": None, "flashes": pop_flash(request)}
    try:
        ctx["form"] = svc.form(tab)
    except google.GoogleError as e:
        ctx["error"] = f"Nie udało się odczytać z Google: {e}"
    return templates.TemplateResponse(request, "dodaj/index.html", ctx)


async def _read(request: Request) -> tuple[str, dict, list[dict]]:
    form = await request.form()
    tab = str(form.get("_tab") or "")
    values = {k: str(v) for k, v in form.items() if not k.startswith("_") and isinstance(v, str)}
    files = []
    for up in form.getlist("_files"):
        if isinstance(up, str) or not getattr(up, "filename", ""):
            continue
        data = await up.read()
        if len(data) > MAX_FILE:
            raise svc.VaultError(f"Plik {up.filename} jest większy niż 25 MB")
        files.append({"name": up.filename, "mime": up.content_type or "", "data": data})
    return tab, values, files


@router.post("/plan")
async def plan(request: Request):
    try:
        tab, values, files = await _read(request)
        p = svc.plan(tab, values, files)
        return JSONResponse({k: v for k, v in p.items() if k not in ("folder_parts", "folder_root")})
    except (svc.VaultError, google.GoogleError) as e:
        return JSONResponse({"errors": [str(e)], "warnings": []})


@router.post("/commit")
async def commit(request: Request):
    try:
        tab, values, files = await _read(request)
        return JSONResponse(svc.commit(tab, values, files))
    except (svc.VaultError, google.GoogleError) as e:
        return JSONResponse({"ok": False, "error": str(e)})


# ─────────────── ✈ Lot (LOGBOOK + JourneyBook) ───────────────

@router.get("/lot")
def lot_form(request: Request, pcz: str = ""):
    from ..services import flight_write, poczekalnia
    ctx = {"tab": "✈ Lot", "groups": _groups(), "meta": None, "error": None, "flashes": pop_flash(request), "inbox": None}
    try:
        ctx["meta"] = flight_write.meta()
        if pcz:
            ctx["inbox"] = poczekalnia.lot(pcz)
    except (flight_write.FlightError, google.GoogleError, ValueError) as e:
        ctx["error"] = str(e)
    v = (ctx["inbox"] or {}).get("values") or (ctx["meta"] or {}).get("last") or {}
    if not ctx["inbox"] and ctx["meta"]:
        v = {**v, "date": ctx["meta"]["today"], "time": "", "time2": "", "remarks": ""}
    ctx["v"] = v
    return templates.TemplateResponse(request, "dodaj/lot.html", ctx)


async def _lot_values(request: Request) -> tuple[dict, str]:
    form = await request.form()
    v = {k: str(x) for k, x in form.items() if not k.startswith("_")}
    v["journey"] = "journey" in form
    return v, str(form.get("_pcz") or "")


@router.post("/lot/plan")
async def lot_plan(request: Request):
    from ..services import flight_write
    try:
        v, _ = await _lot_values(request)
        return JSONResponse(flight_write.plan(v))
    except (flight_write.FlightError, google.GoogleError) as e:
        return JSONResponse({"errors": [str(e)], "warnings": []})


@router.post("/lot/commit")
async def lot_commit(request: Request):
    from ..services import flight_write, poczekalnia
    try:
        v, pcz = await _lot_values(request)
        res = poczekalnia.approve_lot(pcz, v) if pcz else flight_write.commit(v)
        return JSONResponse({**res, "pcz": bool(pcz)})
    except (flight_write.FlightError, google.GoogleError, ValueError) as e:
        return JSONResponse({"ok": False, "error": str(e)})
