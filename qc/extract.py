"""Read a supplier quote and have an LLM copy its fields into fixed JSON, each value with its source text.

The LLM only reads and copies. Arithmetic and unit conversion happen in `qc/normalise.py`.
"""

import base64
import hashlib
import io
import json
import os
import re
from pathlib import Path

import httpx
from dotenv import load_dotenv

from qc.normalise import rfq_units_per_quoted_unit

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "out" / "cache"
API_URL = "https://openrouter.ai/api/v1/chat/completions"
MODEL = "anthropic/claude-sonnet-5.5"
PROMPT_VERSION = 1  # part of the cache key: bump it whenever PROMPT changes
MAX_PAGES = 10  # scanned pages sent to the model; longer files are rejected rather than silently cut

HEADER_FIELDS = ["supplier", "quote_ref", "quote_date", "currency", "vat_treatment", "discount_pct",
                 "validity_days", "incoterm", "delivery", "payment_terms"]
LINE_FIELDS = ["rfq_line", "description", "grade", "quantity", "unit", "pack_size", "unit_price",
               "line_total_printed", "lead_time"]

PROMPT = """You copy data out of a supplier's quotation for the buyer's request for quotation (RFQ) below.
Copy only. Do not calculate, convert units or currencies, or fix the supplier's mistakes.

RFQ {rfq_ref} lines (number | description | grade | quantity | unit):
{rfq_lines}

Return one JSON object, nothing else. Every value is an object {{"value": ..., "source_text": "..."}}.
source_text is copied character for character from the quotation: the shortest exact span that shows the
value (a table cell, a phrase or a sentence). If the quotation does not state a value, use
{{"value": null, "source_text": null}}.

{{
  "supplier": company name of the supplier,
  "quote_ref": the supplier's own quotation number,
  "quote_date": date of the quotation as YYYY-MM-DD,
  "currency": ISO code of the prices, e.g. "AED" or "USD",
  "vat_treatment": "included" if the prices include VAT, "excluded" if they exclude it,
                   "not_applicable" if the supplier is abroad and charges no UAE VAT,
  "discount_pct": quote-level discount in percent as a number, 0 if none (source_text null if none),
  "validity_days": how many days the offer is valid, as a number,
  "incoterm": price basis or delivery terms as written, e.g. "CIF Jebel Ali", "Delivered to site, Jebel Ali",
  "delivery": delivery time as written,
  "payment_terms": payment terms as written,
  "lines": [ one object per quoted item:
    {{
      "rfq_line": number of the RFQ line this item answers (match by item number and description),
      "description": item description as the supplier writes it,
      "grade": steel grade or bolt property class offered for this item exactly as written (e.g. "S355JR",
               "8.8"); "-" if the quotation states none for this item,
      "quantity": quantity as printed (a number),
      "unit": unit of measure as printed, e.g. "MT", "t", "kg", "pcs", "L", "ltr", "box", "drum",
      "pack_size": if the unit is a pack (box, drum, carton), how many RFQ units one pack holds as stated
                   in the quotation (e.g. "box of 50" -> 50, "20 L drum" -> 20); otherwise null,
      "unit_price": unit price as printed (a number),
      "line_total_printed": line total as printed (a number), even if it looks wrong,
      "lead_time": lead time stated for this item only if it differs from the general delivery; otherwise null
    }}
  ]
}}

Numbers are plain JSON numbers without thousands separators (3,150.00 -> 3150.0).
Do not include RFQ lines the supplier did not quote."""


class ExtractionError(RuntimeError):
    """A quote could not be read or the API call failed; the message is safe to show to the user."""


def pdf_text(data: bytes) -> str:
    from pypdf import PdfReader
    return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages)


def has_text_layer(text: str) -> bool:
    return len(text.strip()) > 50


def read_document(path: str | Path) -> dict:
    """Load a quote. A PDF with a text layer gives text; a scanned PDF gives page images; .txt/.eml give text.

    For scans, "text" is OCR output. It is used only to check source text and is never sent to the LLM.
    """
    path = Path(path)
    data = path.read_bytes()
    doc = {"name": path.name, "sha256": hashlib.sha256(data).hexdigest(), "images": []}
    if path.suffix.lower() != ".pdf":
        return doc | {"kind": "text", "text": data.decode("utf-8", errors="replace")}
    text = pdf_text(data)
    if has_text_layer(text):
        return doc | {"kind": "pdf", "text": text}
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(data)
    if len(pdf) > MAX_PAGES:
        raise ExtractionError(f"{path.name}: scanned PDF has {len(pdf)} pages (limit {MAX_PAGES})")
    for page in pdf:
        buf = io.BytesIO()
        page.render(scale=2).to_pil().save(buf, format="PNG")
        doc["images"].append(buf.getvalue())
    from qc.verify import ocr
    return doc | {"kind": "scan", "text": ocr(doc["images"])}


