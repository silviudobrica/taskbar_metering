"""Shared colours and the stylesheet used by every dialog / window."""

BG = "#121214"
SURFACE = "#1A1A1E"
BORDER = "#2D2D35"
TEXT = "#ECEFF1"
TEXT_MUTED = "#90A4AE"
ACCENT = "#2979FF"
ACCENT_HOVER = "#448AFF"
FONT_FAMILY = "Segoe UI"

DIALOG_STYLE = f"""
    QDialog, QWidget#Window {{ background-color: {BG}; }}
    QWidget {{ font-family: '{FONT_FAMILY}', sans-serif; }}
    QLabel {{ color: {TEXT}; font-size: 12px; }}
    QLabel#Title {{ font-size: 22px; font-weight: bold; color: #FFFFFF; }}
    QLabel#Section {{ color: {ACCENT}; font-size: 11px; font-weight: bold; }}
    QLabel#Desc {{ color: {TEXT_MUTED}; font-size: 11px; }}

    QLineEdit, QSpinBox, QComboBox {{
        background-color: {SURFACE}; border: 1px solid {BORDER}; border-radius: 5px;
        padding: 5px 8px; font-size: 12px; color: #FFFFFF;
    }}
    QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border: 1px solid {ACCENT}; }}
    QComboBox QAbstractItemView {{
        background-color: {SURFACE}; color: {TEXT}; border: 1px solid {BORDER};
        selection-background-color: {ACCENT}; selection-color: #FFFFFF;
    }}

    QCheckBox {{ color: {TEXT}; font-size: 12px; spacing: 8px; }}
    QCheckBox:disabled {{ color: #607D8B; }}
    QCheckBox::indicator, QTableView::indicator {{
        width: 14px; height: 14px; border: 2px solid #546E7A; border-radius: 3px;
        background-color: {SURFACE};
    }}
    QCheckBox::indicator:hover, QTableView::indicator:hover {{ border-color: {ACCENT}; }}
    QCheckBox::indicator:checked, QTableView::indicator:checked {{
        border-color: {ACCENT}; background-color: {ACCENT};
    }}

    QPushButton {{
        background-color: {SURFACE}; border: 1px solid {BORDER}; color: #B0BEC5;
        font-size: 12px; font-weight: bold; border-radius: 5px; padding: 7px 14px;
    }}
    QPushButton:hover {{ background-color: {BORDER}; color: #FFFFFF; }}
    QPushButton:disabled {{ color: #455A64; border-color: #23232A; }}
    QPushButton#PrimaryBtn {{ background-color: {ACCENT}; color: white; border: none; }}
    QPushButton#PrimaryBtn:hover {{ background-color: {ACCENT_HOVER}; }}
    QPushButton#DangerBtn {{ background-color: #B71C1C; color: white; border: none; }}
    QPushButton#DangerBtn:hover {{ background-color: #D32F2F; }}

    QTableWidget {{
        background-color: {SURFACE}; alternate-background-color: #1E1E23;
        border: 1px solid {BORDER}; border-radius: 5px; color: {TEXT}; font-size: 12px;
        selection-background-color: #24344F; selection-color: #FFFFFF; outline: none;
    }}
    QHeaderView::section {{
        background-color: {BG}; color: {TEXT_MUTED}; font-size: 11px; font-weight: bold;
        border: none; border-bottom: 1px solid {BORDER}; padding: 5px 8px;
    }}
    QScrollBar:vertical {{ background: transparent; width: 8px; margin: 0; }}
    QScrollBar::handle:vertical {{ background: rgba(255,255,255,0.18); border-radius: 4px; min-height: 20px; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
"""
