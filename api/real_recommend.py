"""Recomendaciones del PC principal a los demás PCs (un solo sentido)."""

import html as html_lib
import re
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from api.backend import ApiProblem
from core.api_schema import (
    Download,
    RecoEventIn,
    Recommend,
    Recommendation,
    RecommendationList,
    Settings,
    Suggestion,
    SuggestionKind,
)
from core.contracts import ErrorCode, JobState, MediaInfo, RequestContext
from core.metadata.files import public_url
from core.queue.worker import Worker
from core.storage.paths import Paths
from core.suggest import reco_status
from core.suggest import sources as feeds
from core.suggest.dismissed import DismissStore
from core.suggest.recommend import MAX, RecommendStore
from core.suggest.related import normalize
from core.suggest.teasers import clean_note, teaser
from core.sync import share

_OG_IMAGE = re.compile(
    r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\']'
    r'[^>]+content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)
_OG_IMAGE_REV = re.compile(
    r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+'
    r'(?:property|name)=["\'](?:og:image|twitter:image)["\']',
    re.IGNORECASE,
)
_OG_TITLE = re.compile(
    r'<meta[^>]+(?:property|name)=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)
_TITLE_TAG = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)


def _pick_thumb(urls: list[str]) -> str | None:
    """Última miniatura (mejor calidad), evitando .avif si hay otra opción."""
    if not urls:
        return None
    non_avif = [u for u in urls if not u.split("?", 1)[0].lower().endswith(".avif")]
    return (non_avif or urls)[-1]


def _scrape_meta(url: str, proxy: str | None) -> tuple[str | None, str | None]:
    """Respaldo rápido por HTML (og:image / title) si yt-dlp no devolvió miniatura."""
    headers = {"User-Agent": feeds.USER_AGENT}
    if (urlsplit(url).hostname or "").lower().endswith("pornhub.com"):
        headers["Cookie"] = "accessAgeDisclaimerPH=1"
    req = urllib.request.Request(url, headers=headers)
    opener = (
        urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        )
        if proxy
        else urllib.request.build_opener()
    )
    try:
        with opener.open(req, timeout=8) as resp:
            raw: bytes = resp.read(300_000)
        page = raw.decode("utf-8", "replace")
    except (urllib.error.URLError, OSError, TimeoutError):
        return None, None
    img = _OG_IMAGE.search(page) or _OG_IMAGE_REV.search(page)
    thumb = urljoin(url, html_lib.unescape(img.group(1).strip())) if img else None
    t_match = _OG_TITLE.search(page) or _TITLE_TAG.search(page)
    title = (
        " ".join(html_lib.unescape(t_match.group(1)).split())[:200] if t_match else None
    )
    return title or None, thumb