def extract(doc: dict, rfq: dict, use_cache: bool = True) -> dict:
    """Return the LLM's answer for one document (fields with value and source_text), cached on disk."""
    CACHE.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^A-Za-z0-9_-]", "_", Path(doc["name"]).stem)[:60]
    cache_file = CACHE / f"{stem}-{doc['sha256'][:12]}-v{PROMPT_VERSION}.json"
    if use_cache and cache_file.exists():
        return json.loads(cache_file.read_text())
    answer = call_llm(build_messages(doc, rfq))
    cache_file.write_text(json.dumps(answer, indent=2))
    return answer


def build_messages(doc: dict, rfq: dict) -> list[dict]:
    rfq_lines = "\n".join(f"{i['rfq_line']} | {i['description']} | {i['grade']} | {i['quantity']} | {i['unit']}"
                          for i in rfq["lines"])
    content = [{"type": "text", "text": PROMPT.format(rfq_ref=rfq["rfq_ref"], rfq_lines=rfq_lines)}]
    if doc["kind"] == "scan":
        content.append({"type": "text", "text": "The quotation is a scanned document; its pages follow."})
        for img in doc["images"]:
            url = "data:image/png;base64," + base64.b64encode(img).decode()
            content.append({"type": "image_url", "image_url": {"url": url}})
    else:
        content.append({"type": "text", "text": f"Quotation text:\n<<<\n{doc['text']}\n>>>"})
    return [{"role": "user", "content": content}]


def call_llm(messages: list[dict]) -> dict:
    load_dotenv(ROOT / ".env")
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise ExtractionError("OPENROUTER_API_KEY is not set (copy .env.example to .env)")
    try:
        r = httpx.post(API_URL, headers={"Authorization": f"Bearer {key}"}, timeout=180,
                       json={"model": MODEL, "messages": messages, "temperature": 0, "max_tokens": 8000})
    except httpx.HTTPError as e:
        raise ExtractionError(f"Could not reach OpenRouter: {type(e).__name__}") from None
    if r.status_code != 200:
        raise ExtractionError(f"OpenRouter returned HTTP {r.status_code}" +
                              (" (credit limit reached)" if r.status_code == 402 else ""))
    reply = r.json()["choices"][0]["message"]["content"]
    match = re.search(r"\{.*\}", reply, re.DOTALL)  # the object may come wrapped in ```json fences
    try:
        return json.loads(match.group(0))
    except (AttributeError, json.JSONDecodeError):
        raise ExtractionError("The model's reply was not valid JSON") from None


NUMBER_FIELDS = {"discount_pct", "validity_days", "rfq_line", "quantity", "pack_size", "unit_price",
                 "line_total_printed"}


def to_quote(answer: dict, rfq: dict, quote_id: str) -> dict:
    """Drop the source text and add the unit conversion factor, which is computed here, not by the LLM.

    The model's output is untrusted input: malformed fields become None rather than raising.
    """
    def v(item: dict, field: str):
        value = item.get(field)
        value = value.get("value") if isinstance(value, dict) else None
        return as_number(value) if field in NUMBER_FIELDS else value

    rfq_unit = {i["rfq_line"]: i["unit"] for i in rfq["lines"]}
    quote = {"id": quote_id} | {k: v(answer, k) for k in HEADER_FIELDS}
    quote["discount_pct"] = quote["discount_pct"] or 0
    quote["lines"] = []
    lines = answer.get("lines")
    for ln in lines if isinstance(lines, list) else []:
        if not isinstance(ln, dict):
            continue
        line = {k: v(ln, k) for k in LINE_FIELDS}
        if line["rfq_line"] not in rfq_unit:
            continue
        line["grade"] = line["grade"] or "-"
        line["rfq_units_per_quoted_unit"] = rfq_units_per_quoted_unit(
            str(line["unit"] or ""), rfq_unit[line["rfq_line"]], line["pack_size"])
        quote["lines"].append(line)
    return quote


def as_number(value) -> int | float | None:
    """Accept 3150, 3150.0 or "3,150.00"; anything else becomes None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        try:
            number = float(value.replace(",", "").strip())
        except ValueError:
            return None
        return int(number) if number.is_integer() else number
    return None
