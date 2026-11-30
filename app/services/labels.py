"""Etykiety wydruku faktury w dwóch językach (pl / en)."""
from __future__ import annotations

LABELS = {
    "pl": {
        "invoice": "Faktura", "seller": "Sprzedawca", "buyer": "Nabywca", "tax_id": "NIP", "lang": "pl", "vat_eu": "VAT UE",
        "tel": "Tel.", "dates": "Płatność", "issue_date": "Data wystawienia", "sale_date": "Data wykonania usługi", "place": "Miejsce wystawienia", "poland": "Polska",
        "method": "Forma", "due": "Termin", "days": "dni", "bank": "Bank", "account": "Nr konta",
        "vat_account": "Rachunek VAT", "pay_net": "Do zapłaty (netto) na rachunek", "pay_vat": "Do zapłaty (VAT) na rachunek VAT", "lines": "Pozycje", "no": "Lp.", "name": "Nazwa", "qty": "Ilość",
        "unit_price": "Cena netto", "vat": "VAT", "net": "Netto", "gross": "Brutto", "total": "Razem",
        "rate_info": "VAT w PLN", "in_words": "Słownie", "notes": "Uwagi", "split": "mechanizm podzielonej płatności", "split_label": "Mechanizm podzielonej płatności", "split_note": "Mechanizm podzielonej płatności (MPP) — kwotę VAT wpłać na rachunek VAT sprzedawcy.",
        "issued_by": "Osoba upoważniona do wystawienia", "received_by": "Osoba upoważniona do odbioru",
        "qr": "Link weryfikacyjny KSeF:", "page": "strona", "draft": "SZKIC — dokument nie jest fakturą",
        "original": "Oryginał", "copy": "Kopia",
        "methods": {"przelew": "przelew", "gotówka": "gotówka", "karta": "karta"},
    },
    "en": {
        "invoice": "Invoice", "seller": "Seller", "buyer": "Buyer", "tax_id": "VAT ID", "lang": "en", "vat_eu": "VAT ID",
        "tel": "Tel.", "dates": "Payment", "issue_date": "Issue date", "sale_date": "Date of service", "place": "Place of issue", "poland": "Poland",
        "method": "Payment method", "due": "Due date", "days": "days", "bank": "Bank", "account": "IBAN",
        "vat_account": "VAT account", "pay_net": "Amount due (net) to account", "pay_vat": "Amount due (VAT) to VAT account", "lines": "Items", "no": "No.", "name": "Description", "qty": "Qty",
        "unit_price": "Unit price (net)", "vat": "VAT", "net": "Net", "gross": "Gross", "total": "Total",
        "rate_info": "VAT in PLN", "in_words": "In words", "notes": "Notes", "split": "split payment mechanism", "split_label": "Split Payment Mechanism", "split_note": "Split Payment Mechanism applies — the VAT amount is to be paid to the seller's VAT account.",
        "issued_by": "Authorized to issue", "received_by": "Authorized to receive",
        "qr": "KSeF verification link:", "page": "page", "draft": "DRAFT — not an invoice",
        "original": "Original", "copy": "Copy",
        "methods": {"przelew": "bank transfer", "gotówka": "cash", "karta": "card"},
    },
}


# nazwy krajów po kodzie ISO (UE + najczęstsi kontrahenci)
COUNTRIES = {
    "PL": ("Polska", "Poland"), "DE": ("Niemcy", "Germany"), "NL": ("Holandia", "Netherlands"),
    "DK": ("Dania", "Denmark"), "SE": ("Szwecja", "Sweden"), "NO": ("Norwegia", "Norway"),
    "FI": ("Finlandia", "Finland"), "FR": ("Francja", "France"), "BE": ("Belgia", "Belgium"),
    "LU": ("Luksemburg", "Luxembourg"), "AT": ("Austria", "Austria"), "CZ": ("Czechy", "Czech Republic"),
    "SK": ("Słowacja", "Slovakia"), "HU": ("Węgry", "Hungary"), "LT": ("Litwa", "Lithuania"),
    "LV": ("Łotwa", "Latvia"), "EE": ("Estonia", "Estonia"), "IE": ("Irlandia", "Ireland"),
    "ES": ("Hiszpania", "Spain"), "PT": ("Portugalia", "Portugal"), "IT": ("Włochy", "Italy"),
    "GR": ("Grecja", "Greece"), "SI": ("Słowenia", "Slovenia"), "HR": ("Chorwacja", "Croatia"),
    "RO": ("Rumunia", "Romania"), "BG": ("Bułgaria", "Bulgaria"), "MT": ("Malta", "Malta"),
    "CY": ("Cypr", "Cyprus"), "GB": ("Wielka Brytania", "United Kingdom"), "CH": ("Szwajcaria", "Switzerland"),
    "US": ("Stany Zjednoczone", "United States"), "IS": ("Islandia", "Iceland"), "EU": ("Unia Europejska", "European Union"),
    "JP": ("Japonia", "Japan"), "SG": ("Singapur", "Singapore"), "VN": ("Wietnam", "Vietnam"),
}


def country_name(code: str | None, lang: str = "pl") -> str:
    code = (code or "PL").upper()
    names = COUNTRIES.get(code)
    return names[0 if lang == "pl" else 1] if names else code
