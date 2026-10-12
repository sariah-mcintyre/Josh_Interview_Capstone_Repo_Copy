"""Reusable GUI helpers and styling constants."""
NAVY = "#002E5D"
ROYAL = "#0047BA"
WHITE = "#FFFFFF"
DARK_GRAY = "#141414"
MEDIUM_GRAY = "#666666"


def button_hover_stylesheet(royal=ROYAL, white=WHITE):
    return f"QPushButton:hover {{ background-color: {royal}; color: {white}; }}"
