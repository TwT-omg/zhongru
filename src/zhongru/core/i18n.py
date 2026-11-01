import json
from pathlib import Path
from typing import Dict

SUPPORTED_LOCALES = ("ru", "en", "zh")
DEFAULT_LOCALE = "ru"


class LocalizationManager:
    """Manages in-memory translation dictionaries for instant UI language switching."""

    def __init__(self, assets_dir: Path, initial_locale: str = DEFAULT_LOCALE) -> None:
        self._assets_dir = assets_dir
        self._locale = initial_locale if initial_locale in SUPPORTED_LOCALES else DEFAULT_LOCALE
        self._catalogs: Dict[str, Dict[str, str]] = {}
        self._preload_catalogs()

    def _preload_catalogs(self) -> None:
        locales_dir = self._assets_dir / "locales"
        for code in SUPPORTED_LOCALES:
            file_path = locales_dir / f"{code}.json"
            if file_path.exists():
                with file_path.open("r", encoding="utf-8") as file:
                    self._catalogs[code] = json.load(file)
            else:
                self._catalogs[code] = {}

    @property
    def locale(self) -> str:
        return self._locale

    def set_locale(self, locale_code: str) -> None:
        if locale_code not in SUPPORTED_LOCALES:
            raise ValueError(f"Unsupported locale: {locale_code}")
        self._locale = locale_code

    def t(self, key: str) -> str:
        """Translates a UI key into the currently active language."""
        catalog = self._catalogs.get(self._locale, {})
        if key in catalog:
            return catalog[key]
        fallback = self._catalogs.get("en", {})
        return fallback.get(key, key)