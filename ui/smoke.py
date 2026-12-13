"""Recorre las vistas a varios tamaños y anota avisos de Qt y recortes."""

from itertools import combinations

from PySide6.QtCore import (
    QMessageLogContext,
    QSettings,
    QtMsgType,
    qInstallMessageHandler,
)
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QWidget

from ui.shell import Shell

SIZES = ((1024, 640), (1280, 800), (1920, 1080))


def geometry_problems(root: QWidget) -> list[str]:
    """Hijos visibles fuera de su padre, solapados o menores que su mínimo."""
    problems = []
    for parent in [root, *root.findChildren(QWidget)]:
        holder = parent.parentWidget()
        if isinstance(holder, QAbstractScrollArea) and holder.viewport() is parent:
            continue  # el contenido de un área con desplazamiento puede ser mayor
        children = [
            child
            for child in parent.children()
            if isinstance(child, QWidget) and child.isVisible() and not child.isWindow()
        ]
        for child in children:
            name = type(child).__name__
            if not parent.rect().contains(child.geometry()):
                problems.append(f"{name} se sale de {type(parent).__name__}")
            need = child.minimumSizeHint()
            if child.width() < need.width() or child.height() < need.height():
                problems.append(f"{name} recortado")
        for one, two in combinations(children, 2):
            if one.geometry().intersects(two.geometry()):
                problems.append(f"{type(one).__name__} solapa {type(two).__name__}")
    return problems


def _fill_suggestions(window: Shell) -> None:
    """Deja visibles las franjas opcionales de «Para ti» con textos largos."""
    view = window.suggestions
    view.home.set_spicy(True)
    view.home.set_teaser(3, shown=True)
    view.home.set_week("Esta semana tu onda fue: " + " · ".join(["porno"] * 8))
    view.reco_bar.setVisible(True)
    long_line = ", ".join(["Erótico", "Sensual", "Pasional", "Solo adultos"] * 6)
    for label in (view.others, view.others_hot):
        label.setText(long_line)
        label.setVisible(True)


def run(app: QApplication, store: QSettings) -> list[str]:
    """Devuelve la lista de problemas; vacía si todo va bien."""
    problems: list[str] = []

    def collect(kind: QtMsgType, context: QMessageLogContext, message: str) -> None:
        if kind != QtMsgType.QtDebugMsg:
            problems.append(f"Qt: {message}")

    previous = qInstallMessageHandler(collect)
    try:
        window = Shell(store)
        window.show()
        _fill_suggestions(window)  # con todo visible es cuando se apiña
        for width, height in SIZES:
            window.resize(width, height)
            for index in range(window.views.count()):
                window.sidebar.select(index)
                app.processEvents()
                where = f"{width}x{height} vista {index}"
                if (window.width(), window.height()) != (width, height):
                    problems.append(f"{where}: la ventana no admite el tamaño")
                problems += [f"{where}: {p}" for p in geometry_problems(window)]
        window.close()
        app.processEvents()
    finally:
        qInstallMessageHandler(previous)
    return problems
