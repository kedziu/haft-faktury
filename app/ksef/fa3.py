"""Generator XML FA(3).

XML jest walidowany oficjalnym schematem XSD FA(3) (app/ksef/schema/schemat.xsd) — testy i wysyłka.
Obsługiwany zakres: krajowa faktura VAT w PLN, stawki 23/8/5/0/zw, MPP, przelew/gotówka/karta.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from lxml import etree

from ..models import Invoice, PaymentMethod
from ..services.calc import summarize

NS = "http://crd.gov.pl/wzor/2025/06/25/13775/"
SCHEMA_PATH = Path(__file__).parent / "schema" / "schemat.xsd"
SYSTEM_INFO = "haft-invoice"

# stawka → (pole netto, pole VAT); dla 0% i zw nie ma pola VAT
RATE_FIELDS = {
    "23": ("P_13_1", "P_14_1"),
    "8": ("P_13_2", "P_14_2"),
    "5": ("P_13_3", "P_14_3"),
    "0": ("P_13_6_1", None),
    "zw": ("P_13_7", None),
    "np": ("P_13_8", None),  # sprzedaż poza terytorium kraju (usługi dla firm z UE)
}

# wartość P_12 w XSD: krajowa stawka 0% to "0 KR"
P12_VALUE = {"0": "0 KR", "np": "np I"}

# FA(3) FormaPlatnosci: 1 gotówka, 2 karta, 6 przelew
PAYMENT_FORM = {PaymentMethod.gotowka: "1", PaymentMethod.karta: "2", PaymentMethod.przelew: "6"}


def _amt(v: Decimal) -> str:
    return f"{v:.2f}"


def _qty(v: Decimal) -> str:
    s = f"{v:f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


def _sub(parent, tag, text=None, **attrs):
    el = etree.SubElement(parent, f"{{{NS}}}{tag}", **attrs)
    if text is not None:
        el.text = str(text)
    return el


def _address(parent, snap: dict):
    adr = _sub(parent, "Adres")
    _sub(adr, "KodKraju", snap.get("country_code") or "PL")
    _sub(adr, "AdresL1", snap.get("street") or "")
    line2 = f"{snap.get('postal_code', '')} {snap.get('city', '')}".strip()
    if line2:
        _sub(adr, "AdresL2", line2)


def build_fa3_xml(inv: Invoice, created_at: datetime | None = None) -> bytes:
    if not inv.number or not inv.seller_snapshot or not inv.buyer_snapshot:
        raise ValueError("XML FA(3) można zbudować tylko dla wystawionej faktury.")
    seller, buyer = inv.seller_snapshot, inv.buyer_snapshot
    created_at = created_at or datetime.now(timezone.utc)

    root = etree.Element(f"{{{NS}}}Faktura", nsmap={None: NS})

    nag = _sub(root, "Naglowek")
    _sub(nag, "KodFormularza", "FA", kodSystemowy="FA (3)", wersjaSchemy="1-0E")
    _sub(nag, "WariantFormularza", "3")
    _sub(nag, "DataWytworzeniaFa", created_at.strftime("%Y-%m-%dT%H:%M:%SZ"))
    _sub(nag, "SystemInfo", SYSTEM_INFO)

    p1 = _sub(root, "Podmiot1")
    di = _sub(p1, "DaneIdentyfikacyjne")
    _sub(di, "NIP", seller["nip"])
    _sub(di, "Nazwa", seller["name"])
    _address(p1, seller)
    if seller.get("email") or seller.get("phone"):
        dk = _sub(p1, "DaneKontaktowe")
        if seller.get("email"):
            _sub(dk, "Email", seller["email"])
        if seller.get("phone"):
            _sub(dk, "Telefon", seller["phone"])

    p2 = _sub(root, "Podmiot2")
    di = _sub(p2, "DaneIdentyfikacyjne")
    vat_ue = (buyer.get("vat_ue") or "").replace(" ", "").upper()
    if vat_ue:
        _sub(di, "KodUE", vat_ue[:2])
        _sub(di, "NrVatUE", vat_ue[2:])
    elif buyer.get("nip"):
        _sub(di, "NIP", buyer["nip"])
    else:
        _sub(di, "BrakID", "1")
    _sub(di, "Nazwa", buyer["name"])
    _address(p2, buyer)
    _sub(p2, "JST", "2")
    _sub(p2, "GV", "2")

    fa = _sub(root, "Fa")
    _sub(fa, "KodWaluty", inv.currency)
    _sub(fa, "P_1", inv.issue_date.isoformat())
    if inv.place_of_issue:
        _sub(fa, "P_1M", inv.place_of_issue)
    _sub(fa, "P_2", inv.number)
    if inv.sale_date != inv.issue_date:
        _sub(fa, "P_6", inv.sale_date.isoformat())

    rows, _, _, total_gross = summarize(inv.items, inv.vat_method)
    for r in rows:
        net_f, vat_f = RATE_FIELDS[r.rate]
        _sub(fa, net_f, _amt(r.net))
        if vat_f:
            _sub(fa, vat_f, _amt(r.vat))
            if inv.currency != "PLN" and inv.fx_rate:  # VAT przeliczony na PLN po kursie NBP (P_14_xW)
                _sub(fa, vat_f + "W", _amt(r.vat * inv.fx_rate))
    _sub(fa, "P_15", _amt(total_gross))

    adn = _sub(fa, "Adnotacje")
    _sub(adn, "P_16", "2")                                  # metoda kasowa
    _sub(adn, "P_17", "2")                                  # samofakturowanie
    _sub(adn, "P_18", "2")                                  # odwrotne obciążenie
    _sub(adn, "P_18A", "1" if inv.split_payment else "2")   # MPP
    zw = _sub(adn, "Zwolnienie")
    _sub(zw, "P_19N", "1")
    nst = _sub(adn, "NoweSrodkiTransportu")
    _sub(nst, "P_22N", "1")
    _sub(adn, "P_23", "2")
    pm = _sub(adn, "PMarzy")
    _sub(pm, "P_PMarzyN", "1")

    _sub(fa, "RodzajFaktury", inv.kind)

    if inv.notes:
        dod = _sub(fa, "DodatkowyOpis")
        _sub(dod, "Klucz", "Uwagi")
        _sub(dod, "Wartosc", inv.notes)

    for it in inv.items:
        w = _sub(fa, "FaWiersz")
        _sub(w, "NrWierszaFa", it.position)
        _sub(w, "P_7", it.name)
        _sub(w, "P_8A", it.unit)
        _sub(w, "P_8B", _qty(it.quantity))
        _sub(w, "P_9A", _amt(it.unit_price_net))
        _sub(w, "P_11", _amt(it.net))
        _sub(w, "P_12", P12_VALUE.get(it.vat_rate, it.vat_rate))

    plat = _sub(fa, "Platnosc")
    if inv.payment_due_date:
        tp = _sub(plat, "TerminPlatnosci")
        _sub(tp, "Termin", inv.payment_due_date.isoformat())
    _sub(plat, "FormaPlatnosci", PAYMENT_FORM[inv.payment_method])
    if inv.payment_method == PaymentMethod.przelew and seller.get("bank_account"):
        rb = _sub(plat, "RachunekBankowy")
        _sub(rb, "NrRB", "".join(ch for ch in seller["bank_account"] if ch.isdigit()))
        if seller.get("bank_name"):
            _sub(rb, "NazwaBanku", seller["bank_name"])

    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", pretty_print=True)


def sha256_hex(xml: bytes) -> str:
    return hashlib.sha256(xml).hexdigest()


def validate(xml: bytes) -> list[str]:
    """Zwraca listę błędów walidacji względem XSD (pusta = OK). Wymaga pliku schema/FA3.xsd."""
    if not SCHEMA_PATH.exists():
        raise FileNotFoundError(f"Brak schematu: {SCHEMA_PATH}")
    schema = etree.XMLSchema(etree.parse(str(SCHEMA_PATH)))
    doc = etree.fromstring(xml)
    if schema.validate(doc):
        return []
    return [f"linia {e.line}: {e.message}" for e in schema.error_log]
