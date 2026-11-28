"""Import kontrahentów z listy eksportowanej z eFakturki (kolumny rozdzielone tabulatorem):

  Lp. | Nazwa skrócona | Nazwa pełna | Adres | Kod pocztowy | Miejscowość | NIP/PESEL

Zasady:
  * wiersze bez numeru porządkowego (nagłówek, puste) są pomijane,
  * duplikaty NIP w pliku i NIP-y już obecne w bazie są pomijane (pierwsze wystąpienie wygrywa);
    kontrahenci bez NIP są porównywani po nazwie,
  * niepoprawny NIP nie trafia do pola NIP — zostaje zapisany w notatkach do ręcznej weryfikacji.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Contractor
from .validators import is_valid_nip, normalize_nip

ROW_RE = re.compile(r"^\d+\.$")


@dataclass
class ImportReport:
    added: list[str] = field(default_factory=list)
    skipped_existing: list[str] = field(default_factory=list)
    skipped_duplicate: list[str] = field(default_factory=list)
    invalid_nip: list[str] = field(default_factory=list)
    incomplete_address: list[str] = field(default_factory=list)

    def summary(self) -> str:
        lines = [f"Dodano: {len(self.added)}"]
        for label, items in (("Pominięto — już w bazie", self.skipped_existing),
                             ("Pominięto — duplikat w pliku", self.skipped_duplicate),
                             ("Bez NIP (niepoprawny, w notatkach)", self.invalid_nip),
                             ("Niepełny adres", self.incomplete_address)):
            if items:
                lines.append(f"{label}: {len(items)}")
                lines += [f"  - {x}" for x in items]
        return "\n".join(lines)


def parse_tsv(text: str) -> list[dict]:
    rows = []
    for line in text.splitlines():
        parts = [p.strip() for p in line.split("\t")]
        if len(parts) < 7 or not ROW_RE.match(parts[0]):
            continue
        rows.append({
            "lp": parts[0].rstrip("."), "short_name": parts[1], "name": parts[2] or parts[1],
            "street": parts[3], "postal_code": parts[4], "city": parts[5], "nip_raw": parts[6],
        })
    return rows


def import_contractors(db: Session, rows: list[dict]) -> ImportReport:
    report = ImportReport()
    existing = set(db.scalars(select(Contractor.nip).where(Contractor.nip.is_not(None))))
    existing_names_no_nip = {n.casefold() for n in db.scalars(select(Contractor.name).where(Contractor.nip.is_(None)))}
    seen: set[str] = set()
    for r in rows:
        label = f"{r['lp']}. {r['name']}"
        nip = normalize_nip(r["nip_raw"])
        notes = ""
        if nip and not is_valid_nip(nip):
            report.invalid_nip.append(f"{label} (w pliku: {r['nip_raw']})")
            notes = f"Import: niepoprawny NIP w pliku źródłowym: {r['nip_raw']}"
            nip = None
        if nip in existing or (not nip and r["name"].casefold() in existing_names_no_nip):
            report.skipped_existing.append(label)
            continue
        if nip and nip in seen:
            report.skipped_duplicate.append(f"{label} (NIP {nip})")
            continue
        if not r["postal_code"] or not r["city"]:
            report.incomplete_address.append(label)
        if nip:
            seen.add(nip)
        else:
            existing_names_no_nip.add(r["name"].casefold())
        db.add(Contractor(name=r["name"], short_name=r["short_name"], nip=nip, street=r["street"],
                          postal_code=r["postal_code"], city=r["city"], notes=notes))
        report.added.append(label)
    db.flush()
    return report
