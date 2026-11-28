"""Narzędzia administracyjne.

  python -m app.cli hash-password          # generuje hash do INVOICE_ADMIN_PASSWORD_HASH
  python -m app.cli load-company plik.json # wczytuje dane sprzedawcy
  python -m app.cli set-series 2026 66     # następna faktura: FV 67/2026
"""
import argparse
import getpass
import json
import secrets
import sys

from .auth import hash_password


def main(argv=None):
    p = argparse.ArgumentParser(prog="app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("hash-password")
    sub.add_parser("gen-secret")
    lc = sub.add_parser("load-company")
    lc.add_argument("path")
    ss = sub.add_parser("set-series")
    ss.add_argument("year", type=int)
    ss.add_argument("last_seq", type=int)
    args = p.parse_args(argv)

    if args.cmd == "hash-password":
        pw = getpass.getpass("Hasło: ")
        if pw != getpass.getpass("Powtórz: "):
            sys.exit("Hasła się różnią.")
        print(hash_password(pw))
    elif args.cmd == "gen-secret":
        print(secrets.token_urlsafe(48))
    elif args.cmd in ("load-company", "set-series"):
        from .db import SessionLocal
        from .services import invoices as svc
        with SessionLocal() as db:
            if args.cmd == "load-company":
                c = svc.get_company(db)
                for k, v in json.load(open(args.path, encoding="utf-8")).items():
                    if not hasattr(c, k):
                        sys.exit(f"Nieznane pole: {k}")
                    setattr(c, k, v)
            else:
                svc.set_series(db, args.year, args.last_seq)
            db.commit()
        print("OK")


if __name__ == "__main__":
    main()
