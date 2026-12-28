"""Vista Ajustes: formulario, cookies y versiones (anexo §12).

Solo muestra y avisa; guardar, restablecer y las cookies las resuelve quien
escuche las señales.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

import strings
from core.api_schema import CookieDomain, Health, Settings
from ui import palettes
from ui.fonts import mono, text
from ui.metrics import Metrics
from ui.widgets.settings_form import SettingsForm

BUTTON_W = 112
FORM_MAX_W = 960  # más ancho que esto el formulario se estira sin ganar nada


def _button(label: str, primary: bool = False) -> QPushButton:
    button = QPushButton(label)
    button.setProperty("role", "primary" if primary else "action")
    button.setFont(text(Metrics.FONT_BODY))
    button.setFixedHeight(Metrics.COMMAND_H)
    button.setMinimumWidth(BUTTON_W)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


class SettingsView(QWidget):
    """Ajustes editables con guardado explícito."""

    save = Signal()
    reset = Signal()
    import_cookies = Signal()
    delete_domain = Signal(str)
    pick_folder = Signal()
    clear_thumbnails = Signal()
    update_ytdlp = Signal()
    restore_ytdlp = Signal()
    update_app = Signal()
    accent_changed = Signal(str)
    auto_update_changed = Signal(bool)
    hero_changed = Signal(bool)
    related_changed = Signal(bool)
    tips_changed = Signal(bool)
    edit_sources = Signal()
    check_sources = Signal()
    copy_ext_key = Signal()
    open_ext_folder = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.form = SettingsForm()
        self.domains = QListWidget()
        self.domains.setAccessibleName(strings.UI_SET_COOKIES)
        self.domains.setFixedHeight(5 * (Metrics.ROW_TITLE + Metrics.XS))
        self.import_button = _button(strings.UI_SET_COOKIES_IMPORT)
        self.delete_button = _button(strings.UI_SET_COOKIES_DELETE)
        self.delete_button.setEnabled(False)
        cookies = QHBoxLayout()
        cookies.addWidget(self.import_button)
        cookies.addWidget(self.delete_button)
        cookies.addStretch()
        self.form.cookies_slot.addWidget(self.domains)
        self.form.cookies_slot.addLayout(cookies)

        self.accent = QComboBox()
        self.accent.setAccessibleName(strings.UI_SET_ACCENT)
        for key in palettes.ACCENTS:
            self.accent.addItem(strings.UI_ACCENT_NAMES[key], key)
        self.accent.currentIndexChanged.connect(
            lambda _: self.accent_changed.emit(str(self.accent.currentData()))
        )
        self.auto_update = QCheckBox(strings.UI_SET_AUTO_UPDATE)
        self.auto_update.toggled.connect(self.auto_update_changed)
        self.hero_toggle = QCheckBox(strings.UI_SET_HERO)
        self.hero_toggle.toggled.connect(self.hero_changed)
        self.related_toggle = QCheckBox(strings.UI_SET_SHELF_RELATED)
        self.related_toggle.toggled.connect(self.related_changed)
        self.tips_toggle = QCheckBox(strings.UI_SET_SHELF_TIPS)
        self.tips_toggle.toggled.connect(self.tips_changed)
        self.about = QLabel()
        self.about.setFont(mono(Metrics.FONT_CAPTION))
        self.about.setProperty("role", "secondary")
        self.legal = QLabel(strings.LEGAL)
        self.legal.setWordWrap(True)
        self.legal.setProperty("role", "secondary")
        self.clear_button = _button(strings.UI_SET_CLEAR_THUMBS)
        self.clear_button.setMinimumWidth(2 * BUTTON_W)
        self.sources_button = _button(strings.UI_SRC_BUTTON)
        self.sources_button.setMinimumWidth(2 * BUTTON_W)
        self.check_sources_button = _button(strings.UI_SRC_CHECK_BUTTON)
        self.check_sources_button.setMinimumWidth(2 * BUTTON_W)
        self.update_button = _button(strings.UI_SET_UPDATE_YTDLP)
        self.update_button.setMinimumWidth(2 * BUTTON_W)
        self.restore_button = _button(strings.UI_SET_RESTORE_YTDLP)
        self.app_button = _button(strings.UI_SET_UPDATE_APP)
        self.app_button.setMinimumWidth(2 * BUTTON_W)
        self.restore_button.setMinimumWidth(2 * BUTTON_W)
        self.form.append(strings.UI_SET_APPEARANCE, self.accent)
        self.form.append(
            strings.UI_SRC_BUTTON,
            self.sources_button,
            self.check_sources_button,
        )
        self.ext_key_button = _button(strings.UI_EXT_COPY_KEY)
        self.ext_folder_button = _button(strings.UI_EXT_OPEN_FOLDER)
        self.form.append(
            strings.UI_EXT_SECTION,
            self.ext_key_button,
            self.ext_folder_button,
        )
        self.form.append(
            strings.UI_SET_ABOUT,
            self.about,
            self.legal,
            self.auto_update,
            self.hero_toggle,
            self.related_toggle,
            self.tips_toggle,
            self.app_button,
            self.update_button,
            self.restore_button,
            self.clear_button,
        )

        body = QWidget()
        body.setObjectName("settingsBody")
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, Metrics.L, 0)
        self.form.setMaximumWidth(FORM_MAX_W)
        self.form.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        centered = QHBoxLayout()
        centered.addStretch(1)
        centered.addWidget(self.form, 100)
        centered.addStretch(1)
        column.addLayout(centered)
        column.addStretch()
        self.scroller = QScrollArea()
        self.scroller.setWidgetResizable(True)
        self.scroller.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroller.setWidget(body)
        self.scroller.setAccessibleName(strings.UI_SET_NAME)
        self.scroller.viewport().setAutoFillBackground(False)

        self.save_button = _button(strings.UI_SET_SAVE, primary=True)
        self.reset_button = _button(strings.UI_SET_RESET)
        footer = QHBoxLayout()
        footer.addStretch()
        footer.addWidget(self.reset_button)
        footer.addWidget(self.save_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(Metrics.XL, Metrics.L, Metrics.XL, Metrics.L)
        layout.setSpacing(Metrics.M)
        layout.addWidget(self.scroller, 1)
        layout.addLayout(footer)

        self.save_button.clicked.connect(self.save)
        self.reset_button.clicked.connect(self.reset)
        self.import_button.clicked.connect(self.import_cookies)
        self.delete_button.clicked.connect(self._delete)
        self.form.pick_folder.connect(self.pick_folder)
        self.clear_button.clicked.connect(self.clear_thumbnails)
        self.sources_button.clicked.connect(self.edit_sources)
        self.check_sources_button.clicked.connect(self.check_sources)
        self.ext_key_button.clicked.connect(self.copy_ext_key)
        self.ext_folder_button.clicked.connect(self.open_ext_folder)
        self.app_button.clicked.connect(self.update_app)
        self.update_button.clicked.connect(self.update_ytdlp)
        self.restore_button.clicked.connect(self.restore_ytdlp)
        self.domains.currentRowChanged.connect(
            lambda row: self.delete_button.setEnabled(row >= 0)
        )

    def fill(self, settings: Settings) -> None:
        self.form.fill(settings)

    def show_cookies(self, items: list[CookieDomain]) -> None:
        self.domains.clear()
        for item in items:
            row = strings.UI_SET_COOKIES_ROW.format(
                domain=item.domain, count=item.count
            )
            self.domains.addItem(row)
            self.domains.item(self.domains.count() - 1).setData(
                Qt.ItemDataRole.UserRole, item.domain
            )
        if not items:
            self.domains.addItem(strings.UI_SET_COOKIES_NONE)
            self.domains.item(0).setFlags(Qt.ItemFlag.NoItemFlags)

    def show_versions(self, health: Health) -> None:
        missing = strings.UI_SET_MISSING
        rows = {
            strings.UI_SET_ABOUT_APP: health.app_version,
            "yt-dlp": health.ytdlp_version or missing,
            "ffmpeg": health.ffmpeg_version or missing,
            "ffprobe": health.ffprobe_version or missing,
        }
        self.about.setText(
            "\n".join(
                strings.UI_SET_ABOUT_LINE.format(name=k, value=v)
                for k, v in rows.items()
            )
        )

    def _delete(self) -> None:
        item = self.domains.currentItem()
        domain = item.data(Qt.ItemDataRole.UserRole) if item else None
        if domain:
            self.delete_domain.emit(domain)

    def show_hero(self, on: bool) -> None:
        self.hero_toggle.blockSignals(True)
        self.hero_toggle.setChecked(on)
        self.hero_toggle.blockSignals(False)

    def show_related(self, on: bool) -> None:
        self.related_toggle.blockSignals(True)
        self.related_toggle.setChecked(on)
        self.related_toggle.blockSignals(False)

    def show_tips(self, on: bool) -> None:
        self.tips_toggle.blockSignals(True)
        self.tips_toggle.setChecked(on)
        self.tips_toggle.blockSignals(False)

    def show_auto_update(self, on: bool) -> None:
        self.auto_update.blockSignals(True)
        self.auto_update.setChecked(on)
        self.auto_update.blockSignals(False)

    def show_accent(self, key: str) -> None:
        """Marca el color vigente sin volver a aplicarlo."""
        self.accent.blockSignals(True)
        self.accent.setCurrentIndex(max(self.accent.findData(key), 0))
        self.accent.blockSignals(False)
