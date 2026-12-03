"""Fila de un candidato del sniffer (anexo §10)."""

from datetime import UTC, datetime
from urllib.parse import urlsplit

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

import strings
from core.api_schema import Candidate
from ui import formatting
from ui.fonts import mono, text
from ui.metrics import Metrics
from ui.widgets.card_parts import ElidedLabel
from ui.widgets.status_pill import StatusPill, Tone

TONES = {
    "probing": Tone.MUTED,
    "valid": Tone.DONE,
    "forbidden": Tone.FAILED,
    "drm": Tone.MUTED,
    "expired": Tone.FAILED,
    "error": Tone.FAILED,
}
REASONS = {
    "drm": strings.UI_CAND_DRM,
    "forbidden": strings.UI_CAND_FORBIDDEN,
    "expired": strings.UI_CAND_EXPIRED,
    "error": strings.UI_CAND_ERROR,
}


def host_of(url: str) -> str:
    try:
        return urlsplit(url).hostname or url
    except ValueError:
        return url


def details(candidate: Candidate, now: datetime | None = None) -> str:
    """Variante máxima, ancho de banda y cuenta atrás, en una línea."""
    parts = []
    if candidate.max_height:
        parts.append(strings.UI_CAND_HEIGHT.format(height=candidate.max_height))
    if candidate.bandwidth_bps:
        parts.append(strings.UI_CAND_RATE.format(mbps=candidate.bandwidth_bps / 1e6))
    if candidate.variant_count > 1:
        parts.append(strings.UI_CAND_VARIANTS.format(count=candidate.variant_count))
    if candidate.expires_at and candidate.status == "valid":
        left = (candidate.expires_at - (now or datetime.now(UTC))).total_seconds()
        if left > 0:
            parts.append(strings.UI_CAND_EXPIRES.format(time=formatting.clock(left)))
    return " · ".join(parts)


class CandidateRow(QWidget):
    """Tipo, host, estado y las dos acciones; el DRM va en gris y sin descarga."""

    download = Signal(str)
    copy = Signal(str)

    def __init__(self, candidate: Candidate) -> None:
        super().__init__()
        self.setObjectName("candidateRow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.id = candidate.id
        self.kind = QLabel()
        self.kind.setProperty("role", "badge")
        self.kind.setFont(text(Metrics.FONT_CAPTION))
        self.host = ElidedLabel()
        self.host.setFont(text(Metrics.FONT_STRONG))
        self.pill = StatusPill()
        self.info = QLabel()
        self.info.setFont(mono(Metrics.FONT_CAPTION))
        self.info.setProperty("role", "secondary")
        self.info.setWordWrap(True)  # el panel es estrecho
        self.reason = QLabel()
        self.reason.setWordWrap(True)
        self.reason.setProperty("role", "secondary")
        self.get = QPushButton(strings.UI_CAND_DOWNLOAD)
        self.get.setProperty("role", "primary")
        self.copy_button = QPushButton(strings.UI_CAND_COPY)
        self.copy_button.setProperty("role", "action")
        for button in (self.get, self.copy_button):
            button.setFixedHeight(Metrics.PILL_H + Metrics.S)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.get.setMinimumWidth(Metrics.XXL * 3)

        top = QHBoxLayout()
        top.setSpacing(Metrics.S)
        for widget in (self.kind, self.host):
            top.addWidget(widget)
        top.setStretch(1, 1)
        top.addWidget(self.pill)
        buttons = QHBoxLayout()
        buttons.setSpacing(Metrics.S)
        buttons.addWidget(self.get)
        buttons.addWidget(self.copy_button)
        buttons.addStretch()
        column = QVBoxLayout(self)
        column.setContentsMargins(Metrics.M, Metrics.M, Metrics.M, Metrics.M)
        column.setSpacing(Metrics.XS)
        column.addLayout(top)
        for widget in (self.info, self.reason):
            column.addWidget(widget)
        column.addLayout(buttons)
        self.get.clicked.connect(lambda: self.download.emit(self.id))
        self.copy_button.clicked.connect(lambda: self.copy.emit(self.id))
        self.update_from(candidate)

    def update_from(self, candidate: Candidate, now: datetime | None = None) -> None:
        self.candidate = candidate
        self.kind.setText(strings.UI_CAND_KINDS[candidate.kind])
        self.host.set_full(host_of(candidate.url))
        label = strings.UI_CAND_STATES[candidate.status]
        self.pill.set_text(label, TONES[candidate.status])
        self.info.setText(details(candidate, now))
        self.info.setVisible(bool(self.info.text()))
        reason = REASONS.get(candidate.status, "")
        self.reason.setText(reason)
        self.reason.setVisible(bool(reason))
        self.get.setVisible(candidate.status != "drm")
        self.get.setEnabled(candidate.status == "valid")
        self.setProperty("dim", candidate.status in ("drm", "expired"))
        self.style().unpolish(self)
        self.style().polish(self)

    def tick(self, now: datetime | None = None) -> None:
        """Cuenta atrás de la caducidad."""
        self.info.setText(details(self.candidate, now))
        self.info.setVisible(bool(self.info.text()))
