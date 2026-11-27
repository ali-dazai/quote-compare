"""Generate the sample request for quotation (RFQ), five fictional supplier quotes and their answer keys.

Every company, reference and price here is made up. Each document carries a "SAMPLE DOCUMENT - FICTIONAL
COMPANY" footer.

Run:  python scripts/make_samples.py
Needs Chrome or Chromium to print HTML to PDF and to screenshot the "scanned" quote. Set CHROME to its path if
it is not on PATH. Under WSL, the Windows Chrome install is used when no Linux browser is found.

Outputs (all under data/):
  rfq/RFQ-PR3-118.pdf                 the buyer's request
  quotes/A..D_*.pdf                   four supplier quotes in four layouts (D looks scanned)
  holdout/E_meridian_email.txt        a fifth quote as a plain email; never tune on it, only test
  truth/<id>.json                     what a perfect extractor returns for each quote
  truth/expected_comparison.json      normalised prices, cheapest compliant supplier per line, expected flags
"""

from __future__ import annotations

import contextlib
import json
import os
import random
import shutil
import subprocess
import tempfile
import time
from pathlib import Path, PureWindowsPath

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
WSL_WINDOWS_CHROME = "/mnt/c/Program Files/Google/Chrome/Application/chrome.exe"
CHROME = os.environ.get("CHROME") or shutil.which("google-chrome") or shutil.which("chromium") or WSL_WINDOWS_CHROME
WINDOWS_CHROME = CHROME.endswith(".exe")  # a Windows browser run from WSL needs Windows paths

USD_TO_AED = 3.6725  # UAE dirham peg
VAT = 0.05
MIN_VALIDITY_DAYS = 14
CIF_CUSTOMS_DUTY = 0.05  # UAE customs duty on CIF value; import VAT is recoverable, so left out
FOOTER = "SAMPLE DOCUMENT - FICTIONAL COMPANY. Names, references and prices are invented for a software demo."

# RFQ line, description, required grade, standard, quantity, unit
RFQ_REF = "RFQ-PR3-118"
RFQ_DATE = "2026-11-16"
ITEMS = [
    (1, "Steel plate 10 mm, 2500 x 6000 mm", "S355JR", "EN 10025-2", 12, "MT"),
    (2, "Steel plate 20 mm, 2500 x 6000 mm", "S355JR", "EN 10025-2", 8, "MT"),
    (3, "IPE 300 beam, 12 m lengths", "S275JR", "EN 10025-2", 15, "MT"),
    (4, "HEA 200 column, 12 m lengths", "S355JR", "EN 10025-2", 10, "MT"),
    (5, "RHS 150 x 100 x 6 mm, 12 m lengths", "S355J2H", "EN 10219", 4, "MT"),
    (6, "Equal angle L 75 x 75 x 8 mm, 6 m lengths", "S275JR", "EN 10025-2", 3, "MT"),
    (7, "Hex bolt M20 x 80, grade 8.8, HDG, with nut and 2 washers", "8.8", "ISO 4014", 2000, "pcs"),
    (8, "Hex bolt M16 x 60, grade 8.8, HDG, with nut and 2 washers", "8.8", "ISO 4014", 1500, "pcs"),
    (9, "Zinc-rich epoxy primer, 75 micron DFT", "-", "-", 400, "L"),
    (10, "Polyurethane topcoat, RAL 7035", "-", "-", 300, "L"),
]
ITEM = {i[0]: i for i in ITEMS}


def money(x: float, dp: int = 2) -> str:
    return f"{x:,.{dp}f}"


def r2(x: float) -> float:
    return round(x + 1e-9, 2)


# ---------------------------------------------------------------------------------------------------------
# Supplier quotes. Each line: rfq_line, description as the supplier writes it, grade offered, quantity, unit,
# unit price as printed, line total as printed. Prices are in the quote's currency and VAT treatment.
# per_rfq_unit converts one quoted unit into RFQ units (e.g. kg -> MT is 0.001, box of 50 -> 50 pcs).
# ---------------------------------------------------------------------------------------------------------


def line(rfq, desc, grade, qty, unit, price, per_rfq_unit, printed_total=None, lead=None):
    total = r2(qty * price)
    return {
        "rfq_line": rfq,
        "description": desc,
        "grade": grade,
        "quantity": qty,
        "unit": unit,
        "unit_price": price,
        "line_total_printed": printed_total if printed_total is not None else total,
        "line_total_correct": total,
        "per_rfq_unit": per_rfq_unit,
        "lead_time": lead,
    }


