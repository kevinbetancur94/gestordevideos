"""Reglas de la interfaz comprobadas sobre el código fuente."""

import ast
import re
from pathlib import Path

UI = Path(__file__).resolve().parent.parent / "ui"
FILES = sorted(UI.rglob("*.py"))
TEXT_CALLS = {
    "setText",
    "setWindowTitle",
    "setToolTip",
    "setPlaceholderText",
    "setAccessibleName",
    "QLabel",
    "QPushButton",
    "drawText",
}
COLOR = re.compile(r"#[0-9A-Fa-f]{6}\b|rgba?\(")
FROM_THEME = {
    "Theme",
    "set_theme",
    "bus",
    "set_accent",
    "ACCENTS",
    "DEFAULT_ACCENT",
    "DARK",
    "MOOD_COLORS",
}


def name_of(call: ast.Call) -> str:
    target = call.func
    return getattr(target, "attr", getattr(target, "id", ""))


def test_no_visible_literals() -> None:
    found = []
    for path in FILES:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and name_of(node) in TEXT_CALLS:
                for argument in node.args:
                    if isinstance(argument, ast.JoinedStr) or (
                        isinstance(argument, ast.Constant)
                        and isinstance(argument.value, str)
                    ):
                        found.append(f"{path.name}:{node.lineno}")
    assert not found


def test_colors_only_in_theme() -> None:
    found = [
        path.name
        for path in FILES
        if path != UI / "theme.py" and COLOR.search(path.read_text(encoding="utf-8"))
    ]
    assert not found


def test_theme_imports() -> None:
    """`active` se lee como `theme.active`: importarlo suelto quedaría viejo."""
    found = []
    for path in FILES:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "ui.theme":
                allowed = FROM_THEME
                found += [a.name for a in node.names if a.name not in allowed]
            elif (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == "theme"
                and path.name != "qss.py"
            ):
                if node.attr not in FROM_THEME | {"active"}:
                    found.append(f"{path.name}: theme.{node.attr}")
    assert not found


def test_ui_never_imports_the_engine() -> None:
    for path in FILES:
        source = path.read_text(encoding="utf-8")
        assert not re.search(r"core\.(engine|queue|postprocess)", source), path.name
