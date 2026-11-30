"""Lo que se puede elegir de un análisis: preajuste, calidad, formato y destino."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

import strings
from core.contracts import MediaInfo, Preset
from ui import analysis
from ui.metrics import Metrics
from ui.widgets.card_parts import ElidedLabel
from ui.widgets.option_group import OptionGroup
from ui.widgets.quality_chip import QualityChip

PRESETS = [(p.value, analysis.PRESET_LABELS[p]) for p in analysis.PRESETS]
# El primero de cada lista es el de siempre: dejarlo no fija nada en el pedido.
CONTAINERS = ("mp4", "mkv", "webm")
AUDIO_FORMATS = ("m4a", "mp3", "opus")


def _heading(value: str) -> QLabel:
    label = QLabel(value)
    label.setProperty("role", "secondary")
    return label


def _rows(widget: QWidget) -> QVBoxLayout:
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(Metrics.XS)
    return layout


class AnalysisForm(QWidget):
    """Opciones de la descarga; `choices` solo devuelve lo que se cambió."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.directory: str | None = None
        self.playlist = False
        self.variant: str | None = None
        self.chips: dict[str, QualityChip] = {}
        self.checks: dict[str, QCheckBox] = {}

        self.presets = OptionGroup(3)
        self.presets.set_options(PRESETS)
        self.variants_title = _heading(strings.UI_VARIANTS)
        self.variants = QWidget()
        self.variant_rows = _rows(self.variants)
        self.subtitles_title = _heading(strings.UI_SUBTITLES)
        self.subtitles = QWidget()
        self.subtitle_rows = _rows(self.subtitles)
        self.format_title = _heading(strings.UI_CONTAINER)
        self.format = QComboBox()
        self.format.setAccessibleName(strings.UI_CONTAINER)
        self.name = QLineEdit()
        self.name.setPlaceholderText(strings.UI_FILENAME_HINT)
        self.name.setAccessibleName(strings.UI_FILENAME)
        self.folder = ElidedLabel()
        self.folder.setProperty("role", "secondary")
        self.browse = QPushButton(strings.UI_CHANGE)
        self.browse.setProperty("role", "action")

        form = _rows(self)
        form.setSpacing(Metrics.S)
        for widget in (
            self.presets,
            self.variants_title,
            self.variants,
            self.subtitles_title,
            self.subtitles,
            self.format_title,
            self.format,
            _heading(strings.UI_FILENAME),
            self.name,
            _heading(strings.UI_FOLDER),
        ):
            form.addWidget(widget)
        folder_row = QHBoxLayout()
        folder_row.addWidget(self.folder, 1)
        folder_row.addWidget(self.browse)
        form.addLayout(folder_row)

        self.presets.chosen.connect(self._preset_chosen)
        self.browse.clicked.connect(self._browse)

    def fill(self, info: MediaInfo, folder: str) -> None:
        """Muestra lo que ofrece este análisis, con todo sin tocar."""
        self.directory, self.playlist = None, bool(info.entries)
        self.presets.choose(Preset.BEST.value)
        for value, button in self.presets.buttons.items():
            button.setEnabled(analysis.preset_enabled(info, Preset(value)))
        self._fill_variants(info)
        self._fill_subtitles(info)
        self._formats(audio=False)
        self.name.clear()
        self.name.setEnabled(not self.playlist)
        self.folder.set_full(folder)

    def choices(self) -> dict[str, object]:
        """Campos de `DownloadSpec` elegidos aquí."""
        chosen: dict[str, object] = {}
        preset = Preset(self.presets.current or Preset.BEST.value)
        audio = preset is Preset.AUDIO
        if preset is not Preset.BEST:
            chosen["preset"] = preset
        if self.variant:
            chosen["variant_id"] = self.variant
        wanted = [name for name, box in self.checks.items() if box.isChecked()]
        if wanted and not audio:
            chosen["subtitle_ids"] = wanted
        if self.format.currentIndex() > 0:
            key = "audio_format" if audio else "container"
            chosen[key] = self.format.currentText()
        if self.name.text().strip() and not self.playlist:
            chosen["filename"] = self.name.text().strip()
        if self.directory:
            chosen["directory"] = self.directory
        return chosen

    def _fill_variants(self, info: MediaInfo) -> None:
        for chip in self.chips.values():
            chip.hide()
            chip.deleteLater()
        self.chips, self.variant = {}, None
        for choice in analysis.video_choices(info):
            chip = QualityChip(choice)
            id = choice.variant.id
            chip.clicked.connect(lambda checked, id=id: self._variant(id, checked))
            self.chips[id] = chip
            self.variant_rows.addWidget(chip, 0, Qt.AlignmentFlag.AlignLeft)
        self.variants.setVisible(bool(self.chips))
        self.variants_title.setVisible(bool(self.chips))

    def _fill_subtitles(self, info: MediaInfo) -> None:
        for box in self.checks.values():
            box.hide()
            box.deleteLater()
        self.checks = {}
        for name in info.subtitles:
            box = QCheckBox(name.replace("&", "&&"))
            self.checks[name] = box
            self.subtitle_rows.addWidget(box)
        self.subtitles.setVisible(bool(self.checks))
        self.subtitles_title.setVisible(bool(self.checks))

    def _variant(self, id: str, checked: bool) -> None:
        """Como mucho una calidad; volver a pulsarla la suelta."""
        self.variant = id if checked else None
        for key, chip in self.chips.items():
            chip.setChecked(key == self.variant)
        if self.presets.current == Preset.VIDEO.value:
            return
        self.presets.choose(None if checked else Preset.BEST.value)
        self._formats(audio=False)

    def _preset_chosen(self, value: object) -> None:
        # Un preajuste manda sobre una calidad concreta.
        self.variant = None
        for chip in self.chips.values():
            chip.setChecked(False)
        self._formats(audio=value == Preset.AUDIO.value)

    def _formats(self, audio: bool) -> None:
        self.format.clear()
        self.format.addItems(list(AUDIO_FORMATS if audio else CONTAINERS))
        self.format_title.setText(
            strings.UI_AUDIO_FORMAT if audio else strings.UI_CONTAINER
        )

    def _browse(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, strings.UI_PICK_FOLDER)
        if chosen:
            self.directory = chosen
            self.folder.set_full(chosen)
