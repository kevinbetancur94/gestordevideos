"""Vista Sugerencias: parecidos a lo último descargado y atajos del historial.

Solo muestra y avisa: qué hay lo decide la API, y qué hace «Descargar» lo decide
quien escuche `download`.
"""

import random
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import strings
from core.api_schema import Download, Suggestion, SuggestionKind
from core.suggest import sources as feeds
from ui import formatting
from ui.fonts import mono, text
from ui.metrics import Metrics
from ui.widgets.buttons import pill
from ui.widgets.empty_state import EmptyState
from ui.widgets.for_you import ForYouPanel
from ui.widgets.hero import HeroCard
from ui.widgets.roulette import RouletteDialog
from ui.widgets.shelf import Card, Shelf

SHELVES, EMPTY = 0, 1
RECENT_MAX = 20


class SuggestionsView(QWidget):
    """Lista de sugerencias con un botón de descarga por fila."""

    refresh = Signal()
    download = Signal(str)  # id de la sugerencia
    analyze = Signal(str)  # id de la sugerencia para abrir el panel de calidades
    similar = Signal(str)  # id de la sugerencia para buscar más parecidos
    play = Signal(str)  # id de una descarga de la biblioteca
    react = Signal(str, str)  # id de la sugerencia y «hot» o «cold»
    open_link = Signal(str)  # id de la sugerencia a visitar en el navegador
    copy_link = Signal(str)  # id de la sugerencia cuyo enlace se copia
    remove_reco = Signal(str)  # id de la recomendación que se elimina
    recommend = Signal(str, str, str)  # enlace, nota y PC destino (vacío = todos)
    recommend_card = Signal(str)  # id de la tarjeta recomendada con 1 clic
    hero_hidden = Signal()  # la persona quitó la portada
    related_hidden = Signal()  # la persona ocultó «Parecido a lo que ves»
    tips_hidden = Signal()  # la persona ocultó «Para retomar»
    another_round = Signal()  # pedir otra ronda fresca de la categoría actual

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        title = QLabel(strings.UI_SUGGEST_TITLE)
        title.setProperty("role", "page-title")
        title.setFont(text(Metrics.FONT_H2, QFont.Weight.DemiBold))
        hint = QLabel(strings.UI_SUGGEST_HINT)
        hint.setProperty("role", "secondary")
        self.button = pill(strings.UI_SUGGEST_REFRESH, primary=True)
        self.button.clicked.connect(self.refresh)
        self.home = ForYouPanel()
        self.tastes_button = pill(strings.UI_TASTE_BUTTON)
        self.others = QLabel()
        self.others.setWordWrap(True)
        self.others.setProperty("role", "secondary")
        self.others.setVisible(False)  # solo en el PC principal con sincronización
        self.others_hot = QLabel()
        self.others_hot.setWordWrap(True)
        self.others_hot.setProperty("role", "secondary")
        self.others_hot.setVisible(False)
        self.status = QLabel()
        self.status.setProperty("role", "secondary")
        self.status.setFont(mono(Metrics.FONT_CAPTION))
        self.status.setWordWrap(True)
        privacy = QLabel(strings.UI_SUGGEST_PRIVACY)
        privacy.setProperty("role", "secondary")
        privacy.setFont(text(Metrics.FONT_CAPTION))

        self.reco_field = QLineEdit()
        self.reco_field.setPlaceholderText(strings.UI_RECO_FIELD)
        self.reco_field.setAccessibleName(strings.UI_RECO_FIELD)
        self.reco_note = QLineEdit()
        self.reco_note.setPlaceholderText(strings.UI_RECO_NOTE)
        self.reco_note.setAccessibleName(strings.UI_RECO_NOTE)
        self.reco_note.setMaxLength(140)
        self.reco_target = QComboBox()
        self.reco_target.setAccessibleName(strings.UI_RECO_TARGET_ALL)
        self.reco_target.addItem(strings.UI_RECO_TARGET_ALL, "")
        self.reco_button = pill(strings.UI_RECO_BUTTON)
        self.reco_bar = QWidget()
        bar = QHBoxLayout(self.reco_bar)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.addWidget(self.reco_field, 2)
        bar.addWidget(self.reco_note, 1)
        bar.addWidget(self.reco_target)
        bar.addWidget(self.reco_button)
        self.reco_bar.setVisible(False)  # solo en el PC principal con sincronización
        self.reco_field.returnPressed.connect(self._send_reco)
        self.reco_note.returnPressed.connect(self._send_reco)
        self.reco_button.clicked.connect(self._send_reco)

        self.hero = HeroCard()
        self.hero.download.connect(lambda id: self._chosen("download", id))
        self.hero.open_link.connect(lambda id: self._chosen("open", id))
        self.hero.another.connect(self._next_hero)
        self.hero.hide_requested.connect(self._hide_hero)
        self.hero_enabled = True
        self.spicy = False
        self._all: list[Card] = []
        self._groups: dict[str, list[Card]] = {
            "results": [],
            "recommended": [],
            "related": [],
            "tips": [],
        }
        self._pool: list[Card] = []
        self._hero_at = 0
        self.results = Shelf(strings.UI_SHELF_SEARCH)
        self.recommended = Shelf(strings.UI_SHELF_RECOMMENDED, featured=True)
        self.related = Shelf(strings.UI_SHELF_RELATED, hideable=True)
        self.tips = Shelf(strings.UI_SHELF_TIPS, hideable=True)
        self.recent = Shelf(strings.UI_SHELF_RECENT)
        self.related.hide_requested.connect(self._hide_related)
        self.tips.hide_requested.connect(self._hide_tips)
        self.shelves = (
            self.results,
            self.recommended,
            self.related,
            self.tips,
            self.recent,
        )
        self._base_menu = [
            ("download", strings.UI_MENU_DOWNLOAD),
            ("analyze", strings.UI_ACT_QUALITY),
            ("similar", strings.UI_ACT_SIMILAR),
            ("open", strings.UI_MENU_OPEN),
            ("copy", strings.UI_MENU_COPY),
            ("hot", strings.UI_MENU_HOT),
            ("cold", strings.UI_MENU_COLD),
        ]
        self._base_actions = [
            ("download", strings.UI_ACT_DOWNLOAD),
            ("analyze", strings.UI_ACT_QUALITY),
            ("similar", strings.UI_ACT_SIMILAR),
            ("open", strings.UI_ACT_WATCH),
            ("copy", strings.UI_ACT_COPY),
            ("hot", strings.UI_MENU_HOT),
            ("cold", strings.UI_MENU_COLD),
        ]
        for shelf in (self.results, self.recommended, self.related, self.tips):
            shelf.activated.connect(self.download)
            shelf.set_menu(list(self._base_menu))
            shelf.set_actions(list(self._base_actions))
            shelf.chosen.connect(self._chosen)
        extra = ("remove", strings.UI_ACT_REMOVE)  # solo para lo que mandó el principal
        self.recommended.set_menu([*self.recommended.entries, extra])
        self.recommended.set_actions([*self.recommended.action_list, extra])
        self.recent.activated.connect(self.play)
        self._raw_results: list[tuple[Card, float | None, str]] = []
        self.results_filter = QWidget()
        self.filter_duration = QComboBox()
        self.filter_duration.setAccessibleName(strings.UI_FILTER_DURATION)
        for label, key in (
            (strings.UI_FILTER_DUR_ANY, ""),
            (strings.UI_FILTER_DUR_SHORT, "short"),
            (strings.UI_FILTER_DUR_MID, "mid"),
            (strings.UI_FILTER_DUR_LONG, "long"),
        ):
            self.filter_duration.addItem(label, key)
        self.filter_site_label = QLabel(strings.UI_FILTER_SITE)
        self.filter_site_label.setProperty("role", "secondary")
        self.filter_site = QComboBox()
        self.filter_site.setAccessibleName(strings.UI_FILTER_SITE)
        self.filter_sort = QComboBox()
        self.filter_sort.setAccessibleName(strings.UI_FILTER_SORT)
        for label, key in (
            (strings.UI_FILTER_SORT_DEFAULT, ""),
            (strings.UI_FILTER_SORT_LONG, "long"),
            (strings.UI_FILTER_SORT_SHORT, "short"),
        ):
            self.filter_sort.addItem(label, key)
        self.filter_empty = QLabel(strings.UI_FILTER_EMPTY)
        self.filter_empty.setProperty("role", "secondary")
        self.filter_empty.setVisible(False)
        dur_label = QLabel(strings.UI_FILTER_DURATION)
        dur_label.setProperty("role", "secondary")
        sort_label = QLabel(strings.UI_FILTER_SORT)
        sort_label.setProperty("role", "secondary")
        self.another_button = pill(strings.UI_RESULTS_ANOTHER)
        self.another_button.clicked.connect(self.another_round)
        self.another_button.setVisible(False)
        frow = QHBoxLayout(self.results_filter)
        frow.setContentsMargins(0, 0, 0, 0)
        frow.setSpacing(Metrics.S)
        frow.addWidget(dur_label)
        frow.addWidget(self.filter_duration)
        frow.addWidget(self.filter_site_label)
        frow.addWidget(self.filter_site)
        frow.addWidget(sort_label)
        frow.addWidget(self.filter_sort)
        frow.addStretch(1)
        frow.addWidget(self.another_button)
        self.results_filter.setVisible(False)
        for box in (self.filter_duration, self.filter_site, self.filter_sort):
            box.currentIndexChanged.connect(self._apply_results_filter)

        column = self.shelves_body = QWidget()
        rows = QVBoxLayout(column)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(Metrics.L)
        rows.addWidget(self.results_filter)
        rows.addWidget(self.filter_empty)
        for shelf in self.shelves:
            rows.addWidget(shelf)
        shelf_hint = QLabel(strings.UI_SHELF_HINT)
        shelf_hint.setProperty("role", "secondary")
        shelf_hint.setFont(text(Metrics.FONT_CAPTION))
        rows.addWidget(shelf_hint)
        rows.addStretch(1)
        self.scroller = QScrollArea()

        self.empty = EmptyState(
            "lightbulb", strings.UI_EMPTY_SUGGEST, strings.UI_EMPTY_SUGGEST_HINT
        )
        self.body = QStackedWidget()
        self.body.addWidget(column)
        self.body.addWidget(self.empty)
        self.body.setCurrentIndex(EMPTY)

        head = QHBoxLayout()
        names = QVBoxLayout()
        names.setSpacing(Metrics.XS)
        names.addWidget(title)
        names.addWidget(hint)
        head.addLayout(names, 1)
        head.addWidget(self.tastes_button, 0, Qt.AlignmentFlag.AlignTop)
        head.addWidget(self.button, 0, Qt.AlignmentFlag.AlignTop)
        # Todo lo que hay bajo la cabecera va en un solo desplazamiento: con la ventana
        # pequeña se baja con la rueda en vez de apiñarse y encimarse.
        page = QWidget()
        page.setObjectName("shelvesBody")
        stack = QVBoxLayout(page)
        stack.setContentsMargins(0, 0, Metrics.M, 0)
        stack.setSpacing(Metrics.M)
        stack.addWidget(self.home)
        stack.addWidget(self.reco_bar)
        stack.addWidget(self.others)
        stack.addWidget(self.others_hot)
        stack.addWidget(self.status)
        stack.addWidget(self.hero)
        stack.addWidget(self.body, 1)
        stack.addWidget(privacy)
        self.scroller = QScrollArea()
        self.scroller.setWidgetResizable(True)
        self.scroller.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroller.setWidget(page)
        self.scroller.viewport().setAutoFillBackground(False)
        self.scroller.setAccessibleName(strings.UI_SUGGEST_TABLE_NAME)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(Metrics.L, Metrics.L, Metrics.L, Metrics.M)
        layout.setSpacing(Metrics.M)
        layout.addLayout(head)
        layout.addWidget(self.scroller, 1)

    def _chosen(self, action: str, id: str) -> None:
        if action in ("hot", "cold"):
            self.react.emit(id, action)
            return
        if action == "remove":
            self.remove_reco.emit(id)
            return
        if action == "recommend":
            self.recommend_card.emit(id)
            return
        {
            "download": self.download,
            "analyze": self.analyze,
            "similar": self.similar,
            "open": self.open_link,
            "copy": self.copy_link,
        }[action].emit(id)

    def _send_reco(self) -> None:
        link = self.reco_field.text().strip()
        if link:
            target = str(self.reco_target.currentData() or "")
            self.recommend.emit(link, self.reco_note.text().strip(), target)

    def set_busy(self, busy: bool) -> None:
        """Mientras busca no se puede pedir otra búsqueda."""
        self.button.setEnabled(not busy)
        if busy:
            self.status.setText(strings.UI_SUGGEST_BUSY)

    def show_list(self, items: list[Suggestion], status: str) -> None:
        """Reparte las sugerencias en sus filas; `status` es la línea de estado."""
        self.status.setText(status)
        groups: dict[str, list[Card]] = {
            "results": [],
            "recommended": [],
            "related": [],
            "tips": [],
        }
        raw_results: list[tuple[Card, float | None, str]] = []
        for item in items:
            clock = formatting.clock(item.duration_s) if item.duration_s else ""
            second = item.reason
            if clock:
                second = f"{second} · {clock}"
            sent = item.kind is SuggestionKind.RECOMMENDED
            is_hot = self.spicy and feeds.looks_adult(item.url)
            reco_badge = (
                strings.UI_SPICY_BADGE_RECOMMENDED
                if is_hot
                else strings.UI_SHELF_BADGE_RECOMMENDED
            )
            card = Card(
                id=item.id,
                title=item.title,
                meta=second,
                thumb=item.thumbnail_url,
                badge=reco_badge if sent else "",
                duration=clock,
                tooltip=item.url,
            )
            if sent:
                groups["recommended"].append(card)
            elif item.kind is SuggestionKind.SEARCH:
                groups["results"].append(card)
                raw_results.append((card, item.duration_s, item.site or ""))
            elif item.kind is SuggestionKind.RELATED:
                groups["related"].append(card)
            else:
                groups["tips"].append(card)
        self._groups = groups
        self._set_results(raw_results)
        self.recommended.set_cards(groups["recommended"])
        has_adult_reco = self.spicy and any(
            i.kind is SuggestionKind.RECOMMENDED and feeds.looks_adult(i.url)
            for i in items
        )
        self.recommended.set_title(
            strings.UI_SPICY_SHELF_RECOMMENDED
            if has_adult_reco
            else strings.UI_SHELF_RECOMMENDED
        )
        self.related.set_cards(groups["related"])
        self.tips.set_cards(groups["tips"])
        self._rebuild_pools()
        # Empieza en uno al azar: con el orden fijo salía siempre el mismo.
        self._hero_at = random.randrange(len(self._pool)) if self._pool else 0
        self._show_hero()
        self._sync_body()

    def _rebuild_pools(self) -> None:
        """Recalcula portada y ruleta respetando filas ocultas y tarjetas quitadas."""
        hero_kinds = ["results", "recommended"]
        if self.related.allowed:
            hero_kinds.append("related")
        all_kinds = list(hero_kinds)
        if self.tips.allowed:
            all_kinds.append("tips")
        self._pool = [c for kind in hero_kinds for c in self._groups[kind] if c.thumb]
        self._all = [c for kind in all_kinds for c in self._groups[kind] if c.thumb]
        if self._hero_at >= len(self._pool):
            self._hero_at = 0

    def _show_hero(self) -> None:
        shown = self.hero_enabled and bool(self._pool)
        self.hero.set_card(self._pool[self._hero_at] if shown else None)

    def set_hero_enabled(self, on: bool) -> None:
        self.hero_enabled = on
        self._show_hero()
        self._sync_body()

    def _hide_hero(self) -> None:
        self.set_hero_enabled(False)
        self.hero_hidden.emit()

    def set_related_enabled(self, on: bool) -> None:
        self.related.set_allowed(on)
        self._rebuild_pools()
        self._show_hero()
        self._sync_body()

    def set_tips_enabled(self, on: bool) -> None:
        self.tips.set_allowed(on)
        self._rebuild_pools()
        self._show_hero()
        self._sync_body()

    def _hide_related(self) -> None:
        self.set_related_enabled(False)
        self.related_hidden.emit()

    def _hide_tips(self) -> None:
        self.set_tips_enabled(False)
        self.tips_hidden.emit()

    def _next_hero(self) -> None:
        if self._pool:
            self._hero_at = (self._hero_at + 1) % len(self._pool)
            self._show_hero()

    def set_recent(self, items: list[Download]) -> None:
        """Lo último descargado en este PC, con el archivo que haya."""
        cards = []
        for d in items[:RECENT_MAX]:
            clock = formatting.clock(d.duration_s) if d.duration_s else ""
            meta = d.site or ""
            if clock:
                meta = f"{meta} · {clock}".strip(" ·")
            cards.append(
                Card(
                    id=d.id,
                    title=d.title or d.url,
                    meta=meta,
                    thumb=d.thumbnail_url,
                    duration=clock,
                    missing=not (d.path and Path(d.path).is_file()),
                    tooltip=d.title or d.url,
                )
            )
        self.recent.set_cards(cards)
        self._sync_body()

    def _set_results(self, raw: list[tuple[Card, float | None, str]]) -> None:
        self._raw_results = raw
        sites = sorted({site for _, _, site in raw if site})
        for box in (self.filter_duration, self.filter_site, self.filter_sort):
            box.blockSignals(True)
        self.filter_duration.setCurrentIndex(0)
        self.filter_sort.setCurrentIndex(0)
        self.filter_site.clear()
        self.filter_site.addItem(strings.UI_FILTER_SITE_ALL, "")
        for site in sites:
            self.filter_site.addItem(site, site)
        for box in (self.filter_duration, self.filter_site, self.filter_sort):
            box.blockSignals(False)
        multi = len(sites) > 1
        self.filter_site_label.setVisible(multi)
        self.filter_site.setVisible(multi)
        self.results_filter.setVisible(bool(raw))
        self._apply_results_filter()

    def _apply_results_filter(self, *_: object) -> None:
        dur = str(self.filter_duration.currentData() or "")
        site = str(self.filter_site.currentData() or "")
        order = str(self.filter_sort.currentData() or "")
        picked = []
        for card, seconds, host in self._raw_results:
            if site and host != site:
                continue
            if dur == "short" and not (seconds is not None and seconds < 300):
                continue
            if dur == "mid" and not (seconds is not None and 300 <= seconds <= 1200):
                continue
            if dur == "long" and not (seconds is not None and seconds > 1200):
                continue
            picked.append((card, seconds))
        if order == "long":
            picked.sort(key=lambda pair: pair[1] or -1.0, reverse=True)
        elif order == "short":
            picked.sort(
                key=lambda pair: pair[1] if pair[1] is not None else float("inf")
            )
        cards = [card for card, _ in picked]
        self.results.set_cards(cards)
        self.filter_empty.setVisible(bool(self._raw_results) and not cards)
        self._sync_body()

    def _sync_body(self) -> None:
        any_cards = any(not s.isHidden() for s in self.shelves) or bool(
            self._raw_results
        )
        self.body.setCurrentIndex(SHELVES if any_cards else EMPTY)

    def _open_roulette(self) -> None:
        """Ruleta con todo lo cargado que tiene miniatura; sin nada, lo avisa."""
        if not self._all:
            self.status.setText(strings.UI_ROULETTE_EMPTY)
            return
        dialog = RouletteDialog(list(self._all), self)
        dialog.set_spicy(self.spicy)
        dialog.download.connect(lambda id: self._chosen("download", id))
        dialog.open_link.connect(lambda id: self._chosen("open", id))
        dialog.react.connect(self.react)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.roulette = dialog
        dialog.open()
        dialog.start()

    def set_spicy(self, spicy: bool) -> None:
        """Títulos y saludo con tono provocativo si la persona es mayor de edad."""
        self.spicy = spicy
        names = (
            (
                strings.UI_SPICY_SHELF_SEARCH,
                strings.UI_SPICY_SHELF_RECOMMENDED,
                strings.UI_SPICY_SHELF_RELATED,
                strings.UI_SPICY_SHELF_TIPS,
                strings.UI_SPICY_SHELF_RECENT,
            )
            if spicy
            else (
                strings.UI_SHELF_SEARCH,
                strings.UI_SHELF_RECOMMENDED,
                strings.UI_SHELF_RELATED,
                strings.UI_SHELF_TIPS,
                strings.UI_SHELF_RECENT,
            )
        )
        for shelf, title in zip(self.shelves, names, strict=True):
            shelf.set_title(title)
        self.home.set_spicy(spicy)
        self.hero.set_kicker(
            strings.UI_HERO_KICKER_SPICY if spicy else strings.UI_HERO_KICKER
        )

    def set_can_recommend(self, on: bool) -> None:
        """Muestra la barra y el botón «Recomendar» en tarjetas si es el principal."""
        self.reco_bar.setVisible(on)
        extra = [("recommend", strings.UI_ACT_RECOMMEND)] if on else []
        for shelf in (self.results, self.related, self.tips):
            shelf.set_menu([*self._base_menu, *extra])
            shelf.set_actions([*self._base_actions, *extra])

    def set_targets(self, names: list[str]) -> None:
        """PCs a los que se puede dirigir una recomendación («todos» va primero)."""
        current = self.reco_target.currentData()
        self.reco_target.clear()
        self.reco_target.addItem(strings.UI_RECO_TARGET_ALL, "")
        for name in names:
            self.reco_target.addItem(name, name)
        self.reco_target.setCurrentIndex(max(self.reco_target.findData(current), 0))

    def remove(self, id: str) -> None:
        for shelf in (self.results, self.recommended, self.related, self.tips):
            shelf.remove(id)
        for kind in self._groups:
            self._groups[kind] = [c for c in self._groups[kind] if c.id != id]
        self._raw_results = [entry for entry in self._raw_results if entry[0].id != id]
        self._rebuild_pools()
        self._show_hero()
        self._sync_body()

    def mark_queued(self, id: str) -> None:
        for shelf in (self.results, self.recommended, self.related, self.tips):
            shelf.set_badge(id, strings.UI_SUGGEST_QUEUED)
