"""Write the comparison to a formatted Excel workbook with three sheets: Comparison, Suppliers, Source text."""

import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from qc.compare import flag_text
from qc.extract import HEADER_FIELDS, LINE_FIELDS
from qc.normalise import CIF_CUSTOMS_DUTY, USD_TO_AED, VAT_RATE
from qc.verify import summary

BOLD = Font(bold=True)
WHITE_BOLD = Font(bold=True, color="FFFFFF")
RED = Font(color="C00000")
RED_BOLD = Font(color="C00000", bold=True)
GREY = Font(color="999999", strike=True)
HEAD_FILL = PatternFill("solid", fgColor="1F3864")
WIN_FILL = PatternFill("solid", fgColor="C6EFCE")
FLAG_FILL = PatternFill("solid", fgColor="FDE9E7")
THIN = Border(bottom=Side(style="thin", color="DDDDDD"))
CENTER = Alignment(horizontal="center")
MONEY = "#,##0.00"

STATUS_TEXT = {
    "verified": "found in document",
    "not_found": "not found in document text - check by eye",
    "value_mismatch": "value not in its source text - check",
    "no_source": "no source text given",
}


def build_workbook(rfq: dict, quotes: list[dict], result: dict, checked: dict) -> bytes:
    """quotes: plain quote dicts; result: compare() output; checked: {quote id: verify() output}."""
    wb = Workbook()
    comparison_sheet(wb.active, rfq, quotes, result)
    supplier_sheet(wb.create_sheet("Suppliers"), quotes, result, checked)
    source_sheet(wb.create_sheet("Source text"), quotes, checked)
    for ws in wb.worksheets:  # print landscape, one page wide
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def put(ws, row: int, col: int, value, font: Font | None = None, fill: PatternFill | None = None,
        fmt: str | None = None):
    """Write one cell. Text that starts with "=" is stored as text: quote content must never become a formula."""
    cell = ws.cell(row=row, column=col, value=value)
    if isinstance(value, str) and value.startswith("="):
        cell.data_type = "s"
    if font:
        cell.font = font
    if fill:
        cell.fill = fill
    if fmt:
        cell.number_format = fmt
    return cell


def header_row(ws, row: int, values: list[str], height: int) -> None:
    for col, v in enumerate(values, 1):
        c = put(ws, row, col, v, WHITE_BOLD, HEAD_FILL)
        c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
    ws.row_dimensions[row].height = height


def widths(ws, sizes: list[int]) -> None:
    for i, w in enumerate(sizes, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def comparison_sheet(ws, rfq: dict, quotes: list[dict], result: dict) -> None:
    ws.title = "Comparison"
    ids = [q["id"] for q in quotes]
    winner_col = 6 + 2 * len(ids)  # after Line..Unit and a price + landed column per supplier
    put(ws, 1, 1, f"Quote comparison - {rfq['rfq_ref']}", Font(bold=True, size=14))
    note = put(ws, 2, 1, f"Prices in AED per RFQ unit, excluding VAT ({VAT_RATE:.0%}), after discount. "
                         f"USD at {USD_TO_AED}. Landed = CIF price + {CIF_CUSTOMS_DUTY:.0%} customs duty. "
                         "Winner = cheapest compliant landed price (green). "
                         "Struck-through grey = grade does not meet the RFQ.")
    note.alignment = Alignment(wrap_text=True)
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=winner_col + 2)
    ws.row_dimensions[2].height = 30

    cols = ["Line", "Description", "Grade", "Qty", "Unit"]
    for sid in ids:
        cols += [f"{sid} price", f"{sid} landed"]
    header_row(ws, 4, cols + ["Winner", "Winner value (AED)", "Cheapest if checks ignored"], 42)

    row, total = 5, 0.0
    for ln in result["lines"]:
        for col, v in enumerate([ln["rfq_line"], ln["description"], ln["required_grade"], ln["quantity"],
                                 ln["unit"]], 1):
            put(ws, row, col, v)
        for i, sid in enumerate(ids):
            price_col, landed_col = 6 + 2 * i, 7 + 2 * i
            offer = ln["offers"].get(sid)
            if offer is None:
                put(ws, row, price_col, "not quoted", RED)
                continue
            p = put(ws, row, price_col, offer["aed_per_unit"], fmt=MONEY)
            lc = put(ws, row, landed_col, offer["landed_aed_per_unit"], fmt=MONEY)
            if not offer["compliant"]:
                p.font = lc.font = GREY
            if sid == ln["cheapest_compliant"]:
                p.fill = lc.fill = WIN_FILL
                lc.font = BOLD
        win = ln["cheapest_compliant"]
        value = round(ln["offers"][win]["landed_aed_per_unit"] * ln["quantity"], 2) if win else None
        total += value or 0
        put(ws, row, winner_col, win, BOLD).alignment = CENTER
        put(ws, row, winner_col + 1, value, fmt=MONEY)
        naive = ln["cheapest_ignoring_grade_and_duty"]
        put(ws, row, winner_col + 2, naive, RED if naive != win else None).alignment = CENTER
        for c in range(1, winner_col + 3):
            ws.cell(row=row, column=c).border = THIN
        row += 1
    put(ws, row, winner_col, "Total", BOLD)
    put(ws, row, winner_col + 1, round(total, 2), BOLD, fmt=MONEY)

    row += 2
    put(ws, row, 1, "Flags", Font(bold=True, size=12))
    names = {q["id"]: q.get("supplier") or q["id"] for q in quotes}
    for f in result["flags"]:
        row += 1
        put(ws, row, 1, f["supplier"], RED_BOLD)
        put(ws, row, 2, f"{names[f['supplier']]}: {flag_text(f)}", RED)
    widths(ws, [6, 52, 10, 8, 6] + [11] * (2 * len(ids)) + [9, 18, 16])
    ws.freeze_panes = "C5"


