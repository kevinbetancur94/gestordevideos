"""Barra lateral pintada a mano: icono, barra de acento, foco e insignia."""

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QKeySequence,
    QPainter,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

import strings
from ui import icons, theme
from ui.fonts import ASSETS, mono, text
from ui.metrics import Metrics
from ui.nav import ITEMS

BADGE = 18


class NavButton(QAbstractButton):
    """Entrada de la barra lateral."""

    def __init__(self, icon: str, name: str, shortcut: str):
        super().__init__()
        self.icon_name, self.label, self.badge = icon, name, 0
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        native = QKeySequence(shortcut).toString(QKeySequence.SequenceFormat.NativeText)
        self.setToolTip(strings.UI_NAV_TIP.format(name=name, shortcut=native))
        self.setAccessibleName(name)
        self.setFixedSize(Metrics.SIDEBAR_W, Metrics.NAV_H)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def sizeHint(self) -> QSize:
        return QSize(Metrics.SIDEBAR_W, Metrics.NAV_H)

    def set_badge(self, count: int) -> None:
        self.badge = max(0, count)
        name = self.label
        if self.badge:
            name = strings.UI_NAV_BADGE.format(name=name, count=self.badge)
        self.setAccessibleName(name)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        colors = theme.active
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(Metrics.S, 3, -Metrics.S, -3)
        if self.isChecked() or self.underMouse():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colors.bg_elevated))
            painter.drawRoundedRect(box, Metrics.RADIUS_CONTROL, Metrics.RADIUS_CONTROL)
        if self.isChecked():
            tint = QColor(colors.accent)
            tint.setAlpha(42)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(tint)
            painter.drawRoundedRect(box, Metrics.RADIUS_CONTROL, Metrics.RADIUS_CONTROL)
            painter.setBrush(QColor(colors.accent))
            painter.drawRoundedRect(QRectF(0, 8, 4, self.height() - 16), 2, 2)
        icon_color = colors.accent if self.isChecked() else colors.text_secondary
        ratio = self.devicePixelRatioF()
        image = icons.pixmap(self.icon_name, icon_color, Metrics.ICON, ratio)
        icon_x = Metrics.L
        painter.drawPixmap(icon_x, (self.height() - Metrics.ICON) // 2, image)
        label_x = icon_x + Metrics.ICON + Metrics.M
        label_w = (
            self.width() - label_x - (BADGE + Metrics.M if self.badge else Metrics.M)
        )
        painter.setPen(
            QColor(colors.text_primary if self.isChecked() else colors.text_secondary)
        )
        weight = QFont.Weight.DemiBold if self.isChecked() else QFont.Weight.Normal
        painter.setFont(text(Metrics.FONT_BODY, weight))
        painter.drawText(
            QRectF(label_x, 0, label_w, self.height()),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            painter.fontMetrics().elidedText(
                self.label, Qt.TextElideMode.ElideRight, int(label_w)
            ),
        )
        if self.hasFocus():
            painter.setPen(QPen(QColor(colors.accent), Metrics.FOCUS_W))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(box, Metrics.RADIUS_CONTROL, Metrics.RADIUS_CONTROL)
        if self.badge:
            spot = QRectF(
                self.width() - BADGE - Metrics.M,
                (self.height() - BADGE) / 2,
                BADGE,
                BADGE,
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colors.accent))
            painter.drawEllipse(spot)
            painter.setPen(QColor(colors.on_accent))
            painter.setFont(mono(10))
            count = str(min(self.badge, 99))
            painter.drawText(spot, Qt.AlignmentFlag.AlignCenter, count)


class Sidebar(QWidget):
    """Cinco entradas exclusivas; emite el índice elegido."""

    selected = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self.setFixedWidth(Metrics.SIDEBAR_W)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, Metrics.M, 0, Metrics.M)
        layout.setSpacing(Metrics.XS)
        # Logo neutro + nombre: claro para cualquiera, discreto por defecto.
        self.logo = QLabel()
        mark = QIcon(str(ASSETS / "app-icon-neutral.svg"))
        side = Metrics.XL
        self.logo.setPixmap(mark.pixmap(side, side))
        brand_name = QLabel(strings.UI_WINDOW_TITLE)
        brand_name.setFont(text(Metrics.FONT_TITLE, QFont.Weight.Bold))
        brand = QHBoxLayout()
        brand.setContentsMargins(Metrics.L, Metrics.XS, Metrics.M, Metrics.M)
        brand.setSpacing(Metrics.S)
        brand.addWidget(self.logo)
        brand.addWidget(brand_name, 1)
        layout.addLayout(brand)
        self._group = QButtonGroup(self)
        self.buttons: list[NavButton] = []
        for index, (icon, name) in enumerate(ITEMS):
            button = NavButton(icon, name, f"Ctrl+{index + 1}")
            self._group.addButton(button, index)
            layout.addWidget(button)
            self.buttons.append(button)
        layout.addStretch()
        self.buttons[0].setChecked(True)
        self._group.idClicked.connect(self.selected)
        theme.bus.changed.connect(self.update)

    def select(self, index: int) -> None:
        self.buttons[index].setChecked(True)
        self.selected.emit(index)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(theme.active.bg_surface))
        right = self.width() - 1
        painter.fillRect(right, 0, 1, self.height(), QColor(theme.active.border))
