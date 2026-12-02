"""Caducidad que lleva una URL en su query (anexo: manifiestos con token corto)."""

import re
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qsl, urlsplit

EXPIRY_PARAMS = ("exp", "expires", "expire", "expiry", "expiration", "validto", "e")
EARLIEST = datetime(2001, 9, 9, tzinfo=UTC)
LATEST = datetime(2100, 1, 1, tzinfo=UTC)
AMZ_DATE = re.compile(r"^\d{8}T\d{6}Z$")


def _from_epoch(raw: str) -> datetime | None:
    if not raw.isdigit() or len(raw) not in (10, 13):
        return None
    seconds = int(raw) / (1000 if len(raw) == 13 else 1)
    when = datetime.fromtimestamp(seconds, UTC)
    return when if EARLIEST <= when <= LATEST else None


def expiry_of(url: str) -> datetime | None:
    """Instante en que caduca la URL, si lo dice (`exp`, `expires`, `e`, X-Amz-*)."""
    query = {n.lower(): v for n, v in parse_qsl(urlsplit(url).query)}
    for name in EXPIRY_PARAMS:
        if name in query and (when := _from_epoch(query[name])):
            return when
    signed, lifetime = query.get("x-amz-date", ""), query.get("x-amz-expires", "")
    if AMZ_DATE.match(signed) and lifetime.isdigit():
        start = datetime.strptime(signed, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        return start + timedelta(seconds=int(lifetime))
    return None


def is_expired(url: str, now: datetime | None = None) -> bool:
    """La URL dice que ya caducó."""
    when = expiry_of(url)
    return when is not None and when <= (now or datetime.now(UTC))
