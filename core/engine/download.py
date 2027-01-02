"""Descarga con yt-dlp: proceso, progreso, cancelación y archivos resultantes.

Prueba manual: `python -m core.engine.download URL [ID_DE_CALIDAD]`.
"""

import hashlib
import os
import queue
import re
import signal
import subprocess
import sys
import threading
from collections import deque
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from core.auth.cookies import CookieJar
from core.auth.redact import redact
from core.contracts import (
    CancelToken,
    DownloadSpec,
    EngineError,
    ErrorCode,
    Preset,
    Progress,
    ProgressCallback,
)
from core.engine import threads
from core.engine.options import _is_youtube, download_args, is_social, parse_progress
from core.engine.parse import classify_error
from core.engine.ytdlp import (
    YtDlpAnalyzer,
    browser_cookie_args,
    browser_cookies_failed,
    context_args,
    needs_impersonate,
    without_browser_cookies,
)
from core.tools import locate

_PARTIAL = (".part", ".ytdl", ".temp")
_MANIFEST_LIMIT = 65_536
_STREAM_RES = re.compile(r"RESOLUTION=\d+x(\d+)", re.IGNORECASE)
_STREAM_BW = re.compile(r"BANDWIDTH=(\d+)", re.IGNORECASE)


def hls_redirect_url(files: list[Path], preset: Preset) -> str | None:
    """Si yt-dlp bajó un .m3u8 maestro disfrazado de .mp4, saca la URL del flujo.

    Sitios como perfectgirls.xxx o pornhat.com sirven un `<source src="...mp4/">`
    cuya respuesta real es una lista `#EXTM3U` con URLs `https://...m3u8`.
    """
    if len(files) != 1:
        return None
    try:
        if files[0].stat().st_size > _MANIFEST_LIMIT:
            return None
        raw = files[0].read_bytes()
    except OSError:
        return None
    if not raw.lstrip().startswith(b"#EXTM3U"):
        return None
    text = raw.decode("utf-8", "replace")
    variants: list[tuple[int, int, str]] = []
    pending_res, pending_bw = 0, 0
    for line in (ln.strip() for ln in text.splitlines()):
        if not line:
            continue
        if line.startswith("#EXT-X-STREAM-INF:"):
            m_res = _STREAM_RES.search(line)
            m_bw = _STREAM_BW.search(line)
            pending_res = int(m_res.group(1)) if m_res else 0
            pending_bw = int(m_bw.group(1)) if m_bw else 0
        elif not line.startswith("#") and line.startswith(("http://", "https://")):
            variants.append((pending_res, pending_bw, line))
            pending_res, pending_bw = 0, 0
    if not variants:
        return None
    cap = {Preset.P720: 720, Preset.P1080: 1080}.get(preset)
    if cap is not None:
        fitting = [v for v in variants if v[0] and v[0] <= cap]
        if fitting:
            return max(fitting, key=lambda v: (v[0], v[1]))[2]
    return max(variants, key=lambda v: (v[0], v[1]))[2]


class DownloadCanceled(Exception):
    """Se pidió parar. Los archivos parciales quedan en el directorio."""


def kill_tree(process: "subprocess.Popen[str]") -> None:
    """Detiene yt-dlp y sus hijos (ffmpeg, deno) para no dejar huérfanos."""
    if process.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(process.pid)],
            capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    else:
        os.killpg(process.pid, signal.SIGKILL)
    process.wait(timeout=15)


def result_files(work_dir: Path) -> list[Path]:
    """Archivos terminados, el más grande primero."""
    files = [
        path
        for path in work_dir.iterdir()
        if path.is_file()
        and path.suffix not in _PARTIAL
        and ".part-Frag" not in path.name
    ]
    return sorted(files, key=lambda path: path.stat().st_size, reverse=True)


