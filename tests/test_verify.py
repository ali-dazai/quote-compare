from qc.verify import check, numbers_in, squash, summary, value_in_source, verify

DOC = squash("Plate 10mm S355JR   12 MT   3,150.00   37,800.00\nValidity: 30 days")


def test_squash_ignores_whitespace_case_and_fullwidth_characters():
    assert squash("Box of 50") == squash("boxof50")
    assert squash("（box）") == squash("(box)")


def test_numbers_in_reads_thousands_separators():
    assert numbers_in("12,000 kg at 3.455") == [12000.0, 3.455]


def test_value_in_source():
    assert value_in_source(3150.0, "3,150.00")
    assert not value_in_source(3510.0, "3,150.00")
    assert value_in_source("S355JR", "Grade S355 JR")
    assert not value_in_source(True, "1")


def test_check_statuses():
    assert check("unit_price", {"value": 3150, "source_text": "3,150.00"}, DOC)["status"] == "verified"
    assert check("unit_price", {"value": 3510, "source_text": "3,150.00"}, DOC)["status"] == "value_mismatch"
    assert check("unit_price", {"value": 3150, "source_text": "3,150.50"}, DOC)["status"] == "not_found"
    assert check("unit_price", {"value": 3150, "source_text": None}, DOC)["status"] == "no_source"


def test_blank_source_text_does_not_count_as_found():
    assert check("grade", {"value": "S355JR", "source_text": "   "}, DOC)["status"] == "no_source"


def test_malformed_model_output_does_not_crash():
    assert check("unit_price", "3150", DOC)["status"] == "no_source"
    out = verify({"lines": ["junk", {"unit_price": {"value": 3150, "source_text": "3,150.00"}}]}, {"text": "3,150.00"})
    assert len(out["lines"]) == 1
    assert out["lines"][0]["unit_price"]["status"] == "verified"


def test_summary_skips_values_the_quote_does_not_state():
    out = verify({"discount_pct": {"value": 0, "source_text": None},
                  "validity_days": {"value": 30, "source_text": "Validity: 30 days"}},
                 {"text": "Validity: 30 days"})
    assert summary(out) == {"verified": 1}
