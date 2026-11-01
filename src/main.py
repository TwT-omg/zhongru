import sys
from pathlib import Path

import flet as ft

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from zhongru.ui.app_shell import AppShell


def resolve_assets_dir() -> Path:
    """Locates the assets directory in both development and packaged APK environments."""
    candidates = (
        SRC_DIR.parent / "assets",
        SRC_DIR / "assets",
        Path.cwd() / "assets",
    )
    for path in candidates:
        if path.exists():
            return path
    return SRC_DIR.parent / "assets"


def main(page: ft.Page) -> None:
    page.padding = 0
    if page.platform in (
        ft.PagePlatform.WINDOWS,
        ft.PagePlatform.LINUX,
        ft.PagePlatform.MACOS,
    ):
        page.window.width = 420
        page.window.height = 860
        page.window.min_width = 360
        page.window.min_height = 640

    assets_dir = resolve_assets_dir()
    AppShell(page=page, assets_dir=assets_dir)


if __name__ == "__main__":
    if hasattr(ft, "run"):
        ft.run(main)
    else:
        ft.app(target=main)