def clean_phone_for_whatsapp(phone):
    """Telefon numarasını WhatsApp formatına temizler (örn: 905321234567)."""
    if not phone:
        return ""
    digits = "".join(filter(str.isdigit, str(phone)))
    if len(digits) == 10 and digits.startswith("5"):
        return "90" + digits
    elif len(digits) == 11 and digits.startswith("05"):
        return "9" + digits
    elif len(digits) == 12 and digits.startswith("90"):
        return digits
    return digits
