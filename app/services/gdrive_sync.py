"""Wysyłka wystawionych faktur (od 2026) na Dysk Google według konwencji vault.

Dla faktury: PDF + notatka .md w vault-new/02-firma/faktury-wystawione/RRRR oraz wiersz w zakładce Faktury
(vault-firma). Operacja jest idempotentna: co już jest (plik o tej nazwie, wiersz o tym numerze), tego nie dubluje.
Po zapisie weryfikuje odczytem. Błąd nie psuje wystawiania faktury — stan widać na fakturze i w `gdrive-sync`.
"""
from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Invoice, InvoiceStatus
from . import google
from .calc import summarize
from .labels import country_name

log = logging.getLogger("gdrive_sync")

FOLDER_ROOT = "1nUQ_9cARugxYZdARg7H3peqKzKiO3rmd"  # vault-new/02-firma/faktury-wystawione
FIRMA_SHEET = "1Zie1KZGWrYctc_BXBGi_vrAxGLZ-hjm68ibRoDNKk4Y"  # vault-firma
TAB = "Faktury"
FIRST_YEAR = 2026
_PL = str.maketrans("ąćęłńóśźżĄĆĘŁŃÓŚŹŻ", "acelnoszzACELNOSZZ")


def slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.translate(_PL)).encode("ascii", "ignore").decode()
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", s.lower())).strip("-")


def eligible(inv: Invoice) -> bool:
    return inv.status == InvoiceStatus.issued and bool(inv.number) and inv.issue_date.year >= FIRST_YEAR


def label_name(inv: Invoice) -> str:
    """Kontrahent w nazwie pliku i w arkuszu: projekt (np. Baltic Power), a gdy go brak — nazwa nabywcy."""
    proj = (inv.buyer.project if inv.buyer else "") or ""
    return proj.strip() or (inv.buyer_snapshot or {}).get("short_name") or (inv.buyer_snapshot or {}).get("name", "")


def sheet_number(inv: Invoice) -> str:
    return inv.number.replace("/", "-").replace(" ", "-")


def base_name(inv: Invoice) -> str:
    return f"{inv.issue_date.isoformat()}_fv_{slug(label_name(inv))}_{slug(sheet_number(inv))}"


def money_pl(v: Decimal) -> str:
    return f"{v:,.2f}".replace(",", " ").replace(".", ",")


def dmy(d: date) -> str:
    return d.strftime("%d.%m.%Y")


def make_pdf(db: Session, inv: Invoice) -> bytes:
    from ..ksef.qr import verification_url
    from .invoices import get_company
    from .pdf import render_invoice_pdf
    qr = None
    if inv.ksef_number and inv.ksef_xml:
        qr = verification_url(get_company(db).nip.replace("-", ""), inv.issue_date, inv.ksef_xml.encode("utf-8"))
    return render_invoice_pdf(inv, copy_label="Oryginał", ksef_qr_url=qr)


def make_note(inv: Invoice, pdf_name: str) -> str:
    rows, net, vat, gross = summarize(inv.items, inv.vat_method)
    b, s = inv.buyer_snapshot or {}, inv.seller_snapshot or {}
    cur = inv.currency
    proj = label_name(inv)
    country = country_name(b.get("country_code", "PL"), "pl")
    desc = f"Faktura {inv.number} – {b.get('name', '')} ({proj}), {money_pl(gross)} {cur}"
    items = "\n".join(f"| {i} | {it.name} | {money_pl(it.unit_price_net)} {cur} | {it.quantity:g} |"
                      for i, it in enumerate(inv.items, 1))
    tags = ", ".join(t for t in ("faktura", "wystawiona", "JDG", slug(b.get("name", "")), slug(proj)) if t)
    return f"""---
description: {desc}
plik: "[[{pdf_name}]]"
typ: faktura-wystawiona
kategoria: Faktury
data_dokumentu: {inv.issue_date.isoformat()}
data_wykonania_uslugi: {inv.sale_date.isoformat()}
numer: "{inv.number}"
nabywca: "{b.get('name', '')}"
kraj_nabywcy: {country}
projekt: "{proj}"
kwota_netto: {net:.2f}
kwota_brutto: {gross:.2f}
waluta: {cur}
zrodlo_tekstu: aplikacja faktur (kontener)
tags: [{tags}]
---

# {desc}

Faktura sprzedażowa z JDG wystawiona {dmy(inv.issue_date)} dla {b.get('name', '')} ({country}). Wartość: **{money_pl(net)} {cur} netto**, {money_pl(gross)} {cur} brutto.

## Kluczowe dane

| Pole | Wartość |
|---|---|
| Numer | {inv.number} |
| Data wystawienia | {dmy(inv.issue_date)} |
| Data wykonania usługi | {dmy(inv.sale_date)} |
| Sprzedawca | {s.get('name', '')}, NIP {s.get('nip', '')} |
| Nabywca | {b.get('name', '')}, {b.get('street', '')}, {b.get('postal_code', '')} {b.get('city', '')}, {country} |
| Termin płatności | {dmy(inv.payment_due_date) if inv.payment_due_date else ''} |
{('| Kurs | ' + inv.fx_note + ' |' + chr(10)) if inv.fx_note else ''}
## Pozycje

| Lp. | Usługa | Cena jedn. (netto) | Ilość |
|---|---|---|---|
{items}

**Razem: {money_pl(gross)} {cur}** brutto
"""


