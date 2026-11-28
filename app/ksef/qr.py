"""Link weryfikacyjny KSeF i kod QR na wydruk.

Format odczytany z obecnych faktur (eFakturka):
  https://qr.ksef.mf.gov.pl/invoice/{NIP}/{DD-MM-YYYY}/{SHA-256 XML, base64url bez '='}
"""
import base64
import hashlib
from datetime import date

import segno

QR_BASE = "https://qr.ksef.mf.gov.pl/invoice"


def verification_url(seller_nip: str, issue_date: date, xml: bytes) -> str:
    digest = base64.urlsafe_b64encode(hashlib.sha256(xml).digest()).rstrip(b"=").decode()
    return f"{QR_BASE}/{seller_nip}/{issue_date.strftime('%d-%m-%Y')}/{digest}"


def qr_svg_data_uri(text: str) -> str:
    return segno.make(text, error="m").svg_data_uri(scale=3, border=1)
