"""Klient API KSeF 2.0 — szkielet na fazę 2.

Przepływ (wg dokumentacji API KSeF 2.0, do potwierdzenia przy implementacji):
  1. uwierzytelnienie tokenem KSeF → token dostępowy (JWT)
  2. otwarcie sesji interaktywnej  (POST /sessions/online) z kluczem AES zaszyfrowanym RSA-OAEP
     kluczem publicznym MF
  3. wysyłka faktury: XML FA(3) zaszyfrowany AES-256, wraz ze skrótami SHA-256
  4. odpytywanie statusu → numer KSeF
  5. zamknięcie sesji, pobranie UPO

Token KSeF czytany wyłącznie z settings.ksef_token (.env), nigdy z bazy.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..config import settings


@dataclass
class SendResult:
    reference: str
    ksef_number: str | None = None
    status: str = "pending"
    error: str | None = None


class KsefNotConfigured(RuntimeError):
    pass


class KsefClient:
    def __init__(self, base_url: str | None = None, token: str | None = None):
        self.base_url = base_url or settings.ksef_base_url
        self.token = token or settings.ksef_token
        if not self.base_url or not self.token:
            raise KsefNotConfigured("Ustaw INVOICE_KSEF_BASE_URL i INVOICE_KSEF_TOKEN w .env")

    def authenticate(self) -> str:
        raise NotImplementedError("Faza 2")

    def open_online_session(self) -> str:
        raise NotImplementedError("Faza 2")

    def send_invoice(self, session_ref: str, xml: bytes) -> SendResult:
        raise NotImplementedError("Faza 2")

    def get_invoice_status(self, session_ref: str, invoice_ref: str) -> SendResult:
        raise NotImplementedError("Faza 2")

    def close_session(self, session_ref: str) -> None:
        raise NotImplementedError("Faza 2")
