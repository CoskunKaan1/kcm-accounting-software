"""
ui/theme.py - Swiss Ledger v2.0 Finansal Editoryal Tasarım Token Sistemi
Aydınlık modda derin petrol-arduvaz (#0B1522) kontrastlı sol kenar çubuğu ile
sıcak taş-kağıt (#F7F7F5) çalışma tuvalini birleştiren; karanlık modda tam gece arduvazı
sunan simetrik token mimarisi.
"""

FONT_SANS = "'Segoe UI Variable Text', 'Segoe UI', -apple-system, Arial, sans-serif"
FONT_DISPLAY = "'Segoe UI Variable Display', 'Segoe UI Semibold', 'Segoe UI', sans-serif"
FONT_MONO = "'Cascadia Mono', 'JetBrains Mono', 'Consolas', 'Courier New', monospace"

LIGHT_TOKENS = {
    "name": "light",
    "bg_canvas": "#F7F7F5",
    "bg_surface": "#FFFFFF",
    "bg_elevated": "#EFEFE9",
    "bg_subtle": "#FAF9F6",
    "bg_hover": "#EAEAE2",
    "border": "#DCDAD2",
    "border_subtle": "#E8E6DF",
    "border_strong": "#BFC0B8",
    "text_primary": "#141B29",
    "text_secondary": "#505D70",
    "text_muted": "#7A8596",
    "accent": "#0F4C81",          # Derin Kurumsal Petrol-Lacivert
    "accent_hover": "#155E9E",
    "accent_soft": "rgba(15, 76, 129, 0.10)",
    "accent_amber": "#B86E00",    # Rafine Kehribar / Vade Vurgusu
    "accent_amber_soft": "#FEF5E7",
    "success": "#157F52",         # Zümrüt Yeşili (Tahsilat / Avans)
    "success_hover": "#116943",
    "success_soft": "#E8F6EF",
    "danger": "#C83232",          # Kiremit Kırmızısı (Borç / Gecikme)
    "danger_hover": "#A82525",
    "danger_soft": "#FDECEC",
    "whatsapp": "#16804A",
    "whatsapp_hover": "#126A3D",
    "selection_bg": "#E1ECF7",
    "selection_fg": "#0F2942",
    "chart_palette": ["#0F4C81", "#157F52", "#B86E00", "#5B4B8A", "#C83232"],
    # Swiss Ledger Kenar Çubuğu Tokenları (Aydınlık Mod: Ferah Arduvaz-Sis Tonu)
    "sidebar_bg": "#E8ECF2",
    "sidebar_surface": "#DDE3EC",
    "sidebar_hover": "#DAE2EE",
    "sidebar_active_bg": "#FFFFFF",
    "sidebar_border": "#CFD7E3",
    "sidebar_text": "#141E2E",
    "sidebar_muted": "#4B5B70",
    "sidebar_accent": "#0F4C81",
    "sidebar_active_text": "#0F4C81",
}

DARK_TOKENS = {
    "name": "dark",
    "bg_canvas": "#0B1017",
    "bg_surface": "#121924",
    "bg_elevated": "#192331",
    "bg_subtle": "#0E151F",
    "bg_hover": "#202D3F",
    "border": "#233043",
    "border_subtle": "#1A2535",
    "border_strong": "#354760",
    "text_primary": "#EEF2F7",
    "text_secondary": "#9AA6B8",
    "text_muted": "#6D7A8E",
    "accent": "#4DA3FF",          # Parlak Çelik-Petrol Mavisi
    "accent_hover": "#6EB4FF",
    "accent_soft": "rgba(77, 163, 255, 0.14)",
    "accent_amber": "#E59A2E",    # Sıcak Kehribar
    "accent_amber_soft": "rgba(229, 154, 46, 0.16)",
    "success": "#36B37E",         # Açık Zümrüt
    "success_hover": "#49C590",
    "success_soft": "rgba(54, 179, 126, 0.16)",
    "danger": "#F05A5A",          # Mercan Kırmızısı
    "danger_hover": "#FF7070",
    "danger_soft": "rgba(240, 90, 90, 0.16)",
    "whatsapp": "#239B5E",
    "whatsapp_hover": "#2BB26E",
    "selection_bg": "#1B3352",
    "selection_fg": "#FFFFFF",
    "chart_palette": ["#4DA3FF", "#36B37E", "#E59A2E", "#9F8FEF", "#F05A5A"],
    # Swiss Ledger Kenar Çubuğu Tokenları (Karanlık Mod: Gece Arduvazı Korunur)
    "sidebar_bg": "#070D16",
    "sidebar_surface": "#0E1726",
    "sidebar_hover": "#162338",
    "sidebar_active_bg": "rgba(88, 166, 255, 0.20)",
    "sidebar_border": "#162234",
    "sidebar_text": "#EEF2F7",
    "sidebar_muted": "#7D8FA8",
    "sidebar_accent": "#58A6FF",
    "sidebar_active_text": "#FFFFFF",
}


def get_tokens(is_dark: bool) -> dict:
    return DARK_TOKENS if is_dark else LIGHT_TOKENS


def get_mono_font(point_size: int = 9, bold: bool = True):
    """Rakamlar, plakalar, TC ve poliçe numaraları için tabular monospace font döner."""
    from PyQt6 import QtGui
    font = QtGui.QFont("Cascadia Mono", point_size)
    if not QtGui.QFontInfo(font).fixedPitch():
        font = QtGui.QFont("Consolas", point_size)
    font.setStyleHint(QtGui.QFont.StyleHint.Monospace)
    font.setWeight(QtGui.QFont.Weight.DemiBold if bold else QtGui.QFont.Weight.Normal)
    return font


def get_sans_font(point_size: int = 9, bold: bool = False):
    from PyQt6 import QtGui
    font = QtGui.QFont("Segoe UI", point_size)
    font.setWeight(QtGui.QFont.Weight.DemiBold if bold else QtGui.QFont.Weight.Normal)
    return font