def drop_half_fragments(work_dir: Path) -> None:
    """Borra los fragmentos a medias antes de reanudar.

    yt-dlp intenta continuarlos con `Range` y hay servidores que responden 416 en
    cada reintento, así que la descarga no termina nunca. Los fragmentos enteros
    se conservan; solo se repiten los que estaban en vuelo.
    """
    for path in work_dir.glob("*.part-Frag*.part"):
        path.unlink(missing_ok=True)


def without_remux(args: list[str]) -> list[str]:
    """Los mismos argumentos sin forzar el contenedor."""
    index = args.index("--remux-video")
    return args[:index] + args[index + 2 :]


def without_thumbnails(args: list[str]) -> list[str]:
    """Los mismos argumentos sin pedir ni convertir la miniatura."""
    out = [a for a in args if a not in ("--write-thumbnail", "--convert-thumbnails")]
    index = out.index("jpg") if "jpg" in out else None
    return out if index is None else out[:index] + out[index + 1 :]


def thumbnail_refused(args: list[str], error: EngineError) -> bool:
    """La miniatura no se pudo convertir (p. ej. un .avif que ffmpeg no abre).

    yt-dlp la convierte antes de bajar el video y, si falla, da el pedido por
    perdido aunque el video no tenga ningún problema. La carátula es opcional.
    """
    return (
        "--convert-thumbnails" in args
        and error.code is ErrorCode.UNKNOWN
        and "ERROR: Preprocessing" in error.detail
    )


_ARIA2_ARGS = (
    "aria2c:-x 8 -s 8 -k 1M --file-allocation=none --max-tries=5 --retry-wait=2"
)


def without_downloader(args: list[str]) -> list[str]:
    """Los mismos argumentos sin descargador externo (vuelve al nativo de yt-dlp)."""
    out: list[str] = []
    skip = 0
    for token in args:
        if skip:
            skip -= 1
            continue
        if token in ("--downloader", "--downloader-args"):
            skip = 1
            continue
        out.append(token)
    return out


def _origin_referer(url: str) -> str | None:
    parts = urlsplit(url)
    if parts.scheme in ("http", "https") and parts.netloc:
        return f"{parts.scheme}://{parts.netloc}/"
    return None


