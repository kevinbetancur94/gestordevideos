"""Reintentos con correcciones: otra carpeta u otra página de origen."""

from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import strings
from core.api_schema import RetryChanges

if TYPE_CHECKING:
    from ui.controller import Controller


def change_folder(main: "Controller", id: str) -> None:
    folder = main.dialogs.pick_folder("")
    if folder is not None:
        changes = RetryChanges(directory=folder)
        main.client.retry(id, on_error=main._failed, changes=changes)


def edit_headers(main: "Controller", id: str, url: str) -> None:
    page = main.dialogs.ask_text(
        strings.UI_HEADERS_TITLE, strings.UI_HEADERS_LABEL, url
    )
    if page is None:
        return
    parts = urlsplit(page)
    origin = f"{parts.scheme}://{parts.netloc}" if parts.netloc else None
    changes = RetryChanges(referer=page, origin=origin)
    main.client.retry(id, on_error=main._failed, changes=changes)