def supplier_sheet(ws, quotes: list[dict], result: dict, checked: dict) -> None:
    header_row(ws, 1, ["ID", "Supplier", "Quote ref", "Date", "Currency", "VAT", "Discount %", "Valid (days)",
                       "Price basis", "Delivery", "Payment", "Lines quoted", "Lines won", "Value won (AED, landed)",
                       "Flags", "Values verified", "Values to check by eye"], 32)
    for r, q in enumerate(quotes, 2):
        won = [ln for ln in result["lines"] if ln["cheapest_compliant"] == q["id"]]
        value = sum(ln["offers"][q["id"]]["landed_aed_per_unit"] * ln["quantity"] for ln in won)
        n_flags = sum(f["supplier"] == q["id"] for f in result["flags"])
        statuses = summary(checked[q["id"]]) if q["id"] in checked else {}
        to_check = sum(v for k, v in statuses.items() if k != "verified")
        values = [q["id"], q.get("supplier"), q.get("quote_ref"), q.get("quote_date"), q.get("currency"),
                  q.get("vat_treatment"), q.get("discount_pct"), q.get("validity_days"), q.get("incoterm"),
                  q.get("delivery"), q.get("payment_terms"), len(q["lines"]), len(won), round(value, 2),
                  n_flags, statuses.get("verified", 0), to_check]
        for c, v in enumerate(values, 1):
            put(ws, r, c, v)
        ws.cell(row=r, column=14).number_format = MONEY
        if n_flags:
            ws.cell(row=r, column=15).font = RED_BOLD
        if to_check:
            ws.cell(row=r, column=17).font = RED_BOLD
    widths(ws, [4, 34, 18, 11, 9, 14, 10, 10, 26, 30, 30, 8, 8, 16, 7, 9, 10])


def source_sheet(ws, quotes: list[dict], checked: dict) -> None:
    header_row(ws, 1, ["Supplier", "Line", "Field", "Value", "Source text (copied from the quote)", "Check"], 20)
    r = 2
    for q in quotes:
        chk = checked.get(q["id"])
        if not chk:
            continue
        rows = [(None, k, chk[k]) for k in HEADER_FIELDS]
        rows += [(ln["rfq_line"]["value"], k, ln[k]) for ln in chk["lines"] for k in LINE_FIELDS if k != "rfq_line"]
        for line, field, item in rows:
            if item["value"] in (None, "-", 0) and not item["source_text"]:
                continue  # not stated in the quote
            value = item["value"] if isinstance(item["value"], (int, float)) else str(item["value"])
            bad = item["status"] != "verified"
            for c, v in enumerate([q["id"], line, field, value, item["source_text"], STATUS_TEXT[item["status"]]], 1):
                put(ws, r, c, v, RED if bad else None, FLAG_FILL if bad else None)
            ws.cell(row=r, column=2).alignment = CENTER
            ws.cell(row=r, column=4).alignment = Alignment(horizontal="left")
            r += 1
    widths(ws, [9, 6, 20, 30, 60, 38])
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:F{r - 1}"
