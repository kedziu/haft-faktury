"""Narzędzia administracyjne.

  python -m app.cli hash-password          # generuje hash do INVOICE_ADMIN_PASSWORD_HASH
  python -m app.cli load-company plik.json # wczytuje dane sprzedawcy
  python -m app.cli set-series 2026 66     # następna faktura: FV 67/2026
  python -m app.cli init-admin --out /root/invoice-admin.pw  # losowe hasło → hash do .env, hasło do pliku
  python -m app.cli password-from-file /root/invoice-admin.pw # hash z hasła zapisanego w pliku
  echo '{...}' | python -m app.cli load-company -              # dane firmy ze stdin
  python -m app.cli import-contractors lista.txt [--dry-run]   # import kontrahentów (TSV z eFakturki)
  python -m app.cli delete-test-invoice "FV 1/2026" --yes      # usuwa OSTATNIĄ testową fakturę i cofa licznik
  python -m app.cli ksef-check                                 # test logowania tokenem do KSeF (bez wysyłania faktur)
  python -m app.cli ksef-test-token                            # TYLKO środowisko TEST: generuje token testowy i zapisuje w .env
  python -m app.cli import-ksef --from 2026-02-01 [--to RRRR-MM-DD] [--dry-run]  # import faktur sprzedażowych z KSeF
  python -m app.cli import-json plik.json [--dry-run]          # import własnych faktur z JSON (np. przepisanych z arkusza)
  python -m app.cli set-due-days 7                             # domyślny termin płatności + uzupełnia brakujące terminy na wystawionych fakturach
  python -m app.cli set-language 01/2026 en                    # język wydruku wystawionej faktury (pl | en)
  python -m app.cli set-project "Brunel" "Baltic Power"        # ustawia pole Projekt kontrahentom o nazwie zawierającej tekst
  python -m app.cli wipe-data --yes [--reset-series]           # kasuje WSZYSTKIE faktury, płatności i kontrahentów
  python -m app.cli google-auth-url                            # adres logowania do Google (Drive + Sheets)
  python -m app.cli google-auth-code "http://localhost/?code=…" # zapisuje token po zalogowaniu
  python -m app.cli gdrive-sync [--dry-run]                    # wysyła na Dysk faktury 2026+ (PDF, notatka .md, wiersz w arkuszu)
  python -m app.cli purchases-to-vault [--year 2026] [--dry-run] # faktury zakupowe KSeF → zakładka Faktury kosztowe
  python -m app.cli vault-export                               # kontrahenci.json i gielda-wskazniki.json → vault/99-system (dla Apps Script)
  python -m app.cli sheet-status                               # KSeF / termin / „Zapłacono” w zakładce Faktury dla faktur 2026+
  python -m app.cli health-sync [--dry-run]                    # zegarek (Health Sync na Dysku) → BIO i Treningi, stare pliki do archiwum
  python -m app.cli google-check                               # test: czyta arkusz vault-osobiste
"""
import argparse
import getpass
import json
import secrets
import os
import sys
from datetime import date
from pathlib import Path

from .auth import hash_password
from .config import BASE_DIR


def set_env_var(key: str, value: str, env_path: Path = BASE_DIR / ".env") -> None:
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    out, found = [], False
    for line in lines:
        if line.startswith(f"{key}="):
            out.append(f"{key}={value}")
            found = True
        else:
            out.append(line)
    if not found:
        out.append(f"{key}={value}")
    env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    os.chmod(env_path, 0o600)


