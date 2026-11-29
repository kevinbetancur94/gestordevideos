"""De la fila de la base de datos a lo que ven los clientes."""

from core.api_schema import ApiError, Download
from core.auth.redact import redact
from core.contracts import Progress
from core.storage.database import JobRecord


def to_download(job: JobRecord, progress: Progress | None = None) -> Download:
    """Sin cabeceras ni cookies; el detalle de error va redactado."""
    error = None
    if job.error_code:
        error = ApiError(code=job.error_code, detail=redact(job.error_detail or ""))
    return Download(
        id=job.id,
        url=job.url,
        title=job.title,
        site=job.site,
        state=job.state,
        paused=job.paused,
        dismissed=job.dismissed,
        is_live=job.is_live,
        quality=job.quality,
        path=job.path,
        size_bytes=job.size_bytes,
        duration_s=job.duration_s,
        thumbnail_url=job.thumbnail_url,
        error=error,
        progress=progress,
        created_at=job.created_at,
        finished_at=job.finished_at,
    )