def quote_a():
    p = [3150, 3200, 3050, 3300, 3780, 3100, 3.20, 2.10, 27.50, 34.00]
    lines = [line(i[0], i[1], i[2], i[4], i[5], p[n], 1) for n, i in enumerate(ITEMS)]
    return {
        "id": "A",
        "supplier": "Northwind Steel Trading LLC",
        "file": "quotes/A_northwind.pdf",
        "quote_ref": "NST/Q/26/4471",
        "quote_date": "2026-11-18",
        "currency": "AED",
        "vat_treatment": "excluded",
        "discount_pct": 0,
        "validity_days": 30,
        "delivery": "2 weeks from PO",
        "payment_terms": "60 days PDC",
        "incoterm": "Delivered to site, Jebel Ali",
        "notes": [],
        "lines": lines,
    }


def quote_b():
    # Steel per kg, every price VAT-inclusive, topcoat not quoted, line 4 total printed with digits swapped.
    rows = [
        (1, "MS Plate S355JR 10mm 2500x6000", "S355JR", 12000, "kg", 3.234, 0.001),
        (2, "MS Plate S355JR 20mm 2500x6000", "S355JR", 8000, "kg", 3.297, 0.001),
        (3, "IPE 300 S275JR x 12M", "S275JR", 15000, "kg", 3.213, 0.001),
        (4, "HEA 200 S355JR x 12M", "S355JR", 10000, "kg", 3.455, 0.001),
        (5, "RHS 150x100x6 S355J2H x 12M", "S355J2H", 4000, "kg", 4.043, 0.001),
        (6, "Angle 75x75x8 S275JR x 6M", "S275JR", 3000, "kg", 3.192, 0.001),
        (7, "HDG Bolt M20x80 8.8 c/w nut + 2 washers", "8.8", 2000, "pcs", 3.465, 1),
        (8, "HDG Bolt M16x60 8.8 c/w nut + 2 washers", "8.8", 1500, "pcs", 2.205, 1),
        (9, "Zinc rich epoxy primer", "-", 400, "ltr", 30.45, 1),
    ]
    lines = []
    for r in rows:
        ln = line(*r)
        if r[0] == 4:
            ln["line_total_printed"] = 35450.00  # correct is 34,550.00
        lines.append(ln)
    return {
        "id": "B",
        "supplier": "Sandstone Metal Supplies LLC",
        "file": "quotes/B_sandstone.pdf",
        "quote_ref": "SMS-2611-093",
        "quote_date": "2026-11-19",
        "currency": "AED",
        "vat_treatment": "included",
        "discount_pct": 0,
        "validity_days": 14,
        "delivery": "3 weeks",
        "payment_terms": "30 days from invoice",
        "incoterm": "Ex-warehouse Al Quoz",
        "notes": ["All prices inclusive of 5% VAT.", "Item 10 (topcoat) not in our range."],
        "lines": lines,
    }


def quote_c():
    # Foreign supplier, USD per tonne, no UAE VAT, offers S235JR instead of S275JR on line 3.
    rows = [
        (1, "HR plate S355JR, 10 x 2500 x 6000", "S355JR", 12, "t", 830.00, 1),
        (2, "HR plate S355JR, 20 x 2500 x 6000", "S355JR", 8, "t", 845.00, 1),
        (3, "IPE 300, 12 m", "S235JR", 15, "t", 800.00, 1),
        (4, "HEA 200, 12 m", "S355JR", 10, "t", 880.00, 1),
        (5, "RHS 150x100x6, 12 m", "S355J2H", 4, "t", 1020.00, 1),
        (6, "Angle 75x75x8, 6 m", "S275JR", 3, "t", 815.00, 1),
        (7, "Bolt M20x80 gr 8.8 HDG + nut + 2 washers", "8.8", 2000, "pcs", 0.86, 1),
        (8, "Bolt M16x60 gr 8.8 HDG + nut + 2 washers", "8.8", 1500, "pcs", 0.55, 1),
        (9, "Epoxy zinc-rich primer", "-", 400, "L", 7.00, 1),
        (10, "PU topcoat RAL 7035", "-", 300, "L", 9.00, 1),
    ]
    return {
        "id": "C",
        "supplier": "Delmar Steel Exports Pvt Ltd",
        "file": "quotes/C_delmar.pdf",
        "quote_ref": "DSE/EXP/2026/0815",
        "quote_date": "2026-11-17",
        "currency": "USD",
        "vat_treatment": "not_applicable",
        "discount_pct": 0,
        "validity_days": 10,
        "delivery": "6-8 weeks from advance payment",
        "payment_terms": "30% advance, 70% against bill of lading",
        "incoterm": "CIF Jebel Ali",
        "notes": [
            "Item 3 offered in S235JR (equivalent available on request).",
            "Customs duty and import VAT for buyer's account.",
        ],
        "lines": [line(*r) for r in rows],
    }


