"""Pruebas de la jarra de cookies y del ocultamiento de secretos."""

import sys
from pathlib import Path

import pytest

from core.auth.cookies import (
    Cookie,
    CookieError,
    CookieJar,
    dump_netscape,
    parse_netscape,
)
from core.auth.redact import redact

SAMPLE = (
    "# Netscape HTTP Cookie File\n"
    ".example.com\tTRUE\t/\tTRUE\t4102444800\tsid\tSECRETO\n"
    "#HttpOnly_example.com\tFALSE\t/cuenta\tFALSE\t0\tses\tOTRO\n"
    ".viejo.test\tTRUE\t/\tFALSE\t1\tx\tVENCIDA\n"
)


def test_parse_and_dump_roundtrip() -> None:
    cookies = parse_netscape("﻿" + SAMPLE.replace("\n", "\r\n"))
    assert len(cookies) == 3 and cookies[1].http_only and cookies[1].expires == 0
    assert parse_netscape(dump_netscape(cookies)) == cookies
    assert "SECRETO" not in repr(cookies)


@pytest.mark.parametrize(
    "line", ["a\tb\tSECRETO", "d.test\tTRUE\t/\tFALSE\tnunca\tn\tSECRETO"]
)
def test_invalid_file_hides_values(line: str) -> None:
    with pytest.raises(CookieError) as error:
        parse_netscape(line)
    assert "SECRETO" not in str(error.value)


def test_matching_rules(tmp_path: Path) -> None:
    jar = CookieJar(tmp_path / "cookies.txt")
    jar.import_text(SAMPLE)
    assert jar.header_for("https://cdn.example.com/v") == "sid=SECRETO"
    assert jar.header_for("https://example.com/cuenta/x") == "ses=OTRO; sid=SECRETO"
    assert jar.header_for("http://example.com/cuentas") is None
    assert jar.header_for("https://malexample.com/") is None
    assert jar.header_for("http://viejo.test/") is None


def test_persistence_replace_and_remove(tmp_path: Path) -> None:
    path = tmp_path / "cookies.txt"
    jar = CookieJar(path)
    jar.import_text(SAMPLE)
    jar.add([Cookie(".example.com", "sid", "NUEVO", subdomains=True)])
    reopened = CookieJar(path)
    assert reopened.header_for("https://example.com/") == "sid=NUEVO"
    assert [(d.domain, d.count) for d in reopened.domains()] == [("example.com", 2)]
    reopened.add([Cookie(".example.com", "sid", "", expires=1)])
    assert reopened.header_for("https://example.com/") is None
    reopened.remove_domain("example.com")
    assert CookieJar(path).domains() == []


def test_rejected_cookie_does_not_damage_jar(tmp_path: Path) -> None:
    jar = CookieJar(tmp_path / "cookies.txt")
    jar.import_text(SAMPLE)
    with pytest.raises(CookieError):
        jar.add([Cookie("a.test", "n", "mal\nvalor")])
    assert jar.header_for("https://a.test/") is None
    assert len(CookieJar(jar.path).domains()) == 1


def test_temporary_copy_is_disposable(tmp_path: Path) -> None:
    jar = CookieJar(tmp_path / "cookies.txt")
    jar.import_text(SAMPLE)
    original = jar.path.read_text(encoding="utf-8")
    with jar.temporary_copy() as copy:
        assert copy.read_text(encoding="utf-8") == original
        copy.write_text("modificado por el motor", encoding="utf-8")
    assert not copy.exists()
    assert jar.path.read_text(encoding="utf-8") == original


@pytest.mark.skipif(sys.platform == "win32", reason="permisos POSIX")
def test_jar_permissions(tmp_path: Path) -> None:
    jar = CookieJar(tmp_path / "cookies.txt")
    jar.import_text(SAMPLE)
    with jar.temporary_copy() as copy:
        assert copy.stat().st_mode & 0o777 == 0o600
    assert jar.path.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize(
    "text",
    [
        "Cookie: sid=SECRETO; b=SECRETO",
        "{'Authorization': 'Bearer SECRETO'}",
        '--add-headers "X-Auth-Token:SECRETO"',
        "GET https://cdn.test/a.m3u8?hdnea=SECRETO&exp=SECRETO",
        "segmento seg1.ts?k=SECRETO",
        "proxy socks5://SECRETO:SECRETO@127.0.0.1:1080",
        "proxy http://usuario:SEC@SECRETO@host.test",
        "access_token=SECRETO",
    ],
)
def test_redaction(text: str) -> None:
    assert "SECRETO" not in redact(text)


def test_redaction_keeps_useful_text() -> None:
    line = "403 en https://cdn.test/v/seg1.ts?token=abc (intento 2)"
    assert redact(line) == "403 en https://cdn.test/v/seg1.ts?token=*** (intento 2)"
