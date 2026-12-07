"""Color de acento elegido: se recuerda en los ajustes de la ventana."""

from PySide6.QtCore import QSettings

from ui import theme

KEY = "tema/acento"
ACCENTS = theme.ACCENTS
DEFAULT = theme.DEFAULT_ACCENT


def apply(key: str) -> str:
    """Pone el acento y devuelve la clave realmente usada."""
    return theme.set_accent(key)


def saved(store: QSettings) -> str:
    value = str(store.value(KEY, DEFAULT))
    return value if value in ACCENTS else DEFAULT


def remember(store: QSettings, key: str) -> None:
    store.setValue(KEY, key)
    store.sync()
