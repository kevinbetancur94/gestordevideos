"""Campos de los ajustes (anexo §12), con `fill` y `collect` contra `Settings`."""

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

import strings
from core.api_schema import Settings
from core.metadata.naming import NamingError, build_stem, with_suffix
from ui.fonts import mono, text
from ui.metrics import Metrics

MB = 1_000_000
SPIN_W, COMBO_W, EDIT_W = 120, 260, 520
DUPLICATES = (
    ("skip", strings.UI_SET_DUP_SKIP),
    ("rename", strings.UI_SET_DUP_RENAME),
    ("overwrite", strings.UI_SET_DUP_OVERWRITE),
)
BROWSERS = (
    ("", strings.UI_SET_BROWSER_NONE),
    ("firefox", strings.UI_SET_BROWSER_FIREFOX),
    ("edge", strings.UI_SET_BROWSER_EDGE),
    ("chrome", strings.UI_SET_BROWSER_CHROME),
    ("brave", strings.UI_SET_BROWSER_BRAVE),
    ("opera", strings.UI_SET_BROWSER_OPERA),
)
LEVELS = (
    ("mosaico", strings.UI_SET_LEVEL_MOSAIC),
    ("oculto", strings.UI_SET_LEVEL_HIDDEN),
    ("off", strings.UI_SET_LEVEL_OFF),
)
FLAGS = (
    ("allow_private_networks", strings.UI_SET_PRIVATE),
    ("notifications", strings.UI_SET_NOTIFY),
    ("clipboard_monitor", strings.UI_SET_CLIPBOARD),
    ("close_to_tray", strings.UI_SET_TRAY),
    ("cache_thumbnails", strings.UI_SET_CACHE),
    ("sync_main", strings.UI_SET_SYNC_MAIN),
)
# (campo, texto, mínimo, máximo) de los números enteros y decimales
INTS = (
    ("max_concurrent", strings.UI_SET_CONCURRENT, 1, 10),
    ("fragment_concurrency", strings.UI_SET_FRAGMENTS, 1, 16),
    ("segment_retries", strings.UI_SET_RETRIES, 1, 10),
    ("manifest_max_age_min", strings.UI_SET_MANIFEST_AGE, 1, 1440),
    ("live_stale_cycles", strings.UI_SET_LIVE_STALE, 2, 100),
)
FLOATS = (
    ("live_max_hours", strings.UI_SET_LIVE_HOURS, 0.1, 72.0),
    ("live_max_gb", strings.UI_SET_LIVE_GB, 0.1, 500.0),
    ("low_disk_gb", strings.UI_SET_LOW_DISK, 0.0, 500.0),
)


def section(title: str) -> QLabel:
    label = QLabel(title)
    label.setFont(text(Metrics.FONT_TITLE))
    return label