def quote_d():
    # Scanned letter. AED excl VAT, bolts per box of 50, paint per 20 L drum, 3% discount, item 5 longer lead.
    rows = [
        (1, "Plate 10mm S355JR (2500x6000)", "S355JR", 12, "MT", 3200.00, 1),
        (2, "Plate 20mm S355JR (2500x6000)", "S355JR", 8, "MT", 3260.00, 1),
        (3, "IPE 300 S275JR 12m", "S275JR", 15, "MT", 3080.00, 1),
        (4, "HEA 200 S355JR 12m", "S355JR", 10, "MT", 3350.00, 1),
        (5, "RHS 150x100x6 S355J2H 12m", "S355J2H", 4, "MT", 3950.00, 1, None, "6 weeks"),
        (6, "Angle 75x75x8 S275JR 6m", "S275JR", 3, "MT", 3150.00, 1),
        (7, "Bolt set M20x80 8.8 HDG (box of 50)", "8.8", 40, "box", 160.00, 50),
        (8, "Bolt set M16x60 8.8 HDG (box of 50)", "8.8", 30, "box", 105.00, 50),
        (9, "Zinc rich epoxy primer (20 L drum)", "-", 20, "drum", 560.00, 20),
        (10, "PU topcoat RAL 7035 (20 L drum)", "-", 15, "drum", 700.00, 20),
    ]
    return {
        "id": "D",
        "supplier": "Falcon Ridge Industrial Supplies LLC",
        "file": "quotes/D_falconridge_scanned.pdf",
        "quote_ref": "FR/2026/1187",
        "quote_date": "2026-11-20",
        "currency": "AED",
        "vat_treatment": "excluded",
        "discount_pct": 3,
        "validity_days": 21,
        "delivery": "Ex-stock, 1 week (item 5: 6 weeks)",
        "payment_terms": "45 days",
        "incoterm": "Delivered to site, Jebel Ali",
        "notes": ["Special discount 3% on subtotal."],
        "lines": [line(*r) for r in rows],
    }


def quote_e():
    # Hold-out: plain email, steel only.
    p = [3120, 3180, 3020, 3280, 3880, 3080]
    lines = [line(i[0], i[1], i[2], i[4], "MT", p[n], 1) for n, i in enumerate(ITEMS[:6])]
    for ln in lines:
        ln["line_total_printed"] = None  # the email gives unit rates only, no line totals
    return {
        "id": "E",
        "supplier": "Meridian Steel & Coatings Trading LLC",
        "file": "holdout/E_meridian_email.txt",
        "quote_ref": "MSC-Q-7719",
        "quote_date": "2026-11-21",
        "currency": "AED",
        "vat_treatment": "excluded",
        "discount_pct": 0,
        "validity_days": 7,
        "delivery": "4 weeks",
        "payment_terms": "45 days",
        "incoterm": "Delivered to site, Jebel Ali",
        "notes": ["Bolts and paint not in our scope."],
        "lines": lines,
    }


QUOTES = [quote_a(), quote_b(), quote_c(), quote_d(), quote_e()]


def totals(q):
    sub = r2(sum(ln["line_total_printed"] or ln["line_total_correct"] for ln in q["lines"]))
    disc = r2(sub * q["discount_pct"] / 100)
    net = r2(sub - disc)
    vat = r2(net * VAT) if q["vat_treatment"] == "excluded" else 0.0
    return sub, disc, net, vat, r2(net + vat)


# ---------------------------------------------------------------------------------------------------------
# HTML layouts
# ---------------------------------------------------------------------------------------------------------

