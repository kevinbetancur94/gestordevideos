"""Diálogo de gustos: casillas generales y, con mayoría de edad, las +18."""

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QGroupBox,
    QLabel,
    QVBoxLayout,
    QWidget,
)

import strings
from core import tastes
from core.api_schema import Tastes

COLUMNS = 3


class TasteDialog(QDialog):
    """Siempre termina con un `Tastes`: guardar, o omitir (queda como contestado)."""

    def __init__(
        self, current: Tastes, can_share: bool, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(strings.UI_TASTE_TITLE)
        self.setMinimumWidth(460)
        self.boxes: dict[str, QCheckBox] = {}
        intro = QLabel(strings.UI_TASTE_INTRO)
        intro.setWordWrap(True)
        self.adult = QCheckBox(strings.UI_TASTE_ADULT_CONFIRM)
        self.adult.setChecked(current.adult)
        self.adult_group = QWidget()  # los dos grupos +18 se habilitan juntos
        inner = QVBoxLayout(self.adult_group)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.addWidget(
            self._group(strings.UI_TASTE_GROUP_SUGGESTIVE, tastes.SUGGESTIVE, current)
        )
        inner.addWidget(
            self._group(strings.UI_TASTE_GROUP_EXPLICIT, tastes.EXPLICIT, current)
        )
        general = self._group(strings.UI_TASTE_GROUP_GENERAL, tastes.GENERAL, current)
        self.adult_group.setEnabled(current.adult)
        self.adult.toggled.connect(self.adult_group.setEnabled)
        self.share = QCheckBox(strings.UI_TASTE_SHARE)
        self.share.setChecked(current.share if current.answered else can_share)
        note = QLabel(strings.UI_TASTE_SHARE_NOTE)
        note.setWordWrap(True)
        note.setProperty("role", "secondary")
        buttons = QDialogButtonBox()
        self.save = buttons.addButton(
            strings.UI_TASTE_SAVE, QDialogButtonBox.ButtonRole.AcceptRole
        )
        self.skip = buttons.addButton(
            strings.UI_TASTE_SKIP, QDialogButtonBox.ButtonRole.RejectRole
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addWidget(general)
        layout.addWidget(self.adult)
        layout.addWidget(self.adult_group)
        if can_share:
            layout.addWidget(self.share)
            layout.addWidget(note)
        self.can_share = can_share
        layout.addWidget(buttons)

    def _group(self, title: str, ids: tuple[str, ...], current: Tastes) -> QGroupBox:
        group = QGroupBox(title)
        grid = QGridLayout(group)
        for position, key in enumerate(ids):
            box = QCheckBox(strings.UI_TASTE_LABELS[key])
            box.setChecked(key in current.tags)
            self.boxes[key] = box
            grid.addWidget(box, position // COLUMNS, position % COLUMNS)
        return group

    def result_tastes(self, saved: bool) -> Tastes:
        """Omitir marca la pregunta como contestada, sin gustos y sin compartir."""
        if not saved:
            return Tastes(answered=True)
        adult = self.adult.isChecked()
        chosen = [key for key, box in self.boxes.items() if box.isChecked()]
        return Tastes(
            answered=True,
            adult=adult,
            tags=tastes.clean(chosen, adult),
            share=self.can_share and self.share.isChecked(),
        )
