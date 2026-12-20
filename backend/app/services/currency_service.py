from typing import Optional

CURRENCY_SYMBOLS = {
    "USD": "$",
    "INR": "₹",
    "EUR": "€",
    "GBP": "£",
}


def normalize_currency(currency: Optional[str]) -> str:
    cleaned = (currency or "USD").strip().upper()
    return cleaned or "USD"


def get_currency_symbol(currency: Optional[str]) -> str:
    code = normalize_currency(currency)
    return CURRENCY_SYMBOLS.get(code, f"{code} ")


def format_currency(amount: Optional[float], currency: Optional[str]) -> str:
    if amount is None:
        return "Not recorded"
    code = normalize_currency(currency)
    symbol = get_currency_symbol(code)
    return f"{symbol}{float(amount):,.2f}"
