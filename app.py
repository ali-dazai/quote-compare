"""Streamlit page: load quotes, run the comparison, show winners, flags and source text, download Excel.

Run with `streamlit run app.py`.
"""

import html
import io
import json
import re
import string
from pathlib import Path

import pandas as pd
import streamlit as st

from qc.compare import flag_text
from qc.extract import ExtractionError, has_text_layer, pdf_text
from qc.normalise import CIF_CUSTOMS_DUTY, USD_TO_AED, VAT_RATE, r2
from qc.pipeline import ROOT, SAMPLES, load_rfq, run
from qc.verify import summary

UPLOADS = ROOT / "out" / "uploads"
ACCURACY = ROOT / "results" / "accuracy.json"
MAX_FILES = len(string.ascii_uppercase)
KIND = {"pdf": "PDF", "scan": "Scanned PDF", "text": "Email / text"}
FIELD_LABEL = {"quantity": "Quantity", "unit": "Unit", "pack_size": "Pack size", "unit_price": "Unit price",
               "line_total_printed": "Line total", "grade": "Grade", "lead_time": "Lead time"}
CHECK_TEXT = {"verified": "found in document", "not_found": "NOT FOUND in OCR text: check by eye",
              "value_mismatch": "value not in its source text: check", "no_source": "-"}
CSS = """<style>
.block-container {padding-top: 2rem; max-width: 1400px;}
.flag {background:#fdecea; border-left:4px solid #c62828; padding:6px 10px; margin:4px 0; border-radius:4px;
       color:#7f1d1d; font-size:0.95rem;}
.catch {background:#fff8e1; border-left:4px solid #f9a825; padding:8px 12px; margin:6px 0; border-radius:4px;}
.small {padding:3px 10px; margin:2px 0; font-size:0.92rem; border-bottom:1px solid #f1f5f9;}
</style>"""


def esc(value) -> str:
    """Escape text that came from a quote or the model before it goes into HTML or markdown."""
    return html.escape(str(value)).translate({ord(c): f"&#{ord(c)};" for c in "[]()*_`#!|~"})


def box(text_html: str, css_class: str) -> None:
    st.markdown(f"<div class='{css_class}'>{text_html}</div>", unsafe_allow_html=True)


def show(value) -> str:
    """Numbers as a quote prints them: thousands separators, no trailing zeros."""
    if value is None:
        return ""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{value:,.4f}".rstrip("0").rstrip(".")
    return str(value)


