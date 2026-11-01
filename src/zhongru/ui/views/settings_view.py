from typing import Callable

import flet as ft

from zhongru.core.i18n import LocalizationManager


class SettingsView(ft.Container):
    """Configuration screen for language, theme mode, and DeepSeek API credentials."""

    def __init__(
        self,
        i18n: LocalizationManager,
        current_theme: str,
        current_api_key: str,
        on_save_settings: Callable[[str, str, str], None],
    ) -> None:
        super().__init__(expand=True, padding=16)
        self._i18n = i18n
        self._current_theme = current_theme
        self._current_api_key = current_api_key
        self._on_save_settings = on_save_settings

        self._build_controls()

    def _build_controls(self) -> None:
        self._lang_dropdown = ft.Dropdown(
            label=self._i18n.t("settings_language"),
            value=self._i18n.locale,
            border_radius=12,
            options=[
                ft.dropdown.Option(key="ru", text="Русский"),
                ft.dropdown.Option(key="en", text="English"),
                ft.dropdown.Option(key="zh", text="简体中文"),
            ],
        )

        self._theme_dropdown = ft.Dropdown(
            label=self._i18n.t("settings_theme"),
            value=self._current_theme,
            border_radius=12,
            options=[
                ft.dropdown.Option(key="light", text=self._i18n.t("theme_light")),
                ft.dropdown.Option(key="dark", text=self._i18n.t("theme_dark")),
            ],
        )

        self._api_key_input = ft.TextField(
            label=self._i18n.t("settings_api_key"),
            hint_text=self._i18n.t("settings_api_hint"),
            value=self._current_api_key,
            password=True,
            can_reveal_password=True,
            border_radius=12,
        )

        self._save_btn = ft.FilledButton(
            content=ft.Row(
                alignment=ft.MainAxisAlignment.CENTER,
                spacing=8,
                controls=[
                    ft.Icon(ft.Icons.SAVE_ROUNDED),
                    ft.Text(self._i18n.t("btn_save"), size=16, weight=ft.FontWeight.W_600),
                ],
            ),
            height=50,
            style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=12)),
            on_click=self._handle_save,
        )

        self.content = ft.Column(
            spacing=20,
            controls=[
                ft.Card(
                    content=ft.Container(
                        padding=16,
                        content=ft.Column(
                            spacing=16,
                            controls=[
                                self._lang_dropdown,
                                self._theme_dropdown,
                                self._api_key_input,
                            ],
                        ),
                    )
                ),
                self._save_btn,
            ],
        )

    def _handle_save(self, e: ft.ControlEvent) -> None:
        selected_locale = self._lang_dropdown.value or "ru"
        selected_theme = self._theme_dropdown.value or "light"
        api_key = (self._api_key_input.value or "").strip()
        self._on_save_settings(selected_locale, selected_theme, api_key)

    def refresh_translations(self) -> None:
        """Refreshes field labels and dropdown captions when locale changes."""
        self._lang_dropdown.label = self._i18n.t("settings_language")
        self._theme_dropdown.label = self._i18n.t("settings_theme")
        self._theme_dropdown.options[0].text = self._i18n.t("theme_light")
        self._theme_dropdown.options[1].text = self._i18n.t("theme_dark")
        self._api_key_input.label = self._i18n.t("settings_api_key")
        self._api_key_input.hint_text = self._i18n.t("settings_api_hint")
        self._save_btn.content.controls[1].value = self._i18n.t("btn_save")