"""«Para ti»: resumen semanal y búsquedas por ánimo."""

import itertools
import re
import threading
import time
import urllib.error
import urllib.request
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor, wait
from datetime import UTC, datetime
from urllib.parse import urlsplit

from pydantic import SecretStr

import strings
from api.real_reactions import ReactionEndpoints
from core import insights
from core.api_schema import (
    Download,
    Settings,
    Source,
    SourceCheck,
    SourceCheckList,
    SourceList,
    Suggestion,
    SuggestionKind,
    SuggestionList,
    Tastes,
    WeeklySummary,
)
from core.auth.cookies import CookieJar
from core.contracts import JobState, RequestContext
from core.generic.engine import cookie_header
from core.generic.http import Fetcher
from core.queue.urls import Resolver
from core.queue.worker import Worker
from core.storage.paths import Paths
from core.suggest import listing, moods
from core.suggest import sources as feeds
from core.suggest.health import SourceHealth
from core.suggest.related import Found, RelatedSearch, Seed, normalize

PER_QUERY = 2
MAX_MOOD = 24
SEARCH_SOURCES = 12  # fuentes consultadas por búsqueda escrita
MAX_SEARCH = 36
PER_SEARCH_YT = 8
SOURCES_PER_MOOD = 6  # fuentes consultadas por búsqueda (al azar entre las activas)
TAGS_PER_SOURCE = 3
SOURCE_BUDGET_S = 8.0  # tope global: una fuente lenta no frena a las demás
PAGE_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,"
    "image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
}
NAMES = {
    "soft": "música",
    "intense": "suspenso",
    "new": "ciencia ficción",
    "same": "más de lo que te gusta",
    "romantic": "romance",
    "tease": "provocador",
    "couple": "en pareja",
    "wild": "salvaje",
    "night": "terror",
    "adrenaline": "acción",
    "laugh": "comedia",
    "direct": "directo",
    "homemade": "animación",
    "girls": "solo ellas",
    "forbidden": "tentación",
}


