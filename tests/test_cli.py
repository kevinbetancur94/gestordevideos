"""Línea de comandos con el núcleo real y un motor simulado."""

import json
import shutil
from pathlib import Path

import pytest
from test_queue import FakeEngine, clip  # noqa: F401  (clip es un fixture)
from typer.testing import CliRunner, Result

from cli import runtime
from cli.app import app
from cli.args import parse_rate, parse_time
from core.api_schema import Settings
from core.auth.cookies import CookieJar

pytestmark = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="sin ffmpeg"
)


class Cli:
    """Ejecuta comandos contra una configuración temporal."""

    def __init__(self, tmp: Path, engine: FakeEngine) -> None:
        self.tmp, self.engine = tmp, engine
        self.runner = CliRunner()

    def __call__(self, *args: str, text: str | None = None) -> Result:
        return self.runner.invoke(app, list(args), input=text)

    def ok(self, *args: str, text: str | None = None) -> str:
        result = self(*args, text=text)
        assert result.exit_code == 0, (result.output, result.exception)
        return result.output

    def jobs(self) -> list[str]:
        with runtime.database() as db:
            return [job.id for job in db.search(limit=-1)[0]]


@pytest.fixture
def cli(tmp_path: Path, clip: Path, monkeypatch: pytest.MonkeyPatch) -> Cli:  # noqa: F811
    for name in ("XDG_CONFIG_HOME", "APPDATA"):
        monkeypatch.setenv(name, str(tmp_path / "config"))
    engine = FakeEngine(clip)

    def fake(settings: Settings, jar: CookieJar) -> FakeEngine:
        return engine

    monkeypatch.setattr(runtime, "engine", fake)
    built = Cli(tmp_path, engine)
    built.ok("config", "fijar", "allow_private_networks", "true")  # sin DNS real
    built.ok("config", "fijar", "download_dir", str(tmp_path / "salida"))
    return built


def test_download_history_log_and_remove(cli: Cli) -> None:
    secret = "sid=SECRETO"
    out = cli.ok("descargar", "https://a.test/uno", "--pedir-cookie", text=secret)
    assert "guardada en" in out and "SECRETO" not in out
    assert cli.engine.cookies == [secret]
    video = cli.tmp / "salida" / "Autor" / "Mi video [uno].mp4"
    assert video.exists()
    assert "Omitida" in cli.ok("descargar", "https://a.test/uno")

    job = cli.jobs()[0][:8]
    assert "completada" in cli.ok("historial", "listar", "--buscar", "video")
    assert "analizando" in cli.ok("registro", job)
    export = cli.tmp / "registro.log"
    cli.ok("registro", job, "--exportar", str(export))
    assert "SECRETO" not in export.read_text("utf-8")

    neighbour = video.with_name("Mi video [uno] extra.mp4")
    neighbour.write_text("no es mío")
    subtitle = video.with_name("Mi video [uno].es.vtt")
    subtitle.write_text("x")
    refused = cli("historial", "eliminar", job, "--borrar-archivo", text="n\n")
    assert refused.exit_code == 1 and video.exists()
    cli.ok("historial", "eliminar", job, "--borrar-archivo", "--si")
    assert not video.exists() and not subtitle.exists() and neighbour.exists()
    assert not cli.jobs()


def test_failures_and_queue_control(cli: Cli) -> None:
    result = cli("descargar", "https://a.test/drm")
    assert result.exit_code == 1 and "DRM" in result.output
    job = cli.jobs()[0][:8]
    assert cli("cola", "pausar", job).exit_code == 1  # está fallida
    cli.ok("cola", "descartar", job)
    assert "descartada" in cli.ok("historial", "listar")
    cli.ok("cola", "reintentar", job)
    cli.ok("cola", "pausar", job)
    assert "pausada" in cli.ok("historial", "listar")
    assert "nada pendiente" in cli.ok("cola", "ejecutar")
    cli.ok("cola", "reanudar", job)
    cli.ok("cola", "cancelar", job)
    assert "cancelada" in cli.ok("historial", "listar", "--estado", "canceled")


def test_batch_file_and_invalid_url(cli: Cli) -> None:
    listing = cli.tmp / "urls.txt"
    listing.write_text("https://a.test/uno\n\nftp://x.test/\nhttps://b.test/dos\n")
    result = cli("descargar", "--archivo", str(listing))
    assert result.exit_code == 1 and "URL no válida" in result.output
    assert "Completadas: 2" in result.output


def test_busy_queue_refuses_changes_but_allows_reading(cli: Cli) -> None:
    with runtime.queue_manager():
        result = cli("descargar", "https://a.test/uno")
        assert result.exit_code == 1 and "Otra instancia" in result.output
        assert "vacío" in cli.ok("historial", "listar")
    cli.ok("descargar", "https://a.test/uno")


@pytest.mark.parametrize(
    "args",
    [
        ["descargar"],
        ["descargar", "https://a.test/v", "--inicio", "9", "--fin", "3"],
        ["descargar", "https://a.test/v", "--limite", "rápido"],
        ["descargar", "https://a.test/v", "--elementos", "1-"],
        ["descargar", "https://a.test/v", "--audio", "es"],
        ["descargar", "https://a.test/v", "--variante=-x"],
        ["descargar", "https://a.test/v", "--contenedor", "exe"],
        ["config", "fijar", "no_existe", "1"],
        ["config", "fijar", "max_concurrent", "99"],
        ["config", "fijar", "filename_template", "../{titulo}"],
    ],
)
def test_bad_input_changes_nothing(cli: Cli, args: list[str]) -> None:
    assert cli(*args).exit_code == 2
    assert not cli.jobs()


def test_analyze(cli: Cli) -> None:
    out = cli.ok("analizar", "https://a.test/uno")
    assert "Mi video" in out and "video" in out
    data = json.loads(cli.ok("analizar", "https://a.test/uno", "--json"))
    assert data["media_id"] == "uno"


def test_cookies_and_settings_never_show_secrets(cli: Cli) -> None:
    source = cli.tmp / "c.txt"
    source.write_text(".a.test\tTRUE\t/\tFALSE\t0\tsid\tSECRETO\n")
    out = cli.ok("cookies", "importar", str(source)) + cli.ok("cookies", "listar")
    assert "a.test" in out and "SECRETO" not in out
    cli.ok("cookies", "borrar", "a.test")
    assert "vacía" in cli.ok("cookies", "listar")
    out = cli.ok("config", "fijar", "proxy", "http://yo:SECRETO@p.test:1")
    assert "SECRETO" not in out + cli.ok("config", "ver")
    assert "ninguno" in cli.ok("config", "fijar", "proxy", "ninguno")


def test_broken_config_can_be_reset(cli: Cli) -> None:
    runtime.paths().settings.write_text("esto no es toml")
    result = cli("config", "ver")
    assert result.exit_code == 1 and "restablecer" in result.output
    cli.ok("config", "restablecer")
    cli.ok("config", "ver")


def test_parsers_and_terminal_safety() -> None:
    assert parse_time("1:02:03") == 3723 and parse_time("90") == 90
    assert parse_rate("2M") == 2 * 1024**2 and parse_rate(None) is None
    from cli.output import plain

    assert plain("a\x1b[2J‮b\nc") == "a [2J b c"