BASE_CSS = """
@page { size: A4; margin: 14mm; }
body { font-family: Arial, Helvetica, sans-serif; font-size: 9.5pt; color: #111; margin: 0; }
table { border-collapse: collapse; width: 100%; }
td, th { padding: 4px 6px; vertical-align: top; }
.num { text-align: right; white-space: nowrap; }
.foot { margin-top: 18px; font-size: 7.5pt; color: #777; border-top: 1px solid #ccc; padding-top: 4px; }
"""


def html_doc(body: str, css: str) -> str:
    return f"<!doctype html><html><head><meta charset='utf-8'><style>{BASE_CSS}{css}</style></head><body>{body}<div class='foot'>{FOOTER}</div></body></html>"


def rfq_html():
    rows = "".join(
        f"<tr><td>{i[0]}</td><td>{i[1]}</td><td>{i[2]}</td><td>{i[3]}</td><td class='num'>{i[4]:,}</td><td>{i[5]}</td></tr>"
        for i in ITEMS
    )
    body = f"""
    <h2>Request for Quotation {RFQ_REF}</h2>
    <p><b>Buyer:</b> Procurement Department, Pipe Rack PR-3 fabrication package (sample)<br>
    <b>Date:</b> {RFQ_DATE} &nbsp; <b>Closing:</b> 2026-11-23<br>
    <b>Delivery:</b> to fabrication yard, Jebel Ali. Quote prices excluding VAT, in AED, per the units below.
    State validity, delivery time and payment terms. Mill test certificates EN 10204 3.1 required for all steel.</p>
    <table border="1"><tr><th>Line</th><th>Description</th><th>Grade</th><th>Standard</th><th>Qty</th><th>Unit</th></tr>{rows}</table>
    """
    return html_doc(body, "th { background: #e8e8e8; text-align: left; } h2 { margin: 0 0 8px; }")


def quote_a_html(q):
    rows = "".join(
        f"<tr><td>{ln['rfq_line']}</td><td>{ln['description']}<br><small>Grade {ln['grade']}</small></td>"
        f"<td class='num'>{ln['quantity']:,}</td><td>{ln['unit']}</td><td class='num'>{money(ln['unit_price'])}</td>"
        f"<td class='num'>{money(ln['line_total_printed'])}</td></tr>"
        for ln in q["lines"]
    )
    sub, _, _, vat, tot = totals(q)
    body = f"""
    <div class='hdr'><div class='logo'>NORTHWIND<span>STEEL TRADING LLC</span></div>
    <div class='addr'>Jebel Ali Industrial Area 1, Dubai, UAE<br>TRN 100000000000003 (sample)</div></div>
    <h1>QUOTATION</h1>
    <table class='meta'><tr><td><b>Quotation No.</b> {q['quote_ref']}</td><td><b>Date</b> 18 Nov 2026</td></tr>
    <tr><td><b>Your Ref.</b> {RFQ_REF}</td><td><b>Currency</b> AED (prices exclude VAT)</td></tr></table>
    <table class='items'><tr><th>#</th><th>Description</th><th>Qty</th><th>Unit</th><th>Unit Price</th><th>Amount</th></tr>{rows}
    <tr class='t'><td colspan='5' class='num'>Subtotal</td><td class='num'>{money(sub)}</td></tr>
    <tr class='t'><td colspan='5' class='num'>VAT 5%</td><td class='num'>{money(vat)}</td></tr>
    <tr class='t'><td colspan='5' class='num'><b>Total AED</b></td><td class='num'><b>{money(tot)}</b></td></tr></table>
    <h3>Terms</h3><ul><li>Validity: 30 days from quotation date</li><li>Delivery: 2 weeks from PO, delivered to site, Jebel Ali</li>
    <li>Payment: 60 days PDC</li><li>Mill test certificates EN 10204 3.1 included</li></ul>
    <p>Regards,<br>Sales Desk, Northwind Steel Trading LLC</p>"""
    css = """.hdr{display:flex;justify-content:space-between;border-bottom:3px solid #0b4f8a;padding-bottom:6px}
    .logo{font-size:20pt;font-weight:bold;color:#0b4f8a}.logo span{display:block;font-size:8pt;letter-spacing:2px}
    .addr{text-align:right;font-size:8pt}h1{font-size:14pt;color:#0b4f8a}.meta td{padding:2px 0}
    .items{margin-top:10px}.items th{background:#0b4f8a;color:#fff;text-align:left}.items td{border-bottom:1px solid #ddd}
    .t td{border:none}"""
    return html_doc(body, css)


