"""Fila de chips: «Todas», «Recientes» y una por etiqueta."""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QPushButton,
    QScrollArea,
    QWidget,
)

import strings
from ui.metrics import Metrics


def _chip(label: str) -> QPushButton:
    button = QPushButton(label)
    button.setCheckable(True)
    button.setProperty("role", "chip-button")
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setFixedHeight(Metrics.CHIP_H)
    return button


class ChipBar(QScrollArea):
    """Una etiqueta a la vez (o ninguna) y «Recientes» aparte; avisa con `changed`."""

    changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAccessibleName(strings.UI_LIB_TAGS_BAR)
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setFixedHeight(Metrics.CHIP_H + Metrics.L)
        self.viewport().setAutoFillBackground(False)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.tag_buttons: dict[str, QPushButton] = {}
        self.all_button = _chip(strings.UI_LIB_ALL_TAGS)
        self.all_button.setChecked(True)
        self.group.addButton(self.all_button)
        self.recent_button = _chip(strings.UI_LIB_RECENT)
        self.recent_button.toggled.connect(lambda _: self.changed.emit())
        self.group.buttonClicked.connect(lambda _: self.changed.emit())
        body = QWidget()
        body.setObjectName("chipBody")
        body.setAutoFillBackground(False)
        self._row = QHBoxLayout(body)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(Metrics.S)
        self._row.addWidget(self.all_button)
        self._row.addWidget(self.recent_button)
        self._row.addStretch(1)
        self.setWidget(body)

    def sizeHint(self) -> QSize:
        return QSize(super().sizeHint().width(), self.height())

    def minimumSizeHint(self) -> QSize:
        """Alto fijo y ancho libre: el scroll horizontal cubre lo que no quepa."""
        return QSize(0, Metrics.CHIP_H + Metrics.L)

    @property
    def tag(self) -> str | None:
        for name, button in self.tag_buttons.items():
            if button.isChecked():
                return name
        return None

    @property
    def recent(self) -> bool:
        return self.recent_button.isChecked()

    def set_tags(self, names: list[str]) -> None:
        """Rehace los chips de etiquetas; conserva la elegida si sigue existiendo."""
        current = self.tag
        for button in self.tag_buttons.values():
            self.group.removeButton(button)
            self._row.removeWidget(button)
            button.deleteLater()
        self.tag_buttons = {}
        for name in names:
            button = _chip(f"#{name}")
            self.group.addButton(button)
            self._row.insertWidget(self._row.count() - 1, button)
            self.tag_buttons[name] = button
        (self.tag_buttons.get(current or "") or self.all_button).setChecked(True)
