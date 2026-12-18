from openpyxl import Workbook, load_workbook

from core.comparator import Cell, compare
from core.matching import pair_rows, suggest
from core.normalizer import Options, normalize
from excel.reader import list_columns, read_column
from excel.writer import write_result
from localization.manager import tr


def cells(*values):
    return [Cell(i, v) for i, v in enumerate(values, start=2)]


def test_design_document_example():
    result = compare(cells(1001, 1002, 1003, 1004, 1005, 1005),
                     cells(1002, 1003, 1005, 1006, 1007, 1008))
    s = result.summary()
    assert [k[1] for k in result.common] == ["1002", "1003", "1005"]
    assert [k[1] for k in result.only_a] == ["1001", "1004"]
    assert [k[1] for k in result.only_b] == ["1006", "1007", "1008"]
    assert (s["matched_cells_a"], s["matched_cells_b"], s["duplicate_cells_a"]) == (4, 3, 2)


def test_persian_variants_match():
    assert normalize("علي كريمي") == normalize("علی کریمی")
    assert normalize("۱۴۰۵/۰۱/۰۲") == normalize("1405/01/02")
    assert normalize("می\u200cشود\u200f ") == normalize("میشود")


def test_numbers_and_text():
    assert normalize(1) == normalize(1.0)
    assert normalize(0.1 + 0.2) == normalize(0.3)
    assert normalize("1234") != normalize(1234)
    on = Options(match_text_numbers=True)
    assert normalize("1234", on) == normalize(1234)
    assert normalize("001234", on) != normalize(1234, on)


def test_file_round_trip(tmp_path):
    source = tmp_path / "in.xlsx"
    book = Workbook()
    ws = book.active
    ws.append(["a", "b"])
    ws.append([1234, "001234"])
    ws["A2"].number_format = "000000"
    ws.append(["=1+1", "x"])      # formula with no cached value
    ws.append(["#N/A", None])
    ws.append([None, "y"])
    ws["B6"] = "z"
    ws["B6"].data_type = "s"
    book.save(source)
    before = source.read_bytes()

    assert list_columns(source, ws.title, 1) == [("A", "a"), ("B", "b")]
    result = compare(read_column(source, ws.title, "A", 2),
                     read_column(source, ws.title, "B", 2))
    s = result.summary()
    assert s["unique_common"] == 1
    assert s["invalid_cells_a"] == 2

    out = write_result(result, tmp_path / "out", source, {})
    assert out.suffix == ".xlsx"
    assert source.read_bytes() == before
    assert load_workbook(out).sheetnames == [
        tr("sheet_summary"), tr("sheet_result"), tr("sheet_invalid")]


def test_input_text_never_becomes_formula(tmp_path):
    result = compare(cells('=HYPERLINK("x")'), cells("a"))
    out = write_result(result, tmp_path / "o.xlsx", tmp_path / "in.xlsx", {})
    assert load_workbook(out)[tr("sheet_result")]["B2"].data_type == "s"


def test_pairs_and_hints():
    result = compare(cells("AB-100", "00777", "x", "x", 55, "kittena"),
                     cells("ab100", "777", "x", "55", "kittenb"))
    pairs = pair_rows(result)
    common = [p for p in pairs if p.status == "common"]
    assert [(p.rows_a, p.rows_b) for p in common] == [([4, 5], [4])]
    reasons = {s.a.value_a: s.reason for s in suggest(result, pairs)}
    assert reasons == {"AB-100": "separators", "00777": "zeros",
                       "55": "type", "kittena": "typo"}


def test_digit_round_trip():
    from localization.manager import en, fa
    assert en(fa("، ".join(map(str, [3, 14, 1500])))) == "3، 14، 1500"


def test_name_hints_and_diacritics():
    assert normalize("محمّد رضایی") == normalize("محمد رضایی")
    a = cells("رضا محمدی", "سید محمد هاشمی", "سارا جعفری", "علی")
    b = cells("محمدی رضا", "محمد هاشمی", "سارا جعفربی", "علی رضا")
    result = compare(a, b)
    reasons = {s.a.value_a: s.reason for s in suggest(result, pair_rows(result))}
    assert reasons == {"رضا محمدی": "words", "سید محمد هاشمی": "partial",
                       "سارا جعفری": "typo"}


def test_codes_get_no_typo_hint():
    result = compare(cells("KP1234567"), cells("KP1234568"))
    assert suggest(result, pair_rows(result)) == []


def test_translations_are_complete():
    import json
    import pathlib
    import re
    folder = pathlib.Path(__file__).resolve().parent.parent / "localization"
    fa, en = (json.loads((folder / f"{c}.json").read_text(encoding="utf-8")) for c in ("fa", "en"))
    assert set(fa) == set(en)
    for key in fa:
        assert fa[key].strip() and en[key].strip(), key
        assert re.findall(r"\{\w+\}", fa[key]) == re.findall(r"\{\w+\}", en[key]), key


def test_language_switch():
    from localization import manager
    try:
        manager.set_language("en")
        assert manager.tr("run") == "Compare" and manager.fa(12) == "12" and manager.comma() == ", "
    finally:
        manager.set_language("fa")
    assert manager.fa(12) == "۱۲" and manager.is_rtl()
