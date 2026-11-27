# Design

## Principle: the model reads, code decides

The LLM is used for the one thing rules can't do well: reading documents with arbitrary layouts. Everything
that affects money is deterministic Python that can be unit-tested and explained line by line: unit
conversion, currency, VAT, discount, duty, compliance, ranking and flags. A wrong extraction can still
happen, but it can't be hidden inside a calculation, and the source-text check makes most of them visible.

## Extraction

- One request per quote to `anthropic/claude-sonnet-5.5` through OpenRouter, at temperature 0, with
  `max_tokens` 8000. The prompt (`PROMPT` in `qc/extract.py`) lists the RFQ lines so the model can map each
  quoted item to an RFQ line number.
- The model returns fixed fields. Each value is `{"value": ..., "source_text": ...}`, where `source_text` is
  the shortest exact span of the document that shows the value.
- The model copies the printed unit and, for packs, the pack size ("box of 50" → 50). The conversion factor is
  computed in code by `normalise.rfq_units_per_quoted_unit`.
- Text PDFs are sent as extracted text (pypdf). Scanned PDFs are rendered at 2× (pypdfium2) and sent as
  images. Emails are sent as text.
- Answers are cached in `out/cache/` under the file's SHA-256 and `PROMPT_VERSION`, so changing the prompt
  invalidates the cache.
- The reply is untrusted. `to_quote` turns malformed fields into `None` instead of crashing, and accepts
  numbers written as strings ("3,150.00").

## Source-text verification

For every value with a source text:

1. **Found**: the source text appears in the document text. The comparison removes all whitespace, folds
   case and applies NFKC normalisation, because PDF text extraction and OCR both break spacing differently
   from the printed page.
2. **Matches**: the value appears in its own source text (3150.0 in "3,150.00", "S355JR" in "Grade S355JR").
   This stops the model quoting one place and reporting another number. Dates, currency codes, VAT treatment
   and free-text fields skip this second check because their wording legitimately differs from the value.

Short spans such as "8.8" are weak evidence on their own, since they occur in many places. The check proves a
value exists in the document, not that it belongs to the right line; that is what the accuracy evaluation
measures.

Scanned documents are checked against OCR text from RapidOCR (an ONNX model installed with pip). Checking
against the model's own transcription would be circular. When OCR misreads a character, the value is
reported as "not found: check by eye", not as wrong.

## Normalisation rules

| Rule | Value |
| --- | --- |
| Target unit | AED per RFQ unit, excluding VAT, after quote-level discount |
| USD to AED | 3.6725 (the UAE dirham peg) |
| VAT | 5%; removed from VAT-inclusive prices |
| Customs duty | 5% added to CIF prices to get the landed price. Import VAT is left out because it is recoverable |
| Rounding | Normalised price rounded to 2 dp, then duty applied and rounded again |
| Compliant | Offered grade equals the RFQ grade exactly, or the RFQ grade is "-" |
| Winner | Cheapest compliant landed price; a tie goes to the quote listed first |
| Minimum validity | 14 days |

Rounding uses `round(x + 1e-9, 2)`: 830 × 3.6725 is 3048.175, which binary floating point stores as
3048.17499…, and plain `round` would give 3048.17.

## Flags

| Flag | Raised when |
| --- | --- |
| `missing_item` | an RFQ line is not quoted |
| `arithmetic_error` | printed line total differs from quantity × unit price by more than 0.01 |
| `grade_mismatch` | the offered grade differs from the RFQ grade (the offer can't win) |
| `longer_lead_time` | a line states its own lead time, different from the general delivery |
| `short_validity` | the offer is valid for fewer than 14 days |
| `foreign_currency` | prices are not in AED |
| `unknown_currency` | no exchange rate for the currency (the quote is not compared) |
| `unknown_unit` | the unit can't be converted to the RFQ unit (the line is not compared) |
| `vat_inclusive_prices` | prices include VAT |
| `landed_cost_excludes_duty_and_import_vat` | the price basis is CIF |

## Security

- Quote text and model output are escaped before rendering (`esc` in `app.py`); HTML is only ever built from
  escaped values.
- Every Excel cell is written through `excel.put`, which stores text starting with "=" as text, so a quote
  can't inject a formula.
- Upload file names are reduced to `[A-Za-z0-9._-]`, uploads are capped at 20 MB, and scans at 10 pages.
- The Streamlit server binds to localhost. The API key comes from `.env` and is only sent to OpenRouter.
