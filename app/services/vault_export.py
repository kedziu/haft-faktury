"""Dane z kontenera dla Apps Script: pliki JSON w vault/99-system.

  kontrahenci.json        — kontrahenci (baza kontenera) + liczba wystawionych faktur, ostatnia faktura
  gielda-wskazniki.json   — Giełda › Wskaźniki: surowe serie, panele ze „stanem wg progów”, uwagi o danych

Apps Script tylko je czyta (Firma › Kontrahenci, Giełda › Wskaźniki). Plik jest podmieniany w miejscu (ten sam id),
więc poprzednie wersje zostają w historii wersji Dysku. Eksport nigdy nie rzuca: błąd wraca w polu `error`.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import threading
from zoneinfo import ZoneInfo

from . import google

log = logging.getLogger(__name__)
TZ = ZoneInfo("Europe/Warsaw")
FOLDER = "1JzBJnvVCMyCh0aYiD9htTHrlJZ6Yw73k"   # vault/99-system
CONTRACTORS_FILE = "kontrahenci.json"
WSK_FILE = "gielda-wskazniki.json"
_lock = threading.Lock()


def _now() -> str:
    return dt.datetime.now(TZ).isoformat(timespec="minutes")


def _put(name: str, data: dict) -> dict:
    raw = json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")
    with _lock:
        found = [f for f in google.drive_list(name, FOLDER) if f.get("name") == name]
        if found:
            google.drive_update(found[0]["id"], raw, "application/json")
            fid = found[0]["id"]
        else:
            fid = google.drive_upload(name, raw, "application/json", FOLDER)["id"]
    return {"file": name, "id": fid, "bytes": len(raw)}


# ---------------------------------------------------------------- kontrahenci

def contractors_data(db) -> dict:
    from sqlalchemy import func, select

    from ..models import Contractor, Invoice, InvoiceStatus

    stats = {bid: (n, last) for bid, n, last in db.execute(
        select(Invoice.buyer_id, func.count(), func.max(Invoice.issue_date))
        .where(Invoice.status == InvoiceStatus.issued).group_by(Invoice.buyer_id)).all()}
    out = []
    for c in db.scalars(select(Contractor).order_by(Contractor.name)).all():
        n, last = stats.get(c.id, (0, None))
        out.append({
            "name": c.name, "short": c.short_name or "", "nip": c.nip or "", "vatUe": c.vat_ue or "",
            "project": c.project or "", "street": c.street or "", "postal": c.postal_code or "", "city": c.city or "",
            "country": c.country_code or "", "email": c.email or "", "phone": c.phone or "",
            "mpp": bool(c.split_payment), "notes": c.notes or "", "active": bool(c.active),
            "invoices": int(n or 0), "lastInvoice": last.isoformat() if last else "",
        })
    return {"generated": _now(), "source": "haft-faktury", "contractors": out}


def export_contractors(db=None) -> dict:
    try:
        if db is None:
            from ..db import SessionLocal
            with SessionLocal() as s:
                return _put(CONTRACTORS_FILE, contractors_data(s))
        return _put(CONTRACTORS_FILE, contractors_data(db))
    except Exception as e:  # noqa: BLE001 — eksport nie może psuć zapisu kontrahenta
        log.warning("eksport kontrahentów: %s", e)
        return {"error": str(e)}


def contractors_in_background() -> None:
    if not google.TOKEN_FILE.exists():
        return
    threading.Thread(target=export_contractors, daemon=True).start()


# ---------------------------------------------------------------- wskaźniki

def wskazniki_data(now: dt.datetime | None = None) -> dict:
    from . import wskazniki as w
    from .wskazniki import export as ex

    now = now or dt.datetime.now(TZ)
    c = w.db()
    raw, flags = [], []
    for s, (name, freq, unit, div, kind, stale) in ex.RAW.items():
        rows = c.execute("select d,v from obs where s=? order by d desc", (s,)).fetchall()
        if not rows:
            raw.append({"s": s, "name": name, "freq": freq, "unit": unit, "date": "", "last": None})
            flags.append(f"{name} ({s}): brak danych")
            continue
        vals = [r[1] / div for r in rows]
        last = vals[0]
        age = (now.date() - dt.date.fromisoformat(rows[0][0])).days
        pct = round(sum(1 for v in vals if v <= last) / len(vals) * 100)
        raw.append({"s": s, "name": name, "freq": freq, "unit": unit, "date": rows[0][0], "age": age, "last": last,
                    "ch": {str(n): ex._chg(last, vals[n] if len(vals) > n else None, kind) for n in ex.LAGS},
                    "pct": pct, "min": min(vals), "max": max(vals), "stale": age > stale})
        if age > stale:
            flags.append(f"{name} ({s}): ostatnia obserwacja z {rows[0][0]} ({age} dni temu) — dane nieświeże")
        if (pct >= 97 or pct <= 3) and s not in ex.TRENDING:
            flags.append(f"{name} ({s}): skrajna wartość względem własnej historii (percentyl {pct})")
    fetched = c.execute("select max(fetched) from meta").fetchone()[0] if _has_meta(c) else None
    c.close()

    panels = []
    for p in w.panel_list():
        try:
            d = ex._prep(w.panel(p["id"], 400))
        except Exception as e:  # noqa: BLE001
            panels.append({"id": p["id"], "title": p.get("title", p["id"]), "error": str(e)})
            continue
        if d.get("error") or not d.get("series"):
            panels.append({"id": p["id"], "title": d.get("title") or p["id"], "error": d.get("error") or "brak danych"})
            continue
        panels.append({
            "id": p["id"], "title": d["title"], "date": d["date"], "label": d.get("lab") or "",
            "state": ex._state(p["id"], d),
            "series": [{"n": s["n"], "last": s["last"], "ch": {str(n): ex._chg(s["last"], s[f"m{n}"], "abs") for n in ex.LAGS}}
                       for s in d["series"]],
            "table": [r[:2] for r in d.get("tab", []) if len(r) > 1],
        })
    return {"generated": now.isoformat(timespec="minutes"), "fetched": fetched or "", "source": "haft-faktury",
            "flags": flags, "raw": raw, "panels": panels}


def _has_meta(c) -> bool:
    return bool(c.execute("select 1 from sqlite_master where type='table' and name='meta'").fetchone())


def export_wskazniki() -> dict:
    try:
        return _put(WSK_FILE, wskazniki_data())
    except Exception as e:  # noqa: BLE001
        log.warning("eksport wskaźników: %s", e)
        return {"error": str(e)}


def export_all() -> dict:
    return {"kontrahenci": export_contractors(), "wskazniki": export_wskazniki()}
