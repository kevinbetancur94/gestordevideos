"""Ajustes y cookies desde la línea de comandos."""

from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError

import strings
from cli import output, runtime
from core.api_schema import Settings
from core.auth.cookies import CookieError
from core.auth.secrets import public_proxy
from core.metadata.naming import NamingError, check_template
from core.storage import config

config_app = typer.Typer(no_args_is_help=True)
cookies_app = typer.Typer(no_args_is_help=True)


def _shown(key: str, value: object) -> str:
    """Para la terminal: sin la contraseña del proxy."""
    if value is None:
        return strings.NONE_VALUE
    if key == "proxy":
        value = public_proxy(str(value))
    if isinstance(value, bool):
        return "true" if value else "false"
    return output.plain(str(value))


@config_app.command("ver", help=strings.H_CONFIG_SHOW)
def show() -> None:
    """Ajustes en uso."""
    for key, value in runtime.load_settings().model_dump().items():
        typer.echo(strings.SETTING_SAVED.format(key=key, value=_shown(key, value)))


@config_app.command("fijar", help=strings.H_CONFIG_SET)
def set_value(key: str, value: str) -> None:
    """Valida el conjunto completo antes de guardar."""
    if key not in Settings.model_fields:
        runtime.fail(strings.UNKNOWN_SETTING.format(key=key), 2)
    data = runtime.load_settings().model_dump()
    data[key] = None if value.lower() == strings.NONE_VALUE else value
    if key == "download_dir" and data[key]:
        data[key] = str(Path(value).expanduser().resolve())
    try:
        settings = Settings.model_validate(data)
        check_template(settings.filename_template)
    except ValidationError:
        runtime.fail(strings.BAD_VALUE.format(fields=key), 2)
    except NamingError as error:
        runtime.fail(strings.BAD_TEMPLATE.format(reason=error), 2)
    config.save(settings, runtime.paths().settings)
    saved = _shown(key, getattr(settings, key))
    typer.echo(strings.SETTING_SAVED.format(key=key, value=saved))


@config_app.command("restablecer", help=strings.H_CONFIG_RESET)
def reset() -> None:
    """Funciona aunque el archivo actual esté roto."""
    config.reset(runtime.paths().settings)
    typer.echo(strings.SETTINGS_RESET)


@cookies_app.command("importar", help=strings.H_COOKIES_IMPORT)
def import_cookies(
    file: Annotated[Path, typer.Argument(metavar="COOKIES.TXT")],
) -> None:
    """Añade a la jarra; los valores no se muestran nunca."""
    try:
        text = file.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as error:
        reason = type(error).__name__  # el mensaje podría incluir contenido
        runtime.fail(strings.CANNOT_READ.format(path=file, reason=reason), 2)
    try:
        runtime.cookie_jar().import_text(text)
    except CookieError as error:
        runtime.fail(strings.BAD_COOKIES.format(reason=error), 2)
    list_cookies()


@cookies_app.command("listar", help=strings.H_COOKIES_LIST)
def list_cookies() -> None:
    """Dominios, cantidad y caducidad."""
    domains = runtime.cookie_jar().domains()
    if not domains:
        typer.echo(strings.NO_COOKIES)
    for item in domains:
        expires = item.expires_at
        typer.echo(
            strings.COOKIE_LINE.format(
                domain=output.plain(item.domain),
                count=item.count,
                expires=f"{expires:%Y-%m-%d}" if expires else strings.SESSION,
            )
        )


@cookies_app.command("borrar", help=strings.H_COOKIES_DELETE)
def delete_cookies(domain: str) -> None:
    """Incluye los subdominios."""
    runtime.cookie_jar().remove_domain(domain)
    typer.echo(strings.COOKIES_DELETED.format(domain=output.plain(domain)))