@st.cache_data(show_spinner=False)
def thumbnail(path: str) -> bytes | None:
    """Top half of page 1 (letterhead and price table) as a PNG; None for text files."""
    if not path.lower().endswith(".pdf"):
        return None
    import pypdfium2 as pdfium
    img = pdfium.PdfDocument(path)[0].render(scale=1.2).to_pil()
    img = img.crop((0, 0, img.width, img.height // 2))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@st.cache_data(show_spinner=False)
def is_scan(path: str) -> bool:
    return not has_text_layer(pdf_text(Path(path).read_bytes()))


def save_uploads(uploaded) -> list[Path]:
    """Store uploads under out/uploads with a safe file name (never trust the client's name as a path)."""
    UPLOADS.mkdir(parents=True, exist_ok=True)
    paths = []
    for f in uploaded:
        name = re.sub(r"[^A-Za-z0-9._-]", "_", Path(f.name).name)[:80] or "quote"
        path = UPLOADS / name
        path.write_bytes(f.getvalue())
        paths.append(path)
    return paths


def quotes_section(rfq: dict) -> None:
    st.subheader("1 · Supplier quotes")
    c1, c2 = st.columns([1, 3])
    if c1.button("Load sample quotes", type="primary"):
        st.session_state.files = list(SAMPLES)
        st.session_state.pop("out", None)
    uploaded = c2.file_uploader("…or upload quotes (PDF, scanned PDF, .txt email)", type=["pdf", "txt", "eml"],
                                accept_multiple_files=True, label_visibility="collapsed")
    if uploaded:
        paths = save_uploads(uploaded[:MAX_FILES])
        if paths != st.session_state.get("files"):
            st.session_state.files = paths
            st.session_state.pop("out", None)

    files = st.session_state.get("files", [])
    if not files:
        return
    for col, qid, path in zip(st.columns(len(files)), string.ascii_uppercase, map(Path, files), strict=False):
        img = thumbnail(str(path))
        kind = KIND["text"] if img is None else KIND["scan" if is_scan(str(path)) else "pdf"]
        card = col.container(height=330, border=True)
        card.markdown(f"**{qid}** · {kind}  \n<span style='color:#64748b;font-size:0.8rem'>{esc(path.name)}</span>",
                      unsafe_allow_html=True)
        if img:
            card.image(img, width="stretch")
        else:
            card.text(path.read_text(errors="replace").split("\n\n", 1)[-1][:700])

    if st.button("Run comparison", type="primary"):
        status = st.status("Reading quotes…", expanded=True)
        try:
            st.session_state.out = run(files, rfq,
                                       lambda qid, name: status.write(f"Extracting **{qid}** · {esc(name)}"))
        except ExtractionError as e:
            status.update(label="Stopped", state="error")
            st.error(str(e))
            return
        status.update(label="Done: extracted, checked against source text, normalised, compared",
                      state="complete", expanded=False)


def comparison_section(out: dict):
    """Metrics and the comparison table. Returns the table's selection state (a clicked cell)."""
    result, quotes = out["result"], out["quotes"]
    ids = [q["id"] for q in quotes]
    st.subheader("2 · Comparison: AED per RFQ unit, landed, excl. VAT, after discount")
    award = sum(ln["offers"][ln["cheapest_compliant"]]["landed_aed_per_unit"] * ln["quantity"]
                for ln in result["lines"] if ln["cheapest_compliant"])
    counts = [summary(c) for c in out["checked"].values()]
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Recommended award (landed)", f"AED {award:,.0f}")
    m2.metric("Suppliers / lines", f"{len(ids)} / {len(result['lines'])}")
    m3.metric("Flags raised", len(result["flags"]))
    m4.metric("Values found in source text",
              f"{sum(c.get('verified', 0) for c in counts)} / {sum(sum(c.values()) for c in counts)}")

    rows = []
    for ln in result["lines"]:
        row = {"Line": ln["rfq_line"], "Item": ln["description"], "Grade": ln["required_grade"],
               "Qty": f"{ln['quantity']:,} {ln['unit']}"}
        for sid in ids:
            offer = ln["offers"].get(sid)
            row[sid] = f"{offer['landed_aed_per_unit']:,.2f}" if offer else "not quoted"
        row["Winner"] = ln["cheapest_compliant"]
        row["Looks cheapest (no checks)"] = ln["cheapest_ignoring_grade_and_duty"]
        rows.append(row)
    table = pd.DataFrame(rows)

    def style_row(row):
        ln = result["lines"][row.name]
        styles = []
        for col in table.columns:
            css = ""
            if col in ids:
                offer = ln["offers"].get(col)
                if offer is None:
                    css = "color:#b91c1c; background:#fdecea"
                elif not offer["compliant"]:
                    css = "color:#9ca3af; background:#f3f4f6"
                elif col == ln["cheapest_compliant"]:
                    css = "background:#c6efce; font-weight:bold; color:#14532d"
            elif col == "Winner":
                css = "font-weight:bold"
            elif col == "Looks cheapest (no checks)" and row[col] != row["Winner"]:
                css = "color:#b91c1c"
            styles.append(css)
        return styles

    pick = st.dataframe(table.style.apply(style_row, axis=1), hide_index=True, width="stretch",
                        on_select="rerun", selection_mode="single-cell", key="table",
                        height=35 * (len(rows) + 1) + 3,
                        column_config={"Item": st.column_config.TextColumn(width="large")}
                        | {sid: st.column_config.TextColumn(alignment="right") for sid in ids})
    st.caption(f"Green = cheapest compliant landed price. Grey = grade does not meet the RFQ, so it can't win. "
               f"CIF prices include {CIF_CUSTOMS_DUTY:.0%} customs duty. **Click a price to see where it came from.**")
    return pick


def explanation_section(out: dict) -> None:
    """Why the cheapest-looking offer lost on each line, and the full flag list."""
    result = out["result"]
    by_id = {q["id"]: q for q in out["quotes"]}
    left, right = st.columns([1.15, 1])
    with left:
        st.markdown("##### Where the cheapest-looking offer lost")
        naives = [ln["cheapest_ignoring_grade_and_duty"] for ln in result["lines"] if ln["offers"]]
        if naives:
            top = max(set(naives), key=naives.count)
            wins = [ln["rfq_line"] for ln in result["lines"] if ln["cheapest_compliant"] == top]
            box(f"Ignoring grade and duty, <b>{top}</b> looks cheapest on <b>{naives.count(top)} of "
                f"{len(result['lines'])}</b> lines. After the checks it wins <b>{len(wins)}</b> "
                f"(line{'s' if len(wins) != 1 else ''} {', '.join(map(str, wins)) or '-'}).", "catch")
        for ln in result["lines"]:
            naive, win = ln["cheapest_ignoring_grade_and_duty"], ln["cheapest_compliant"]
            if not naive or not win or naive == win:
                continue
            lost, won = ln["offers"][naive], ln["offers"][win]
            if not lost["compliant"]:
                offered = next(x["grade"] for x in by_id[naive]["lines"] if x["rfq_line"] == ln["rfq_line"])
                why = f"offers <b>{esc(offered)}</b>, RFQ needs <b>{esc(ln['required_grade'])}</b>"
            else:
                why = (f"{lost['aed_per_unit']:,.2f} + {CIF_CUSTOMS_DUTY:.0%} duty (CIF) = "
                       f"<b>{lost['landed_aed_per_unit']:,.2f}</b>")
            extra = ""
            discount = by_id[win].get("discount_pct") or 0
            if discount and not lost["compliant"]:
                before = r2(won["landed_aed_per_unit"] / (1 - discount / 100))
                others = [x["landed_aed_per_unit"] for k, x in ln["offers"].items() if x["compliant"] and k != win]
                if others and before > min(others):
                    extra = f" Without its {discount:g}% discount {win} would be {before:,.2f} and lose."
            box(f"<b>Line {ln['rfq_line']}</b> · {naive}: {why} → <b>{win}</b> wins at "
                f"{won['landed_aed_per_unit']:,.2f}.{extra}", "small")
    with right:
        st.markdown("##### Flags")
        for f in result["flags"]:
            box(f"<b>{f['supplier']}</b> · {esc(flag_text(f))}", "flag")


def source_section(out: dict, pick) -> None:
    """The source text and check result behind one supplier's line, plus the calculation done in code."""
    result, checked = out["result"], out["checked"]
    by_id = {q["id"]: q for q in out["quotes"]}
    ids = list(by_id)
    st.subheader("3 · Where each number came from")
    default_q, default_line = ids[0], result["lines"][0]["rfq_line"]
    cells = (pick.selection.get("cells") if pick else None) or []
    if cells and cells[0][1] in ids:
        default_q, default_line = cells[0][1], result["lines"][cells[0][0]]["rfq_line"]
    line_numbers = [ln["rfq_line"] for ln in result["lines"]]
    s1, s2, _ = st.columns([2, 1, 3])
    qid = s1.selectbox("Supplier", ids, index=ids.index(default_q), key=f"q-{default_q}-{default_line}",
                       format_func=lambda k: f"{k} · {by_id[k].get('supplier') or k}")
    line_no = s2.selectbox("RFQ line", line_numbers, index=line_numbers.index(default_line),
                           key=f"l-{default_q}-{default_line}")

    chk, doc = checked[qid], out["docs"][qid]
    st.caption(f"Document: {esc(doc['name'])} ({KIND[doc['kind']]}). Check = the source text is in the document "
               + ("(OCR text of the scan)" if doc["kind"] == "scan" else "text") + " and contains the value.")
    line = next((ln for ln in chk["lines"] if ln["rfq_line"]["value"] == line_no), None)
    if line is None:
        box(f"{qid} did not quote line {line_no}.", "flag")
        return
    items = [(FIELD_LABEL[k], line[k]) for k in FIELD_LABEL]
    items += [("Currency", chk["currency"]), ("VAT", chk["vat_treatment"]), ("Discount %", chk["discount_pct"]),
              ("Price basis", chk["incoterm"]), ("Validity (days)", chk["validity_days"])]
    rows = pd.DataFrame([{"Field": label, "Value": show(it["value"]),
                          "Source text (copied from the quote)": it["source_text"] or "",
                          "Check": CHECK_TEXT[it["status"]] if it["source_text"] else "not stated"}
                         for label, it in items])
    colour = {"found in document": "color:#15803d", "not stated": "color:#9ca3af"}
    st.dataframe(rows.style.map(lambda v: colour.get(v, "color:#b91c1c; background:#fdecea; font-weight:bold"),
                                subset=["Check"]),
                 hide_index=True, width="stretch", height=35 * (len(rows) + 1) + 3)

    offer = next(x for x in result["lines"] if x["rfq_line"] == line_no)["offers"].get(qid)
    if offer:
        q = by_id[qid]
        ql = next(x for x in q["lines"] if x["rfq_line"] == line_no)
        steps = [f"{show(ql['unit_price'])} {esc(q['currency'])} per {esc(ql['unit'])}"]
        if q["currency"] != "AED":
            steps.append(f"× {USD_TO_AED} AED/USD")
        if q["vat_treatment"] == "included":
            steps.append(f"÷ {1 + VAT_RATE:g} (remove VAT)")
        if ql["rfq_units_per_quoted_unit"] != 1:
            steps.append(f"÷ {ql['rfq_units_per_quoted_unit']:g} ({esc(ql['unit'])} → RFQ unit)")
        if q["discount_pct"]:
            steps.append(f"× {1 - q['discount_pct'] / 100:g} ({q['discount_pct']:g}% discount)")
        steps.append(f"= **{offer['aed_per_unit']:,.2f}**")
        if offer["landed_aed_per_unit"] != offer["aed_per_unit"]:
            steps.append(f"× {1 + CIF_CUSTOMS_DUTY:g} duty = **{offer['landed_aed_per_unit']:,.2f}** landed")
        st.markdown("Calculation (code, not the LLM): " + " ".join(steps))
    for f in result["flags"]:
        if f["supplier"] == qid and f.get("rfq_line") == line_no:
            box(esc(flag_text(f)), "flag")


def accuracy_section(out: dict, rfq: dict) -> None:
    st.subheader("4 · Accuracy and export")
    a1, a2 = st.columns([2, 1])
    if ACCURACY.exists():
        acc = json.loads(ACCURACY.read_text())
        dev, hold, e2e = acc["dev_A_to_D"], acc["holdout_E"], acc["end_to_end"]
        a1.markdown(
            f"Extraction accuracy against the answer keys, field by field ({acc['model']}, temperature 0):  \n"
            f"• Quotes A–D (PDF, scan): **{dev['correct']}/{dev['fields']} fields = {dev['accuracy_pct']}%**  \n"
            f"• Held-out email E (never used to write the prompt): **{hold['correct']}/{hold['fields']} = "
            f"{hold['accuracy_pct']}%**  \n"
            f"• End to end: **{e2e['winners_matching_answer_key']}/{e2e['lines']}** line winners match the "
            "answer key")
    a2.download_button("Download Excel comparison", out["excel"], file_name=f"{rfq['rfq_ref']}-comparison.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", type="primary")
    a2.caption("Sheets: Comparison · Suppliers · Source text")


def main() -> None:
    st.set_page_config(page_title="Quote Compare", page_icon="📊", layout="wide")
    st.markdown(CSS, unsafe_allow_html=True)
    rfq = load_rfq()
    st.title("Quote Compare")
    st.caption(f"{rfq['rfq_ref']} · pipe-rack steel package, {len(rfq['lines'])} lines · supplier quotes in any "
               "format → one like-for-like comparison. The LLM only reads; every number is checked and calculated "
               "by code.")
    quotes_section(rfq)
    out = st.session_state.get("out")
    if not out:
        return
    pick = comparison_section(out)
    explanation_section(out)
    source_section(out, pick)
    accuracy_section(out, rfq)


main()
