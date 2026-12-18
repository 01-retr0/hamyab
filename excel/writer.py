"""Writes the result workbook. The source file is never modified."""
import datetime as dt
import os
import tempfile
from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from core.matching import pair_rows, suggest
from localization.manager import comma, is_rtl, tr

FILLS = {"common": "E2F0E6", "only_a": "F8E1DF", "only_b": "F8EBD3"}
ORDER = {"only_a": 0, "only_b": 1, "common": 2}
_LINE = Border(bottom=Side(style="thin", color="D9D6CF"))
_HEAD = PatternFill("solid", fgColor="2F3B39")


def _put(ws, row, column, value, fill=None):
    if isinstance(value, str):
        value = ILLEGAL_CHARACTERS_RE.sub("", value)
    cell = ws.cell(row, column, value)
    if isinstance(value, str):
        cell.data_type = "s"  # never let input text become a formula
    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    cell.border = _LINE
    if fill:
        cell.fill = PatternFill("solid", fgColor=fill)
    return cell


def _table(book, title, headers, widths, rows):
    """rows is a list of (values, fill)."""
    ws = book.create_sheet(title)
    ws.sheet_view.rightToLeft = is_rtl()
    ws.sheet_view.showGridLines = False
    for column, (header, width) in enumerate(zip(headers, widths), start=1):
        cell = _put(ws, 1, column, header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = _HEAD
        ws.column_dimensions[cell.column_letter].width = width
    ws.row_dimensions[1].height = 24
    for r, (values, fill) in enumerate(rows, start=2):
        for c, value in enumerate(values, start=1):
            _put(ws, r, c, value, fill)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    return ws


def _rows(numbers):
    return comma().join(map(str, numbers))


def _note(pair):
    notes = []
    for side, rows in (("A", pair.rows_a), ("B", pair.rows_b)):
        if len(rows) > 1:
            notes.append(f"{len(rows)} {tr('times_in')} {side}")
    return comma().join(notes)


def write_result(result, output, source, info: dict) -> Path:
    output, source = Path(output), Path(source)
    if output.suffix.lower() != ".xlsx":
        output = output.with_name(output.name + ".xlsx")
    if output.exists() and os.path.samefile(output, source):
        raise ValueError("error_overwrite_source")

    pairs = pair_rows(result)
    near = suggest(result, pairs)
    invalid = [(side, i.row, str(i.value))
               for side, column in (("A", result.a), ("B", result.b))
               for i in column.items if i.status == "invalid"]

    book = Workbook()
    book.remove(book.active)

    count = {s: sum(p.status == s for p in pairs) for s in ORDER}
    summary = [
        ([tr("file"), source.name], None),
        ([tr("run_date"), dt.datetime.now().strftime("%Y-%m-%d %H:%M")], None),
        ([tr("column_a"), info.get("a", "")], None),
        ([tr("column_b"), info.get("b", "")], None),
        ([tr("common"), count["common"]], FILLS["common"]),
        ([tr("only_a"), count["only_a"]], FILLS["only_a"]),
        ([tr("only_b"), count["only_b"]], FILLS["only_b"]),
        ([tr("duplicate"), sum(p.duplicate for p in pairs)], None),
        ([tr("tab_near"), len(near)], None),
        ([tr("invalid"), len(invalid)], None),
    ]
    _table(book, tr("sheet_summary"), [tr("item"), tr("amount")], [28, 40], summary)

    # One row per distinct value, differences first.
    _table(
        book, tr("sheet_result"),
        [tr("state"), tr("value_a"), tr("row_a"), tr("value_b"), tr("row_b"), tr("note")],
        [16, 26, 16, 26, 16, 24],
        [([tr(p.status), p.value_a, _rows(p.rows_a), p.value_b, _rows(p.rows_b), _note(p)],
          FILLS[p.status]) for p in sorted(pairs, key=lambda p: ORDER[p.status])])

    if near:
        _table(
            book, tr("sheet_near"),
            [tr("value_a"), tr("row_a"), tr("value_b"), tr("row_b"), tr("difference")],
            [26, 16, 26, 16, 32],
            [([s.a.value_a, _rows(s.a.rows_a), s.b.value_b, _rows(s.b.rows_b),
               tr(f"reason_{s.reason}")], None) for s in near])
    if invalid:
        _table(book, tr("sheet_invalid"),
               [tr("column"), tr("row"), tr("value")], [12, 12, 36],
               [(list(row), None) for row in invalid])

    # Atomic replace: a failed run never leaves a half-written report.
    handle, temp = tempfile.mkstemp(suffix=".xlsx", dir=output.parent)
    os.close(handle)
    try:
        book.save(temp)
        os.replace(temp, output)
    finally:
        if os.path.exists(temp):
            os.remove(temp)
    return output
