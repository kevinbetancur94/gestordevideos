"""Opciones comunes y validación de lo que llega por la línea de comandos."""

import re
from pathlib import Path
from typing import Annotated

import typer
from pydantic import SecretStr, ValidationError

import strings
from cli import runtime
from core.api_schema import Settings
from core.contracts import DownloadSpec, DuplicatePolicy, RequestContext
from core.queue.urls import parse_input

_RATE = re.compile(r"(\d+(?:\.\d+)?)([kKmMgG]?)")
ITEMS = re.compile(r"\d+([-:]\d+)?(,\d+([-:]\d+)?)*")

Referer = Annotated[str | None, typer.Option("--referer", help=strings.O_REFERER)]
Origin = Annotated[str | None, typer.Option("--origin", help=strings.O_ORIGIN)]
Agent = Annotated[str | None, typer.Option("--user-agent", help=strings.O_USER_AGENT)]
AskCookie = Annotated[bool, typer.Option("--pedir-cookie", help=strings.O_ASK_COOKIE)]
Proxy = Annotated[str | None, typer.Option("--proxy", help=strings.O_PROXY)]
NoCert = Annotated[bool, typer.Option("--sin-verificar", help=strings.O_NO_CERT)]


def parse_time(text: str | None) -> float | None:
    """Segundos a partir de `90`, `1:30` o `0:01:30`."""
    if text is None:
        return None
    if not re.fullmatch(r"(\d+:){0,2}\d+(\.\d+)?", text):
        runtime.fail(strings.BAD_TIME.format(value=text), 2)
    seconds = 0.0
    for part in text.split(":"):
        seconds = seconds * 60 + float(part)
    return seconds


def parse_rate(text: str | None) -> int | None:
    """Bytes por segundo a partir de `500K`, `2M` o un número."""
    if text is None:
        return None
    found = _RATE.fullmatch(text)
    factor = {"": 1, "k": 1024, "m": 1024**2, "g": 1024**3}
    value = int(float(found[1]) * factor[found[2].lower()]) if found else 0
    if value <= 0:
        runtime.fail(strings.BAD_RATE.format(value=text), 2)
    return value


def request_context(
    referer: str | None,
    origin: str | None,
    user_agent: str | None,
    ask_cookie: bool,
    proxy: str | None,
    no_check: bool,
    rate: str | None = None,
) -> RequestContext:
    """Cabeceras y red. La cookie se pide oculta, nunca como argumento."""
    cookie = None
    if ask_cookie:
        cookie = SecretStr(typer.prompt(strings.PROMPT_COOKIE, hide_input=True))
    return RequestContext(
        referer=referer,
        origin=origin,
        user_agent=user_agent,
        cookie=cookie,
        proxy=proxy,
        rate_limit_bps=parse_rate(rate),
        no_check_certificate=no_check,
    )


def collect_urls(urls: list[str], file: Path | None) -> list[str]:
    """URLs de los argumentos y del archivo, sin repetidas."""
    text = "\n".join(urls)
    if file:
        try:
            text += "\n" + file.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as error:
            runtime.fail(strings.CANNOT_READ.format(path=file, reason=error), 2)
    found = parse_input(text)
    if not found:
        runtime.fail(strings.NO_URLS, 2)
    return found


def build_specs(urls: list[str], fields: dict[str, object]) -> list[DownloadSpec]:
    """Un pedido por URL, validado contra el contrato."""
    try:
        return [DownloadSpec.model_validate({"url": u} | fields) for u in urls]
    except ValidationError as error:
        names = ", ".join(sorted({str(e["loc"][0]) for e in error.errors()}))
        runtime.fail(strings.BAD_VALUE.format(fields=names), 2)


def check_ids(*values: str | None) -> None:
    """IDs de calidad, audio e idioma: nada que parezca una opción."""
    for value in values:
        if value is not None and not re.fullmatch(r"[A-Za-z0-9_.][\w.-]*", value):
            runtime.fail(strings.BAD_ID_VALUE.format(value=value), 2)


def policy(settings: Settings, chosen: DuplicatePolicy | None) -> DuplicatePolicy:
    """La política pedida o, si no, la de los ajustes."""
    return chosen or DuplicatePolicy(settings.duplicate_policy)
