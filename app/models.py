"""Model danych.

Pola nazwane z myślą o strukturze FA(3) (KSeF), żeby faza 2 była mapowaniem, a nie przebudową.
Faktura po wystawieniu przechowuje *migawkę* danych sprzedawcy i nabywcy — późniejsza zmiana
kontrahenta nie zmienia treści wystawionej faktury.
"""
from __future__ import annotations

import enum
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import false as sa_false
from sqlalchemy import (
    JSON, Boolean, Date, DateTime, Enum, ForeignKey, Integer, Numeric, String, Text,
    UniqueConstraint, func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

Money = Numeric(14, 2)


class InvoiceStatus(str, enum.Enum):
    draft = "draft"        # szkic — bez numeru, edytowalny
    issued = "issued"      # wystawiona — numer nadany, treść zablokowana
    cancelled = "cancelled"


class KsefStatus(str, enum.Enum):
    none = "none"
    pending = "pending"
    accepted = "accepted"
    rejected = "rejected"


class PaymentMethod(str, enum.Enum):
    przelew = "przelew"
    gotowka = "gotówka"
    karta = "karta"


class Company(Base):
    """Dane sprzedawcy — jeden wiersz (id=1)."""
    __tablename__ = "company"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), default="")
    nip: Mapped[str] = mapped_column(String(10), default="")
    street: Mapped[str] = mapped_column(String(255), default="")
    postal_code: Mapped[str] = mapped_column(String(10), default="")
    city: Mapped[str] = mapped_column(String(100), default="")
    country_code: Mapped[str] = mapped_column(String(2), default="PL")
    phone: Mapped[str] = mapped_column(String(50), default="")
    email: Mapped[str] = mapped_column(String(255), default="")
    bank_name: Mapped[str] = mapped_column(String(100), default="")
    bank_account: Mapped[str] = mapped_column(String(64), default="")
    place_of_issue: Mapped[str] = mapped_column(String(100), default="")
    issuer_name: Mapped[str] = mapped_column(String(255), default="")
    default_payment_days: Mapped[int] = mapped_column(Integer, default=7)
    default_notes: Mapped[str] = mapped_column(Text, default="")
    tagline: Mapped[str] = mapped_column(String(255), default="")
    invoice_prefix: Mapped[str] = mapped_column(String(10), default="FV")
    # szablon numeru: {prefix} {seq} {year}, np. "{prefix} {seq}/{year}" albo "{seq:02d}/{year}"
    number_format: Mapped[str] = mapped_column(String(50), default="{prefix} {seq}/{year}", server_default="{prefix} {seq}/{year}")
    vat_bank_account: Mapped[str] = mapped_column(String(64), default="", server_default="")  # rachunek VAT (MPP)
    pit_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("8.5"), server_default="8.5")  # ryczałt %
    zus_monthly: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"), server_default="0")  # domyślny ZUS/mies.
    bank_currency: Mapped[str] = mapped_column(String(3), default="", server_default="")  # waluta rachunku ("" = nie podawaj)
    vat_bank_currency: Mapped[str] = mapped_column(String(3), default="", server_default="")


class NumberSeries(Base):
    """Licznik numeracji per rok. last_seq=66 → następna faktura FV 67/rok."""
    __tablename__ = "number_series"

    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last_seq: Mapped[int] = mapped_column(Integer, default=0)


class Contractor(Base):
    __tablename__ = "contractors"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    short_name: Mapped[str] = mapped_column(String(100), default="", server_default="")
    nip: Mapped[str | None] = mapped_column(String(10), index=True)
    street: Mapped[str] = mapped_column(String(255), default="")
    postal_code: Mapped[str] = mapped_column(String(10), default="")
    city: Mapped[str] = mapped_column(String(100), default="")
    country_code: Mapped[str] = mapped_column(String(2), default="PL")
    vat_ue: Mapped[str] = mapped_column(String(20), default="", server_default="")  # numer VAT UE, np. DE273620672
    project: Mapped[str] = mapped_column(String(100), default="", server_default="")  # projekt, którego dotyczą faktury
    email: Mapped[str] = mapped_column(String(255), default="")
    phone: Mapped[str] = mapped_column(String(50), default="")
    split_payment: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    invoices: Mapped[list[Invoice]] = relationship(back_populates="buyer")