def quote_b_html(q):
    rows = "".join(
        f"<tr><td>{n + 1}</td><td>{ln['description']}</td><td class='num'>{ln['quantity']:,}</td><td>{ln['unit']}</td>"
        f"<td class='num'>{ln['unit_price']:.3f}</td><td class='num'>{money(ln['line_total_printed'])}</td></tr>"
        for n, ln in enumerate(q["lines"])
    )
    _, _, _, _, tot = totals(q)
    body = f"""
    <table class='top'><tr><td><b style='font-size:15pt'>Sandstone Metal Supplies L.L.C</b><br>Warehouse 14, Al Quoz 3, Dubai</td>
    <td class='num'>Ref: {q['quote_ref']}<br>Date: 19/11/2026<br>Attn: Procurement, {RFQ_REF}</td></tr></table>
    <p>Dear Sir,<br>With reference to your enquiry, we are pleased to quote as follows. <b>All prices inclusive of 5% VAT.</b></p>
    <table class='g'><tr><th>S.No</th><th>Item</th><th>Qty</th><th>UOM</th><th>Rate (AED)</th><th>Total (AED)</th></tr>{rows}
    <tr><td colspan='5' class='num'><b>Grand Total (incl. VAT)</b></td><td class='num'><b>{money(tot)}</b></td></tr></table>
    <p><b>Note:</b> Item 10 (topcoat) not in our range.</p>
    <p><b>Terms &amp; Conditions</b><br>Validity: 14 days<br>Delivery: 3 weeks, ex-warehouse Al Quoz<br>Payment: 30 days from invoice</p>
    <p>Thanks &amp; regards,<br>Sales Coordinator</p>"""
    css = ".top td{padding:0}.g{margin-top:6px}.g th,.g td{border:1px solid #444}.g th{background:#f3e3c3}"
    return html_doc(body, css)


def quote_c_html(q):
    rows = "".join(
        f"<tr><td>{ln['rfq_line']}</td><td>{ln['description']}</td><td>{ln['grade']}</td><td class='num'>{ln['quantity']:,}</td>"
        f"<td>{ln['unit']}</td><td class='num'>{money(ln['unit_price'])}</td><td class='num'>{money(ln['line_total_printed'])}</td></tr>"
        for ln in q["lines"]
    )
    _, _, _, _, tot = totals(q)
    body = f"""
    <div class='band'>DELMAR STEEL EXPORTS PVT LTD &middot; Export Division</div>
    <h2>PROFORMA OFFER {q['quote_ref']}</h2>
    <p>Date: November 17, 2026 &nbsp;|&nbsp; Against enquiry {RFQ_REF} &nbsp;|&nbsp; Price basis: <b>CIF Jebel Ali</b> &nbsp;|&nbsp; Currency: <b>USD</b></p>
    <table class='o'><tr><th>Line</th><th>Product</th><th>Grade</th><th>Qty</th><th>Unit</th><th>Price USD</th><th>Value USD</th></tr>{rows}
    <tr><td colspan='6' class='num'><b>Total CIF value USD</b></td><td class='num'><b>{money(tot)}</b></td></tr></table>
    <ol class='terms'><li>Offer valid for 10 days.</li><li>Shipment: 6-8 weeks from receipt of advance payment.</li>
    <li>Payment: 30% advance by TT, 70% against copy of bill of lading.</li>
    <li>Item 3 offered in S235JR (equivalent available on request).</li>
    <li>Customs duty and import VAT for buyer's account.</li><li>Mill test certificates EN 10204 3.1 will be provided.</li></ol>"""
    css = """.band{background:#2b2b2b;color:#f0c040;padding:6px 10px;font-weight:bold;letter-spacing:1px}
    h2{font-size:12pt}.o th{border-bottom:2px solid #2b2b2b;text-align:left}.o td{border-bottom:1px dotted #999}
    body{font-family:Georgia,serif}"""
    return html_doc(body, css)


