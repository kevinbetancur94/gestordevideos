"""Reintentos con carpeta u origen corregidos."""

from types import SimpleNamespace
from typing import cast
from unittest.mock import MagicMock

from ui import retry_actions
from ui.controller import Controller


def main(answer: str | None) -> tuple[Controller, MagicMock]:
    client = MagicMock()
    dialogs = MagicMock()
    dialogs.pick_folder.return_value = answer
    dialogs.ask_text.return_value = answer
    fake = SimpleNamespace(client=client, dialogs=dialogs, _failed=lambda f: None)
    return cast(Controller, fake), client


def test_change_folder_retries_with_directory() -> None:
    controller, client = main("/data/otra")
    retry_actions.change_folder(controller, "j1")
    assert client.retry.call_args.args == ("j1",)
    assert client.retry.call_args.kwargs["changes"].directory == "/data/otra"


def test_cancelled_dialog_does_nothing() -> None:
    controller, client = main(None)
    retry_actions.change_folder(controller, "j1")
    retry_actions.edit_headers(controller, "j1", "https://a.test/v")
    assert not client.retry.called


def test_edit_headers_sets_referer_and_origin() -> None:
    controller, client = main("https://sitio.test/ver?id=1")
    retry_actions.edit_headers(controller, "j1", "https://a.test/v")
    changes = client.retry.call_args.kwargs["changes"]
    assert changes.referer == "https://sitio.test/ver?id=1"
    assert changes.origin == "https://sitio.test"