class Invoice(Base):
    __tablename__ = "invoices"
    __table_args__ = (UniqueConstraint("year", "seq", name="uq_invoice_year_seq"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[InvoiceStatus] = mapped_column(Enum(InvoiceStatus), default=InvoiceStatus.draft, index=True)
    kind: Mapped[str] = mapped_column(String(10), default="VAT")  # FA(3) RodzajFaktury: VAT, KOR, ZAL...
    # skąd faktura: "app" (wystawiona tutaj) lub "efakturka" (import historii)
    source: Mapped[str] = mapped_column(String(20), default="app", server_default="app")
    external_ref: Mapped[str | None] = mapped_column(String(64))
    # "rate" — VAT od sumy netto w stawce (domyślnie); "line" — suma VAT z pozycji (faktury z eFakturki)
    vat_method: Mapped[str] = mapped_column(String(8), default="rate", server_default="rate")

    number: Mapped[str | None] = mapped_column(String(50), unique=True)  # P_2
    year: Mapped[int | None] = mapped_column(Integer)
    seq: Mapped[int | None] = mapped_column(Integer)

    issue_date: Mapped[date] = mapped_column(Date)            # P_1
    sale_date: Mapped[date] = mapped_column(Date)             # P_6
    place_of_issue: Mapped[str] = mapped_column(String(100), default="")  # P_1M
    currency: Mapped[str] = mapped_column(String(3), default="PLN")
    fx_rate: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))  # kurs NBP do przeliczenia VAT na PLN
    language: Mapped[str] = mapped_column(String(2), default="pl", server_default="pl")  # język wydruku: pl | en
    fx_note: Mapped[str] = mapped_column(String(200), default="", server_default="")  # np. "Kurs NBP 219/A/NBP/2026 z 10.11.2026"

    buyer_id: Mapped[int | None] = mapped_column(ForeignKey("contractors.id", ondelete="SET NULL"))
    buyer: Mapped[Contractor | None] = relationship(back_populates="invoices")
    seller_snapshot: Mapped[dict | None] = mapped_column(JSON)  # Podmiot1
    buyer_snapshot: Mapped[dict | None] = mapped_column(JSON)   # Podmiot2

    payment_method: Mapped[PaymentMethod] = mapped_column(Enum(PaymentMethod), default=PaymentMethod.przelew)
    payment_due_date: Mapped[date | None] = mapped_column(Date)
    split_payment: Mapped[bool] = mapped_column(Boolean, default=False)  # P_18A
    notes: Mapped[str] = mapped_column(Text, default="")

    total_net: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    total_vat: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    total_gross: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))  # P_15

    # KSeF — faza 2
    ksef_status: Mapped[KsefStatus] = mapped_column(Enum(KsefStatus), default=KsefStatus.none)
    ksef_number: Mapped[str | None] = mapped_column(String(64))
    ksef_reference: Mapped[str | None] = mapped_column(String(128))
    ksef_xml_sha256: Mapped[str | None] = mapped_column(String(64))
    ksef_sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    ksef_error: Mapped[str | None] = mapped_column(Text)
    ksef_xml: Mapped[str | None] = mapped_column(Text)  # dokładnie ten XML, który poszedł do KSeF (z niego QR i skrót)
    ksef_upo: Mapped[str | None] = mapped_column(Text)  # UPO (XML)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
    issued_at: Mapped[datetime | None] = mapped_column(DateTime)
    gdrive_pdf_id: Mapped[str | None] = mapped_column(String(64))   # plik faktury na Dysku Google (od 2026)
    gdrive_synced_at: Mapped[datetime | None] = mapped_column(DateTime)
    gdrive_with_qr: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())  # PDF na Dysku z numerem KSeF i QR
    gdrive_error: Mapped[str] = mapped_column(Text, default="", server_default="")

    items: Mapped[list[InvoiceItem]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", order_by="InvoiceItem.position"
    )
    paid: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())

    @property
    def ksef_applicable(self) -> bool:
        """Faktury sprzed 2026 roku nie trafiają do KSeF (obowiązek zaczął się w 2026)."""
        return self.issue_date.year >= 2026

    @property
    def paid_amount(self) -> Decimal:
        return self.total_gross if self.paid else Decimal("0")

    @property
    def amount_due(self) -> Decimal:
        return max(self.total_gross - self.paid_amount, Decimal("0"))

    @property
    def payment_status(self) -> str:
        """unpaid | paid | overdue"""
        if self.paid:
            return "paid"
        if self.status == InvoiceStatus.issued and self.payment_due_date and self.payment_due_date < date.today():
            return "overdue"
        return "unpaid"

    @property
    def is_editable(self) -> bool:
        return self.status == InvoiceStatus.draft


