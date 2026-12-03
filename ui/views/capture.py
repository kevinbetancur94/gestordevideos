"""Vista Capturar: navegador a la izquierda y candidatos a la derecha (anexo §10).

El navegador lo pone quien la use con `attach`; sin él (WebEngine no disponible)
la vista muestra un aviso en su lugar.
"""

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

import strings
from ui.anim import AnimationClock
from ui.metrics import Metrics
from ui.widgets.browser_bar import BrowserBar
from ui.widgets.candidate_panel import CandidatePanel
from ui.widgets.empty_state import EmptyState


class CaptureView(QWidget):
    """Barra, página y panel de candidatos colapsable."""

    def __init__(self, clock: AnimationClock, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.bar = BrowserBar()
        self.panel = CandidatePanel(clock)
        self.unavailable = EmptyState(
            "radar", strings.UI_BROWSER_UNAVAILABLE, strings.UI_EMPTY_CAPTURE_HINT
        )
        self.page = QVBoxLayout()
        self.page.setContentsMargins(0, 0, 0, 0)
        self.page.addWidget(self.unavailable, 1)
        self.web: QWidget | None = None
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(Metrics.M)
        body.addLayout(self.page, 1)
        body.addWidget(self.panel)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(Metrics.XL, Metrics.L, Metrics.XL, Metrics.L)
        layout.setSpacing(Metrics.M)
        layout.addWidget(self.bar)
        layout.addLayout(body, 1)
        self.bar.toggle_panel.connect(self.toggle_panel)

    def attach(self, web: QWidget) -> None:
        """Pone el navegador en lugar del aviso."""
        self.unavailable.hide()
        self.web = web
        self.page.addWidget(web, 1)

    def toggle_panel(self) -> None:
        self.panel.setVisible(self.panel.isHidden())
