"""Compare normalised offers line by line, pick the cheapest compliant one and raise flags."""

from qc.normalise import MIN_VALIDITY_DAYS, TO_AED, USD_TO_AED, aed_per_rfq_unit, is_cif, landed, r2


def compare(rfq: dict, quotes: list[dict]) -> dict:
    """Compare quotes (dicts shaped like `data/truth/*.json`) against the RFQ. Returns lines and flags."""
    out = {"rfq_ref": rfq["rfq_ref"], "lines": [], "flags": []}
    for item in rfq["lines"]:
        n, required = item["rfq_line"], item["grade"]
        offers = {}
        for q in quotes:
            ln = find_line(q, n)
            if ln is None or not can_price(q, ln):
                continue
            price = aed_per_rfq_unit(q, ln)
            offers[q["id"]] = {
                "aed_per_unit": price,
                "landed_aed_per_unit": landed(q, price),
                "compliant": required == "-" or ln["grade"] == required,
            }
        ok = {k: v for k, v in offers.items() if v["compliant"]}
        out["lines"].append({
            "rfq_line": n, "description": item["description"], "required_grade": required,
            "quantity": item["quantity"], "unit": item["unit"], "offers": offers,
            # min() returns the first of equal values, so a tie goes to the quote listed first
            "cheapest_compliant": min(ok, key=lambda k: ok[k]["landed_aed_per_unit"]) if ok else None,
            "cheapest_ignoring_grade_and_duty": (min(offers, key=lambda k: offers[k]["aed_per_unit"])
                                                 if offers else None),
        })
    for q in quotes:
        out["flags"] += flags_for(rfq, q)
    return out


def find_line(quote: dict, rfq_line: int) -> dict | None:
    return next((ln for ln in quote["lines"] if ln["rfq_line"] == rfq_line), None)


def can_price(quote: dict, line: dict) -> bool:
    """A line can be compared only if its currency, unit and price are all known."""
    return (quote.get("currency") in TO_AED and line.get("unit_price") is not None
            and bool(line.get("rfq_units_per_quoted_unit")))


def flags_for(rfq: dict, q: dict) -> list[dict]:
    flags, s = [], q["id"]
    required = {i["rfq_line"]: i["grade"] for i in rfq["lines"]}
    quoted = {ln["rfq_line"] for ln in q["lines"]}
    for n in sorted(set(required) - quoted):
        flags.append({"supplier": s, "rfq_line": n, "type": "missing_item"})
    for ln in q["lines"]:
        n = ln["rfq_line"]
        if not ln.get("rfq_units_per_quoted_unit"):
            flags.append({"supplier": s, "rfq_line": n, "type": "unknown_unit", "unit": ln.get("unit")})
        printed, qty, price = ln.get("line_total_printed"), ln.get("quantity"), ln.get("unit_price")
        if None not in (printed, qty, price) and abs(printed - r2(qty * price)) > 0.01:
            flags.append({"supplier": s, "rfq_line": n, "type": "arithmetic_error",
                          "printed": printed, "correct": r2(qty * price)})
        if required.get(n, "-") != "-" and ln["grade"] != required[n]:
            flags.append({"supplier": s, "rfq_line": n, "type": "grade_mismatch",
                          "required": required[n], "offered": ln["grade"]})
        if ln.get("lead_time"):
            flags.append({"supplier": s, "rfq_line": n, "type": "longer_lead_time", "lead_time": ln["lead_time"]})
    if q.get("validity_days") is not None and q["validity_days"] < MIN_VALIDITY_DAYS:
        flags.append({"supplier": s, "type": "short_validity", "days": q["validity_days"]})
    if q.get("currency") not in TO_AED:
        flags.append({"supplier": s, "type": "unknown_currency", "currency": q.get("currency")})
    elif q["currency"] != "AED":
        flags.append({"supplier": s, "type": "foreign_currency", "currency": q["currency"]})
    if q.get("vat_treatment") == "included":
        flags.append({"supplier": s, "type": "vat_inclusive_prices"})
    if is_cif(q):
        flags.append({"supplier": s, "type": "landed_cost_excludes_duty_and_import_vat"})
    return flags


FLAG_TEXT = {
    "missing_item": "Line {rfq_line} not quoted",
    "unknown_unit": "Line {rfq_line}: unit '{unit}' can't be converted to the RFQ unit, so it isn't compared",
    "arithmetic_error": "Line {rfq_line}: printed total {printed:,.2f}, but qty x price = {correct:,.2f}",
    "grade_mismatch": "Line {rfq_line}: offers {offered}, RFQ asks {required} (not compliant)",
    "longer_lead_time": "Line {rfq_line}: lead time {lead_time}",
    "short_validity": f"Offer valid only {{days}} days (policy: {MIN_VALIDITY_DAYS}+)",
    "unknown_currency": "Currency '{currency}' has no exchange rate, so the quote isn't compared",
    "foreign_currency": f"Priced in {{currency}}; converted at {USD_TO_AED} AED/USD",
    "vat_inclusive_prices": "Prices include 5% VAT; VAT removed for comparison",
    "landed_cost_excludes_duty_and_import_vat": "CIF: 5% customs duty added to compare landed cost",
}


def flag_text(flag: dict) -> str:
    return FLAG_TEXT[flag["type"]].format(**flag)