class InvoiceItem(Base):
    """Pozycja faktury — FA(3) FaWiersz."""
    __tablename__ = "invoice_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    invoice: Mapped[Invoice] = relationship(back_populates="items")
    position: Mapped[int] = mapped_column(Integer)                       # NrWierszaFa
    name: Mapped[str] = mapped_column(String(512))                       # P_7
    unit: Mapped[str] = mapped_column(String(20), default="szt.")        # P_8A
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))            # P_8B
    unit_price_net: Mapped[Decimal] = mapped_column(Numeric(14, 2))      # P_9A
    vat_rate: Mapped[str] = mapped_column(String(4))                     # P_12: 23, 8, 5, 0, zw
    net: Mapped[Decimal] = mapped_column(Money)                          # P_11
    vat: Mapped[Decimal] = mapped_column(Money)
    gross: Mapped[Decimal] = mapped_column(Money)


class PurchaseInvoice(Base):
    """Faktura zakupowa pobrana z KSeF (jesteśmy nabywcą). Źródło prawdy: zapisany XML."""
    __tablename__ = "purchase_invoices"

    id: Mapped[int] = mapped_column(primary_key=True)
    ksef_number: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    number: Mapped[str] = mapped_column(String(100), default="")
    kind: Mapped[str] = mapped_column(String(20), default="VAT")
    issue_date: Mapped[date] = mapped_column(Date, index=True)
    sale_date: Mapped[date | None] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date)
    currency: Mapped[str] = mapped_column(String(3), default="PLN")
    seller_name: Mapped[str] = mapped_column(String(255), default="")
    seller_nip: Mapped[str] = mapped_column(String(20), default="")
    seller_country: Mapped[str] = mapped_column(String(2), default="PL")
    seller_address: Mapped[str] = mapped_column(String(255), default="")
    total_net: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    total_vat: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    total_gross: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    split_payment: Mapped[bool] = mapped_column(Boolean, default=False)
    bank_account: Mapped[str] = mapped_column(String(64), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    items_json: Mapped[str] = mapped_column(Text, default="[]")
    ksef_xml: Mapped[str] = mapped_column(Text, default="")
    paid: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())
    imported_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class TaxPeriod(Base):
    """Miesięczne obciążenia (ZUS, PIT-28, VAT) — kwoty od księgowej; puste pole = brak zobowiązania/szacunek."""
    __tablename__ = "tax_periods"

    id: Mapped[int] = mapped_column(primary_key=True)
    period: Mapped[str] = mapped_column(String(7), unique=True, index=True)  # RRRR-MM
    zus: Mapped[Decimal | None] = mapped_column(Money)
    pit: Mapped[Decimal | None] = mapped_column(Money)
    vat: Mapped[Decimal | None] = mapped_column(Money)
    paid: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())
    note: Mapped[str] = mapped_column(String(255), default="", server_default="")
