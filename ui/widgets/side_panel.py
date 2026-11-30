"""Coloca el panel a la derecha: empuja el contenido o lo cubre con un velo."""

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPoint, QPropertyAnimation
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

from ui import theme
from ui.metrics import Metrics


class Scrim(QWidget):
    """Velo sobre el contenido cuando el panel se superpone."""

    def paintEvent(self, event: QPaintEvent) -> None:
        color = QColor(theme.active.bg_base)
        color.setAlpha(Metrics.SCRIM_ALPHA)
        QPainter(self).fillRect(self.rect(), color)


class SidePanel(QObject):
    """Sigue el tamaño de `host`; con ventana estrecha el panel va encima."""

    def __init__(self, host: QWidget, panel: QWidget) -> None:
        super().__init__(host)
        self.host, self.panel = host, panel
        panel.setParent(host)
        panel.hide()
        self.scrim = Scrim(host)
        self.scrim.hide()
        layout = host.layout()
        assert layout
        self.margins = layout.contentsMargins()
        self.slide = QPropertyAnimation(panel, b"pos", self)
        self.slide.setDuration(Metrics.PANEL_MS)
        self.slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        host.installEventFilter(self)
        panel.installEventFilter(self)

    def place(self) -> None:
        """Ajusta ancho, velo y margen del contenido."""
        window = self.host.window().width()
        wide = window >= Metrics.PANEL_WIDE_MIN
        width = Metrics.PANEL_W if wide else Metrics.PANEL_W_SMALL
        shown = not self.panel.isHidden()
        push = shown and window >= Metrics.PANEL_PUSH_MIN
        margins = self.margins
        layout = self.host.layout()
        assert layout
        layout.setContentsMargins(
            margins.left(),
            margins.top(),
            margins.right() + (width if push else 0),
            margins.bottom(),
        )
        self.slide.stop()
        self.panel.setGeometry(self.host.width() - width, 0, width, self.host.height())
        self.scrim.setGeometry(self.host.rect())
        self.scrim.setVisible(shown and not push)
        self.scrim.raise_()
        self.panel.raise_()

    def _enter(self) -> None:
        self.place()
        self.slide.setStartValue(QPoint(self.host.width(), 0))
        self.slide.setEndValue(self.panel.pos())
        self.slide.start()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        # Al destruirse pueden llegar eventos con el objeto ya a medias.
        if not hasattr(self, "host"):
            return False
        kind = event.type()
        if watched is self.host and kind == QEvent.Type.Resize:
            self.place()
        elif watched is self.panel and kind == QEvent.Type.ShowToParent:
            self._enter()
        elif watched is self.panel and kind == QEvent.Type.HideToParent:
            self.place()
        return False
