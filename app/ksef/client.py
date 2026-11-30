"""Brama do API KSeF 2.0 — cienka warstwa na oficjalnym SDK `ksef2`.

Przepływ wysyłki: uwierzytelnienie tokenem KSeF → sesja interaktywna FA(3) → wysłanie zaszyfrowanej faktury
→ oczekiwanie na numer KSeF → pobranie UPO → zamknięcie sesji.
Token czytany wyłącznie z .env (INVOICE_KSEF_TOKEN), nigdy z bazy.
Reszta aplikacji zna tylko protokół `Gateway`, więc w testach podstawiamy atrapę.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol

from ..config import settings


class KsefNotConfigured(RuntimeError):
    pass


class KsefRejected(Exception):
    """KSeF odrzucił fakturę (błąd trwały — ponowna wysyłka tego samego XML nic nie da)."""


@dataclass
class SendResult:
    reference: str
    ksef_number: str
    upo: str | None = None


class Gateway(Protocol):
    def send(self, xml: bytes) -> SendResult: ...
    def find_ksef_number(self, invoice_number: str, issue_date: date) -> str | None: ...


class SdkGateway:
    """Implementacja na `ksef2`. Nie była uruchamiana z prawdziwym tokenem — pierwszy test na środowisku TEST."""

    def __init__(self, nip: str, token: str | None = None, env: str | None = None):
        self.token = token or settings.ksef_token
        self.env = (env or settings.ksef_env).lower()
        self.nip = nip
        if not self.token:
            raise KsefNotConfigured("Brak INVOICE_KSEF_TOKEN w .env")
        if not nip:
            raise KsefNotConfigured("Brak NIP sprzedawcy w ustawieniach firmy")

    def _auth(self):
        from ksef2 import Client, Environment
        envs = {"test": Environment.TEST, "demo": Environment.DEMO, "prod": Environment.PRODUCTION}
        if self.env not in envs:
            raise KsefNotConfigured(f"INVOICE_KSEF_ENV musi być: test | demo | prod (jest: {self.env!r})")
        return Client(envs[self.env]).authentication.with_token(ksef_token=self.token, nip=self.nip)

    def send(self, xml: bytes) -> SendResult:
        from ksef2 import KSeFInvoiceRejectedError
        from ksef2.models import FormSchema
        auth = self._auth()
        with auth.online_session(form_code=FormSchema.FA3) as session:
            submission = session.send_invoice(xml)
            try:
                status = submission.wait(timeout=90)
            except KSeFInvoiceRejectedError as e:
                raise KsefRejected(str(e)) from e
            upo = None
            try:
                upo = submission.download_upo().decode("utf-8", "replace")
            except Exception:  # UPO bywa dostępne chwilę później — nie blokuje przyjęcia faktury
                pass
            return SendResult(reference=submission.reference_number, ksef_number=status.ksef_number, upo=upo)

    def find_ksef_number(self, invoice_number: str, issue_date: date) -> str | None:
        """Szuka w KSeF faktury o danym numerze (po timeoucie lub utraconej odpowiedzi)."""
        from datetime import datetime, timedelta
        from ksef2.models import InvoicesFilter
        auth = self._auth()
        filters = InvoicesFilter(
            role=role, date_type="issue_date",
            date_from=datetime.combine(issue_date - timedelta(days=1), datetime.min.time()),
            date_to=datetime.combine(issue_date + timedelta(days=1), datetime.min.time()),
            invoice_number=invoice_number)
        resp = auth.invoices.search(filters).first_response()
        for meta in resp.invoices:
            if meta.invoice_number == invoice_number:
                return meta.ksef_number
        return None


    def iter_seller_invoices(self, date_from: date, date_to: date, on_wait=None):
        return self.iter_invoices("seller", date_from, date_to, on_wait)

    def iter_invoices(self, role: str, date_from: date, date_to: date, on_wait=None, known=frozenset()):
        """Generator (ksef_number, xml_bytes) faktur z KSeF w roli seller (sprzedaż) albo buyer (zakup);
        numery z `known` są pomijane bez pobierania XML.
        Zakres dzielony na okna ≤ 90 dni (limit API: 3 miesiące). Pobieranie po numerze ma limit
        16 zapytań/min, więc robimy przerwy; przy przekroczeniu limitu generator kończy się (import jest wznawialny)."""
        import time
        from datetime import datetime, timedelta
        from ksef2 import KSeFRateLimitError
        from ksef2.models import InvoicesFilter
        auth = self._auth()
        start = date_from
        while start <= date_to:
            end = min(start + timedelta(days=89), date_to)
            filters = InvoicesFilter(
                role="seller", date_type="issue_date",
                date_from=datetime.combine(start, datetime.min.time()),
                date_to=datetime.combine(end + timedelta(days=1), datetime.min.time()))
            for meta in auth.invoices.search(filters):
                if meta.ksef_number in known:
                    continue
                try:
                    xml = auth.invoices.download(meta.ksef_number, timeout=30)
                except KSeFRateLimitError:
                    if on_wait:
                        on_wait("Limit zapytań KSeF — przerywam; uruchom import ponownie za ok. godzinę (pominie już pobrane).")
                    return
                yield meta.ksef_number, xml
                time.sleep(4.2)  # 16 zapytań/min
            start = end + timedelta(days=1)


def get_gateway(nip: str) -> Gateway:
    return SdkGateway(nip)
