import flet as ft


class AppTheme:
    """Provides Material 3 light and dark theme configurations."""

    LIGHT_THEME = ft.Theme(
        color_scheme_seed=ft.Colors.RED_700,
        use_material3=True,
        visual_density=ft.VisualDensity.COMFORTABLE,
    )

    DARK_THEME = ft.Theme(
        color_scheme_seed=ft.Colors.RED_400,
        use_material3=True,
        visual_density=ft.VisualDensity.COMFORTABLE,
    )

    @staticmethod
    def apply_theme(page: ft.Page, mode: str) -> None:
        """Applies the requested theme mode ('light' or 'dark') to the Flet page."""
        page.theme = AppTheme.LIGHT_THEME
        page.dark_theme = AppTheme.DARK_THEME
        page.theme_mode = ft.ThemeMode.DARK if mode == "dark" else ft.ThemeMode.LIGHT
        page.update()