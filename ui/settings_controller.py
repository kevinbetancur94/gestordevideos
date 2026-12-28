"""Conecta la vista Ajustes con la API: cargar, guardar, restablecer y cookies."""

import sys
from pathlib import Path

from pydantic import ValidationError

import strings
from api.security import load_credentials
from core.api_schema import CookieDomain, Settings, SyncCheck
from core.storage.paths import user_paths
from ui import app_update, nav, ytdlp_actions
from ui.controller import Controller
from ui.thumbs import loader
from ui.views.settings import SettingsView

SETTINGS_VIEW = nav.SETTINGS


class SettingsController:
    """Lleva los ajustes entre la API y la vista."""

    def __init__(self, view: SettingsView, main: Controller) -> None:
        self.view, self.main = view, main
        self.client, self.dialogs = main.client, main.dialogs
        view.save.connect(self.save)
        view.reset.connect(self.reset)
        view.import_cookies.connect(self.import_cookies)
        view.delete_domain.connect(self.delete_domain)
        view.pick_folder.connect(self.pick_folder)
        view.form.pick_sync_folder.connect(self.pick_sync_folder)
        view.form.test_sync_folder.connect(self.test_sync_folder)
        view.clear_thumbnails.connect(self.clear_thumbnails)
        view.update_app.connect(lambda: app_update.check(main, silent=False))
        view.update_ytdlp.connect(lambda: ytdlp_actions.update(main))
        view.restore_ytdlp.connect(lambda: ytdlp_actions.restore(main))
        view.copy_ext_key.connect(self.copy_ext_key)
        view.open_ext_folder.connect(self.open_ext_folder)
        main.events.connected.connect(self.load)
        main.window.sidebar.selected.connect(self._entered)

    def _entered(self, index: int) -> None:
        if index == SETTINGS_VIEW and self.main.online:
            self.load()

    def load(self) -> None:
        self.client.settings(self._got, self.main._failed)
        self.client.cookies(self._cookies, self.main._failed)
        if self.main.health:
            self.view.show_versions(self.main.health)

    def _got(self, settings: Settings) -> None:
        self.main._got_settings(settings)
        self.view.fill(settings)

    def _cookies(self, items: list[CookieDomain]) -> None:
        self.view.show_cookies(items)

    def save(self) -> None:
        base = self.main.settings
        if base is None:
            return
        try:
            settings = self.view.form.collect(base)
        except ValidationError as error:
            self.main.window.toasts.show(
                strings.UI_TOAST_ERROR.format(reason=error.errors()[0]["msg"])
            )
            return

        def saved(result: Settings) -> None:
            self._got(result)
            self.main.window.toasts.show(strings.UI_TOAST_SAVED)

        self.client.save_settings(settings, saved, self.main._failed)

    def reset(self) -> None:
        def done(result: Settings) -> None:
            self._got(result)
            self.main.window.toasts.show(strings.UI_TOAST_RESET)

        self.client.reset_settings(done, self.main._failed)

    def pick_folder(self) -> None:
        current = self.view.form.directory.text()
        chosen = self.dialogs.pick_folder(current)
        if chosen:
            self.view.form.directory.setText(chosen)

    def test_sync_folder(self) -> None:
        saved = self.main.settings.sync_dir if self.main.settings else None
        if (self.view.form.sync_dir.text() or None) != (saved or None):
            self.main.window.toasts.show(strings.UI_SYNC_SAVE_FIRST)
            return
        self.main.client.sync_check(self._sync_checked, self.main._failed)

    def _sync_checked(self, result: SyncCheck) -> None:
        self.dialogs.inform(sync_report(result))

    def pick_sync_folder(self) -> None:
        chosen = self.dialogs.pick_folder(self.view.form.sync_dir.text())
        if chosen:
            self.view.form.sync_dir.setText(chosen)

    def import_cookies(self) -> None:
        content = self.dialogs.pick_cookies()
        if content is None:
            return

        def done(items: list[CookieDomain]) -> None:
            self._cookies(items)
            self.main.window.toasts.show(strings.UI_TOAST_COOKIES_IMPORTED)

        self.client.import_cookies(content, done, self.main._failed)

    def clear_thumbnails(self) -> None:
        loader.clear()
        self.main.window.toasts.show(strings.UI_TOAST_THUMBS_CLEARED)

    def copy_ext_key(self) -> None:
        token, port = load_credentials(user_paths().api)
        self.dialogs.copy_text(f"{port}|{token}")
        self.main.window.toasts.show(strings.UI_EXT_KEY_COPIED)

    def open_ext_folder(self) -> None:
        candidates = [
            Path(sys.executable).resolve().parent / "extension",
            Path(__file__).resolve().parent.parent / "extension",
        ]
        folder = next((p for p in candidates if p.is_dir()), None)
        if folder is None:
            self.main.window.toasts.show(strings.UI_EXT_FOLDER_MISSING)
            return
        self.dialogs.open_local(folder)

    def delete_domain(self, domain: str) -> None:
        def done(_: object) -> None:
            self.main.window.toasts.show(
                strings.UI_TOAST_COOKIES_DELETED.format(domain=domain)
            )
            self.client.cookies(self._cookies, self.main._failed)

        self.client.delete_cookies(domain, done, self.main._failed)


def sync_report(result: SyncCheck) -> str:
    """Texto de «Probar carpeta»: estado, PCs vistos y recomendaciones."""
    lines = [strings.UI_SYNC_STATUS[result.status]]
    if result.status != "ok":
        return lines[0]
    if not result.devices:
        lines.append(strings.UI_SYNC_NO_DEVICES)
    else:
        lines.append(strings.UI_SYNC_DEVICES)
        for device in result.devices:
            seen = (
                device.last_seen.astimezone().strftime("%d/%m %H:%M")
                if device.last_seen
                else "—"
            )
            files = ", ".join(strings.UI_SYNC_FILES.get(f, f) for f in device.files)
            lines.append(
                strings.UI_SYNC_DEVICE_LINE.format(
                    name=device.name, files=files, seen=seen
                )
            )
    if result.has_recommendations:
        lines.append(strings.UI_SYNC_RECOS)
    return "\n".join(lines)
