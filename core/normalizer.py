"""Turns raw cell values into comparison keys. No Excel or GUI dependency."""
import datetime as dt
import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal

_CHAR_MAP = str.maketrans(
    "يىك" + "۰۱۲۳۴۵۶۷۸۹" + "٠١٢٣٤٥٦٧٨٩",
    "ییک" + "0123456789" + "0123456789",
)
# ZWNJ, ZWJ, ZWSP, bidi controls, BOM, soft hyphen, tatweel
_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff\u00ad\u0640\u064b-\u0652\u0670]")
_PRESENTATION_FORMS = re.compile("[\ufb50-\ufdff\ufe70-\ufefc]")
# No leading zeros: "001234" must stay text.
_PLAIN_NUMBER = re.compile(r"-?(0|[1-9]\d*)(\.\d+)?", re.ASCII)

Key = tuple[str, str]


@dataclass(frozen=True)
class Options:
    match_text_numbers: bool = False
    ignore_case: bool = False


def clean_text(value: str) -> str:
    value = _PRESENTATION_FORMS.sub(lambda m: unicodedata.normalize("NFKC", m[0]), value)
    value = unicodedata.normalize("NFC", value).translate(_CHAR_MAP)
    return " ".join(_INVISIBLE.sub("", value).split())


def _number(value: Decimal) -> str:
    if value == 0:
        return "0"
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def normalize(value, options: Options = Options()) -> Key | None:
    """Return (type, canonical text), or None for an empty cell."""
    if value is None:
        return None
    if isinstance(value, bool):
        return ("bool", str(value).upper())
    if isinstance(value, int):
        return ("number", str(value))
    if isinstance(value, float):
        # Excel keeps 15 significant digits.
        return ("number", _number(Decimal(format(value, ".15g"))))
    if isinstance(value, dt.datetime):
        if value.time() == dt.time():
            return ("date", value.date().isoformat())
        return ("date", value.isoformat(sep=" "))
    if isinstance(value, (dt.date, dt.time)):
        return ("date", value.isoformat())

    text = clean_text(str(value))
    if not text:
        return None
    if options.match_text_numbers and _PLAIN_NUMBER.fullmatch(text):
        return ("number", _number(Decimal(text)))
    return ("text", text.casefold() if options.ignore_case else text)
