"""Ajustes en TOML validados con pydantic (modelo `Settings` del contrato)."""

import json
import os
import sys
import tempfile
import tomllib
from pathlib import Path

from pydantic import ValidationError

from core.api_schema import Settings


class ConfigError(Exception):
    """El archivo de ajustes existe pero no se puede leer o validar."""


def config_dir() -> Path:
    """Directorio de configuración del usuario según la plataforma."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "descargador"


def default_settings() -> Settings:
    """Valores por defecto."""
    return Settings(download_dir=str(Path.home() / "Downloads" / "Descargador"))


def _toml_value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return repr(value)
    # Las secuencias de escape de JSON son válidas en cadenas básicas de TOML,
    # salvo que TOML además exige escapar el carácter DEL.
    return json.dumps(str(value), ensure_ascii=False).replace("\x7f", "\\u007f")


def save(settings: Settings, path: Path) -> None:
    """Escritura atómica. En Linux el archivo queda con permisos 0600."""
    # Los ajustes son planos: no hace falta una librería para escribir TOML.
    lines = [
        f"{key} = {_toml_value(value)}"
        for key, value in settings.model_dump().items()
        if value is not None
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    temporary = Path(name)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write("\n".join(lines) + "\n")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def load(path: Path) -> Settings:
    """Lee los ajustes; si no existen, devuelve los de fábrica sin escribir."""
    defaults = default_settings()
    try:
        # utf-8-sig tolera el BOM que añaden algunos editores de Windows.
        data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return defaults
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ConfigError(str(error)) from error
    try:
        return Settings.model_validate({"download_dir": defaults.download_dir} | data)
    except ValidationError as error:
        # Sin los valores recibidos: un proxy puede llevar contraseña.
        fields = ", ".join(str(item["loc"][0]) for item in error.errors())
        raise ConfigError(f"valores no válidos en: {fields}") from None


def reset(path: Path) -> Settings:
    """Restaura y guarda los valores de fábrica."""
    settings = default_settings()
    save(settings, path)
    return settings
