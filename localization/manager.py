"""Text catalogue with runtime language switching (fa / en)."""
import json
from pathlib import Path

LANGUAGES = ("fa", "en")
_DIR = Path(__file__).resolve().parent
_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
_ASCII = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")
_state = {"language": "fa", "texts": {}}


def set_language(code: str) -> None:
    code = code if code in LANGUAGES else "fa"
    _state["texts"] = json.loads((_DIR / f"{code}.json").read_text(encoding="utf-8"))
    _state["language"] = code


def language() -> str:
    return _state["language"]


def is_rtl() -> bool:
    return language() == "fa"


def tr(key: str) -> str:
    return _state["texts"].get(key, key)


def fa(number) -> str:
    """Counters in the digits of the current language. Never use it on the user's data."""
    text = str(number)
    return text.translate(_DIGITS) if is_rtl() else text


def en(text: str) -> str:
    """Back to ASCII digits, for text that is copied out of the app."""
    return text.translate(_ASCII)


def comma() -> str:
    return "، " if is_rtl() else ", "


set_language("fa")
