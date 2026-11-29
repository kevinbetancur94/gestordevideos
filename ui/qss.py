"""Hoja de estilos generada desde un tema. Las fuentes se fijan en código."""

from ui.metrics import Metrics
from ui.theme import Theme


def build(theme: Theme) -> str:
    """Estilos de los widgets estándar."""
    radius = Metrics.RADIUS_CONTROL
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
QToolTip {{
    background: {theme.bg_elevated};
    color: {theme.text_primary};
    border: 1px solid {theme.border_strong};
    border-radius: {radius}px;
    padding: {Metrics.XS}px {Metrics.S}px;
}}
"""
