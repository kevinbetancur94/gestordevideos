"""Hoja de estilos generada desde un tema. Las fuentes se fijan en código."""

from ui.metrics import Metrics
from ui.theme import MOOD_COLORS, Theme


def build(theme: Theme) -> str:
    """Estilos de los widgets estándar."""
    radius = Metrics.RADIUS_CONTROL
    moods = "".join(
        f"""
QPushButton[mood="{key}"] {{
    border: 2px solid transparent;
    border-radius: 19px;
    padding: 0 {Metrics.M}px;
    color: {theme.text_primary};
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {start}, stop:1 {end});
}}
QPushButton[mood="{key}"]:hover, QPushButton[mood="{key}"]:focus {{
    border-color: {theme.text_primary};
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {end}, stop:1 {start});
}}
QPushButton[mood="{key}"]:pressed {{ border-color: {theme.text_secondary}; }}
QPushButton[mood="{key}"]:disabled {{
    background: {theme.bg_elevated};
    color: {theme.text_muted};
}}
"""
        for key, (start, end) in MOOD_COLORS.items()
    )
    return f"""
QMainWindow, QStackedWidget {{ background: {theme.bg_base}; }}
QWidget {{ color: {theme.text_primary}; }}
QLabel {{ background: transparent; }}
QLabel[role="secondary"] {{ color: {theme.text_secondary}; }}
QLabel[level="warning"] {{ color: {theme.warning}; }}
QWidget#statusBar {{
    background: {theme.bg_surface};
    border-top: 1px solid {theme.border};
}}
QLabel[role="page-title"] {{
    border-left: 5px solid {theme.accent};
    padding-left: {Metrics.M}px;
}}
QLabel[role="shelf-title"] {{
    border-left: 4px solid {theme.accent};
    padding-left: {Metrics.S}px;
}}
QFrame#hero {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {theme.bg_elevated},
        stop:0.65 {theme.bg_surface},
        stop:1 {theme.bg_elevated});
    border: 1px solid {theme.border_strong};
    border-top: 2px solid {theme.accent};
    border-radius: {Metrics.RADIUS_DIALOG}px;
}}
QFrame#hero:hover {{ border-color: {theme.accent}; }}
QLabel[role="kicker"] {{ color: {theme.accent_hover}; }}
QFrame#downloadCard {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {theme.bg_elevated}, stop:1 {theme.bg_surface});
    border: {Metrics.FOCUS_W}px solid {theme.border};
    border-radius: {Metrics.RADIUS_CARD}px;
}}
QFrame#downloadCard:hover, QFrame#downloadCard:focus {{
    border-color: {theme.accent};
}}
QFrame#statCard:hover {{ border-color: {theme.accent}; }}
QLabel[role="chip"] {{
    background: {theme.bg_elevated};
    color: {theme.text_secondary};
    border-radius: {Metrics.XS}px;
    padding: 0 {Metrics.S}px;
}}
QPushButton[role="chip-button"] {{
    background: {theme.bg_elevated};
    color: {theme.text_secondary};
    border: 1px solid {theme.border};
    border-radius: {Metrics.CHIP_H // 2}px;
    padding: 0 {Metrics.M}px;
}}
QPushButton[role="chip-button"]:hover {{ border-color: {theme.accent}; }}
QPushButton[role="chip-button"]:checked {{
    background: {theme.accent};
    border-color: {theme.accent};
    color: {theme.on_accent};
}}
QPushButton[role="action"]:checked {{
    background: {theme.accent};
    border-color: {theme.accent};
    color: {theme.on_accent};
}}
QToolButton[role="action"], QPushButton[role="action"] {{
    background: {theme.bg_elevated};
    border: {Metrics.FOCUS_W}px solid {theme.bg_elevated};
    border-radius: {Metrics.XS}px;
}}
QPushButton[role="action"] {{ padding: 0 {Metrics.XS}px; }}
QToolButton[role="action"]:hover, QPushButton[role="action"]:hover {{
    border-color: {theme.border_strong};
}}
QToolButton[role="action"]:focus, QPushButton[role="action"]:focus {{
    border-color: {theme.accent};
}}
QLineEdit {{
    background: {theme.bg_surface};
    border: {Metrics.FOCUS_W}px solid {theme.border};
    border-radius: {radius}px;
    padding: 0 {Metrics.M}px;
    selection-background-color: {theme.accent_pressed};
}}
QLineEdit:hover {{ border-color: {theme.border_strong}; }}
QLineEdit:focus {{
    background: {theme.bg_elevated};
    border-color: {theme.accent};
}}
QLineEdit[invalid="true"] {{ border-color: {theme.warning}; }}
QLabel[tone="warning"] {{ color: {theme.warning}; }}
QPushButton[role="primary"] {{
    border: none;
    border-radius: {radius}px;
    color: {theme.text_primary};
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {theme.accent}, stop:1 {theme.violet});
}}
QPushButton[role="primary"]:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {theme.accent_hover}, stop:1 {theme.violet});
}}
QPushButton[role="primary"]:pressed {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {theme.accent_pressed}, stop:1 {theme.violet});
}}
QPushButton[role="primary"]:focus {{
    border: {Metrics.FOCUS_W}px solid {theme.text_primary};
}}
QPushButton[pill="true"] {{
    padding: 0 {Metrics.L}px;
    min-width: {Metrics.PILL_W}px;
}}
QPushButton[pill="true"][role="action"] {{
    background: {theme.bg_elevated};
    border: 1px solid {theme.border_strong};
    border-radius: {radius}px;
    color: {theme.text_primary};
}}
QPushButton[pill="true"][role="action"]:hover {{ border-color: {theme.accent}; }}
QPushButton[pill="true"][role="action"]:checked {{
    background: {theme.accent};
    border-color: {theme.accent};
    color: {theme.on_accent};
}}
QPushButton[pill="true"][role="action"]:checked:hover {{
    background: {theme.accent_hover};
    border-color: {theme.accent_hover};
}}
QPushButton[pill="true"][role="action"]:disabled {{ color: {theme.text_muted}; }}
QListView, QListWidget {{
    background: {theme.bg_surface};
    border: 1px solid {theme.border};
    border-radius: {radius}px;
}}
QListView#shelfList, QListView#libraryList {{
    background: transparent;
    border: none;
}}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle:horizontal {{
    background: {theme.border_strong};
    border-radius: {Metrics.XS}px;
    min-width: {Metrics.XXL}px;
}}
QScrollBar::handle:horizontal:hover {{ background: {theme.text_muted}; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: transparent;
}}
QScrollArea {{ background: transparent; border: none; }}
QWidget#cardList, QWidget#settingsBody, QWidget#shelvesBody,
QWidget#chipBody {{ background: transparent; }}
QFrame#statCard {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {theme.bg_elevated}, stop:1 {theme.bg_surface});
    border: 1px solid {theme.border};
    border-top: 3px solid {theme.accent};
    border-radius: {Metrics.RADIUS_CARD}px;
}}
QFrame#statCard QLabel[role="stat"] {{
    color: {theme.accent};
    background: transparent;
}}
QFrame#teaserCard {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {theme.bg_elevated}, stop:1 {theme.bg_surface});
    border: 1.5px solid {theme.accent};
    border-left: 5px solid {theme.accent};
    border-radius: {Metrics.RADIUS_CARD}px;
}}
QFrame#teaserCard QLabel {{ background: transparent; }}
QFrame#featuredShelf {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {theme.bg_elevated}, stop:1 {theme.bg_surface});
    border: 1.5px solid {theme.accent};
    border-top: 3px solid {theme.accent};
    border-radius: {Metrics.RADIUS_CARD}px;
}}
QFrame#featuredShelf QLabel[role="featured-title"] {{
    color: {theme.accent};
    background: transparent;
}}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{
    background: {theme.border_strong};
    border-radius: {Metrics.XS}px;
    min-height: {Metrics.XXL}px;
}}
QScrollBar::handle:vertical:hover {{ background: {theme.text_muted}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
QFrame#toast {{
    background: {theme.bg_elevated};
    border: 1px solid {theme.border_strong};
    border-radius: {radius}px;
}}
QFrame#analysisPanel {{
    background: {theme.bg_surface};
    border-left: 1px solid {theme.border_strong};
}}
QWidget#panelContent {{ background: transparent; }}
QPushButton[role="option"] {{
    background: transparent;
    color: {theme.text_secondary};
    border: {Metrics.FOCUS_W}px solid {theme.border};
    border-radius: {radius}px;
    padding: 0 {Metrics.S}px;
}}
QPushButton[role="option"]:checked {{
    background: {theme.bg_elevated};
    color: {theme.text_primary};
    border-color: {theme.accent};
}}
QPushButton[role="option"]:focus {{ border-color: {theme.accent_hover}; }}
QPushButton[role="primary"]:disabled {{
    background: {theme.bg_elevated};
    color: {theme.text_muted};
}}
QComboBox {{
    background: {theme.bg_surface};
    color: {theme.text_primary};
    border: {Metrics.FOCUS_W}px solid {theme.border};
    border-radius: {radius}px;
    padding: {Metrics.XS}px {Metrics.M}px;
}}
QComboBox:hover {{ border-color: {theme.border_strong}; }}
QComboBox:focus {{ border-color: {theme.accent}; }}
QComboBox QAbstractItemView {{
    background: {theme.bg_elevated};
    color: {theme.text_primary};
    border: 1px solid {theme.border_strong};
    border-radius: {radius}px;
    padding: {Metrics.XS}px;
    selection-background-color: {theme.accent_pressed};
}}
QCheckBox {{ spacing: {Metrics.S}px; }}
QCheckBox::indicator {{
    width: {Metrics.M}px;
    height: {Metrics.M}px;
    background: {theme.bg_surface};
    border: 1px solid {theme.border_strong};
    border-radius: {Metrics.XS}px;
}}
QCheckBox::indicator:checked {{
    background: {theme.accent};
    border-color: {theme.accent};
}}
QCheckBox:focus::indicator {{ border-color: {theme.accent_hover}; }}
QPushButton[role="option"]:disabled {{ color: {theme.text_muted}; }}
QTableView {{
    background: {theme.bg_base};
    alternate-background-color: {theme.bg_surface};
    color: {theme.text_primary};
    border: 1px solid {theme.border};
    border-radius: {radius}px;
    selection-background-color: {theme.bg_elevated};
    selection-color: {theme.text_primary};
    outline: 0;
}}
QTableView::item {{ padding: 0 {Metrics.S}px; }}
QTableView:focus {{ border-color: {theme.accent}; }}
QHeaderView::section {{
    background: {theme.bg_surface};
    color: {theme.text_secondary};
    border: 0;
    border-bottom: 1px solid {theme.border};
    padding: {Metrics.XS}px {Metrics.S}px;
}}
QMenu {{
    background: {theme.bg_elevated};
    color: {theme.text_primary};
    border: 1px solid {theme.border_strong};
    border-radius: {Metrics.RADIUS_CARD}px;
    padding: {Metrics.XS}px;
}}
QMenu::item {{ padding: {Metrics.XS}px {Metrics.L}px; border-radius: {Metrics.XS}px; }}
QMenu::item:selected {{ background: {theme.accent_pressed}; }}
QMenu::item:disabled {{ color: {theme.text_muted}; }}
#historyDetail {{
    background: {theme.bg_surface};
    border: 1px solid {theme.border};
    border-radius: {radius}px;
}}
QSpinBox, QDoubleSpinBox {{
    background: {theme.bg_surface};
    color: {theme.text_primary};
    border: {Metrics.FOCUS_W}px solid {theme.border};
    border-radius: {radius}px;
    padding: {Metrics.XS}px {Metrics.S}px;
}}
QSpinBox:focus, QDoubleSpinBox:focus {{ border-color: {theme.accent}; }}
QLineEdit:read-only {{ color: {theme.text_secondary}; }}
QLabel[role="badge"] {{
    background: {theme.bg_base};
    color: {theme.text_secondary};
    border: 1px solid {theme.border_strong};
    border-radius: {Metrics.XS}px;
    padding: 0 {Metrics.XS}px;
}}
QDialog {{ background: {theme.bg_surface}; }}
QDialog QPushButton {{
    background: {theme.bg_elevated};
    border: {Metrics.FOCUS_W}px solid {theme.border_strong};
    border-radius: {radius}px;
    padding: {Metrics.XS}px {Metrics.M}px;
}}
QDialog QPushButton:hover {{ border-color: {theme.accent}; }}
QDialog QPushButton:focus {{ border-color: {theme.accent}; }}
QDialog QPushButton[role="primary"] {{
    border: {Metrics.FOCUS_W}px solid {theme.accent};
    background: {theme.accent_pressed};
}}
QPlainTextEdit, QListWidget {{
    background: {theme.bg_base};
    border: 1px solid {theme.border};
    border-radius: {radius}px;
    selection-background-color: {theme.accent_pressed};
}}
QToolTip {{
    background: {theme.bg_elevated};
    color: {theme.text_primary};
    border: 1px solid {theme.border_strong};
    border-radius: {radius}px;
    padding: {Metrics.XS}px {Metrics.S}px;
}}
{moods}
"""
