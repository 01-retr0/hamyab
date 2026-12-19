"""Writes the result workbook: one sheet per result tab. The source file is never modified."""
import datetime as dt
import os
import re
import tempfile
from difflib import SequenceMatcher
from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.hyperlink import Hyperlink

from core.matching import char_diff, pair_rows, split_words, suggest
from localization.manager import comma, fa, is_rtl, tr

FILLS = {"common": "E2F0E6", "only_a": "F8E1DF", "only_b": "F8EBD3",
         "duplicate": "EAE4F6", "near": "D9EEEA"}
TABS = {"all": "2F3B39", "common": "1D7A4D", "only_a": "B8423A", "only_b": "A86A0C",
        "duplicate": "6B55B5", "tab_near": "0F6E64", "sheet_invalid": "7A7A7A"}
ORDER = {"only_a": 0, "only_b": 1, "common": 2}
_LINE = Border(bottom=Side(style="thin", color="D9D6CF"))
_HEAD = PatternFill("solid", fgColor="2F3B39")
_RED = InlineFont(color="FFC0392B", b=True)
_BAD_NAME = re.compile(r"[\[\]:*?/\\'\u200f\u200e]")
_MAX_CHANGES = 6


def _clean(text):
    return ILLEGAL_CHARACTERS_RE.sub("", text)


def _rich(parts):
    """Parts of (text, changed): changed characters are red and bold."""
    if not any(changed for _, changed in parts):
        return _clean("".join(text for text, _ in parts))
    return CellRichText(*[TextBlock(_RED, _clean(t)) if c else _clean(t) for t, c in parts])


def _put(ws, row, column, value, fill=None, left=False):
    if isinstance(value, str):
        value = _clean(value)
    cell = ws.cell(row, column, value)
    if isinstance(value, (str, CellRichText)):
        cell.data_type = "s"  # never let input text become a formula
    cell.alignment = Alignment(horizontal="left" if left else "center",
                               vertical="center", wrap_text=True)
    cell.border = _LINE
    if fill:
        cell.fill = PatternFill("solid", fgColor=fill)
    return cell


def _width(values, header):
    longest = max([len(str(header))] + [max(map(len, str(v).split("\n"))) for v in values] or [0])
    return min(max(longest + 4, 12), 48)


def _sheet(book, key, count, headers, rows, empty=None):
    """rows is a list of (values, fill). Returns the finished sheet."""
    name = _BAD_NAME.sub("", tr(key)).strip()
    title = f"{name} ({fa(count)})"[:31] if count is not None else name[:31]
    ws = book.create_sheet(title)
    ws.sheet_properties.tabColor = TABS[key]
    ws.sheet_view.rightToLeft = is_rtl()
    ws.sheet_view.showGridLines = False
    for c, header in enumerate(headers, start=1):
        cell = _put(ws, 1, c, header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = _HEAD
        ws.column_dimensions[cell.column_letter].width = _width([str(r[0][c - 1]) for r in rows], header)
    ws.row_dimensions[1].height = 26
    if not rows:
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=len(headers))
        cell = _put(ws, 2, 1, empty or tr("nothing_here"))
        cell.font = Font(italic=True, color="777777")
        ws.row_dimensions[2].height = 30
        return ws
    for r, (values, fill) in enumerate(rows, start=2):
        for c, value in enumerate(values, start=1):
            _put(ws, r, c, value, fill)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    return ws


def _rows(numbers):
    return comma().join(map(str, numbers))


def _visible(text):
    """Spaces and half-spaces are invisible: name them."""
    return text.replace("\u200c", f"[{tr('diff_zwnj')}]").replace(" ", f"[{tr('diff_space')}]")


