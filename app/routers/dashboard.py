"""Pulpit: skrót terminów i zobowiązań ze wszystkich sekcji (tylko odczyt)."""
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..auth import require_user
from ..db import get_db
from ..services import dashboard as svc
from ..templating import templates
from .common import pop_flash

router = APIRouter(prefix="/pulpit", dependencies=[Depends(require_user)])


@router.get("")
def index(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse(request, "dashboard.html", {"d": svc.build(db), "flashes": pop_flash(request)})
