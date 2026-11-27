"""Check every extracted value against its document.

Two checks per value, both plain code:
  1. found:   the source text appears in the document text, ignoring whitespace and case.
  2. matches: the value appears in its own source text (3150.0 in "3,150.00"), so the model cannot quote
              one place and report a different number.
For a scan the document text is OCR output. OCR often drops spaces, hence the whitespace-blind comparison.
When OCR misreads a character the check fails and the value is marked "check by eye", never "wrong".
"""

import re
import unicodedata
from functools import lru_cache

from qc.extract import HEADER_FIELDS, LINE_FIELDS

NO_VALUE_CHECK = {"quote_date", "currency", "vat_treatment", "rfq_line", "supplier", "incoterm"}


def squash(s: str) -> str:
    """NFKC folds full-width characters OCR sometimes returns; then drop all whitespace and lowercase."""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s)).casefold()


def numbers_in(s: str) -> list[float]:
    return [float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", s)]


def value_in_source(value, source: str) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return any(abs(n - value) < 1e-9 for n in numbers_in(source))
    return squash(str(value)) in squash(source)


def check(field: str, item: dict | None, doc_squashed: str) -> dict:
    """Return {"value", "source_text", "status"}; status is verified, not_found, value_mismatch or no_source."""
    item = item if isinstance(item, dict) else {}
    value, source = item.get("value"), item.get("source_text")
    if not isinstance(source, str) or not squash(source):  # a blank source would "match" any document
        source = None
        status = "no_source"
    elif squash(source) not in doc_squashed:
        status = "not_found"
    elif field not in NO_VALUE_CHECK and value is not None and value != "-" and not value_in_source(value, source):
        status = "value_mismatch"
    else:
        status = "verified"
    return {"value": value, "source_text": source, "status": status}


def verify(answer: dict, doc: dict) -> dict:
    """Same shape as the LLM answer, with a status on every value."""
    text = squash(doc["text"])
    out = {k: check(k, answer.get(k), text) for k in HEADER_FIELDS}
    lines = answer.get("lines")
    out["lines"] = [{k: check(k, ln.get(k), text) for k in LINE_FIELDS}
                    for ln in (lines if isinstance(lines, list) else []) if isinstance(ln, dict)]
    return out


def summary(checked: dict) -> dict:
    """Count statuses, ignoring values the quote doesn't state (no value and no source)."""
    items = [checked[k] for k in HEADER_FIELDS] + [f for ln in checked["lines"] for f in ln.values()]
    counts: dict[str, int] = {}
    for it in items:
        if it["value"] in (None, "-") and not it["source_text"]:  # not stated in the quote
            continue
        if it["value"] == 0 and not it["source_text"]:  # e.g. discount 0 when no discount is printed
            continue
        counts[it["status"]] = counts.get(it["status"], 0) + 1
    return counts


@lru_cache(maxsize=1)
def _ocr_engine():
    from rapidocr_onnxruntime import RapidOCR  # loads ONNX models; imported only when a scan needs it
    return RapidOCR()


def ocr(images: list[bytes]) -> str:
    """OCR page images with RapidOCR (a pip-installable ONNX model). Returns one line per text box."""
    lines = []
    for img in images:
        result, _ = _ocr_engine()(img)
        lines += [text for _box, text, _conf in (result or [])]
    return "\n".join(lines)
