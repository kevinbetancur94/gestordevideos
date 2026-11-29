"""Un único reloj de animación; parado si no hay nada visible que animar."""

from PySide6.QtCore import QElapsedTimer, QObject, QTimer
from PySide6.QtGui import QHideEvent, QShowEvent
from PySide6.QtWidgets import QWidget
from shiboken6 import isValid

from ui.metrics import Metrics


class AnimatedWidget(QWidget):
    """Base de los widgets animados: se apuntan al reloj solo mientras se ven."""

    def __init__(self, clock: "AnimationClock", parent: QWidget | None = None):
        super().__init__(parent)
        self.clock = clock
        self._animating = True

    def set_animating(self, animating: bool) -> None:
        """Sin trabajo en marcha no hace falta repintar."""
        self._animating = animating
        self._sync(self.isVisible())

    def tick(self, elapsed_ms: int) -> None:
        """Avanza la animación."""
        self.update()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._sync(True)

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self._sync(False)

    def _sync(self, visible: bool) -> None:
        if visible and self._animating:
            self.clock.register(self)
        else:
            self.clock.unregister(self)


class AnimationClock(QObject):
    """QTimer compartido de 33 ms."""

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._widgets: dict[int, AnimatedWidget] = {}
        self._tracked: set[int] = set()
        self._paused = False
        self._elapsed = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setInterval(Metrics.CLOCK_MS)
        self._timer.timeout.connect(self._tick)

    def register(self, widget: AnimatedWidget) -> None:
        key = id(widget)
        if key not in self._tracked:
            # Un widget destruido sin ocultarse no debe quedarse apuntado.
            widget.destroyed.connect(lambda *_, key=key: self._forget(key))
            self._tracked.add(key)
        self._widgets[key] = widget
        self._update()

    def unregister(self, widget: AnimatedWidget) -> None:
        self._widgets.pop(id(widget), None)
        self._update()

    def set_paused(self, paused: bool) -> None:
        """Ventana minimizada u oculta por completo."""
        self._paused = paused
        self._update()

    def is_running(self) -> bool:
        return self._timer.isActive()

    def _forget(self, key: int) -> None:
        self._tracked.discard(key)
        self._widgets.pop(key, None)
        # Al cerrar, el reloj puede destruirse antes que los widgets.
        if isValid(self) and isValid(self._timer):
            self._update()

    def _update(self) -> None:
        wanted = bool(self._widgets) and not self._paused
        if wanted and not self._timer.isActive():
            self._elapsed.start()
            self._timer.start()
        elif not wanted:
            self._timer.stop()

    def _tick(self) -> None:
        elapsed = int(self._elapsed.elapsed())
        for widget in list(self._widgets.values()):
            widget.tick(elapsed)
