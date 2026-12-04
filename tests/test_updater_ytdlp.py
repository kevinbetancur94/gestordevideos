"""Actualizador de yt-dlp contra un servidor local con binarios falsos."""

import hashlib
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from webserver import Site

from core.updater import ytdlp
from core.updater.ytdlp import UpdateError

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="binarios falsos de sh")

ASSET = "yt-dlp_linux"


def fake(version: str, extraction: bool = True, runs: bool = True) -> bytes:
    body = "#!/bin/sh\n"
    body += (
        f'[ "$1" = "--version" ] && {{ echo {version}; exit {0 if runs else 3}; }}\n'
    )
    body += 'echo \'{"id": "prueba"}\'\n' if extraction else "exit 1\n"
    return body.encode()


def sums(data: bytes, name: str = ASSET) -> bytes:
    return f"{hashlib.sha256(data).hexdigest()}  {name}\n".encode()


@pytest.fixture
def site() -> Iterator[Site]:
    server = Site().start()
    yield server
    server.stop()


def publish(site: Site, data: bytes, listed: bytes | None = None) -> None:
    site.add("/" + ytdlp.SUMS_NAME, listed if listed is not None else sums(data))
    site.add("/" + ASSET, data)


def run(site: Site, binary: Path) -> ytdlp.UpdateResult:
    return ytdlp.update(binary, site.base, name=ASSET, allow_http=True)


def test_first_install_downloads_verifies_and_runs(site: Site, tmp_path: Path) -> None:
    publish(site, fake("2099.01.01"))
    binary = tmp_path / "bin" / "yt-dlp"
    result = run(site, binary)
    assert (result.before, result.after, result.changed) == (None, "2099.01.01", True)
    assert ytdlp.run_version(binary) == "2099.01.01"
    assert not list(binary.parent.glob("*.new"))


def test_already_current_does_not_download_again(site: Site, tmp_path: Path) -> None:
    publish(site, fake("2099.01.01"))
    binary = tmp_path / "yt-dlp"
    run(site, binary)
    before = len(site.hits("/" + ASSET))
    result = run(site, binary)
    assert result.changed is False and result.after == "2099.01.01"
    assert len(site.hits("/" + ASSET)) == before


def test_update_keeps_a_backup_and_restore_goes_back(
    site: Site, tmp_path: Path
) -> None:
    binary = tmp_path / "yt-dlp"
    publish(site, fake("2000.01.01"))
    run(site, binary)
    publish(site, fake("2099.01.01"))
    result = run(site, binary)
    assert (result.before, result.after) == ("2000.01.01", "2099.01.01")
    assert ytdlp.run_version(ytdlp.backup_of(binary)) == "2000.01.01"
    assert ytdlp.restore(binary) == "2000.01.01"
    assert ytdlp.run_version(binary) == "2000.01.01"


def test_checksum_mismatch_keeps_the_old_binary(site: Site, tmp_path: Path) -> None:
    binary = tmp_path / "yt-dlp"
    publish(site, fake("2000.01.01"))
    run(site, binary)
    publish(site, fake("2099.01.01"), listed=sums(b"otra cosa"))
    with pytest.raises(UpdateError, match="checksum"):
        run(site, binary)
    assert ytdlp.run_version(binary) == "2000.01.01"
    assert not list(tmp_path.glob("*.new"))


@pytest.mark.parametrize(
    "broken", [fake("2099.01.01", runs=False), fake("2099.01.01", extraction=False)]
)
def test_a_binary_that_fails_its_checks_is_not_installed(
    site: Site, tmp_path: Path, broken: bytes
) -> None:
    binary = tmp_path / "yt-dlp"
    publish(site, fake("2000.01.01"))
    run(site, binary)
    publish(site, broken)
    with pytest.raises(UpdateError, match="prueba"):
        run(site, binary)
    assert ytdlp.run_version(binary) == "2000.01.01"
    assert not ytdlp.backup_of(binary).exists()


def test_asset_missing_from_the_sums_is_an_error(site: Site, tmp_path: Path) -> None:
    data = fake("2099.01.01")
    publish(site, data, listed=sums(data, "otro-nombre"))
    with pytest.raises(UpdateError, match="no lista"):
        run(site, tmp_path / "yt-dlp")


def test_http_origin_is_refused_unless_allowed(tmp_path: Path) -> None:
    with pytest.raises(UpdateError, match="https"):
        ytdlp.update(tmp_path / "yt-dlp", "http://example.com/releases")


def test_restore_without_backup_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(UpdateError, match="anterior"):
        ytdlp.restore(tmp_path / "yt-dlp")


def test_asset_name_per_platform() -> None:
    assert ytdlp.asset_name("win32") == "yt-dlp.exe"
    assert ytdlp.asset_name("linux", "x86_64") == "yt-dlp_linux"
    assert ytdlp.asset_name("linux", "aarch64") == "yt-dlp_linux_aarch64"
    assert ytdlp.asset_name("darwin") == "yt-dlp_macos"


def test_parse_sums_ignores_noise() -> None:
    digest = "a" * 64
    assert ytdlp.parse_sums(f"{digest}  x\n\nbasura\n{digest} *y\n") == {
        "x": digest,
        "y": digest,
    }


def test_cli_update_and_restore(
    site: Site, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from typer.testing import CliRunner

    from cli.app import app

    binary = tmp_path / "yt-dlp"
    monkeypatch.setattr("cli.update.default_binary", lambda: binary)
    real = ytdlp.update
    monkeypatch.setattr(
        ytdlp,
        "update",
        lambda path: real(path, site.base, name=ASSET, allow_http=True),
    )
    runner = CliRunner()
    publish(site, fake("2000.01.01"))
    first = runner.invoke(app, ["actualizar-ytdlp"])
    assert first.exit_code == 0 and "— → 2000.01.01" in first.output
    publish(site, fake("2099.01.01"))
    assert "2000.01.01 → 2099.01.01" in runner.invoke(app, ["actualizar-ytdlp"]).output
    again = runner.invoke(app, ["actualizar-ytdlp"])
    assert "ya está al día" in again.output
    back = runner.invoke(app, ["actualizar-ytdlp", "--restaurar"])
    assert back.exit_code == 0 and "2000.01.01" in back.output
    bad = runner.invoke(app, ["actualizar-ytdlp", "--restaurar"])
    assert bad.exit_code == 1
