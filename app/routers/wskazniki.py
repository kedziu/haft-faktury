"""Giełda › Wskaźniki: API dla panelu (dane z FRED i Yahoo, liczone lokalnie — patrz services/wskazniki)."""
from fastapi import APIRouter, Depends

from ..auth import require_user
from ..services import wskazniki as svc

router = APIRouter(prefix="/gielda/wskazniki/api", dependencies=[Depends(require_user)])


@router.get("/status")
def status():
    return svc.status()


@router.get("/panels")
def panels():
    return svc.panel_list()


@router.get("/panel/{pid}")
def panel(pid: str, bars: int = 1300):
    return svc.panel(pid, bars)


@router.post("/refresh")
def refresh():
    return svc.refresh_now()


@router.get("/opis")
def opis(fresh: bool = False):
    return svc.opis(fresh)
