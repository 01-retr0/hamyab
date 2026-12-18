"""Reads xlsx/xlsm/xltx/xltm. Macros are never executed."""
import re
from itertools import zip_longest
from pathlib import Path
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string, get_column_letter

from core.comparator import Cell

SUPPORTED = {".xlsx", ".xlsm", ".xltx", ".xltm"}
_ZERO_FORMAT = re.compile(r"0{2,}")


class ReadError(Exception):
    """The message is a localization key."""


def _open(path, **kwargs):
    path = Path(path)
    if path.suffix.lower() not in SUPPORTED:
        raise ReadError("error_format")
    if not path.is_file():
        raise ReadError("error_missing")
    try:
        return load_workbook(path, read_only=True, keep_links=False, **kwargs)
    except (BadZipFile, KeyError, ValueError) as exc:
        # Password-protected files are not zip archives either.
        raise ReadError("error_corrupt") from exc


def list_sheets(path) -> list[str]:
    book = _open(path)
    try:
        return [ws.title for ws in book.worksheets]
    finally:
        book.close()


def list_columns(path, sheet: str, header_row: int) -> list[tuple[str, str]]:
    """Return (letter, header text) for every used column."""
    book = _open(path, data_only=True)
    try:
        ws = book[sheet]
        ws.reset_dimensions()  # some generators write wrong dimensions
        width, header = 0, ()
        for number, row in enumerate(ws.iter_rows(values_only=True), start=1):
            width = max(width, len(row))
            if number == header_row:
                header = row
            if number >= header_row + 100:
                break
    finally:
        book.close()
    return [
        (get_column_letter(i + 1),
         str(header[i]) if i < len(header) and header[i] is not None else "")
        for i in range(width)
    ]


def preview(path, sheet: str, limit: int = 60) -> list[tuple]:
    book = _open(path, data_only=True)
    try:
        ws = book[sheet]
        ws.reset_dimensions()
        return list(ws.iter_rows(max_row=limit, values_only=True))
    finally:
        book.close()


def _to_cell(number, value_cell, formula_cell) -> Cell:
    value = getattr(value_cell, "value", None)
    if getattr(value_cell, "data_type", None) == "e":
        return Cell(number, value, error=str(value))
    if value is None:
        if getattr(formula_cell, "data_type", None) == "f":
            return Cell(number, None, error="FORMULA_WITHOUT_VALUE")
        return Cell(number, None)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if abs(value) >= 1e15:
            # Digits beyond 15 are already lost in the source file.
            return Cell(number, value, error="NUMBER_PRECISION_LOST")
        fmt = value_cell.number_format or ""
        if _ZERO_FORMAT.fullmatch(fmt) and value >= 0 and value == int(value):
            # Leading zeros exist only in the cell format: keep what the user sees.
            return Cell(number, str(int(value)).zfill(len(fmt)))
    return Cell(number, value)


def read_column(path, sheet: str, column: str, start_row: int) -> list[Cell]:
    index = column_index_from_string(column)
    values = _open(path, data_only=True)
    formulas = _open(path, data_only=False)
    try:
        streams = []
        for book in (values, formulas):
            ws = book[sheet]
            ws.reset_dimensions()
            streams.append(ws.iter_rows(min_row=start_row, min_col=index, max_col=index))
        cells = [
            _to_cell(number, v[0] if v else None, f[0] if f else None)
            for number, (v, f) in enumerate(zip_longest(*streams), start=start_row)
        ]
    finally:
        values.close()
        formulas.close()
    # Drop the trailing empty tail left by formatted but unused rows.
    while cells and cells[-1].value is None and not cells[-1].error:
        cells.pop()
    return cells
