"""Rupees the way people in India write them."""


def rupees(amount: float) -> str:
    """1800000 -> '18,00,000'. Paise are shown only when there are any."""
    whole, paise = divmod(round(abs(amount) * 100), 100)
    digits, groups = str(whole)[-3:], str(whole)[:-3]
    while groups:
        digits, groups = f"{groups[-2:]},{digits}", groups[:-2]
    return f"{'−' if amount < 0 else ''}{digits}{f'.{paise:02d}' if paise else ''}"