class HomeEndpoints(ReactionEndpoints):
    """Mezcla de `RealBackend`: usa `_all`, `_read_tastes`, `worker` y `searcher`."""

    worker: Worker
    paths: Paths
    jar: CookieJar
    resolver: Resolver
    searcher: Callable[[Settings], RelatedSearch]

    def _all(
        self, text: str = "", state: JobState | None = None, site: str | None = None
    ) -> list[Download]:
        raise NotImplementedError

    def _read_tastes(self) -> Tastes:
        raise NotImplementedError

    def sources(self) -> SourceList:
        store = feeds.SourceStore(self.paths.base / feeds.FILE)
        return SourceList(items=store.read(), limit=feeds.MAX_SOURCES)

    def set_sources(self, items: list[Source]) -> SourceList:
        store = feeds.SourceStore(self.paths.base / feeds.FILE)
        saved = store.write(items)
        cache = self.__dict__.get("_search_cache")
        if cache is not None:
            cache.clear()
        return SourceList(items=saved, limit=feeds.MAX_SOURCES)

    def check_sources(self) -> SourceCheckList:
        """Prueba cada fuente activa con una palabra de prueba y cuenta sus videos."""
        active = [s for s in self.sources().items if s.enabled]

        def run(source: Source) -> SourceCheck:
            url = feeds.search_url(source.template, feeds.check_word(source))
            started = time.monotonic()
            try:
                page = self.fetch_page(url)
            except Exception as error:  # el motivo se le muestra a la persona
                rescued = self._listed(url, "") if listing.walled(error) else None
                if rescued:
                    bad = self.probe_download(rescued[0].url)
                    if bad:
                        return SourceCheck(
                            name=source.name,
                            template=source.template,
                            status="error",
                            count=len(rescued),
                            seconds=round(time.monotonic() - started, 1),
                            detail=strings.UI_SRC_HINT_NO_DOWNLOAD.format(
                                count=len(rescued), why=bad
                            ),
                        )
                    return SourceCheck(
                        name=source.name,
                        template=source.template,
                        status="ok",
                        count=len(rescued),
                        seconds=round(time.monotonic() - started, 1),
                        detail=strings.UI_SRC_VIA_YTDLP,
                    )
                why = str(getattr(error, "detail", None) or error)[:140]
                return SourceCheck(
                    name=source.name,
                    template=source.template,
                    status="error",
                    seconds=round(time.monotonic() - started, 1),
                    detail=strings.UI_SRC_HINT_ERROR.format(why=why or "sin detalle"),
                )
            found = feeds.extract(page, url, "")
            size = len(page.encode("utf-8", "replace"))
            hint = None
            if not found:
                found = self._listed(url, "") or []
                if found:
                    hint = strings.UI_SRC_VIA_YTDLP
            if not found:
                hint = self._why_empty(source, page, url, size)
                return SourceCheck(
                    name=source.name,
                    template=source.template,
                    status="empty",
                    count=0,
                    seconds=round(time.monotonic() - started, 1),
                    detail=hint,
                )
            if bad := self.probe_download(found[0].url):
                return SourceCheck(
                    name=source.name,
                    template=source.template,
                    status="error",
                    count=len(found),
                    seconds=round(time.monotonic() - started, 1),
                    detail=strings.UI_SRC_HINT_NO_DOWNLOAD.format(
                        count=len(found), why=bad
                    ),
                )
            return SourceCheck(
                name=source.name,
                template=source.template,
                status="ok",
                count=len(found),
                seconds=round(time.monotonic() - started, 1),
                detail=hint,
            )

        with ThreadPoolExecutor(max_workers=6) as pool:
            checked = list(pool.map(run, active))
        self._health().record({c.name: c.status == "ok" for c in checked})
        return SourceCheckList(items=checked)

    def _health(self) -> SourceHealth:
        return SourceHealth(self.paths.base)

    def _why_empty(self, source: Source, page: str, url: str, size: int) -> str:
        """Motivo probable de que no haya videos; guarda la página para revisarla."""
        links, images = feeds.page_stats(page, url)
        title = feeds.page_title(page)
        if feeds.looks_gated(page):
            why = strings.UI_SRC_HINT_GATE.format(title=title)
        elif size < feeds.TINY_PAGE_BYTES:
            why = strings.UI_SRC_HINT_TINY.format(size=size)
        else:
            why = strings.UI_SRC_HINT_EMPTY.format(
                size=size // 1024, links=links, images=images, title=title
            )
        saved = self._save_page(source, page)
        return (
            f"{why}. {strings.UI_SRC_HINT_SAVED.format(path=saved)}" if saved else why
        )

    def _save_page(self, source: Source, page: str) -> str | None:
        """Guarda en la carpeta de datos lo que devolvió el sitio."""
        slug = re.sub(r"[^\w.-]+", "_", source.name.strip())[:40] or "fuente"
        path = self.paths.base / feeds.DIAGNOSTIC_DIR / f"{slug}.html"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(page[: feeds.MAX_SAVED_CHARS], encoding="utf-8")
        except OSError:
            return None
        return str(path)

    def list_page(self, url: str, reason: str) -> list[Found]:
        """Videos de una página según yt-dlp (punto de sustitución en pruebas)."""
        proxy = self.worker.settings.proxy
        if self.jar.for_url(url):
            with self.jar.temporary_copy() as cookies:
                return listing.list_page(
                    url, reason, feeds.PER_PAGE, proxy=proxy, cookies=cookies
                )
        return listing.list_page(url, reason, feeds.PER_PAGE, proxy=proxy)

    def _listed(self, url: str, reason: str) -> list[Found] | None:
        """Respaldo con yt-dlp; `None` si tampoco pudo (cuenta como lectura fallida)."""
        try:
            return self.list_page(url, reason)
        except Exception:
            return None

    def probe_download(self, url: str) -> str | None:
        """Comprueba si yt-dlp puede descargar el video (sustituible en pruebas)."""
        proxy = self.worker.settings.proxy
        if self.jar.for_url(url):
            with self.jar.temporary_copy() as cookies:
                return listing.probe_video(url, proxy=proxy, cookies=cookies)
        return listing.probe_video(url, proxy=proxy)

    def fetch_page(self, url: str) -> str:
        """HTML de una página de resultados (punto de sustitución en pruebas)."""

        class Never:
            def is_set(self) -> bool:
                return False

        settings = self.worker.settings
        header = cookie_header(self.jar, url)
        context = RequestContext(
            user_agent=feeds.USER_AGENT,
            proxy=settings.proxy,
            cookie=SecretStr(header) if header else None,
        )
        fetcher = Fetcher(
            context,
            url,
            retries=1,
            allow_private=settings.allow_private_networks,
            resolve=self.resolver,
            extra_headers=PAGE_HEADERS,
        )
        try:
            body, _ = fetcher.get(url, Never(), limit=feeds.MAX_PAGE_BYTES)
        except Exception as error:
            if listing.walled(error):
                fallback = self._urllib_page(url, header, settings.proxy)
                if fallback is not None:
                    return fallback
            raise
        finally:
            fetcher.close()
        return body.decode("utf-8", "replace")

    def _urllib_page(
        self, url: str, cookie: str | None, proxy: str | None
    ) -> str | None:
        """Respaldo con urllib si httpx recibe 403/410 (p. ej. Pornhub)."""
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if parts.scheme not in ("http", "https") or not host:
            return None
        if not self.worker.settings.allow_private_networks:
            try:
                self.resolver(host)
            except Exception:
                return None
        extra_cookie = cookie or ""
        if (
            host.endswith("pornhub.com")
            and "accessAgeDisclaimerPH=" not in extra_cookie
        ):
            extra_cookie = f"{extra_cookie}; accessAgeDisclaimerPH=1".lstrip("; ")
        headers = {
            "User-Agent": feeds.USER_AGENT,
            "Accept-Language": PAGE_HEADERS["Accept-Language"],
        }
        if extra_cookie:
            headers["Cookie"] = extra_cookie
        req = urllib.request.Request(url, headers=headers)
        opener = (
            urllib.request.build_opener(
                urllib.request.ProxyHandler({"http": proxy, "https": proxy})
            )
            if proxy
            else urllib.request.build_opener()
        )
        try:
            with opener.open(req, timeout=10) as resp:
                raw: bytes = resp.read(feeds.MAX_PAGE_BYTES)
            return raw.decode("utf-8", "replace")
        except (urllib.error.URLError, OSError, TimeoutError):
            return None

    def _from_sources(
        self,
        tags: list[str],
        known: set[str],
        reason: str,
        *,
        typed: str | None = None,
        adult: bool = False,
        only_source: str | None = None,
    ) -> tuple[list[Suggestion], int]:
        """Resultados de las fuentes activas y cuántas lecturas fallaron.

        Con `typed` se busca esa frase en más fuentes; si no, las palabras de `tags`.
        Las fuentes +18 y las generales nunca se mezclan: con `adult` solo se
        consultan las +18, y sin él solo las generales.
        """
        enabled = [s for s in self.sources().items if s.enabled and s.adult == adult]
        if only_source:
            enabled = [s for s in enabled if s.name == only_source]
        kind = SuggestionKind.SEARCH
        if typed is None:
            active = self._health().pick(enabled, SOURCES_PER_MOOD)
            jobs = [
                (source, strings.UI_TASTE_LABELS[tag].lower())
                for source in active
                for tag in tags[:TAGS_PER_SOURCE]
            ]
        else:
            active = self._health().pick(enabled, SEARCH_SOURCES)
            jobs = [(source, typed) for source in active]

        def run(job: tuple[Source, str]) -> list[Found] | None:
            source, word = job
            url = feeds.search_url(source.template, word)
            why = f"{reason} · {source.name}"
            try:
                page = self.fetch_page(url)
            except Exception as error:  # un sitio caído no debe tumbar la búsqueda
                return self._listed(url, why) if listing.walled(error) else None
            return feeds.extract(page, url, why) or self._listed(url, why) or []

        results: list[list[Found] | None] = []
        if jobs:
            pool = ThreadPoolExecutor(max_workers=6)
            futures: list[Future[list[Found] | None]] = [
                pool.submit(run, job) for job in jobs
            ]
            done, _ = wait(futures, timeout=SOURCE_BUDGET_S)
            pool.shutdown(wait=False, cancel_futures=True)
            results = [f.result() if f in done else None for f in futures]
        outcome: dict[str, bool] = {}
        for (source, _), batch in zip(jobs, results, strict=True):
            outcome[source.name] = outcome.get(source.name, False) or bool(batch)
        self._health().record(outcome)
        items: list[Suggestion] = []
        seen = set(known)
        batches = [
            sorted(
                batch,
                key=lambda f: (bool(f.thumbnail), bool(f.duration_s)),
                reverse=True,
            )
            for batch in results
            if batch
        ]
        for slot in itertools.zip_longest(*batches):
            for f in slot:
                if f is None:
                    continue
                key = normalize(f.url)
                if key in seen:
                    continue
                seen.add(key)
                items.append(_suggestion(f, f.reason, kind))
        return items, sum(1 for r in results if r is None)

    def weekly_summary(self) -> WeeklySummary:
        return insights.weekly(self._all(state=JobState.COMPLETED), datetime.now(UTC))

    def mood(
        self, name: moods.Mood, exclude: list[str] | None = None
    ) -> SuggestionList:
        """Busca por las etiquetas que encajan con el ánimo; no se guarda en caché."""
        mine = self._read_tastes()
        # Solo «Tentación» (y solo con mayoría de edad confirmada) consulta fuentes +18.
        explicit = name == "forbidden" and mine.adult
        all_downloads = self._all()
        recent_titles = [
            d.title
            for d in all_downloads
            if d.state is JobState.COMPLETED
            and d.title
            and feeds.looks_adult(d.url) == explicit
        ][:20]
        week = [t.tag for t in self.weekly_summary().top]
        liked = [
            tag
            for title in (*self.hot_titles(exclude_adult=not explicit), *recent_titles)
            for tag in insights.tags_in(title)
        ]
        picked = moods.pick(name, [*mine.tags, *liked], mine.adult, week)
        seeds = [Seed(strings.UI_TASTE_LABELS[tag].lower(), "") for tag in picked]
        skip = {normalize(u) for u in (exclude or [])[:60] if u}
        known = {normalize(d.url) for d in all_downloads} | self.cold_urls() | skip
        error = None
        found: list[Found] = []
        try:
            if not explicit:
                found = self.searcher(self.worker.settings).search(
                    seeds, known, PER_QUERY
                )
        except RuntimeError as failure:
            error = str(failure) or "la búsqueda no respondió"
        reason = f"Categoría: {NAMES[name]}"
        if explicit and not any(s.enabled and s.adult for s in self.sources().items):
            error = strings.UI_SEARCH_NO_ADULT_SOURCES
        extra, failed = self._from_sources(picked, known, reason, adult=explicit)
        if failed and not extra and not found and error is None:
            error = "no se pudieron leer las fuentes"
        items = [
            *extra,
            *(_suggestion(f, reason, SuggestionKind.SEARCH) for f in found),
        ]
        unique = {i.id: i for i in items}
        return SuggestionList(
            items=list(unique.values())[:MAX_MOOD],
            refreshed_at=datetime.now(UTC),
            related_error=error,
        )

    def search(
        self, q: str, adult: bool = False, source: str | None = None
    ) -> SuggestionList:
        """Busca lo escrito en YouTube y en las fuentes generales.

        Con `adult` (y la mayoría de edad confirmada) busca solo en las fuentes +18,
        así lo explícito sale únicamente cuando la persona lo pide. `source` permite
        limitar la búsqueda a `"youtube"` o al nombre de una fuente concreta.
        """
        word = " ".join(q.split())[:100]
        mine = self._read_tastes()
        known = {normalize(d.url) for d in self._all()} | self.cold_urls()
        explicit = adult and mine.adult
        only_yt = source == "youtube" and not explicit
        only_feed = source if source and source != "youtube" else None
        cache = self.__dict__.setdefault("_search_cache", OrderedDict())
        lock = self.__dict__.setdefault("_search_lock", threading.Lock())
        cache_key = (word.casefold(), adult, mine.adult, source or "")
        with lock:
            hit = cache.get(cache_key)
            if hit is not None and time.monotonic() - hit[0] < 300.0:
                cached_items = [i for i in hit[1] if normalize(i.url) not in known]
                return SuggestionList(
                    items=cached_items[:MAX_SEARCH],
                    refreshed_at=datetime.now(UTC),
                    related_error=None,
                )
        error = None
        found: list[Found] = []
        try:
            if not explicit and not only_feed:
                found = self.searcher(self.worker.settings).search(
                    [Seed(word, "")], known, PER_SEARCH_YT
                )
        except RuntimeError as failure:
            error = str(failure) or "la búsqueda no respondió"
        reason = f"Tu búsqueda: {word}"
        extra: list[Suggestion] = []
        failed = 0
        if explicit and not any(s.enabled and s.adult for s in self.sources().items):
            error = strings.UI_SEARCH_NO_ADULT_SOURCES
        if word and not only_yt:
            extra, failed = self._from_sources(
                [], known, reason, typed=word, adult=explicit, only_source=only_feed
            )
        if failed and not extra and not found and error is None:
            error = "no se pudieron leer las fuentes"
        items = [
            *extra,
            *(_suggestion(f, reason, SuggestionKind.SEARCH) for f in found),
        ]
        unique = list({i.id: i for i in items}.values())[:MAX_SEARCH]
        if unique and error is None:
            with lock:
                cache[cache_key] = (time.monotonic(), unique)
                cache.move_to_end(cache_key)
                while len(cache) > 40:
                    cache.popitem(last=False)
        return SuggestionList(
            items=unique,
            refreshed_at=datetime.now(UTC),
            related_error=error,
        )


def _suggestion(
    found: Found, reason: str, kind: SuggestionKind = SuggestionKind.RELATED
) -> Suggestion:
    return Suggestion(
        id=f"mood:{normalize(found.url)}",
        kind=kind,
        title=found.title,
        url=found.url,
        site=found.site or urlsplit(found.url).hostname,
        thumbnail_url=found.thumbnail,
        duration_s=found.duration_s,
        reason=reason,
    )
