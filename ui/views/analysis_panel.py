"""Panel de análisis (anexo §9): qué es el enlace y cómo bajarlo.

Solo muestra y avisa: `download` entrega el `DownloadSpec` elegido y `canceled`
la URL que se descarta. Lo que no se toca queda sin fijar para que mande lo que
diga la configuración.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

import strings
from core.contracts import DownloadSpec, ErrorCode, MediaInfo
from ui import formatting
from ui.fonts import text
from ui.metrics import Metrics
from ui.widgets.analysis_form import AnalysisForm
from ui.widgets.card_parts import ElidedLabel
from ui.widgets.thumbnail import Thumbnail


def _label(role: str = "") -> QLabel:
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.PlainText)  # títulos ajenos: nunca HTML
    label.setWordWrap(True)
    # Un título sin espacios no debe ensanchar el panel.
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    if role:
        label.setProperty("role", role)
    return label


def _button(value: str, role: str) -> QPushButton:
    button = QPushButton(value)
    button.setProperty("role", role)
    button.setFixedHeight(Metrics.COMMAND_H)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


class AnalysisPanel(QFrame):
    """Panel lateral; tres caras: analizando, resultado y fallo."""

    download = Signal(object)  # un `DownloadSpec`
    canceled = Signal(str)  # URL que no se llegó a descargar
    closed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("analysisPanel")
        self.setAccessibleName(strings.UI_PANEL_NAME)
        self.url = ""
        self.info: MediaInfo | None = None

        self.title = _label()
        self.title.setFont(text(Metrics.FONT_TITLE))
        self.meta = ElidedLabel()
        self.meta.setProperty("role", "secondary")
        self.notice = _label()
        self.notice.setProperty("level", "warning")

        self.thumb = Thumbnail(wide=True)
        self.thumb.setAccessibleName(strings.UI_PANEL_THUMB)
        self.form = AnalysisForm()

        content = QWidget()
        content.setObjectName("panelContent")
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, Metrics.S, 0)
        column.setSpacing(Metrics.S)
        for widget in (self.thumb, self.title, self.meta, self.notice, self.form):
            column.addWidget(widget)
        column.addStretch()
        scroller = QScrollArea()
        scroller.setWidgetResizable(True)
        scroller.setFrameShape(QScrollArea.Shape.NoFrame)
        scroller.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroller.setWidget(content)
        scroller.viewport().setAutoFillBackground(False)

        self.accept = _button(strings.UI_DOWNLOAD, "primary")
        self.cancel = _button(strings.UI_CANCEL, "action")
        buttons = QHBoxLayout()
        buttons.addWidget(self.cancel, 1)
        buttons.addWidget(self.accept, 2)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(Metrics.L, Metrics.L, Metrics.L, Metrics.L)
        layout.setSpacing(Metrics.M)
        layout.addWidget(scroller, 1)
        layout.addLayout(buttons)

        self.accept.clicked.connect(self.submit)
        self.cancel.clicked.connect(self.dismiss)
        for sequence, slot in (
            ("Esc", self.dismiss),
            ("Ctrl+Return", self.submit),
            ("Ctrl+Enter", self.submit),
        ):
            # Del panel: solo responden mientras está a la vista.
            QShortcut(QKeySequence(sequence), self).activated.connect(slot)
        self.hide()

    # --- caras

    def show_loading(self, url: str) -> None:
        self._reset(url)
        self.title.setText(strings.UI_ANALYZING)
        self.meta.set_full(url)

    def show_error(self, url: str, code: ErrorCode) -> None:
        """Se puede añadir igual: la tarjeta fallida ofrece cómo arreglarlo."""
        self._reset(url)
        self.title.setText(strings.UI_ANALYZE_FAILED)
        self.meta.set_full(url)
        self._warn(strings.UI_ERRORS[code])
        self.accept.setText(strings.UI_DOWNLOAD_ANYWAY)
        self.accept.setEnabled(True)

    def show_info(self, url: str, info: MediaInfo, folder: str) -> None:
        self._reset(url)
        self.info = info
        self.title.setText(info.title)
        if info.thumbnails:
            self.thumb.set_url(info.thumbnails[0])
            self.thumb.show()
        parts = [info.uploader or ""]
        if info.duration_s:
            parts.append(formatting.clock(info.duration_s))
        self.meta.set_full(strings.UI_SEP.join(p for p in parts if p))
        if info.drm:
            self._warn(strings.UI_ERRORS[ErrorCode.DRM])
            return
        notes = []
        if info.guest_quality_limited:
            notes.append(strings.UI_GUEST_LIMIT)
        if info.is_live:
            notes.append(strings.UI_LIVE_NOTICE)
        if info.entries:
            notes.append(strings.UI_PLAYLIST_NOTICE.format(count=len(info.entries)))
        self._warn("\n".join(notes))
        self.form.fill(info, folder)
        self.form.show()
        self.accept.setEnabled(True)

    def spec(self) -> DownloadSpec:
        """El pedido; solo lleva lo que se haya cambiado."""
        chosen: dict[str, object] = {"url": self.url}
        if self.info is not None:
            chosen |= self.form.choices()
        return DownloadSpec.model_validate(chosen)

    # --- acciones

    def submit(self) -> None:
        if not self.accept.isEnabled() or not self.url:
            return
        spec = self.spec()
        self.close_panel()
        self.download.emit(spec)

    def dismiss(self) -> None:
        url = self.url
        self.close_panel()
        self.canceled.emit(url)

    def close_panel(self) -> None:
        self.url, self.info = "", None
        self.hide()
        self.closed.emit()

    # --- interno

    def _reset(self, url: str) -> None:
        self.url, self.info = url, None
        self._warn("")
        self.form.hide()
        self.thumb.hide()
        self.thumb.set_url(None)
        self.accept.setText(strings.UI_DOWNLOAD)
        self.accept.setEnabled(False)
        self.show()

    def _warn(self, message: str) -> None:
        self.notice.setText(message)
        self.notice.setVisible(bool(message))
