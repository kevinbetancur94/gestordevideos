"""Botones de opción excluyentes (los preajustes del panel de análisis)."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QGridLayout, QPushButton, QWidget

from ui.metrics import Metrics


class OptionGroup(QWidget):
    """Rejilla de botones marcables; como mucho uno marcado."""

    chosen = Signal(object)  # el valor del botón marcado

    def __init__(self, columns: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.columns = columns
        self.buttons: dict[str, QPushButton] = {}
        self.current: str | None = None
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(Metrics.XS)

    def set_options(self, options: list[tuple[str, str]]) -> None:
        """Sustituye los botones por `(valor, texto)`."""
        for button in self.buttons.values():
            self.grid.removeWidget(button)
            button.hide()
            button.deleteLater()
        self.buttons, self.current = {}, None
        for index, (value, label) in enumerate(options):
            button = QPushButton(label.replace("&", "&&"))
            button.setProperty("role", "option")
            button.setCheckable(True)
            button.setMinimumHeight(Metrics.CHIP_H)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, v=value: self._clicked(v))
            self.buttons[value] = button
            self.grid.addWidget(button, index // self.columns, index % self.columns)

    def choose(self, value: str | None) -> None:
        """Marca uno, o ninguno, sin avisar."""
        self.current = value if value in self.buttons else None
        for key, button in self.buttons.items():
            button.setChecked(key == self.current)

    def _clicked(self, value: str) -> None:
        self.choose(value)
        self.chosen.emit(value)
