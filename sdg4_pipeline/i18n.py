"""Lightweight translation lookup for the templates."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"


@lru_cache(maxsize=1)
def _catalogue() -> dict:
    with (CONFIG_DIR / "translations.yaml").open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def languages() -> list[str]:
    return list(_catalogue()["languages"])


def t(key: str, lang: str = "en", *, section: str = "strings") -> str:
    """Translate ``key``; fall back to English, then to the key itself."""
    entry = _catalogue().get(section, {}).get(key)
    if not entry:
        return key
    return entry.get(lang) or entry.get("en") or key
