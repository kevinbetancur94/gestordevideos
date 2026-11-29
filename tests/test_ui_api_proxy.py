"""Un proxy del sistema nunca debe ver las peticiones a la API local."""

import pytest
from PySide6.QtWidgets import QApplication

from ui.api_client import ApiClient, ApiConfig


def test_system_proxy_is_ignored(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    client = ApiClient(ApiConfig("http://127.0.0.1:1", "token"))
    # httpx anota un transporte por cada proxy que va a usar.
    assert not client._http._mounts
    client.close()