def _needs_default_referer(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return host == "redtube.com" or host.endswith(".redtube.com")


def _has_referer(args: list[str]) -> bool:
    return "--referer" in args or any(a.lower().startswith("referer:") for a in args)


def needs_referer_retry(args: list[str], error: EngineError) -> bool:
    """Algunos CDNs (p. ej. RedTube) responden HTTP 410 Gone sin Referer."""
    if _has_referer(args):
        return False
    low = error.detail.lower()
    return "http error 410" in low or "410: gone" in low


def unusual_extension_refused(args: list[str], error: EngineError) -> bool:
    """Algunos URLs (p. ej. xHamster) terminan en `.v1700...` y yt-dlp los salta."""
    return (
        "allow-unsafe-ext" not in args
        and "is unusual and will be skipped for safety reasons" in error.detail.lower()
    )


def remux_refused(args: list[str], error: EngineError) -> bool:
    """El contenedor pedido no admite los códecs descargados."""
    return (
        "--remux-video" in args
        and error.code is ErrorCode.UNKNOWN
        and "[VideoRemuxer]" in error.detail
        and "ERROR: Postprocessing" in error.detail
    )


class YtDlpEngine(YtDlpAnalyzer):
    """Motor yt-dlp completo (interfaz `DownloadEngine`)."""

    name = "yt-dlp"

    def __init__(
        self,
        command: list[str] | None = None,
        jar: CookieJar | None = None,
        ffmpeg: str | None = None,
        fragments: int = 4,
        retries: int = 3,
        cookies_browser: str = "",
    ) -> None:
        super().__init__(command, jar, cookies_browser=cookies_browser)
        self.ffmpeg = ffmpeg or locate("ffmpeg")
        self.aria2c = locate("aria2c")
        self.fragments = fragments
        self.retries = retries

    def download(
        self,
        spec: DownloadSpec,
        work_dir: Path,
        on_progress: ProgressCallback,
        cancel: CancelToken,
    ) -> list[Path]:
        """Descarga a `work_dir` (uno por trabajo, para poder reanudar)."""
        if not self.ffmpeg:
            raise EngineError(ErrorCode.FFMPEG_MISSING)
        if spec.context.cookie and not self.jar:
            raise ValueError("una cookie manual necesita la jarra")
        work_dir.mkdir(parents=True, exist_ok=True)
        drop_half_fragments(work_dir)
        target_url = spec.url
        if threads.is_threads(spec.url):
            found = threads.resolve(spec.url, proxy=spec.context.proxy)
            if found is None:
                raise EngineError(
                    ErrorCode.UNSUPPORTED_URL,
                    "no se encontró video en esa publicación de Threads",
                )
            target_url = found.mp4_url
            spec = spec.model_copy(update={"variant_id": None})
        use_aria2 = (
            bool(self.aria2c)
            and spec.trim_start_s is None
            and spec.trim_end_s is None
            and not _is_youtube(spec.url)
            and not is_social(spec.url)
        )
        aria2_opts = (
            [
                "--downloader",
                "aria2c",
                "--downloader",
                "dash,m3u8:native",
                "--downloader-args",
                _ARIA2_ARGS,
            ]
            if use_aria2
            else []
        )
        with self._cookie_args(target_url, spec.context) as cookies:
            base_opts = download_args(spec, self.fragments, self.retries)
            if target_url != spec.url:
                base_opts = without_thumbnails(base_opts)
            ref_opts = (
                ["--referer", ref]
                if not spec.context.referer
                and _needs_default_referer(spec.url)
                and (ref := _origin_referer(spec.url))
                else []
            )
            args = [
                *self.command,
                "--ignore-config",
                "--no-plugin-dirs",
                "--encoding",
                "utf-8",
                "--ffmpeg-location",
                self.ffmpeg,
                "--paths",
                str(work_dir.resolve()),
                "--output",
                "media.%(ext)s",
                *base_opts,
                *aria2_opts,
                *ref_opts,
                *context_args(spec.context),
                *browser_cookie_args(self.cookies_browser),
                *cookies,
                target_url,
            ]
            self._attempt(args, spec, work_dir, on_progress, cancel)
            files = result_files(work_dir)
            if redirect := hls_redirect_url(files, spec.preset):
                files[0].unlink(missing_ok=True)
                retry_args = without_thumbnails(args[:-1])
                if not spec.context.referer:
                    retry_args += ["--add-headers", f"Referer:{spec.url}"]
                retry_args.append(redirect)
                self._attempt(retry_args, spec, work_dir, on_progress, cancel)
                files = result_files(work_dir)
        if not files:
            raise EngineError(ErrorCode.UNKNOWN, "yt-dlp no generó ningún archivo")
        return files

    def _attempt(
        self,
        args: list[str],
        spec: DownloadSpec,
        work_dir: Path,
        on_progress: ProgressCallback,
        cancel: CancelToken,
    ) -> None:
        """Una pasada de yt-dlp con las salidas de emergencia conocidas."""
        try:
            self._follow(args, on_progress, cancel)
        except EngineError as error:
            if thumbnail_refused(args, error):
                # Se repite sin miniatura; lo ya descargado no se vuelve a bajar.
                self._attempt(
                    without_thumbnails(args), spec, work_dir, on_progress, cancel
                )
            elif remux_refused(args, error):
                # Se borra la conversión a medias y se deja el formato original;
                # yt-dlp reconoce lo ya descargado y no lo vuelve a bajar.
                for name in (f"media.{spec.container}", f"media.temp.{spec.container}"):
                    (work_dir / name).unlink(missing_ok=True)
                self._follow(without_remux(args), on_progress, cancel)
            elif browser_cookies_failed(args, error):
                self._attempt(
                    without_browser_cookies(args), spec, work_dir, on_progress, cancel
                )
            elif "--downloader" in args:
                # Si aria2c falla (p. ej. el sitio rechaza conexiones múltiples),
                # se reintenta con el descargador nativo de yt-dlp.
                self._attempt(
                    without_downloader(args), spec, work_dir, on_progress, cancel
                )
            elif needs_referer_retry(args, error) and (
                ref := _origin_referer(spec.url)
            ):
                self._attempt(
                    [*args[:-1], "--referer", ref, args[-1]],
                    spec,
                    work_dir,
                    on_progress,
                    cancel,
                )
            elif unusual_extension_refused(args, error):
                self._attempt(
                    [*args[:-1], "--compat-options", "allow-unsafe-ext", args[-1]],
                    spec,
                    work_dir,
                    on_progress,
                    cancel,
                )
            elif needs_impersonate(error) and "--impersonate" not in args:
                self._attempt(
                    [*args[:-1], "--impersonate", "chrome", args[-1]],
                    spec,
                    work_dir,
                    on_progress,
                    cancel,
                )
            else:
                raise

    def _follow(
        self, args: list[str], on_progress: ProgressCallback, cancel: CancelToken
    ) -> None:
        if cancel.is_set():
            raise DownloadCanceled
        # Grupo propio en Linux para poder matar también a los hijos.
        options: dict[str, Any] = {
            "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0),
            "start_new_session": sys.platform != "win32",
        }
        if self.aria2c:
            env = os.environ.copy()
            extra = str(Path(self.aria2c).parent)
            env["PATH"] = extra + os.pathsep + env.get("PATH", "")
            options["env"] = env
        try:
            process = subprocess.Popen(
                args,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                encoding="utf-8",
                errors="replace",
                **options,
            )
        except FileNotFoundError:
            raise EngineError(ErrorCode.YTDLP_MISSING, self.command[0]) from None
        lines: queue.Queue[str | None] = queue.Queue()

        def read() -> None:
            assert process.stdout
            for line in process.stdout:
                lines.put(line)
            lines.put(None)

        threading.Thread(target=read, daemon=True).start()
        tail: deque[str] = deque(maxlen=60)
        try:
            while True:
                if cancel.is_set():
                    raise DownloadCanceled
                try:
                    line = lines.get(timeout=0.2)
                except queue.Empty:
                    continue
                if line is None:
                    break
                progress = parse_progress(line)
                if progress:
                    on_progress(progress)
                else:
                    tail.append(line.rstrip())
            code = process.wait()
        finally:
            kill_tree(process)
        if code:
            output = "\n".join(tail)
            raise EngineError(classify_error(output), redact(output[-2000:]))


def _main() -> None:
    url = sys.argv[1]
    variant = sys.argv[2] if len(sys.argv) > 2 else None
    spec = DownloadSpec(url=url, variant_id=variant, preset=Preset.P720)

    def show(progress: Progress) -> None:
        total = progress.total_bytes
        percent = f"{progress.downloaded_bytes / total:.0%}" if total else "?"
        speed = (progress.speed_bps or 0) / 1_000_000
        print(f"{percent:>5}  {speed:6.1f} MB/s", flush=True)

    # Una carpeta por pedido: así no se confunden y repetir el comando reanuda.
    key = hashlib.sha1(f"{url}|{variant}".encode()).hexdigest()[:8]
    folder = Path("downloads") / "prueba" / key
    try:
        for path in YtDlpEngine().download(spec, folder, show, threading.Event()):
            print("LISTO:", path.resolve())
    except KeyboardInterrupt:
        print("Cancelado; los parciales quedan en", folder.resolve())
    except EngineError as error:
        sys.exit(f"{error.code}: {error.detail}")


if __name__ == "__main__":
    _main()
