"""Vista Descargas; la lista llega en la 2b."""

import strings
from ui.widgets.empty_state import EmptyState


class DownloadsView(EmptyState):
    """Estado vacío de la vista."""

    def __init__(self) -> None:
        super().__init__(
            "download", strings.UI_EMPTY_DOWNLOADS, strings.UI_EMPTY_DOWNLOADS_HINT
        )
