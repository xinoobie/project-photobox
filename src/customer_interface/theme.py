"""Design tokens + global stylesheet, matching the Xinoobie Photobooth UI/UX poster.

Look: lavender/purple glass cards over a blurred purple background, navy text,
purple gradient primary buttons. Camera/countdown screens use the dark variant.
"""

from __future__ import annotations

# ---- colours ---------------------------------------------------------------
ACCENT = "#7C6CF2"
ACCENT_HI = "#9A8BFA"
ACCENT_LO = "#5F50DC"
ACCENT_SOFT = "#EEEBFF"
INK = "#241F4A"          # navy text on light cards
MUTED = "#6C6896"
FAINT = "#A29FC4"
LINE = "#E3DFF7"
SUCCESS = "#22C55E"
DANGER = "#EF4444"
WARN = "#F59E0B"

# ---- type ------------------------------------------------------------------
FONT = "'Poppins','Segoe UI','Inter','Helvetica Neue',sans-serif"
SCRIPT = "'Segoe Script','Lucida Handwriting','Brush Script MT','Snell Roundhand',cursive"

# primary text colours per variant (used by Button for its inner label/icon)
VARIANT_FG = {
    "primary": "#FFFFFF",
    "ghost": "#4B3FC4",
    "glass": "#FFFFFF",
    "danger": "#FFFFFF",
    "tab": "#6C6896",
}

THEME_QSS = f"""
QWidget {{ font-family: {FONT}; color: {INK}; }}
QLabel {{ background: transparent; }}

QPushButton {{ border: none; outline: none; }}
QPushButton[variant="primary"] {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT_HI}, stop:1 {ACCENT_LO});
    border-radius: 22px;
}}
QPushButton[variant="primary"]:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #AEA1FF, stop:1 #6F60EC);
}}
QPushButton[variant="primary"]:pressed {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT}, stop:1 {ACCENT_LO});
}}
QPushButton[variant="primary"]:disabled {{ background: #CFCBEA; }}

QPushButton[variant="ghost"] {{
    background: rgba(124,108,242,0.10);
    border: 2px solid rgba(124,108,242,0.40);
    border-radius: 22px;
}}
QPushButton[variant="ghost"]:hover {{ background: rgba(124,108,242,0.20); }}
QPushButton[variant="ghost"]:pressed {{ background: rgba(124,108,242,0.30); }}

QPushButton[variant="glass"] {{
    background: rgba(255,255,255,0.14);
    border: 2px solid rgba(255,255,255,0.38);
    border-radius: 22px;
}}
QPushButton[variant="glass"]:hover {{ background: rgba(255,255,255,0.24); }}

QPushButton[variant="danger"] {{ background: {DANGER}; border-radius: 22px; }}

QPushButton[variant="tab"] {{
    background: transparent; border: none; border-bottom: 4px solid transparent; border-radius: 0;
}}
QPushButton[variant="tab"]:checked {{ border-bottom: 4px solid {ACCENT}; }}

QSlider::groove:horizontal {{ height: 8px; background: {LINE}; border-radius: 4px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 4px; }}
QSlider::handle:horizontal {{
    width: 26px; height: 26px; margin: -10px 0; border-radius: 13px;
    background: white; border: 4px solid {ACCENT};
}}

QProgressBar {{
    background: rgba(124,108,242,0.18); border: none; border-radius: 11px;
    min-height: 22px; max-height: 22px; text-align: center; color: transparent;
}}
QProgressBar::chunk {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT_HI}, stop:1 {ACCENT_LO});
    border-radius: 11px;
}}

QLineEdit {{
    background: white; border: 2px solid {LINE}; border-radius: 16px;
    padding: 12px 18px; font-size: 22px; color: {INK};
}}
QLineEdit:focus {{ border: 2px solid {ACCENT}; }}
"""


def heading(size: int = 46, color: str = INK, weight: int = 800) -> str:
    return f"font-size:{size}px;font-weight:{weight};color:{color};background:transparent;"


def text_style(size: int = 22, color: str = MUTED, weight: int = 500) -> str:
    return f"font-size:{size}px;font-weight:{weight};color:{color};background:transparent;"