def quote_d_html(q):
    rows = "".join(
        f"<tr><td>{ln['rfq_line']}</td><td>{ln['description']}</td><td class='num'>{ln['quantity']}</td><td>{ln['unit']}</td>"
        f"<td class='num'>{money(ln['unit_price'])}</td><td class='num'>{money(ln['line_total_printed'])}</td></tr>"
        for ln in q["lines"]
    )
    sub, disc, net, vat, tot = totals(q)
    body = f"""
    <div style='text-align:center'><b style='font-size:16pt'>FALCON RIDGE INDUSTRIAL SUPPLIES L.L.C.</b><br>
    P.O. Box 00000, Ras Al Khor Industrial 2, Dubai - U.A.E.</div><hr>
    <p>Our Ref: {q['quote_ref']} &nbsp;&nbsp;&nbsp;&nbsp; Date: 20.11.2026<br>To: The Procurement Manager &nbsp;&nbsp; Your Ref: {RFQ_REF}</p>
    <p><u>Sub: Quotation for structural steel, bolts and paint</u></p>
    <p>Dear Sir, we thank you for your enquiry and offer the following, prices in UAE Dirhams excluding VAT:</p>
    <table border='1'><tr><th>Item</th><th>Description</th><th>Qty</th><th>Unit</th><th>Unit Rate</th><th>Amount</th></tr>{rows}
    <tr><td colspan='5' class='num'>Subtotal</td><td class='num'>{money(sub)}</td></tr>
    <tr><td colspan='5' class='num'>Less special discount 3%</td><td class='num'>({money(disc)})</td></tr>
    <tr><td colspan='5' class='num'>Net</td><td class='num'>{money(net)}</td></tr>
    <tr><td colspan='5' class='num'>VAT 5%</td><td class='num'>{money(vat)}</td></tr>
    <tr><td colspan='5' class='num'><b>Grand Total AED</b></td><td class='num'><b>{money(tot)}</b></td></tr></table>
    <p>Delivery: ex-stock, within 1 week, except item 5 (RHS) 6 weeks. Delivered to site, Jebel Ali.<br>
    Payment: 45 days. Validity: 21 days. Mill certificates 3.1 supplied with material.</p>
    <p>Yours faithfully,<br><br>for Falcon Ridge Industrial Supplies L.L.C.</p>"""
    css = "body{font-family:'Times New Roman',serif;font-size:11pt} th,td{border:1px solid #000}"
    return html_doc(body, css)


def quote_e_text(q):
    ln = {x["rfq_line"]: x for x in q["lines"]}
    return f"""From: sales@meridian-steel.example
To: procurement@buyer.example
Date: Sat, 21 Nov 2026 10:42 +0400
Subject: RE: {RFQ_REF} structural steel - our quote {q['quote_ref']}

Dear Procurement team,

Thanks for the enquiry. Please find our best rates below, AED per MT, excluding VAT:

- 10mm S355JR plate (12 MT): {money(ln[1]['unit_price'])}
- 20mm S355JR plate (8 MT): {money(ln[2]['unit_price'])}
- IPE300 S275JR (15 MT): {money(ln[3]['unit_price'])}
- HEA200 S355JR (10 MT): {money(ln[4]['unit_price'])}
- RHS 150x100x6 S355J2H (4 MT): {money(ln[5]['unit_price'])}
- L75x75x8 S275JR (3 MT): {money(ln[6]['unit_price'])}

Bolts and paint not in our scope, sorry.

Delivery 4 weeks to your yard in Jebel Ali. Payment 45 days. Offer valid 7 days as mill prices are moving.
MTCs 3.1 with every delivery.

Best regards,
Sales, Meridian Steel & Coatings Trading LLC
({FOOTER})
"""


# ---------------------------------------------------------------------------------------------------------
# Rendering with headless Chrome
# ---------------------------------------------------------------------------------------------------------


def work_dir() -> Path:
    """A scratch folder the browser can read and write. Windows Chrome needs one on the Windows side."""
    if not WINDOWS_CHROME:
        return Path(tempfile.mkdtemp(prefix="qc-samples-"))
    win_temp = subprocess.run(["cmd.exe", "/c", "echo %TEMP%"], capture_output=True, text=True, cwd="/mnt/c")
    folder = Path(native_to_wsl(win_temp.stdout.strip())) / "qc-samples"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def native_to_wsl(path: str) -> str:
    return subprocess.run(["wslpath", "-u", path], capture_output=True, text=True, check=True).stdout.strip()


