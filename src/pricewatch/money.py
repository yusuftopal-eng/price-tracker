"""Price parsing that understands both "1.299,90 TL" and "1,299.90" without guessing wrong."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

_CURRENCY_SIGNS = {"₺": "TRY", "TL": "TRY", "$": "USD", "€": "EUR", "£": "GBP"}


def parse_price(value: object) -> Decimal | None:
    """
    Parses a price from structured data or page text.

    Numbers from JSON-LD (e.g. 1299.9) are taken as they are. In text, the right-most separator followed by
    one or two digits is the decimal mark; every other separator groups thousands.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return _positive(Decimal(str(value)))
    text = re.sub(r"[^\d.,]", "", str(value))
    if not text or not any(c.isdigit() for c in text):
        return None
    m = re.search(r"[.,](\d{1,2})$", text)
    if m:
        whole, frac = text[: m.start()], m.group(1)
    else:
        whole, frac = text, ""
    whole = re.sub(r"[.,]", "", whole)
    try:
        return _positive(Decimal(f"{whole or '0'}.{frac or '0'}"))
    except InvalidOperation:
        return None


def _positive(d: Decimal) -> Decimal | None:
    return d.quantize(Decimal("0.01")) if d > 0 else None


def detect_currency(text: str | None) -> str | None:
    if not text:
        return None
    text = text.strip()
    if re.fullmatch(r"[A-Z]{3}", text):
        return text
    for sign, code in _CURRENCY_SIGNS.items():
        if sign in text:
            return code
    return None


def format_price(amount: Decimal, currency: str | None) -> str:
    """Turkish formatting: 1.299,90 ₺"""
    s = f"{amount:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    symbol = {"TRY": "₺", "USD": "$", "EUR": "€", "GBP": "£"}.get(currency or "", currency or "")
    return f"{s} {symbol}".strip()
