import json
from pathlib import Path
from typing import Any, Dict

import flet as ft

from zhongru.core.config import (
    STORAGE_KEY_API_TOKEN,
    STORAGE_KEY_LOCALE,
    STORAGE_KEY_THEME,
)
from zhongru.core.i18n import DEFAULT_LOCALE, LocalizationManager
from zhongru.core.theme import AppTheme
from zhongru.services.audio_service import CloudAudioProcessor
from zhongru.services.deepseek_service import DeepSeekPronunciationEvaluator
from zhongru.ui.views.practice_view import PracticeView
from zhongru.ui.views.settings_view import SettingsView


class AppShell:
    """Root controller coordinating navigation, state persistence, and services."""

    def __init__(self, page: ft.Page, assets_dir: Path) -> None:
        self._page = page
        self._settings_file = self._resolve_settings_path()
        self._state: Dict[str, Any] = self._load_state()

        initial_locale = self._state.get(STORAGE_KEY_LOCALE, DEFAULT_LOCALE)
        initial_theme = self._state.get(STORAGE_KEY_THEME, "dark")
        initial_api_key = self._state.get(STORAGE_KEY_API_TOKEN, "")

        self._i18n = LocalizationManager(assets_dir=assets_dir, initial_locale=initial_locale)
        self._audio_processor = CloudAudioProcessor()
        self._evaluator = DeepSeekPronunciationEvaluator(api_key=initial_api_key)

        AppTheme.apply_theme(self._page, initial_theme)
        self._setup_shell(initial_theme, initial_api_key)

    @staticmethod
    def _resolve_settings_path() -> Path:
        try:
            config_dir = Path.home() / ".zhongru"
            config_dir.mkdir(parents=True, exist_ok=True)
            return config_dir / "settings.json"
        except Exception:
            return Path("zhongru_settings.json")

    def _load_state(self) -> Dict[str, Any]:
        if self._settings_file.exists():
            try:
                with self._settings_file.open("r", encoding="utf-8") as file:
                    return json.load(file)
            except Exception:
                return {}
        return {}

    def _save_state(self) -> None:
        try:
            with self._settings_file.open("w", encoding="utf-8") as file:
                json.dump(self._state, file, indent=2)
        except Exception:
            pass

    def _setup_shell(self, initial_theme: str, initial_api_key: str) -> None:
        self._page.title = f"{self._i18n.t('app_title')} — {self._i18n.t('app_subtitle')}"

        self._appbar_title = ft.Text(
            self._i18n.t("app_title"), weight=ft.FontWeight.BOLD, size=20
        )
        self._page.appbar = ft.AppBar(
            title=self._appbar_title,
            center_title=False,
            actions=[
                ft.IconButton(
                    icon=ft.Icons.BRIGHTNESS_6_ROUNDED,
                    on_click=self._quick_toggle_theme,
                    tooltip=self._i18n.t("settings_theme"),
                )
            ],
        )

        self._practice_view = PracticeView(
            page=self._page,
            i18n=self._i18n,
            audio_processor=self._audio_processor,
            evaluator=self._evaluator,
            on_notify=self.show_notification,
        )

        self._settings_view = SettingsView(
            i18n=self._i18n,
            current_theme=initial_theme,
            current_api_key=initial_api_key,
            on_save_settings=self._apply_new_settings,
        )

        self._body_container = ft.Container(expand=True, content=self._practice_view)

        self._page.navigation_bar = ft.NavigationBar(
            selected_index=0,
            on_change=self._handle_nav_change,
            destinations=[
                ft.NavigationBarDestination(
                    icon=ft.Icons.MIC_NONE_ROUNDED,
                    selected_icon=ft.Icons.MIC_ROUNDED,
                    label=self._i18n.t("nav_practice"),
                ),
                ft.NavigationBarDestination(
                    icon=ft.Icons.SETTINGS_OUTLINED,
                    selected_icon=ft.Icons.SETTINGS_ROUNDED,
                    label=self._i18n.t("nav_settings"),
                ),
            ],
        )

        self._page.add(self._body_container)

    def _handle_nav_change(self, e: ft.ControlEvent) -> None:
        idx = self._page.navigation_bar.selected_index
        self._body_container.content = (
            self._practice_view if idx == 0 else self._settings_view
        )
        self._page.update()

    def _quick_toggle_theme(self, e: ft.ControlEvent) -> None:
        current = self._state.get(STORAGE_KEY_THEME, "dark")
        next_theme = "light" if current == "dark" else "dark"
        self._state[STORAGE_KEY_THEME] = next_theme
        self._save_state()
        AppTheme.apply_theme(self._page, next_theme)

    def _apply_new_settings(self, locale: str, theme: str, api_key: str) -> None:
        self._state[STORAGE_KEY_LOCALE] = locale
        self._state[STORAGE_KEY_THEME] = theme
        self._state[STORAGE_KEY_API_TOKEN] = api_key
        self._save_state()

        self._i18n.set_locale(locale)
        self._evaluator.update_api_key(api_key)
        AppTheme.apply_theme(self._page, theme)

        self._appbar_title.value = self._i18n.t("app_title")
        self._page.navigation_bar.destinations[0].label = self._i18n.t("nav_practice")
        self._page.navigation_bar.destinations[1].label = self._i18n.t("nav_settings")

        self._practice_view.refresh_translations()
        self._settings_view.refresh_translations()

        self.show_notification(self._i18n.t("msg_saved"))
        self._page.update()

    def show_notification(self, message: str) -> None:
        """Displays a bottom snackbar notification compatible across Flet versions."""
        snack = ft.SnackBar(content=ft.Text(message))
        if hasattr(self._page, "show_dialog"):
            self._page.show_dialog(snack)
        elif hasattr(self._page, "open"):
            self._page.open(snack)
        else:
            self._page.snack_bar = snack
            snack.open = True
            self._page.update()