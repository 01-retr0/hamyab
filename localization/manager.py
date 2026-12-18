"""Central Persian text catalogue."""
import json
from pathlib import Path

_TEXTS = json.loads(Path(__file__).with_name("fa.json").read_text(encoding="utf-8"))
_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


_EN = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")


def tr(key: str) -> str:
    return _TEXTS.get(key, key)


def fa(number) -> str:
    """Persian digits for counters. Never use it on the user's data."""
    return str(number).translate(_DIGITS)


def en(text: str) -> str:
    """Back to ASCII digits, for text that is copied out of the app."""
    return text.translate(_EN)
