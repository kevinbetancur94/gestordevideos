"""Vista Capturar; el navegador llega en la 2c."""

import strings
from ui.widgets.empty_state import EmptyState


class CaptureView(EmptyState):
    """Estado vacío de la vista."""

    def __init__(self) -> None:
        super().__init__(
            "radar", strings.UI_EMPTY_CAPTURE, strings.UI_EMPTY_CAPTURE_HINT
        )