@dataclass
class Report:
    number: str
    actions: list[str] = field(default_factory=list)
    error: str = ""


def _find_row(inv: Invoice) -> tuple[int | None, list[list], dict]:
    """(numer wiersza 1-based istniejącego wpisu | None, wszystkie wiersze, indeksy kolumn po nagłówkach)."""
    with google.fresh():
        g = google.sheet_values(FIRMA_SHEET, f"{TAB}!A1:L2000")
    head = [str(h).strip().lower() for h in (g[0] if g else [])]
    col = {k: head.index(k) for k in ("data wystawienia", "kontrahent", "waluta", "numer", "plik") if k in head}
    col["przychód"] = next(i for i, h in enumerate(head) if h.startswith("przych"))
    want = sheet_number(inv)
    for n, r in enumerate(g[1:], start=2):
        if len(r) > col["numer"] and str(r[col["numer"]]).strip() == want:
            return n, g, col
    return None, g, col


def _set_link(row: int, col_idx: int, url: str, name: str) -> None:
    cell = f"{TAB}!{chr(ord('A') + col_idx)}{row}"
    for sep in (",", ";"):
        google.sheet_update(FIRMA_SHEET, cell, [[f'=HYPERLINK("{url}"{sep}"{name}")']], raw=False)
        with google.fresh():
            shown = google.sheet_values(FIRMA_SHEET, cell)
        if shown and shown[0] and not str(shown[0][0]).startswith("#"):
            return
    raise google.GoogleError(f"Nie udało się zapisać linku w {cell} (#ERROR!)")


