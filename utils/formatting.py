def format_currency(amount):
    """Türk Lirası formatında temiz gösterim: ₺ 106.000,00"""
    try:
        val = float(amount)
        formatted = f"{val:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        return f"₺ {formatted}"
    except (ValueError, TypeError):
        return "₺ 0,00"