class SettingsForm(QWidget):
    """Todos los campos editables, agrupados por secciones."""

    pick_folder = Signal()
    pick_sync_folder = Signal()
    test_sync_folder = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ints: dict[str, QSpinBox] = {}
        self.floats: dict[str, QDoubleSpinBox] = {}
        self.flags: dict[str, QCheckBox] = {}
        self.directory = QLineEdit()
        self.directory.setReadOnly(True)
        self.choose = QPushButton(strings.UI_SET_DIR_PICK)
        self.template = QLineEdit()
        self.duplicates = self._combo(DUPLICATES)
        self.browser = self._combo(BROWSERS)
        self.rate = QDoubleSpinBox()
        self.rate.setRange(0, 10_000)
        self.rate.setDecimals(1)
        self.rate.setFont(mono(Metrics.FONT_BODY))
        self.proxy = QLineEdit()
        self.level = self._combo(LEVELS)

        for box in (self.rate,):
            box.setFixedWidth(SPIN_W)
        for combo in (self.duplicates, self.browser, self.level):
            combo.setMaximumWidth(COMBO_W)
        for edit in (self.directory, self.template, self.proxy):
            edit.setMaximumWidth(EDIT_W)
        self.choose.setProperty("role", "action")
        self.choose.setFixedSize(Metrics.XXL * 3, Metrics.COMMAND_H)
        self.sections: dict[str, QFormLayout] = {}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(Metrics.M)
        general = self._block(strings.UI_SET_GENERAL, outer)
        folder = QHBoxLayout()
        folder.addWidget(self.directory, 1)
        folder.addWidget(self.choose)
        general.addRow(strings.UI_SET_DIR, folder)
        general.addRow(strings.UI_SET_TEMPLATE, self.template)
        self.preview = QLabel()
        self.preview.setWordWrap(True)
        self.preview.setProperty("role", "secondary")
        self.preview.setFont(mono(Metrics.FONT_CAPTION))
        general.addRow("", self.preview)
        self.template.textChanged.connect(self._preview)
        general.addRow(strings.UI_SET_DUPLICATES, self.duplicates)
        general.addRow(strings.UI_SET_BROWSER, self.browser)
        browser_hint = QLabel(strings.UI_SET_BROWSER_HINT)
        browser_hint.setWordWrap(True)
        browser_hint.setProperty("role", "secondary")
        browser_hint.setFont(text(Metrics.FONT_CAPTION))
        general.addRow("", browser_hint)
        discreet = self._block(strings.UI_SET_DISCREET, outer)
        discreet.addRow(strings.UI_SET_DISCREET_LEVEL, self.level)
        self._flag(discreet, "cache_thumbnails")
        self._extra_layout = QVBoxLayout()
        self._extra_layout.setContentsMargins(0, 0, 0, 0)
        self._extra_layout.setSpacing(Metrics.M)
        outer.addLayout(self._extra_layout)

        outer.addSpacing(Metrics.M)
        self.advanced_toggle = QPushButton(strings.UI_SET_ADV_SHOW)
        self.advanced_toggle.setProperty("role", "action")
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.setFixedHeight(Metrics.COMMAND_H)
        outer.addWidget(self.advanced_toggle)

        self.advanced_box = QWidget()
        adv_layout = QVBoxLayout(self.advanced_box)
        adv_layout.setContentsMargins(0, 0, 0, 0)
        adv_layout.setSpacing(Metrics.M)
        network = self._block(strings.UI_SET_NETWORK, adv_layout)
        for name in ("max_concurrent", "fragment_concurrency", "segment_retries"):
            network.addRow(*self._int(name))
        network.addRow(strings.UI_SET_RATE, self.rate)
        network.addRow(strings.UI_SET_PROXY, self.proxy)
        advanced = self._block(strings.UI_SET_ADVANCED, adv_layout)
        for name in ("manifest_max_age_min", "live_stale_cycles"):
            advanced.addRow(*self._int(name))
        for name, label, low, high in FLOATS:
            advanced.addRow(label, self._float(name, low, high))
        for name in ("allow_private_networks", "notifications"):
            self._flag(advanced, name)
        for name in ("clipboard_monitor", "close_to_tray"):
            self._flag(advanced, name)
        self.choose.clicked.connect(self.pick_folder)
        self._sync_block(adv_layout)
        self.cookies_slot = self._slot_after(strings.UI_SET_COOKIES, adv_layout)
        self.advanced_box.setVisible(False)
        outer.addWidget(self.advanced_box)
        self.advanced_toggle.toggled.connect(self._toggle_advanced)

    def _toggle_advanced(self, on: bool) -> None:
        self.advanced_box.setVisible(on)
        self.advanced_toggle.setText(
            strings.UI_SET_ADV_HIDE if on else strings.UI_SET_ADV_SHOW
        )

    def _sync_block(self, target: QVBoxLayout) -> None:
        """Historial compartido entre PCs: nombre, carpeta y si este es el principal."""
        self.device = QLineEdit()
        self.device.setPlaceholderText(strings.UI_SET_SYNC_DEVICE_HINT)
        self.sync_dir = QLineEdit()
        self.sync_dir.setReadOnly(True)
        for edit in (self.device, self.sync_dir):
            edit.setMaximumWidth(EDIT_W)
        self.sync_pick = QPushButton(strings.UI_SET_DIR_PICK)
        self.sync_clear = QPushButton(strings.UI_SET_SYNC_CLEAR)
        self.sync_test = QPushButton(strings.UI_SYNC_TEST)
        for button in (self.sync_pick, self.sync_clear, self.sync_test):
            button.setProperty("role", "action")
            button.setFixedHeight(Metrics.COMMAND_H)
            button.setMinimumWidth(Metrics.XXL * 3)
        help_text = QLabel(strings.UI_SET_SYNC_HELP)
        help_text.setWordWrap(True)
        help_text.setProperty("role", "secondary")
        block = self._block(strings.UI_SET_SYNC, target)
        block.addRow("", help_text)
        block.addRow(strings.UI_SET_SYNC_DEVICE, self.device)
        folder = QHBoxLayout()
        folder.addWidget(self.sync_dir, 1)
        folder.addWidget(self.sync_pick)
        folder.addWidget(self.sync_clear)
        block.addRow(strings.UI_SET_SYNC_FOLDER, folder)
        test = QHBoxLayout()
        test.addWidget(self.sync_test)
        test.addStretch(1)
        block.addRow("", test)
        self._flag(block, "sync_main")
        self.sync_pick.clicked.connect(self.pick_sync_folder)
        self.sync_clear.clicked.connect(self.sync_dir.clear)
        self.sync_test.clicked.connect(self.test_sync_folder)

    def _preview(self, template: str) -> None:
        """Cómo quedaría un nombre con datos de ejemplo, o por qué no vale."""
        try:
            stem = build_stem(Path(), template, dict(strings.UI_SET_TEMPLATE_SAMPLE))
        except NamingError as error:
            self.preview.setText(strings.UI_SET_TEMPLATE_BAD.format(reason=error))
            return
        path = with_suffix(stem, strings.UI_SET_TEMPLATE_EXT).as_posix()
        self.preview.setText(strings.UI_SET_TEMPLATE_PREVIEW.format(path=path))

    # --- construcción

    def _combo(self, options: tuple[tuple[str, str], ...]) -> QComboBox:
        combo = QComboBox()
        for value, label in options:
            combo.addItem(label, value)
        return combo

    def _block(self, title: str, target: QVBoxLayout) -> QFormLayout:
        """Cada sección es un bloque vertical: título y formulario."""
        target.addSpacing(Metrics.M)
        target.addWidget(section(title))
        form = QFormLayout()
        form.setHorizontalSpacing(Metrics.XL)
        form.setVerticalSpacing(Metrics.S)
        target.addLayout(form)
        self.sections[title] = form
        return form

    def _slot_after(self, title: str, target: QVBoxLayout) -> QVBoxLayout:
        """Hueco para la lista de cookies, que pone la vista."""
        target.addSpacing(Metrics.M)
        target.addWidget(section(title))
        slot = QVBoxLayout()
        target.addLayout(slot)
        return slot

    def append(self, title: str, *widgets: QWidget) -> None:
        """Sección extra visible en la parte principal, con widgets ya hechos."""
        self._extra_layout.addSpacing(Metrics.M)
        self._extra_layout.addWidget(section(title))
        for widget in widgets:
            self._extra_layout.addWidget(widget)

    def _int(self, name: str) -> tuple[str, QSpinBox]:
        _, label, low, high = next(row for row in INTS if row[0] == name)
        box = QSpinBox()
        box.setRange(low, high)
        box.setFont(mono(Metrics.FONT_BODY))
        box.setFixedWidth(SPIN_W)
        self.ints[name] = box
        return label, box

    def _float(self, name: str, low: float, high: float) -> QDoubleSpinBox:
        box = QDoubleSpinBox()
        box.setRange(low, high)
        box.setDecimals(1)
        box.setFont(mono(Metrics.FONT_BODY))
        box.setFixedWidth(SPIN_W)
        self.floats[name] = box
        return box

    def _flag(self, form: QFormLayout, name: str) -> None:
        label = next(text for key, text in FLAGS if key == name)
        box = QCheckBox(label)
        self.flags[name] = box
        form.addRow(box)

    # --- datos

    def fill(self, settings: Settings) -> None:
        self.directory.setText(settings.download_dir)
        self.template.setText(settings.filename_template)
        self._select(self.duplicates, settings.duplicate_policy)
        self._select(self.browser, settings.cookies_browser)
        self._select(self.level, settings.discreet_level)
        self.rate.setValue((settings.rate_limit_bps or 0) / MB)
        self.proxy.setText(settings.proxy or "")
        self.device.setText(settings.device_name)
        self.sync_dir.setText(settings.sync_dir or "")
        for name, box in self.ints.items():
            box.setValue(getattr(settings, name))
        for name, spin in self.floats.items():
            spin.setValue(getattr(settings, name))
        for name, check in self.flags.items():
            check.setChecked(getattr(settings, name))

    def collect(self, base: Settings) -> Settings:
        """`base` con lo que hay en los campos; valida con pydantic."""
        values: dict[str, object] = {
            "download_dir": self.directory.text(),
            "filename_template": self.template.text().strip() or base.filename_template,
            "duplicate_policy": self.duplicates.currentData(),
            "cookies_browser": self.browser.currentData(),
            "discreet_level": self.level.currentData(),
            "rate_limit_bps": int(self.rate.value() * MB) or None,
            "proxy": self.proxy.text().strip() or None,
            "device_name": self.device.text().strip(),
            "sync_dir": self.sync_dir.text().strip() or None,
        }
        values |= {name: box.value() for name, box in self.ints.items()}
        values |= {name: spin.value() for name, spin in self.floats.items()}
        values |= {name: check.isChecked() for name, check in self.flags.items()}
        return Settings.model_validate(base.model_dump() | values)

    @staticmethod
    def _select(combo: QComboBox, value: str) -> None:
        combo.setCurrentIndex(max(0, combo.findData(value)))
