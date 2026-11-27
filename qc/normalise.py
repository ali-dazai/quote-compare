"""Convert a quoted price into AED per RFQ unit, excluding VAT, after discount.

A quote is a dict shaped like `data/truth/A.json`: plain values, no source text.
"""

USD_TO_AED = 3.6725  # the UAE dirham is pegged to the US dollar
VAT_RATE = 0.05  # UAE VAT
CIF_CUSTOMS_DUTY = 0.05  # UAE customs duty on the CIF value; import VAT is recoverable, so it is left out
MIN_VALIDITY_DAYS = 14

TO_AED = {"AED": 1.0, "USD": USD_TO_AED}

# Base unit and size of each quoted unit: weight in kg, volume in L, count in pcs.
UNIT_SIZE = {
    "mt": ("kg", 1000), "t": ("kg", 1000), "ton": ("kg", 1000), "tonne": ("kg", 1000), "kg": ("kg", 1),
    "l": ("l", 1), "ltr": ("l", 1), "litre": ("l", 1), "liter": ("l", 1),
    "pcs": ("pcs", 1), "pc": ("pcs", 1), "nos": ("pcs", 1), "no": ("pcs", 1), "each": ("pcs", 1),
}
PACK_UNITS = {"box", "drum", "pail", "pack", "set", "carton"}


def r2(x: float) -> float:
    """Round to 2 dp. The small offset stops binary floats such as 3048.17499999 rounding down."""
    return round(x + 1e-9, 2)


def rfq_units_per_quoted_unit(quoted_unit: str, rfq_unit: str, pack_size: float | None = None) -> float | None:
    """How many RFQ units one quoted unit holds: kg against MT is 0.001, a box of 50 against pcs is 50.

    Returns None when the units cannot be matched, so the caller flags the line instead of guessing.
    """
    q, r = quoted_unit.strip().lower(), rfq_unit.strip().lower()
    if q in PACK_UNITS:
        return float(pack_size) if pack_size else None
    if q not in UNIT_SIZE or r not in UNIT_SIZE:
        return None
    (q_base, q_size), (r_base, r_size) = UNIT_SIZE[q], UNIT_SIZE[r]
    if q_base != r_base:
        return None
    return q_size / r_size


def aed_per_rfq_unit(quote: dict, line: dict) -> float:
    """Normalised price: AED per RFQ unit, excluding VAT, after any quote-level discount, rounded to 2 dp."""
    price = line["unit_price"] * TO_AED[quote["currency"]]
    if quote["vat_treatment"] == "included":
        price /= 1 + VAT_RATE
    price /= line["rfq_units_per_quoted_unit"]
    price *= 1 - quote["discount_pct"] / 100
    return r2(price)


def is_cif(quote: dict) -> bool:
    return "CIF" in (quote.get("incoterm") or "").upper()


def landed(quote: dict, aed_per_unit: float) -> float:
    """Landed price: a CIF price still owes customs duty. Applied to the rounded normalised price."""
    return r2(aed_per_unit * (1 + CIF_CUSTOMS_DUTY)) if is_cif(quote) else aed_per_unit
