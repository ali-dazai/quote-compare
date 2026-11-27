from qc.extract import as_number, build_messages, to_quote


def field(value, source="x"):
    return {"value": value, "source_text": source}


def test_as_number():
    assert as_number("3,150.00") == 3150
    assert as_number(3.455) == 3.455
    assert as_number("n/a") is None
    assert as_number(True) is None


def test_to_quote_converts_units_and_drops_unknown_lines(rfq):
    answer = {
        "currency": field("AED"), "vat_treatment": field("excluded"), "discount_pct": field(None, None),
        "validity_days": field("21"),
        "lines": [
            {"rfq_line": field(7), "unit": field("box"), "pack_size": field(50), "unit_price": field("160.00"),
             "quantity": field(40), "grade": field("8.8")},
            {"rfq_line": field(99), "unit": field("pcs")},  # not an RFQ line
            "not a line",
        ],
    }
    q = to_quote(answer, rfq, "D")
    assert q["discount_pct"] == 0 and q["validity_days"] == 21
    assert len(q["lines"]) == 1
    line = q["lines"][0]
    assert line["rfq_units_per_quoted_unit"] == 50 and line["unit_price"] == 160


def test_missing_grade_becomes_dash(rfq):
    q = to_quote({"lines": [{"rfq_line": field(9), "unit": field("L")}]}, rfq, "A")
    assert q["lines"][0]["grade"] == "-"


def test_scan_is_sent_as_images_and_text_as_text(rfq):
    scan = build_messages({"kind": "scan", "images": [b"png"], "text": "ocr text"}, rfq)[0]["content"]
    assert [c["type"] for c in scan] == ["text", "text", "image_url"]
    assert all("ocr text" not in c.get("text", "") for c in scan)  # OCR is only for checking
    text = build_messages({"kind": "pdf", "images": [], "text": "quote body"}, rfq)[0]["content"]
    assert "quote body" in text[-1]["text"]
