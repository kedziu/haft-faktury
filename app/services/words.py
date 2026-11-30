from decimal import Decimal

from num2words import num2words

from .calc import money


def amount_in_words(amount: Decimal, currency: str = "PLN", lang: str = "pl") -> str:
    """936.03 → '(PLN) dziewięćset trzydzieści sześć, 03/100' — format z obecnych faktur."""
    q = money(amount)
    whole = int(q)
    grosze = int((q - whole) * 100)
    return f"({currency}) {num2words(whole, lang=lang)}, {grosze:02d}/100"
