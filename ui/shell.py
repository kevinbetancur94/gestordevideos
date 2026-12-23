"""Ventana principal: barra lateral, cuatro vistas y barra de estado."""

import json

from PySide6.QtCore import QByteArray, QEvent, QSettings
from PySide6.QtGui import (
    QCloseEvent,
    QHideEvent,
    QIcon,
    QKeySequence,
    QShortcut,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import strings
from ui import app_update, nav, palettes, qss, theme, transitions
from ui.anim import AnimationClock
from ui.fonts import ASSETS, text
from ui.metrics import Metrics
from ui.nav import ITEMS
from ui.state import DownloadListModel
from ui.tray import Tray
from ui.views.downloads import DownloadsView
from ui.views.history import HistoryView
from ui.views.library import LibraryView
from ui.views.onboarding import OnboardingView
from ui.views.settings import SettingsView
from ui.views.stats import StatsView
from ui.views.suggestions import SuggestionsView
from ui.widgets.sidebar import Sidebar
from ui.widgets.status_bar import StatusBar
from ui.widgets.toast import Toasts

GEOMETRY = "ventana/geometria"
HERO_KEY = "paraTi/portada"
RELATED_KEY = "paraTi/parecido"
TIPS_KEY = "paraTi/retomar"
FAVS_KEY = "paraTi/favoritas"
FAVS_ADULT_KEY = "paraTi/favoritas18"


def apply_theme() -> None:
    """Reaplica la hoja de estilos del tema activo a toda la aplicación."""
    app = QApplication.instance()
    if isinstance(app, QApplication):
        app.setStyleSheet(qss.build(theme.active))


def setup(app: QApplication) -> None:
    """Estilo base, fuente y tema; los cambios de tema se aplican solos."""
    app.setStyle("Fusion")
    app.setFont(text(Metrics.FONT_BODY))
    if not app.property("temaConectado"):  # una sola vez, aunque se repita
        theme.bus.changed.connect(apply_theme)
        app.setProperty("temaConectado", True)
    apply_theme()


class Shell(QMainWindow):
    """Marco nativo; recuerda tamaño y posición."""

    def __init__(self, store: QSettings) -> None:
        super().__init__()
        self.store = store
        self.clock = AnimationClock(self)
        self.setWindowTitle(strings.UI_WINDOW_TITLE)
        self.setWindowIcon(QIcon(str(ASSETS / "app-icon-neutral.svg")))
        self.setMinimumSize(Metrics.MIN_W, Metrics.MIN_H)

        self.model = DownloadListModel(self)
        self.sidebar = Sidebar()
        self.views = QStackedWidget()
        self.downloads = DownloadsView(self.model, self.clock)
        self.history = HistoryView()
        self.library = LibraryView()
        self.suggestions = SuggestionsView()
        self.stats = StatsView()
        self.settings = SettingsView()
        for view in (
            self.downloads,
            self.history,
            self.library,
            self.suggestions,
            self.stats,
            self.settings,
        ):
            self.views.addWidget(view)
        self.status = StatusBar()

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self.sidebar)
        row.addWidget(self.views, 1)
        root = QWidget()
        column = QVBoxLayout(root)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addLayout(row, 1)
        column.addWidget(self.status)
        self.onboarding = OnboardingView()
        self.pages = QStackedWidget()  # 0: la app, 1: el primer arranque
        self.pages.addWidget(root)
        self.pages.addWidget(self.onboarding)
        self.setCentralWidget(self.pages)
        self.toasts = Toasts(self)
        self.tray = Tray(ASSETS / "app-icon-neutral.svg", self)
        self.tray.set_visible(True)
        self.close_to_tray = False
        self.quitting = False
        self.tray.show_requested.connect(self.restore)
        self.tray.quit_requested.connect(self.quit)
        panic = QShortcut(QKeySequence("Ctrl+Shift+H"), self)
        panic.activated.connect(self.hide_away)

        self.sidebar.selected.connect(self.views.setCurrentIndex)
        self.views.currentChanged.connect(
            lambda _: transitions.fade_in(self.views.currentWidget())
        )
        self.settings.show_accent(palettes.apply(palettes.saved(store)))
        self.settings.accent_changed.connect(self._accent)
        self.settings.show_auto_update(app_update.auto_enabled(store))
        self.settings.auto_update_changed.connect(
            lambda on: app_update.remember_auto(store, on)
        )
        self.downloads.open_suggestions.connect(self._go_suggestions)
        self.downloads.open_roulette.connect(self._go_roulette)
        hero_on = bool(store.value(HERO_KEY, True, type=bool))
        self.suggestions.set_hero_enabled(hero_on)
        self.settings.show_hero(hero_on)
        self.settings.hero_changed.connect(lambda on: self._hero(store, on))
        self.suggestions.hero_hidden.connect(lambda: self._hero(store, False))
        related_on = bool(store.value(RELATED_KEY, True, type=bool))
        self.suggestions.set_related_enabled(related_on)
        self.settings.show_related(related_on)
        self.settings.related_changed.connect(lambda on: self._related(store, on))
        self.suggestions.related_hidden.connect(lambda: self._related(store, False))
        tips_on = bool(store.value(TIPS_KEY, True, type=bool))
        self.suggestions.set_tips_enabled(tips_on)
        self.settings.show_tips(tips_on)
        self.settings.tips_changed.connect(lambda on: self._tips(store, on))
        self.suggestions.tips_hidden.connect(lambda: self._tips(store, False))
        for adult_mode, key in ((False, FAVS_KEY), (True, FAVS_ADULT_KEY)):
            raw = store.value(key, "[]")
            try:
                parsed = json.loads(raw) if isinstance(raw, str) else raw
            except ValueError:
                parsed = []
            saved_favs = [str(x) for x in parsed] if isinstance(parsed, list) else []
            self.suggestions.home.set_favorites(adult_mode, saved_favs)
        self.suggestions.home.favorites_changed.connect(
            lambda adult, items: store.setValue(
                FAVS_ADULT_KEY if adult else FAVS_KEY,
                json.dumps(items, ensure_ascii=False),
            )
        )
        keys = [(f"Ctrl+{n}", n - 1) for n in range(1, len(ITEMS) + 1)]
        keys.append(("Ctrl+,", nav.SETTINGS))
        for sequence, index in keys:
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.activated.connect(lambda index=index: self.sidebar.select(index))

        paste = QShortcut(QKeySequence("Ctrl+V"), self)
        paste.activated.connect(self._paste)

        self.resize(Metrics.MIN_W, Metrics.MIN_H)
        saved = store.value(GEOMETRY)
        if isinstance(saved, QByteArray):
            self.restoreGeometry(saved)

    def _go_suggestions(self) -> None:
        self.sidebar.select(nav.SUGGESTIONS)

    def _go_roulette(self) -> None:
        self.sidebar.select(nav.SUGGESTIONS)
        self.suggestions.home.roulette_button.click()

    def _hero(self, store: QSettings, on: bool) -> None:
        """Mostrar u ocultar la portada de «Para ti»; se recuerda entre sesiones."""
        store.setValue(HERO_KEY, on)
        self.suggestions.set_hero_enabled(on)
        self.settings.show_hero(on)

    def _related(self, store: QSettings, on: bool) -> None:
        """Mostrar u ocultar «Parecido a lo que ves»; se recuerda entre sesiones."""
        store.setValue(RELATED_KEY, on)
        self.suggestions.set_related_enabled(on)
        self.settings.show_related(on)

    def _tips(self, store: QSettings, on: bool) -> None:
        """Mostrar u ocultar «Para retomar»; se recuerda entre sesiones."""
        store.setValue(TIPS_KEY, on)
        self.suggestions.set_tips_enabled(on)
        self.settings.show_tips(on)

    def _accent(self, key: str) -> None:
        palettes.remember(self.store, palettes.apply(key))

    def show_onboarding(self, on: bool) -> None:
        """El asistente ocupa toda la ventana mientras falte completarlo."""
        self.pages.setCurrentIndex(1 if on else 0)

    def _paste(self) -> None:
        """Fuera de un campo de texto, pega y analiza (anexo §8)."""
        if self.pages.currentIndex() == 1:
            return
        self.sidebar.select(0)
        field = self.downloads.bar.field
        field.setFocus()
        field.clear()
        field.paste()
        self.downloads.bar.submit()

    def hide_away(self) -> None:
        """Pánico: la ventana desaparece y las descargas siguen."""
        if self.tray.available:
            self.hide()
        else:
            self.showMinimized()  # sin bandeja no habría cómo recuperarla

    def restore(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit(self) -> None:
        """Salir de verdad, aunque «cerrar a bandeja» esté activo."""
        self.quitting = True
        self.close()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self._sync_clock()

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self._sync_clock()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._sync_clock()

    def _sync_clock(self) -> None:
        self.clock.set_paused(self.isMinimized() or not self.isVisible())

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.close_to_tray and self.tray.available and not self.quitting:
            event.ignore()
            self.hide()
            return
        self.store.setValue(GEOMETRY, self.saveGeometry())
        self.tray.set_visible(False)
        super().closeEvent(event)
