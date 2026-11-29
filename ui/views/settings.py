"""Vista Ajustes; las secciones llegan en la 2d."""

import strings
from ui.widgets.empty_state import EmptyState


class SettingsView(EmptyState):
    """Estado vacío de la vista."""

    def __init__(self) -> None:
        super().__init__(
            "settings", strings.UI_EMPTY_SETTINGS, strings.UI_EMPTY_SETTINGS_HINT
        )