class RecommendEndpoints:
    """Mezcla de `RealBackend`: usa `worker`, `paths` y `analyze`."""

    worker: Worker
    paths: Paths

    def analyze(self, url: str, context: RequestContext) -> MediaInfo:
        raise NotImplementedError

    def _recommend_store(self) -> RecommendStore | None:
        settings = self.worker.settings
        return RecommendStore(Path(settings.sync_dir)) if settings.sync_dir else None

    def recommendations(self) -> RecommendationList:
        store = self._recommend_store()
        return RecommendationList(items=store.read() if store else [], limit=MAX)

    def recommend(self, request: Recommend) -> RecommendationList:
        settings = self.worker.settings
        store = self._recommend_store()
        if store is None or not settings.sync_main:
            raise ApiProblem(
                409,
                "solo el PC principal con carpeta sincronizada puede recomendar",
                ErrorCode.UNSUPPORTED_URL,
            )
        url = public_url(request.url.strip())
        if urlsplit(url).scheme not in ("http", "https"):
            raise ApiProblem(422, "el enlace no es válido", ErrorCode.UNSUPPORTED_URL)
        title, thumb, duration = (
            request.title,
            request.thumbnail_url,
            request.duration_s,
        )
        if not title or not thumb:
            try:
                info = self.analyze(url, RequestContext())
                title = title or info.title
                thumb = thumb or _pick_thumb(info.thumbnails)
                duration = duration or info.duration_s
            except Exception:  # un enlace que no se pudo analizar igual se recomienda
                pass
        if not thumb or not title:
            scraped_title, scraped_thumb = _scrape_meta(url, settings.proxy)
            title = title or scraped_title
            thumb = thumb or scraped_thumb
        item = Recommendation(
            id=uuid.uuid4().hex,
            url=url,
            title=title or urlsplit(url).netloc or url,
            site=request.site or urlsplit(url).hostname,
            thumbnail_url=thumb,
            duration_s=duration,
            target=(request.target or "").strip() or None,
            note=clean_note(request.note),
            author=share.device_name(settings.device_name),
            created_at=datetime.now(UTC),
        )
        return RecommendationList(items=store.add(item), limit=MAX)

    def mark_recommendation(self, request: RecoEventIn) -> None:
        """Un PC secundario registra que destapó, vio, descargó o eliminó un enlace."""
        settings = self.worker.settings
        if not settings.sync_dir or settings.sync_main:
            return
        reco_status.record(
            Path(settings.sync_dir), settings.device_name, request.url, request.action
        )

    def dismiss_recommendation(self, id: str) -> RecommendationList:
        """Elimina una recomendación: del archivo compartido si es el principal; en los
        demás PCs solo deja de mostrarse aquí (ellos no escriben en esa carpeta)."""
        store = self._recommend_store()
        if store is None:
            raise ApiProblem(
                409, "no hay carpeta sincronizada", ErrorCode.UNSUPPORTED_URL
            )
        found = next((r for r in store.read() if r.id == id), None)
        if found is None:
            raise ApiProblem(404, "esa recomendación ya no está")
        if self.worker.settings.sync_main:
            store.remove(id)
        else:
            DismissStore(self.paths.base).add(found.url)
            if self.worker.settings.sync_dir:
                reco_status.record(
                    Path(self.worker.settings.sync_dir),
                    self.worker.settings.device_name,
                    found.url,
                    "dismissed",
                )
        return RecommendationList(items=store.read(), limit=MAX)

    def _recommended_for_me(
        self, settings: Settings, known: set[str], local: list[Download]
    ) -> list[Suggestion]:
        """Recomendaciones para este PC (o para todos) que aún no se descargaron."""
        store = self._recommend_store()
        if store is None:
            return []
        own = share.device_name(settings.device_name)
        gone = DismissStore(self.paths.base).urls()
        statuses = (
            reco_status.read_all(Path(settings.sync_dir))
            if settings.sync_main and settings.sync_dir
            else []
        )
        others_dl: dict[str, set[str]] = {}
        if settings.sync_main:
            for d in local:
                if d.device and d.state is JobState.COMPLETED:
                    others_dl.setdefault(normalize(d.url), set()).add(d.device)
        found = []
        for item in reversed(store.read()):
            if not settings.sync_main and (
                normalize(item.url) in known or normalize(item.url) in gone
            ):
                continue
            if (
                not settings.sync_main
                and item.target
                and share.file_stem(item.target) != share.file_stem(own)
            ):
                continue
            if settings.sync_main:
                dest = f"Para {item.target}" if item.target else "Para todos"
                status = reco_status.summary_for(
                    item.url, statuses, others_dl.get(normalize(item.url))
                )
                reason = f"{dest} · {status}"
            else:
                reason = teaser(item.title, item.note)
            found.append(
                Suggestion(
                    id=f"recommended:{item.id}",
                    kind=SuggestionKind.RECOMMENDED,
                    title=item.title,
                    url=item.url,
                    site=item.site,
                    thumbnail_url=item.thumbnail_url,
                    duration_s=item.duration_s,
                    reason=reason,
                )
            )
        return found