def sync_invoice(db: Session, inv: Invoice, dry_run: bool = False) -> Report:
    rep = Report(inv.number or "?")
    try:
        base = base_name(inv)
        pdf_name, md_name = base + ".pdf", base + ".md"
        year_folder = FOLDER_ROOT if dry_run else google.drive_folder(str(inv.issue_date.year), FOLDER_ROOT)
        existing = {} if dry_run else {f["name"]: f for f in google.drive_list(pdf_name, year_folder) + google.drive_list(md_name, year_folder)}
        if dry_run:
            years = google._get("https://www.googleapis.com/drive/v3/files", q=f"name = '{inv.issue_date.year}' and '{FOLDER_ROOT}' in parents and trashed = false",
                                fields="files(id)").get("files", [])
            if years:
                year_folder = years[0]["id"]
                existing = {f["name"]: f for f in google.drive_list(pdf_name, year_folder) + google.drive_list(md_name, year_folder)}
            else:
                rep.actions.append(f"utworzyć folder {inv.issue_date.year}")
        # PDF
        want_qr = bool(inv.ksef_number and inv.ksef_xml)
        if pdf_name in existing and want_qr and not inv.gdrive_with_qr:
            pdf_id = existing[pdf_name]["id"]
            if dry_run:
                rep.actions.append(f"podmienić PDF {pdf_name} na wersję z numerem KSeF i kodem QR")
            else:
                data = make_pdf(db, inv)
                google.drive_update(pdf_id, data, "application/pdf")
                chk = google.drive_list(pdf_name, year_folder)
                if not chk or int(chk[0].get("size", 0)) != len(data):
                    raise google.GoogleError("Weryfikacja podmienionego PDF na Dysku nie powiodła się")
                rep.actions.append(f"podmieniono PDF {pdf_name} (wersja z KSeF i QR)")
        elif pdf_name in existing:
            pdf_id = existing[pdf_name]["id"]
            rep.actions.append(f"PDF jest już na Dysku ({pdf_name})")
        elif dry_run:
            pdf_id = ""
            rep.actions.append(f"wgrać PDF {pdf_name}")
        else:
            data = make_pdf(db, inv)
            up = google.drive_upload(pdf_name, data, "application/pdf", year_folder)
            chk = google.drive_list(pdf_name, year_folder)
            if not chk or int(chk[0].get("size", 0)) != len(data):
                raise google.GoogleError("Weryfikacja PDF na Dysku nie powiodła się")
            pdf_id = up["id"]
            rep.actions.append(f"wgrano PDF {pdf_name}")
        # notatka
        if md_name in existing:
            rep.actions.append("notatka .md już jest")
        elif dry_run:
            rep.actions.append(f"wgrać notatkę {md_name}")
        else:
            note = make_note(inv, pdf_name).encode("utf-8")
            google.drive_upload(md_name, note, "text/markdown", year_folder)
            chk = google.drive_list(md_name, year_folder)
            if not chk:
                raise google.GoogleError("Weryfikacja notatki na Dysku nie powiodła się")
            rep.actions.append(f"wgrano notatkę {md_name}")
        # wiersz w arkuszu
        row, grid, col = _find_row(inv)
        url = f"https://drive.google.com/file/d/{pdf_id}/view" if pdf_id else ""
        if row:
            cur = grid[row - 1]
            has_file = len(cur) > col["plik"] and str(cur[col["plik"]]).strip()
            if has_file:
                rep.actions.append(f"wiersz {row} w arkuszu już ma plik")
            elif dry_run:
                rep.actions.append(f"uzupełnić link do pliku w wierszu {row}")
            else:
                _set_link(row, col["plik"], url, pdf_name)
                rep.actions.append(f"uzupełniono link w wierszu {row}")
        elif dry_run:
            rep.actions.append("dopisać wiersz w arkuszu Faktury")
        else:
            idx = next((n for n, r in enumerate(grid[1:], start=1)
                        if len(r) > col["data wystawienia"] and str(r[col["data wystawienia"]]).strip() <= inv.issue_date.isoformat()), len(grid) - 1 + 1)
            gid = google.sheet_gid(FIRMA_SHEET, TAB)
            google.sheet_insert_row(FIRMA_SHEET, gid, idx)
            row = idx + 1
            width = max(col.values()) + 1
            vals = [""] * width
            vals[col["data wystawienia"]] = inv.issue_date.isoformat()
            vals[col["kontrahent"]] = label_name(inv)
            vals[col["waluta"]] = inv.currency
            vals[col["przychód"]] = float(inv.total_net)
            vals[col["numer"]] = sheet_number(inv)
            google.sheet_update(FIRMA_SHEET, f"{TAB}!A{row}:{chr(ord('A') + width - 1)}{row}", [vals], raw=True)
            _set_link(row, col["plik"], url, pdf_name)
            with google.fresh():
                back = google.sheet_values(FIRMA_SHEET, f"{TAB}!A{row}:{chr(ord('A') + width - 1)}{row}")[0]
            if str(back[col["numer"]]) != sheet_number(inv) or str(back[col["data wystawienia"]]) != inv.issue_date.isoformat():
                raise google.GoogleError(f"Weryfikacja wiersza {row} w arkuszu nie powiodła się")
            rep.actions.append(f"dopisano wiersz {row} w arkuszu Faktury")
        if not dry_run and pdf_id:
            inv.gdrive_pdf_id, inv.gdrive_synced_at, inv.gdrive_error = pdf_id, datetime.now(), ""
            inv.gdrive_with_qr = want_qr
            db.commit()
    except Exception as e:  # nie psuje wystawiania faktury
        rep.error = str(e)
        log.exception("gdrive sync %s", inv.number)
        if not dry_run:
            inv.gdrive_error = str(e)[:500]
            db.commit()
    return rep


def sync_all(db: Session, dry_run: bool = False) -> list[Report]:
    invs = db.scalars(select(Invoice).where(Invoice.status == InvoiceStatus.issued).order_by(Invoice.issue_date)).all()
    return [sync_invoice(db, i, dry_run) for i in invs if eligible(i) and not (i.gdrive_synced_at and not dry_run and (i.gdrive_with_qr or not i.ksef_number))]


def sync_in_background(invoice_id: int) -> None:
    """Po wystawieniu: własna sesja, błąd tylko do logu i pola gdrive_error."""
    from ..db import SessionLocal
    with SessionLocal() as db:
        inv = db.get(Invoice, invoice_id)
        if inv and eligible(inv) and google.TOKEN_FILE.exists():
            sync_invoice(db, inv)
            from . import sheet_status   # numer KSeF, termin i status zapłaty w wierszu (dla aplikacji vault)
            res = sheet_status.write(inv)
            if res.get("error"):
                log.warning("sheet status %s: %s", inv.number, res["error"])