def _detail(reason, a, b):
    """Exactly what differs between two values, in words."""
    if reason == "partial":
        wa, wb = split_words(a), split_words(b)
        side, extra = ("A", [w for w in wa if w not in wb]) if len(wa) > len(wb) \
            else ("B", [w for w in wb if w not in wa])
        return tr("diff_extra_words").format(side=side, words=" ".join(extra))
    if reason in ("type", "words"):
        return ""
    parts = []
    matcher = SequenceMatcher(None, a, b, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        x, y = _visible(a[i1:i2]), _visible(b[j1:j2])
        if x and y:
            parts.append(tr("diff_replace").format(a=x, b=y))
        elif x:
            parts.append(tr("diff_only_a").format(a=x))
        else:
            parts.append(tr("diff_only_b").format(b=y))
    if len(parts) > _MAX_CHANGES:
        parts = parts[:_MAX_CHANGES] + [tr("diff_more")]
    return "\n".join(parts)


def _values(a, b, highlight=True):
    """Value cells for A and B, with the differing characters in red."""
    if not (highlight and a and b and a != b):
        return a, b
    parts_a, parts_b = char_diff(a, b)
    return _rich(parts_a), _rich(parts_b)


def _counts_note(pair):
    notes = []
    for side, rows in (("A", pair.rows_a), ("B", pair.rows_b)):
        if len(rows) > 1:
            notes.append(f"{fa(len(rows))} {tr('times_in')} {side}")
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
    similar_to = {}
    for s in near:
        similar_to[id(s.a)] = s.b.value_b
        similar_to[id(s.b)] = s.a.value_a

    by_status = {s: [p for p in pairs if p.status == s] for s in ORDER}
    dups = [p for p in pairs if p.duplicate]

    def side_by_side(p, note=""):
        raw_differs = p.status == "common" and p.value_a != p.value_b
        a, b = _values(p.value_a, p.value_b, raw_differs)
        extra = [n for n in (
            tr("note_normalized") if raw_differs else "",
            tr("note_similar").format(value=similar_to[id(p)]) if id(p) in similar_to else "",
            _counts_note(p)) if n]
        return [a, _rows(p.rows_a), b, _rows(p.rows_b), "\n".join(extra)]

    head_ab = [tr("value_a"), tr("row_a"), tr("value_b"), tr("row_b"), tr("note")]
    book = Workbook()
    book.remove(book.active)

    sheets = {}
    ordered = sorted(pairs, key=lambda p: ORDER[p.status])
    sheets["all"] = _sheet(
        book, "all", len(pairs), [tr("state"), *head_ab],
        [([tr(p.status), *side_by_side(p)], FILLS[p.status]) for p in ordered])
    sheets["common"] = _sheet(
        book, "common", len(by_status["common"]), head_ab,
        [(side_by_side(p), FILLS["common"]) for p in by_status["common"]])
    sheets["only_a"] = _sheet(
        book, "only_a", len(by_status["only_a"]), [tr("value"), tr("row"), tr("count_col"), tr("note")],
        [([p.value_a, _rows(p.rows_a), len(p.rows_a),
           tr("note_similar").format(value=similar_to[id(p)]) if id(p) in similar_to else ""],
          FILLS["only_a"]) for p in by_status["only_a"]])
    sheets["only_b"] = _sheet(
        book, "only_b", len(by_status["only_b"]), [tr("value"), tr("row"), tr("count_col"), tr("note")],
        [([p.value_b, _rows(p.rows_b), len(p.rows_b),
           tr("note_similar").format(value=similar_to[id(p)]) if id(p) in similar_to else ""],
          FILLS["only_b"]) for p in by_status["only_b"]])
    sheets["duplicate"] = _sheet(
        book, "duplicate", len(dups),
        [tr("value"), tr("state"), tr("count_a"), tr("row_a"), tr("count_b"), tr("row_b")],
        [([p.value_a or p.value_b, tr(p.status), len(p.rows_a), _rows(p.rows_a),
           len(p.rows_b), _rows(p.rows_b)], FILLS["duplicate"]) for p in dups])
    near_rows = []
    for s in near:
        a, b = _values(s.a.value_a, s.b.value_b, s.reason not in ("type", "words", "partial"))
        near_rows.append(([a, _rows(s.a.rows_a), b, _rows(s.b.rows_b), tr(f"reason_{s.reason}"),
                           _detail(s.reason, s.a.value_a, s.b.value_b)], FILLS["near"]))
    sheets["tab_near"] = _sheet(
        book, "tab_near", len(near),
        [tr("value_a"), tr("row_a"), tr("value_b"), tr("row_b"), tr("difference"),
         tr("difference_detail")], near_rows)
    if invalid:
        sheets["sheet_invalid"] = _sheet(
            book, "sheet_invalid", len(invalid), [tr("column"), tr("row"), tr("value")],
            [(list(row), None) for row in invalid])

    _summary(book, source, info, result, sheets, {
        "all": len(pairs), "common": len(by_status["common"]),
        "only_a": len(by_status["only_a"]), "only_b": len(by_status["only_b"]),
        "duplicate": len(dups), "tab_near": len(near), "sheet_invalid": len(invalid)})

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


def _summary(book, source, info, result, sheets, counts):
    ws = book.create_sheet(_BAD_NAME.sub("", tr("sheet_summary")), 0)
    ws.sheet_properties.tabColor = "2F3B39"
    ws.sheet_view.rightToLeft = is_rtl()
    ws.sheet_view.showGridLines = False
    for letter, width in zip("ABC", (30, 14, 70)):
        ws.column_dimensions[letter].width = width

    s = result.summary()
    facts = [
        (tr("file"), source.name),
        (tr("run_date"), dt.datetime.now().strftime("%Y-%m-%d %H:%M")),
        (tr("column_a"), info.get("a", "")),
        (tr("column_b"), info.get("b", "")),
        (tr("data_cells_a"), s["data_cells_a"]),
        (tr("data_cells_b"), s["data_cells_b"]),
        (tr("empty_cells_a"), s["empty_cells_a"]),
        (tr("empty_cells_b"), s["empty_cells_b"]),
        (tr("invalid_cells_a"), s["invalid_cells_a"]),
        (tr("invalid_cells_b"), s["invalid_cells_b"]),
    ]
    for r, (label, value) in enumerate(facts, start=1):
        _put(ws, r, 1, label).font = Font(bold=True)
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=3)
        _put(ws, r, 2, value, left=True)
        ws.cell(r, 3).border = _LINE

    top = len(facts) + 2
    for c, header in enumerate((tr("sheet_col"), tr("count_col"), tr("note")), start=1):
        cell = _put(ws, top, c, header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = _HEAD
    ws.row_dimensions[top].height = 26

    fills = {"all": None, "common": FILLS["common"], "only_a": FILLS["only_a"],
             "only_b": FILLS["only_b"], "duplicate": FILLS["duplicate"],
             "tab_near": FILLS["near"], "sheet_invalid": None}
    desc = {"all": "desc_all", "common": "desc_common", "only_a": "desc_only_a",
            "only_b": "desc_only_b", "duplicate": "desc_duplicate",
            "tab_near": "desc_near", "sheet_invalid": "desc_invalid"}
    row = top + 1
    for key, sheet in sheets.items():
        link = _put(ws, row, 1, sheet.title, fills[key])
        link.font = Font(bold=True, color="0B5CAD", underline="single")
        ref = f"A{row}"
        link.hyperlink = Hyperlink(ref=ref, location=f"'{sheet.title}'!A1", display=sheet.title)
        _put(ws, row, 2, counts[key], fills[key]).font = Font(bold=True)
        _put(ws, row, 3, tr(desc[key]), fills[key], left=True)
        row += 1
