"""Formato de la salida en terminal.

Los títulos vienen de sitios ajenos: se les quitan los caracteres de control
para que no puedan manipular la terminal.
"""

import re
import threading
import time

import typer

import strings
from core.auth.redact import redact
from core.contracts import ErrorCode, JobState, MediaInfo, Progress, Variant
from core.metadata.files import public_url
from core.storage.database import Database, JobRecord

_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f‪-‮⁦-⁩]+")
SHORT_ID = 8


def plain(text: str | None) -> str:
    """Una sola línea sin caracteres de control."""
    return _CONTROL.sub(" ", text or "").strip()


def size(value: float | None) -> str:
    """Bytes en unidades legibles."""
    if value is None:
        return strings.UNKNOWN_VALUE
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1000:
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1000
    return f"{value:.1f} TB"


def duration(seconds: float | None) -> str:
    """`m:ss` o `h:mm:ss`."""
    if seconds is None:
        return strings.UNKNOWN_VALUE
    minutes, secs = divmod(round(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"


def _variant(variant: Variant) -> str:
    if variant.has_video and variant.has_audio:
        kind = strings.A_VIDEO_AUDIO
    else:
        kind = strings.A_VIDEO if variant.has_video else strings.A_AUDIO
    codecs = "+".join(c for c in (variant.video_codec, variant.audio_codec) if c)
    parts = [
        f"{plain(variant.id):<14}",
        f"{kind:<11}",
        f"{f'{variant.height}p' if variant.height else '':<6}",
        f"{plain(codecs):<24}",
        size(variant.size_bytes) if variant.size_bytes else "",
        plain(variant.language),
        "DRM" if variant.drm else "",
    ]
    return "  " + "  ".join(part for part in parts if part).rstrip()


def media_info(info: MediaInfo) -> None:
    """Resumen del análisis."""
    typer.echo(strings.A_TITLE.format(value=plain(info.title)))
    typer.echo(strings.A_UPLOADER.format(value=plain(info.uploader) or "?"))
    typer.echo(strings.A_DURATION.format(value=duration(info.duration_s)))
    typer.echo(strings.A_EXTRACTOR.format(value=plain(info.extractor) or "?"))
    if info.drm:
        typer.echo(strings.ERRORS[ErrorCode.DRM])
    if info.is_live:
        typer.echo(strings.A_LIVE)
    if info.guest_quality_limited:
        typer.echo(strings.A_GUEST)
    if info.variants:
        typer.echo(strings.A_VARIANTS)
        for variant in info.variants:
            typer.echo(_variant(variant))
    if info.subtitles:
        typer.echo(strings.A_SUBS.format(value=plain(", ".join(info.subtitles))))
    if info.entries:
        typer.echo(strings.A_ENTRIES.format(count=len(info.entries)))
        for entry in info.entries:
            label = plain(entry.title) or public_url(entry.url)
            typer.echo(f"  {entry.index:>4}  {label}")


def state_name(job: JobRecord) -> str:
    """Estado en español, con las marcas de pausa y descarte."""
    if job.paused and job.state is JobState.QUEUED:
        return strings.PAUSED
    name = strings.STATES[job.state]
    return f"{name}, {strings.DISMISSED}" if job.dismissed else name


def history_line(job: JobRecord) -> str:
    """Una fila del historial."""
    title = plain(job.title) or plain(public_url(job.url))
    return (
        f"{job.id[:SHORT_ID]}  {state_name(job):<12}  {plain(job.site):<18}  "
        f"{size(job.size_bytes):>9}  {duration(job.duration_s):>8}  "
        f"{job.created_at.astimezone():%Y-%m-%d %H:%M}  {title}"
    )


def error_lines(job: JobRecord) -> list[str]:
    """Mensaje accionable, detalle y dónde mirar."""
    if job.error_code is None:
        return []
    short = job.id[:SHORT_ID]
    lines = [
        strings.FAILED_LINE.format(job=short, message=strings.ERRORS[job.error_code])
    ]
    detail = (job.error_detail or "").strip().splitlines()
    if detail:
        lines.append(strings.DETAIL_LINE.format(detail=plain(redact(detail[-1]))))
    lines.append(strings.LOG_HINT.format(job=short))
    return lines


class Reporter:
    """Imprime avances y cambios; lo llaman varios hilos a la vez."""

    def __init__(self, every: float = 1.0) -> None:
        self.every = every
        self.states: dict[str, JobState] = {}
        self._shown: dict[str, float] = {}
        self._lock = threading.Lock()

    def progress(self, job_id: str, progress: Progress) -> None:
        """Como mucho una línea por descarga cada `every` segundos."""
        with self._lock:
            now = time.monotonic()
            if now - self._shown.get(job_id, float("-inf")) < self.every:
                return
            self._shown[job_id] = now
            total = progress.total_bytes
            done = progress.downloaded_bytes
            percent = f"{min(done / total, 1):.0%}" if total else "?"
            speed = f"{size(progress.speed_bps)}/s" if progress.speed_bps else "?"
            typer.echo(
                strings.PROGRESS_LINE.format(
                    job=job_id[:SHORT_ID],
                    percent=percent,
                    speed=speed,
                    eta=duration(progress.eta_s),
                    size=size(total or done),
                )
            )

    def change(self, db: Database, job_id: str) -> None:
        """Anuncia el resultado; una playlist expandida ya no existe."""
        try:
            job = db.get(job_id)
        except KeyError:
            return
        with self._lock:
            if self.states.get(job_id) is job.state:
                return
            self.states[job_id] = job.state
            short = job_id[:SHORT_ID]
            if job.state is JobState.COMPLETED:
                typer.echo(strings.SAVED.format(job=short, path=plain(job.path)))
            elif job.state is JobState.FAILED:
                for line in error_lines(job):
                    typer.echo(line, err=True)
            elif job.error_detail == "duplicate":
                typer.echo(strings.DUPLICATE.format(job=short))
            elif job.state is JobState.QUEUED:
                url = plain(public_url(job.url))
                typer.echo(strings.QUEUED.format(job=short, url=url))
            else:
                typer.echo(
                    strings.STATE_LINE.format(
                        job=short, state=state_name(job), title=plain(job.title)
                    )
                )

    def summary(self) -> int:
        """Muestra el recuento de esta ejecución y devuelve las fallidas."""
        states = list(self.states.values())
        failed = states.count(JobState.FAILED)
        typer.echo(
            strings.SUMMARY.format(
                done=states.count(JobState.COMPLETED),
                failed=failed,
                skipped=states.count(JobState.CANCELED),
            )
        )
        return failed
