"""Renderowanie faktury do PDF (WeasyPrint) z szablonu templates/pdf/invoice.html."""
from __future__ import annotations

from ..config import BASE_DIR
from ..models import Invoice
from ..templating import templates, TEMPLATES_DIR
from decimal import Decimal

from .calc import money, summarize
from .labels import LABELS, country_name
from .words import amount_in_words

# logo tylko z data/logo.png (poza repo); bez pliku wydruk jest bez logo
_LOGO_CANDIDATES = (BASE_DIR / "data" / "logo.png",)


def _seller(inv: Invoice) -> dict:
    """Dane sprzedawcy z faktury; rachunki bankowe zawsze aktualne z Ustawień, dopóki faktura nie trafiła do KSeF."""
    from sqlalchemy.orm import object_session
    from .invoices import get_company, seller_snapshot
    seller = dict(inv.seller_snapshot or {})
    db = object_session(inv)
    if db is not None and not (inv.ksef_number or inv.ksef_xml):
        live = seller_snapshot(get_company(db))
        if not seller:
            seller = live
        else:
            for k in ("bank_name", "bank_account", "vat_bank_account"):
                seller[k] = live[k]
    return seller


def invoice_context(inv: Invoice, copy_label: str = "Oryginał", ksef_qr_url: str | None = None) -> dict:
    t = LABELS.get(inv.language or "pl", LABELS["pl"])
    copy_label = t["copy"] if copy_label == "Kopia" else t["original"]
    rows, net, vat, gross = summarize(inv.items, inv.vat_method)
    qr_svg = None
    if ksef_qr_url:
        from ..ksef.qr import qr_svg_data_uri
        qr_svg = qr_svg_data_uri(ksef_qr_url)
    return {
        "t": t, "country": lambda code: country_name(code, inv.language or "pl"), "inv": inv, "seller": _seller(inv), "buyer": inv.buyer_snapshot or {},
        "rate_rows": rows, "total_net": net, "total_vat": vat, "total_gross": gross,
        "vat_pln": money(total_vat_pln) if (total_vat_pln := (vat * inv.fx_rate if inv.fx_rate else Decimal("0"))) else Decimal("0"),
        "paid": inv.paid_amount, "due": max(gross - inv.paid_amount, 0),
        "in_words": amount_in_words(gross, inv.currency, inv.language or "pl"), "copy_label": copy_label,
        "payment_days": (inv.payment_due_date - inv.issue_date).days if inv.payment_due_date else None,
        "ksef_qr_url": ksef_qr_url, "qr_svg": qr_svg,
        "logo_uri": next((p.as_uri() for p in _LOGO_CANDIDATES if p.exists()), None),
    }


def render_invoice_html(inv: Invoice, **kw) -> str:
    return templates.get_template("pdf/invoice.html").render(invoice_context(inv, **kw))


def render_invoice_pdf(inv: Invoice, **kw) -> bytes:
    from weasyprint import HTML  # import leniwy — ciężka biblioteka
    return HTML(string=render_invoice_html(inv, **kw), base_url=str(TEMPLATES_DIR.parent / "static")).write_pdf()