def main(argv=None):
    p = argparse.ArgumentParser(prog="app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("hash-password")
    sub.add_parser("gen-secret")
    ia = sub.add_parser("init-admin")
    ia.add_argument("--out", required=True, help="plik, do którego trafi hasło (chmod 600)")
    ic = sub.add_parser("import-contractors")
    ic.add_argument("path")
    ic.add_argument("--dry-run", action="store_true")
    dt = sub.add_parser("delete-test-invoice")
    dt.add_argument("number")
    dt.add_argument("--yes", action="store_true", help="potwierdzenie usunięcia")
    dt.add_argument("--allow-import", action="store_true", help="pozwól usunąć też fakturę z importu")
    sub.add_parser("ksef-check")
    sub.add_parser("google-auth-url")
    ga = sub.add_parser("google-auth-code")
    ga.add_argument("redirected", help="adres z paska po zalogowaniu (http://localhost/?code=…) lub sam kod")
    sub.add_parser("google-check")
    hs = sub.add_parser("health-sync")
    hs.add_argument("--dry-run", action="store_true", help="tylko pokaż, co zostałoby zrobione")
    gs = sub.add_parser("gdrive-sync")
    gs.add_argument("--dry-run", action="store_true", help="tylko pokaż, co zostałoby zrobione")
    pv = sub.add_parser("purchases-to-vault", help="faktury zakupowe z KSeF → zakładka Faktury kosztowe (vault-firma)")
    pv.add_argument("--year", type=int, help="tylko ten rok wystawienia")
    pv.add_argument("--dry-run", action="store_true", help="tylko pokaż, co zostałoby zrobione")
    sub.add_parser("vault-export", help="kontrahenci.json i gielda-wskazniki.json → vault/99-system (dla Apps Script)")
    sub.add_parser("sheet-status", help="wpisz numer KSeF, termin i status zapłaty w zakładce Faktury (vault-firma)")
    sp = sub.add_parser("set-project")
    sp.add_argument("name_contains")
    sp.add_argument("project")
    nb = sub.add_parser("nbp-rate")
    nb.add_argument("currency")
    nb.add_argument("sale_date", help="RRRR-MM-DD")
    sl = sub.add_parser("set-language")
    sl.add_argument("number")
    sl.add_argument("lang", choices=["pl", "en"])
    su = sub.add_parser("set-unit", help="ustaw miarę (jednostkę) we wszystkich pozycjach faktury")
    su.add_argument("number")
    su.add_argument("unit")
    ip_ = sub.add_parser("import-purchases", help="pobierz faktury zakupowe (nabywca) z KSeF")
    ip_.add_argument("--from", dest="date_from", default="2026-02-01")
    ip_.add_argument("--to", dest="date_to")
    sub.add_parser("show-purchases")
    sub.add_parser("wipe-purchases", help="usuń wszystkie zaimportowane faktury zakupowe (do ponownego importu)")
    it_ = sub.add_parser("import-taxes", help="wczytaj miesięczne ZUS/PIT/VAT z JSON (nie nadpisuje istniejących okresów)")
    it_.add_argument("path")
    wt = sub.add_parser("wipe-taxes", help="usuń okresy podatkowe sprzed podanego roku")
    wt.add_argument("--before", type=int, required=True)
    sf = sub.add_parser("set-fx", help="uzupełnij kurs NBP (dzień przed datą sprzedaży) na fakturze w obcej walucie")
    sf.add_argument("number", help="numer faktury albo ALL (wszystkie w walucie bez kursu)")
    sub.add_parser("show-bank")
    vf = sub.add_parser("validate-fa3", help="zbuduj XML FA(3) faktury i sprawdź ze schematem (bez wysyłki)")
    vf.add_argument("number")
    sd = sub.add_parser("set-due-days")
    sd.add_argument("days", type=int)
    ij = sub.add_parser("import-json")
    ij.add_argument("path")
    ij.add_argument("--dry-run", action="store_true")
    ik = sub.add_parser("import-ksef")
    ik.add_argument("--from", dest="date_from", required=True, help="RRRR-MM-DD, początek (data wystawienia)")
    ik.add_argument("--to", dest="date_to", help="RRRR-MM-DD, domyślnie dziś")
    ik.add_argument("--dry-run", action="store_true")
    sub.add_parser("ksef-test-token")
    wd = sub.add_parser("wipe-data")
    wd.add_argument("--yes", action="store_true", help="potwierdzenie (nieodwracalne)")
    wd.add_argument("--reset-series", action="store_true", help="wyzeruj liczniki numeracji")
    wh = sub.add_parser("wipe-history", help="usuwa faktury sprzed 2026 i błędnie założonych kontrahentów historii")
    wh.add_argument("--yes", action="store_true")
    pf = sub.add_parser("password-from-file")
    pf.add_argument("path")
    lc = sub.add_parser("load-company")
    lc.add_argument("path")
    ss = sub.add_parser("set-series")
    ss.add_argument("year", type=int)
    ss.add_argument("last_seq", type=int)
    sub.add_parser("wskazniki-opis", help="sprawdź odczyt opisu Groka z Dysku (bez treści)")
    sub.add_parser("wskazniki-snapshot", help="wypisz (JSON, tylko odczyt) bieżące wartości paneli Giełda › Wskaźniki")
    we = sub.add_parser("wskazniki-export", help="wygeneruj pliki .md dla Groka (dane, wiedza, instrukcja) do katalogu")
    we.add_argument("--out", required=True)
    we.add_argument("--only", choices=["dane", "wiedza", "instrukcja"], help="tylko jeden plik")
    args = p.parse_args(argv)

    if args.cmd == "wskazniki-export":
        from pathlib import Path
        from .services.wskazniki import export
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        for name, text in export.build_all().items():
            if args.only and args.only not in name:
                continue
            (out / name).write_text(text, encoding="utf-8")
            print(f"{out / name}  ({len(text)} znaków)")
        return 0

    if args.cmd == "wskazniki-opis":
        from .services import wskazniki as w
        r = w.opis(True)
        print({k: (len(v) if k == "body" else v) for k, v in r.items()})
        return 0

    if args.cmd == "wskazniki-snapshot":
        import json
        from .services import wskazniki as w
        print(json.dumps(w.snapshot(), ensure_ascii=False))
        return 0

    if args.cmd == "hash-password":
        pw = getpass.getpass("Hasło: ")
        if pw != getpass.getpass("Powtórz: "):
            sys.exit("Hasła się różnią.")
        print(hash_password(pw))
    elif args.cmd == "gen-secret":
        print(secrets.token_urlsafe(48))
    elif args.cmd == "init-admin":
        pw = secrets.token_urlsafe(12)
        set_env_var("INVOICE_ADMIN_PASSWORD_HASH", hash_password(pw))
        out = Path(args.out)
        out.touch(mode=0o600, exist_ok=True)
        out.write_text(pw + "\n", encoding="utf-8")
        os.chmod(out, 0o600)
        print(f"Hasło zapisane w {out}. Zrestartuj usługę: systemctl restart invoice")
    elif args.cmd == "delete-test-invoice":
        from .db import SessionLocal
        from .services.invoices import delete_test_invoice
        if not args.yes:
            sys.exit("Dodaj --yes, żeby potwierdzić usunięcie.")
        with SessionLocal() as db:
            delete_test_invoice(db, args.number, allow_import=args.allow_import)
            db.commit()
        print(f"Usunięto {args.number}, licznik cofnięty.")
    elif args.cmd == "ksef-test-token":
        from ksef2 import Client, Environment
        from .db import SessionLocal
        from .services.invoices import get_company
        with SessionLocal() as db:
            nip = get_company(db).nip
        if not nip:
            sys.exit("Najpierw wpisz NIP firmy w ustawieniach aplikacji.")
        auth = Client(Environment.TEST).authentication.with_test_certificate(nip=nip)
        tok = auth.tokens.generate(permissions=["invoice_read", "invoice_write"], description="haft-faktury (test)")
        secret = tok.token  # KSeF pokazuje go tylko raz
        set_env_var("INVOICE_KSEF_ENV", "test")
        set_env_var("INVOICE_KSEF_TOKEN", secret)
        tok.wait()
        print(f"Token testowy dla NIP {nip} zapisany w .env (INVOICE_KSEF_ENV=test). Zrestartuj usługę: systemctl restart invoice")
    elif args.cmd == "import-ksef":
        from datetime import date as _date
        from .db import SessionLocal
        from .ksef.client import SdkGateway
        from .services.invoices import get_company
        from .services.ksef_import import import_xml_invoices
        d_from = _date.fromisoformat(args.date_from)
        d_to = _date.fromisoformat(args.date_to) if args.date_to else _date.today()
        with SessionLocal() as db:
            gw = SdkGateway(get_company(db).nip)
            report = import_xml_invoices(db, gw.iter_seller_invoices(d_from, d_to, on_wait=print))
            print(report.summary())
            if args.dry_run:
                db.rollback()
                print("(dry-run — nic nie zapisano)")
            else:
                db.commit()
    elif args.cmd == "import-json":
        from .db import SessionLocal
        from .services.json_import import import_invoices as import_json
        with SessionLocal() as db:
            res = import_json(db, json.loads(Path(args.path).read_text(encoding="utf-8")))
            print(f"Zaimportowano: {len(res['imported'])}: " + "; ".join(res["imported"]))
            print(f"Pominięto (już są): {len(res['skipped'])}. Liczniki: {res['series']}")
            if args.dry_run:
                db.rollback()
                print("(dry-run — nic nie zapisano)")
            else:
                db.commit()
    elif args.cmd == "validate-fa3":
        from sqlalchemy import select
        from .db import SessionLocal
        from .models import Invoice
        from .ksef.fa3 import build_fa3_xml, validate
        from .services.invoices import seller_snapshot, get_company
        with SessionLocal() as db:
            inv = db.scalar(select(Invoice).where(Invoice.number == args.number))
            if inv is None:
                sys.exit(f"Nie ma faktury {args.number}")
            if inv.ksef_xml is None:
                inv.seller_snapshot = seller_snapshot(get_company(db))
            errors = validate(build_fa3_xml(inv))
            db.rollback()
            print("XML zgodny ze schematem FA(3)" if not errors else "BŁĘDY: " + "; ".join(errors[:5]))
            print(f"Faktura {inv.number}: {inv.total_gross} {inv.currency}, nabywca {inv.buyer_snapshot['name']}, KSeF: {inv.ksef_status.value}")
    elif args.cmd == "set-unit":
        from sqlalchemy import select
        from .db import SessionLocal
        from .models import Invoice
        with SessionLocal() as db:
            inv = db.scalar(select(Invoice).where(Invoice.number == args.number))
            if inv is None:
                sys.exit(f"Nie ma faktury {args.number}")
            if inv.ksef_xml is not None:
                sys.exit("Faktura jest już w KSeF — nie zmieniam.")
            for it in inv.items:
                it.unit = args.unit
            db.commit()
            print(f"{inv.number}: miara = {args.unit} ({len(inv.items)} poz.)")
    elif args.cmd == "import-purchases":
        from datetime import date as _d
        from .db import SessionLocal
        from .ksef.client import get_gateway
        from .services.invoices import get_company
        from .services.purchases import sync_purchases
        with SessionLocal() as db:
            nip = get_company(db).nip.replace("-", "")
            rep = sync_purchases(db, get_gateway(nip), _d.fromisoformat(args.date_from),
                                 _d.fromisoformat(args.date_to) if args.date_to else None)
            print(rep.summary())
    elif args.cmd == "wipe-purchases":
        from sqlalchemy import delete
        from .db import SessionLocal
        from .models import PurchaseInvoice
        with SessionLocal() as db:
            n = db.execute(delete(PurchaseInvoice)).rowcount
            db.commit()
            print(f"Usunięto faktur zakupowych: {n}")
    elif args.cmd == "show-purchases":
        from sqlalchemy import select
        from .db import SessionLocal
        from .models import PurchaseInvoice
        with SessionLocal() as db:
            for p in db.scalars(select(PurchaseInvoice).order_by(PurchaseInvoice.issue_date)):
                print(p.number, p.issue_date, p.seller_name, p.seller_nip, p.total_gross, p.currency, p.ksef_number)
    elif args.cmd == "import-taxes":
        from decimal import Decimal as D
        from sqlalchemy import select
        from .db import SessionLocal
        from .models import TaxPeriod
        data = json.loads(Path(args.path).read_text(encoding="utf-8"))["periods"]
        with SessionLocal() as db:
            have = set(db.scalars(select(TaxPeriod.period)))
            n = 0
            for r in data:
                if r["period"] in have:
                    continue
                db.add(TaxPeriod(period=r["period"], paid=bool(r.get("paid")), note=r.get("note", ""),
                                 **{k: (D(str(r[k])) if r.get(k) is not None else None) for k in ("zus", "pit", "vat")}))
                n += 1
            db.commit()
            print(f"Zaimportowano okresów: {n}, pominięto istniejące: {len(data) - n}")
    elif args.cmd == "wipe-taxes":
        from sqlalchemy import delete
        from .db import SessionLocal
        from .models import TaxPeriod
        with SessionLocal() as db:
            n = db.execute(delete(TaxPeriod).where(TaxPeriod.period < f"{args.before:04d}")).rowcount
            db.commit()
            print(f"Usunięto okresów sprzed {args.before}: {n}")
    elif args.cmd == "set-fx":
        from sqlalchemy import select
        from .db import SessionLocal
        from .models import Invoice
        from .services import nbp
        with SessionLocal() as db:
            if args.number.upper() == "ALL":
                invs = list(db.scalars(select(Invoice).where(Invoice.currency != "PLN", Invoice.fx_rate.is_(None),
                                                             Invoice.ksef_xml.is_(None)).order_by(Invoice.issue_date)))
            else:
                one = db.scalar(select(Invoice).where(Invoice.number == args.number))
                if one is None:
                    sys.exit(f"Nie ma faktury {args.number}")
                invs = [one]
            for inv in invs:
                if inv.currency == "PLN":
                    print(f"{inv.number}: faktura w PLN — pomijam")
                    continue
                try:
                    r = nbp.fetch_rate(inv.currency, inv.sale_date)
                except nbp.NbpError as e:
                    print(f"{inv.number} ({inv.issue_date}): BŁĄD {e}")
                    continue
                inv.fx_rate, inv.fx_note = r.rate, r.note
                db.commit()
                print(f"{inv.number} ({inv.issue_date}): 1 {inv.currency} = {r.rate} PLN ({r.note})")
    elif args.cmd == "show-bank":
        from sqlalchemy import select
        from .db import SessionLocal
        from .models import Invoice
        from .services.invoices import get_company
        with SessionLocal() as db:
            c = get_company(db)
            print("Ustawienia:", repr(c.bank_name), repr(c.bank_account), "VAT:", repr(c.vat_bank_account))
            for inv in db.scalars(select(Invoice)):
                sn = inv.seller_snapshot or {}
                print(inv.number or "szkic", inv.status.value, "ksef:", bool(inv.ksef_number), bool(inv.ksef_xml),
                      repr(sn.get("bank_account")), repr(sn.get("vat_bank_account")))
    elif args.cmd == "set-due-days":
        from datetime import timedelta
        from sqlalchemy import select
        from .db import SessionLocal
        from .models import Invoice, InvoiceStatus
        from .services.invoices import get_company
        with SessionLocal() as db:
            get_company(db).default_payment_days = args.days
            n = 0
            for inv in db.scalars(select(Invoice).where(Invoice.status == InvoiceStatus.issued,
                                                         Invoice.payment_due_date.is_(None))):
                inv.payment_due_date = inv.issue_date + timedelta(days=args.days)
                n += 1
            db.commit()
        print(f"Domyślny termin: {args.days} dni; uzupełniono termin na {n} fakturach.")
    elif args.cmd == "set-language":
        from sqlalchemy import select
        from .db import SessionLocal
        from .models import Invoice
        with SessionLocal() as db:
            inv = db.scalar(select(Invoice).where(Invoice.number == args.number))
            if inv is None:
                sys.exit(f"Nie ma faktury {args.number}")
            inv.language = args.lang
            db.commit()
        print(f"{args.number}: język wydruku = {args.lang}")
    elif args.cmd == "nbp-rate":
        from datetime import date as _d
        from .services.nbp import fetch_rate
        r = fetch_rate(args.currency, _d.fromisoformat(args.sale_date))
        print(f"{r.rate} — {r.note}")
    elif args.cmd == "google-auth-url":
        from .services import google
        print(google.auth_url())
    elif args.cmd == "google-auth-code":
        from .services import google
        google.exchange_code(args.redirected)
        print("Token Google zapisany w secrets/google_token.json")
    elif args.cmd == "health-sync":
        from .services import health_sync
        rep = health_sync.run(dry=args.dry_run)
        print("\n".join(rep["changes"] + ["UWAGA: " + w for w in rep["warnings"]]) or "Arkusz bez zmian")
        print(f"Pliki do archiwum: {rep['archived']}" + (" (podgląd, nic nie zapisano)" if args.dry_run else ""))
        if not rep["ok"]:
            sys.exit("BŁĄD: " + rep["error"])
    elif args.cmd == "gdrive-sync":
        from .db import SessionLocal
        from .services import gdrive_sync
        with SessionLocal() as db:
            reps = gdrive_sync.sync_all(db, dry_run=args.dry_run)
        for r in reps:
            print(f"{r.number}: " + ("BŁĄD " + r.error if r.error else "; ".join(r.actions)))
        print(f"Razem: {len(reps)} faktur" + (" (podgląd, nic nie zapisano)" if args.dry_run else ""))
    elif args.cmd == "purchases-to-vault":
        from datetime import date as _d
        from sqlalchemy import select
        from .db import SessionLocal
        from .models import PurchaseInvoice
        from .services import purchase_sheet
        with SessionLocal() as db:
            q = select(PurchaseInvoice).order_by(PurchaseInvoice.issue_date)
            if args.year:
                q = q.where(PurchaseInvoice.issue_date >= _d(args.year, 1, 1), PurchaseInvoice.issue_date <= _d(args.year, 12, 31))
            for p in db.scalars(q).all():
                try:
                    r = purchase_sheet.write(p, dry_run=args.dry_run)
                    print(f"{p.issue_date} {p.seller_name} {p.number}: {r['action']} wiersz {r['row']} {sorted(r['cells'])}")
                except Exception as e:
                    print(f"{p.issue_date} {p.seller_name} {p.number}: BŁĄD {e}")
        if args.dry_run:
            print("(podgląd — nic nie zapisano)")
    elif args.cmd == "vault-export":
        from .services import vault_export
        for k, v in vault_export.export_all().items():
            print(f"{k}: {v}")
    elif args.cmd == "sheet-status":
        from sqlalchemy import select
        from .db import SessionLocal
        from .models import Invoice, InvoiceStatus
        from .services import sheet_status
        with SessionLocal() as db:
            invs = db.scalars(select(Invoice).where(Invoice.status == InvoiceStatus.issued).order_by(Invoice.issue_date)).all()
            for inv in invs:
                res = sheet_status.write(inv)
                if "skipped" not in res or "brak wiersza" in res.get("skipped", ""):
                    print(f"{inv.number}: {res}")
    elif args.cmd == "google-check":
        from .services import google
        ss = "13lAg_GuDJ1JihevnGfZyenWDGw8R6Z85zvI9UOEen-M"  # vault-osobiste
        print("Zakładki:", ", ".join(google.sheet_titles(ss)))
        for tab in ("Dokumenty", "Zdrowie"):
            rows = google.sheet_values(ss, tab + "!A1:F4")
            print(tab, "→", rows[:3])
    elif args.cmd == "set-project":
        from sqlalchemy import select
        from .db import SessionLocal
        from .models import Contractor
        with SessionLocal() as db:
            rows = db.scalars(select(Contractor).where(Contractor.name.ilike(f"%{args.name_contains}%"))).all()
            for c in rows:
                c.project = args.project
            db.commit()
        print(f"Ustawiono projekt „{args.project}”: " + ", ".join(c.name for c in rows) if rows else "Nie znaleziono kontrahenta.")
    elif args.cmd == "ksef-check":
        from .config import settings
        from .db import SessionLocal
        from .ksef.client import SdkGateway
        from .services.invoices import get_company
        with SessionLocal() as db:
            nip = get_company(db).nip
        print(f"Środowisko: {settings.ksef_env}, NIP: {nip}, token: {'ustawiony' if settings.ksef_token else 'BRAK'}")
        gw = SdkGateway(nip)
        auth = gw._auth()
        print("OK — uwierzytelnienie tokenem działa.")
        from datetime import datetime, timedelta
        from ksef2.models import InvoicesFilter
        now = datetime.now()
        for role in ("seller", "buyer"):
            try:
                f = InvoicesFilter(role=role, date_type="issue_date", date_from=now - timedelta(days=89), date_to=now)
                n = sum(1 for _ in auth.invoices.search(f))
                print(f"Faktury (rola: {role}) z ostatnich 89 dni: {n}")
            except Exception as e:
                print(f"Zapytanie o faktury (rola: {role}) nie powiodło się: {type(e).__name__}: {e}")
    elif args.cmd == "wipe-data":
        from .db import SessionLocal
        from .services.invoices import wipe_data
        if not args.yes:
            sys.exit("Dodaj --yes, żeby potwierdzić nieodwracalne usunięcie faktur i kontrahentów.")
        with SessionLocal() as db:
            counts = wipe_data(db, reset_series=args.reset_series)
            db.commit()
        print("Usunięto: " + ", ".join(f"{k}={v}" for k, v in counts.items()))
    elif args.cmd == "wipe-history":
        from sqlalchemy import select
        from .db import SessionLocal
        from .models import Contractor, Invoice
        if not args.yes:
            sys.exit("Dodaj --yes, żeby potwierdzić usunięcie faktur sprzed 2026.")
        wrong = {"Brunel Polska Sp. z o.o.", "GE Japan", "GE Vietnam", "GE EU"}
        with SessionLocal() as db:
            old = list(db.scalars(select(Invoice).where(Invoice.issue_date < date(2026, 1, 1))))
            for inv in old:
                db.delete(inv)
            db.flush()
            gone = 0
            for c in db.scalars(select(Contractor).where(Contractor.name.in_(wrong))):
                if not c.invoices:
                    db.delete(c)
                    gone += 1
            db.commit()
        print(f"Usunięto faktur: {len(old)}, kontrahentów: {gone}")
    elif args.cmd == "password-from-file":
        pw = Path(args.path).read_text(encoding="utf-8").strip()
        if len(pw) < 8:
            sys.exit("Hasło w pliku jest krótsze niż 8 znaków — popraw plik i uruchom ponownie.")
        set_env_var("INVOICE_ADMIN_PASSWORD_HASH", hash_password(pw))
        print(f"Ustawiono hasło z pliku ({len(pw)} znaków). Zrestartuj usługę: systemctl restart invoice")
    elif args.cmd == "import-contractors":
        from .db import SessionLocal
        from .services.importer import import_contractors, parse_tsv
        text = sys.stdin.read() if args.path == "-" else Path(args.path).read_text(encoding="utf-8")
        with SessionLocal() as db:
            report = import_contractors(db, parse_tsv(text))
            print(report.summary())
            if args.dry_run:
                db.rollback()
                print("(dry-run — nic nie zapisano)")
            else:
                db.commit()
    elif args.cmd in ("load-company", "set-series"):
        from .db import SessionLocal
        from .services import invoices as svc
        with SessionLocal() as db:
            if args.cmd == "load-company":
                c = svc.get_company(db)
                src = sys.stdin if args.path == "-" else open(args.path, encoding="utf-8")
                for k, v in json.load(src).items():
                    if not hasattr(c, k):
                        sys.exit(f"Nieznane pole: {k}")
                    setattr(c, k, v)
            else:
                svc.set_series(db, args.year, args.last_seq)
            db.commit()
        print("OK")


if __name__ == "__main__":
    main()
