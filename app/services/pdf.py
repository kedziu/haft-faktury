"""Renderowanie faktury do PDF (WeasyPrint) z szablonu templates/pdf/invoice.html."""
from __future__ import annotations

from ..config import BASE_DIR
from ..models import Invoice
from ..templating import templates, TEMPLATES_DIR
from .calc import summarize
from .words import amount_in_words

# data/logo.png (podmiana bez zmian w repo) ma pierwszeństwo przed logo z repo
_LOGO_CANDIDATES = (BASE_DIR / "data" / "logo.png", BASE_DIR / "app" / "static" / "branding" / "logo.png")


def invoice_context(inv: Invoice, copy_label: str = "Oryginał", ksef_qr_url: str | None = None) -> dict:
    rows, net, vat, gross = summarize(inv.items, inv.vat_method)
    qr_svg = None
    if ksef_qr_url:
        from ..ksef.qr import qr_svg_data_uri
        qr_svg = qr_svg_data_uri(ksef_qr_url)
    return {
        "inv": inv, "seller": inv.seller_snapshot or {}, "buyer": inv.buyer_snapshot or {},
        "rate_rows": rows, "total_net": net, "total_vat": vat, "total_gross": gross,
        "paid": inv.paid_amount, "due": max(gross - inv.paid_amount, 0),
        "in_words": amount_in_words(gross, inv.currency), "copy_label": copy_label,
        "payment_days": (inv.payment_due_date - inv.issue_date).days if inv.payment_due_date else None,
        "ksef_qr_url": ksef_qr_url, "qr_svg": qr_svg,
        "logo_uri": next((p.as_uri() for p in _LOGO_CANDIDATES if p.exists()), None),
    }


def render_invoice_html(inv: Invoice, **kw) -> str:
    return templates.get_template("pdf/invoice.html").render(invoice_context(inv, **kw))


def render_invoice_pdf(inv: Invoice, **kw) -> bytes:
    from weasyprint import HTML  # import leniwy — ciężka biblioteka
    return HTML(string=render_invoice_html(inv, **kw), base_url=str(TEMPLATES_DIR.parent / "static")).write_pdf()
