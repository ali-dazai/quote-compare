"""Perfect extraction (the answer keys) fed through the code must reproduce expected_comparison.json."""

import copy

from qc.compare import compare, flag_text
from qc.normalise import r2, rfq_units_per_quoted_unit


def test_offers_and_winners_match_expected(rfq, truth, expected):
    got = compare(rfq, list(truth.values()))
    for g, e in zip(got["lines"], expected["lines"], strict=True):
        assert g["offers"] == e["offers"], g["rfq_line"]
        assert g["cheapest_compliant"] == e["cheapest_compliant"], g["rfq_line"]
        assert g["cheapest_ignoring_grade_and_duty"] == e["cheapest_ignoring_grade_and_duty"], g["rfq_line"]


def test_flags_match_expected(rfq, truth, expected):
    assert compare(rfq, list(truth.values()))["flags"] == expected["flags"]


def test_winners_without_holdout(rfq, truth, expected):
    got = compare(rfq, [truth[k] for k in "ABCD"])
    assert [ln["cheapest_compliant"] for ln in got["lines"]] == \
        [ln["cheapest_compliant_excluding_holdout"] for ln in expected["lines"]]


def test_cheapest_looking_quote_mostly_loses(rfq, truth):
    got = compare(rfq, [truth[k] for k in "ABCD"])
    naive = [ln["cheapest_ignoring_grade_and_duty"] for ln in got["lines"]]
    winners = [ln["cheapest_compliant"] for ln in got["lines"]]
    assert naive.count("C") == 9
    assert sum(n == "C" and w != "C" for n, w in zip(naive, winners, strict=True)) == 8
    assert winners == list("BBDDABDDCD")


def test_unit_conversion_matches_answer_keys(rfq, truth):
    rfq_unit = {i["rfq_line"]: i["unit"] for i in rfq["lines"]}
    pack = {"box": 50, "drum": 20}
    for q in truth.values():
        for ln in q["lines"]:
            got = rfq_units_per_quoted_unit(ln["unit"], rfq_unit[ln["rfq_line"]], pack.get(ln["unit"]))
            assert got == ln["rfq_units_per_quoted_unit"], (q["id"], ln["rfq_line"])


def test_unconvertible_units_return_none():
    assert rfq_units_per_quoted_unit("bundle", "MT") is None
    assert rfq_units_per_quoted_unit("kg", "pcs") is None
    assert rfq_units_per_quoted_unit("box", "pcs", None) is None


def test_rounding_avoids_float_artefacts():
    assert r2(830 * 3.6725) == 3048.18  # 3048.175 is stored as 3048.17499...
    assert r2(25.71 * 1.05) == 27.0


def test_unknown_currency_is_flagged_not_compared(rfq, truth):
    q = copy.deepcopy(truth["A"]) | {"currency": "EUR"}
    got = compare(rfq, [q])
    assert all(not ln["offers"] for ln in got["lines"])
    flag = next(f for f in got["flags"] if f["type"] == "unknown_currency")
    assert "EUR" in flag_text(flag)


def test_unknown_unit_is_flagged_not_compared(rfq, truth):
    q = copy.deepcopy(truth["A"])
    q["lines"][0] |= {"unit": "bundle", "rfq_units_per_quoted_unit": None}
    got = compare(rfq, [q])
    assert "A" not in got["lines"][0]["offers"]
    assert {"supplier": "A", "rfq_line": 1, "type": "unknown_unit", "unit": "bundle"} in got["flags"]