def browser_path(path: Path) -> str:
    if not WINDOWS_CHROME:
        return str(path)
    return subprocess.run(["wslpath", "-w", str(path)], capture_output=True, text=True, check=True).stdout.strip()


def file_url(path: Path) -> str:
    return PureWindowsPath(browser_path(path)).as_uri() if WINDOWS_CHROME else path.as_uri()


def chrome(args: list[str], work: Path, tag: str) -> None:
    profile = browser_path(work / f"profile-{tag}-{int(time.time())}")
    cmd = [CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={profile}", *args]
    # Chrome sometimes keeps running after writing its output, so a timeout is fine; the caller checks the file
    with contextlib.suppress(subprocess.TimeoutExpired):
        subprocess.run(cmd, capture_output=True, timeout=90)


def render_pdf(html: str, name: str, out: Path, work: Path) -> None:
    page, pdf = work / f"{name}.html", work / f"{name}.pdf"
    page.write_text(html, encoding="utf-8")
    chrome(["--no-pdf-header-footer", f"--print-to-pdf={browser_path(pdf)}", file_url(page)], work, name)
    assert pdf.exists() and pdf.stat().st_size > 1000, f"render failed: {name}"
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(pdf, out)


def render_scanned(html: str, name: str, out: Path, work: Path) -> None:
    """Screenshot the page, then tilt, speckle and blur it so it looks like a photocopied scan."""
    from PIL import Image, ImageFilter

    page, png = work / f"{name}.html", work / f"{name}.png"
    page.write_text(html, encoding="utf-8")
    chrome(["--window-size=820,1160", "--force-device-scale-factor=1.6", f"--screenshot={browser_path(png)}",
            file_url(page)], work, name)
    assert png.exists(), f"screenshot failed: {name}"
    img = Image.open(png).convert("L")
    img = img.rotate(0.9, resample=Image.BICUBIC, expand=True, fillcolor=255)
    rnd = random.Random(7)
    px = img.load()
    w, h = img.size
    for _ in range(w * h // 60):
        x, y = rnd.randrange(w), rnd.randrange(h)
        px[x, y] = rnd.choice((90, 140, 200))
    img = img.filter(ImageFilter.GaussianBlur(0.6)).point(lambda v: 235 if v > 235 else v)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "PDF", resolution=150)


# ---------------------------------------------------------------------------------------------------------
# Answer keys
# ---------------------------------------------------------------------------------------------------------


def aed_per_rfq_unit(q, ln) -> float:
    price = ln["unit_price"]
    if q["currency"] == "USD":
        price *= USD_TO_AED
    if q["vat_treatment"] == "included":
        price /= 1 + VAT
    price /= ln["per_rfq_unit"]
    price *= 1 - q["discount_pct"] / 100
    return r2(price)


def expected_comparison():
    out = {"rfq_ref": RFQ_REF, "rules": {
        "usd_to_aed": USD_TO_AED, "vat_rate": VAT, "min_validity_days": MIN_VALIDITY_DAYS,
        "normalised_price": "AED per RFQ unit, excluding VAT, after any quote-level discount, rounded to 2 dp",
        "compliant": "offered grade equals the RFQ grade (or RFQ grade is '-')",
        "landed_price": f"CIF quotes get {CIF_CUSTOMS_DUTY:.0%} customs duty added; the winner is the cheapest compliant landed price",
    }, "lines": [], "flags": []}
    for item in ITEMS:
        n = item[0]
        offers = {}
        for q in QUOTES:
            ln = next((x for x in q["lines"] if x["rfq_line"] == n), None)
            if ln is None:
                continue
            ok = item[2] == "-" or ln["grade"] == item[2]
            quoted = aed_per_rfq_unit(q, ln)
            landed = r2(quoted * (1 + CIF_CUSTOMS_DUTY)) if "CIF" in q["incoterm"] else quoted
            offers[q["id"]] = {"aed_per_unit": quoted, "landed_aed_per_unit": landed, "compliant": ok}
        valid = {k: v for k, v in offers.items() if v["compliant"]}
        best = min(valid, key=lambda k: valid[k]["landed_aed_per_unit"]) if valid else None
        best_ad = min((k for k in valid if k != "E"), key=lambda k: valid[k]["landed_aed_per_unit"], default=None)
        naive = min(offers, key=lambda k: offers[k]["aed_per_unit"])
        out["lines"].append({"rfq_line": n, "description": item[1], "required_grade": item[2], "quantity": item[4],
                             "unit": item[5], "offers": offers, "cheapest_compliant": best,
                             "cheapest_compliant_excluding_holdout": best_ad,
                             "cheapest_ignoring_grade_and_duty": naive})
    for q in QUOTES:
        quoted = {x["rfq_line"] for x in q["lines"]}
        for n in sorted(set(ITEM) - quoted):
            out["flags"].append({"supplier": q["id"], "rfq_line": n, "type": "missing_item"})
        for ln in q["lines"]:
            if ln["line_total_printed"] is not None and abs(ln["line_total_printed"] - ln["line_total_correct"]) > 0.01:
                out["flags"].append({"supplier": q["id"], "rfq_line": ln["rfq_line"], "type": "arithmetic_error",
                                     "printed": ln["line_total_printed"], "correct": ln["line_total_correct"]})
            req = ITEM[ln["rfq_line"]][2]
            if req != "-" and ln["grade"] != req:
                out["flags"].append({"supplier": q["id"], "rfq_line": ln["rfq_line"], "type": "grade_mismatch",
                                     "required": req, "offered": ln["grade"]})
            if ln["lead_time"]:
                out["flags"].append({"supplier": q["id"], "rfq_line": ln["rfq_line"], "type": "longer_lead_time",
                                     "lead_time": ln["lead_time"]})
        if q["validity_days"] < MIN_VALIDITY_DAYS:
            out["flags"].append({"supplier": q["id"], "type": "short_validity", "days": q["validity_days"]})
        if q["currency"] != "AED":
            out["flags"].append({"supplier": q["id"], "type": "foreign_currency", "currency": q["currency"]})
        if q["vat_treatment"] == "included":
            out["flags"].append({"supplier": q["id"], "type": "vat_inclusive_prices"})
        if "CIF" in q["incoterm"]:
            out["flags"].append({"supplier": q["id"], "type": "landed_cost_excludes_duty_and_import_vat"})
    return out


def rfq_json():
    # The buyer's own RFQ, as structured data (it is our document, so it needs no extraction).
    lines = [{"rfq_line": i[0], "description": i[1], "grade": i[2], "standard": i[3], "quantity": i[4], "unit": i[5]}
             for i in ITEMS]
    return {"rfq_ref": RFQ_REF, "rfq_date": RFQ_DATE, "lines": lines}


def main() -> None:
    work = work_dir()
    a, b, c, d, e = QUOTES
    render_pdf(rfq_html(), "rfq", DATA / "rfq" / f"{RFQ_REF}.pdf", work)
    (DATA / "rfq" / f"{RFQ_REF}.json").write_text(json.dumps(rfq_json(), indent=2), encoding="utf-8")
    render_pdf(quote_a_html(a), "A", DATA / a["file"], work)
    render_pdf(quote_b_html(b), "B", DATA / b["file"], work)
    render_pdf(quote_c_html(c), "C", DATA / c["file"], work)
    render_scanned(quote_d_html(d), "D", DATA / d["file"], work)
    (DATA / "holdout").mkdir(parents=True, exist_ok=True)
    (DATA / e["file"]).write_text(quote_e_text(e), encoding="utf-8")
    write_truth()
    print("wrote", sorted(str(p.relative_to(ROOT)) for p in DATA.rglob("*") if p.is_file()))


def write_truth() -> None:
    truth = DATA / "truth"
    truth.mkdir(parents=True, exist_ok=True)
    for q in QUOTES:
        sub, disc, net, vat, tot = totals(q)
        key = {k: v for k, v in q.items()}
        key["lines"] = [{k: v for k, v in ln.items() if k != "per_rfq_unit"} | {"rfq_units_per_quoted_unit": ln["per_rfq_unit"]}
                        for ln in q["lines"]]
        key["printed_totals"] = {"subtotal": sub, "discount": disc, "net": net, "vat": vat, "grand_total": tot}
        (truth / f"{q['id']}.json").write_text(json.dumps(key, indent=2), encoding="utf-8")
    (truth / "expected_comparison.json").write_text(json.dumps(expected_comparison(), indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
