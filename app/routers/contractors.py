from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..auth import require_user
from ..db import get_db
from ..models import Contractor, Invoice, InvoiceStatus
from ..services import vault_export
from ..services.validators import is_valid_nip, normalize_nip
from ..templating import templates
from .common import flash, pop_flash, redirect

router = APIRouter(prefix="/contractors", dependencies=[Depends(require_user)])

FIELDS = ("name", "short_name", "nip", "vat_ue", "project", "street", "postal_code", "city", "country_code", "email", "phone", "notes")


@router.get("")
def index(request: Request, q: str = "", db: Session = Depends(get_db)):
    stmt = select(Contractor).where(Contractor.active).order_by(Contractor.name)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Contractor.name.ilike(like), Contractor.short_name.ilike(like), Contractor.project.ilike(like), Contractor.nip.like(like.replace("-", "")), Contractor.city.ilike(like)))
    contractors = db.scalars(stmt).all()
    counts = dict(db.execute(
        select(Invoice.buyer_id, func.count()).where(Invoice.status == InvoiceStatus.issued).group_by(Invoice.buyer_id)
    ).all())
    return templates.TemplateResponse(request, "contractors/list.html", {
        "contractors": contractors, "q": q, "counts": counts, "flashes": pop_flash(request),
    })


def _render(request, c, form, error=None, status_code=200):
    return templates.TemplateResponse(request, "contractors/form.html",
                                      {"c": c, "form": form, "error": error, "flashes": pop_flash(request)},
                                      status_code=status_code)


def _form_from(c: Contractor | None) -> dict:
    if c is None:
        return {k: "" for k in FIELDS} | {"split_payment": False}
    return {k: getattr(c, k) or "" for k in FIELDS} | {"split_payment": c.split_payment}


async def _read(request: Request) -> dict:
    f = await request.form()
    return {k: (f.get(k) or "").strip() for k in FIELDS} | {"split_payment": f.get("split_payment") == "on"}


def _validate(db: Session, form: dict, current_id: int | None) -> str | None:
    if not form["name"]:
        return "Nazwa jest wymagana."
    nip = normalize_nip(form["nip"])
    if nip:
        if not is_valid_nip(nip):
            return f"NIP {form['nip']} jest niepoprawny (zła suma kontrolna)."
        dup = db.scalar(select(Contractor).where(Contractor.nip == nip, Contractor.active, Contractor.id != (current_id or 0)))
        if dup:
            return f"Kontrahent z tym NIP już istnieje: {dup.name}."
    form["nip"] = nip or ""
    return None


def _apply(c: Contractor, form: dict) -> None:
    for k in FIELDS:
        setattr(c, k, form[k] or None if k == "nip" else form[k])
    c.country_code = (form["country_code"] or "PL").upper()[:2]
    c.vat_ue = form["vat_ue"].replace(" ", "").upper()
    c.split_payment = form["split_payment"]


@router.get("/new")
def new_form(request: Request):
    return _render(request, None, _form_from(None))


@router.post("/new")
async def create(request: Request, db: Session = Depends(get_db)):
    form = await _read(request)
    if err := _validate(db, form, None):
        return _render(request, None, form, err, 422)
    c = Contractor()
    _apply(c, form)
    db.add(c)
    db.commit()
    vault_export.contractors_in_background()
    flash(request, f"Dodano kontrahenta {c.name}.")
    nxt = request.query_params.get("next") or ""
    if nxt.startswith("/invoices/new") and not nxt.startswith("//"):
        return redirect(f"/invoices/new?buyer_id={c.id}")
    return redirect("/contractors")


@router.get("/{cid}")
def edit_form(cid: int, request: Request, db: Session = Depends(get_db)):
    c = db.get(Contractor, cid) or _404()
    return _render(request, c, _form_from(c))


@router.post("/{cid}")
async def update(cid: int, request: Request, db: Session = Depends(get_db)):
    c = db.get(Contractor, cid) or _404()
    form = await _read(request)
    if err := _validate(db, form, cid):
        return _render(request, c, form, err, 422)
    _apply(c, form)
    db.commit()
    vault_export.contractors_in_background()
    flash(request, "Zapisano kontrahenta. Wystawione faktury zachowują poprzednie dane.")
    return redirect("/contractors")


@router.post("/{cid}/archive")
def archive(cid: int, request: Request, db: Session = Depends(get_db)):
    c = db.get(Contractor, cid) or _404()
    c.active = False  # nie usuwamy — faktury się do niego odwołują
    db.commit()
    vault_export.contractors_in_background()
    flash(request, f"Przeniesiono {c.name} do archiwum.")
    return redirect("/contractors")


def _404():
    raise HTTPException(404, "Nie ma takiego kontrahenta")
