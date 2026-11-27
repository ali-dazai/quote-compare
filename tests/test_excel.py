import io

from openpyxl import load_workbook

from qc.compare import compare
from qc.excel import build_workbook


def test_workbook_sheets_and_winners(rfq, truth):
    quotes = [truth[k] for k in "ABCD"]
    wb = load_workbook(io.BytesIO(build_workbook(rfq, quotes, compare(rfq, quotes), {})))
    assert wb.sheetnames == ["Comparison", "Suppliers", "Source text"]
    ws = wb["Comparison"]
    winner_col = 6 + 2 * len(quotes)
    assert [ws.cell(row=r, column=winner_col).value for r in range(5, 15)] == list("BBDDABDDCD")


def test_quote_text_never_becomes_a_formula(rfq, truth):
    q = dict(truth["A"]) | {"supplier": '=HYPERLINK("http://example.invalid","x")'}
    wb = load_workbook(io.BytesIO(build_workbook(rfq, [q], compare(rfq, [q]), {})))
    cell = wb["Suppliers"].cell(row=2, column=2)
    assert cell.data_type == "s"
    assert cell.value.startswith("=HYPERLINK")
