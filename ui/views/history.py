"""Vista Historial; la tabla llega en la 2d."""

import strings
from ui.widgets.empty_state import EmptyState


class HistoryView(EmptyState):
    """Estado vacío de la vista."""

    def __init__(self) -> None:
        super().__init__(
            "history", strings.UI_EMPTY_HISTORY, strings.UI_EMPTY_HISTORY_HINT
        )
