# Quote Compare

[![CI](https://github.com/ali-dazai/quote-compare/actions/workflows/ci.yml/badge.svg)](https://github.com/ali-dazai/quote-compare/actions/workflows/ci.yml)

Supplier quotations for the same request for quotation (RFQ) arrive as clean PDFs, scanned letters and
emails, in different units, currencies and VAT treatments. Quote Compare reads them all and produces one
like-for-like Excel comparison: every line in AED per RFQ unit, the cheapest compliant supplier per line, and
flags for missing items, wrong grades, arithmetic errors, short validity and landed-cost surprises.

An LLM reads the documents and copies each value together with the exact text it came from. Everything
after that is plain, tested Python: the source text is checked against the document, and all conversions,
arithmetic and ranking are done in code.

**Demo video (1 min 43 s):** https://ali-dazai.github.io/quote-compare/

Built by Ali Hussain Syed ([ali-dazai](https://github.com/ali-dazai)) in November 2026, with AI assistance (Claude Code).

![Comparison of five supplier quotes: landed price per line, winner in green, the cheapest-looking quote and the flags](docs/images/comparison.png)

## What it catches

The sample RFQ (a pipe-rack steel package, 10 lines) has five fictional supplier quotes, each built to trip
up a manual comparison:

| Quote | Format | What makes it hard |
| --- | --- | --- |
| A | Clean PDF, AED excl. VAT | Nothing: the control |
| B | PDF, steel priced per kg, prices incl. VAT | Line 4 total printed as 35,450.00 (qty × price = 34,550.00); topcoat not quoted |
| C | PDF, USD per tonne, CIF Jebel Ali | Line 3 offered in S235JR instead of S275JR; 10-day validity; customs duty for the buyer |
| D | Scanned letter, no text layer | Bolts per box of 50, paint per 20 L drum, 3% discount on the subtotal, one item at 6 weeks |
| E | Plain email | Steel only; 7-day validity |

Ignoring grade and duty, quote C looks cheapest on 9 of 10 lines. After converting everything to AED per
RFQ unit, adding 5% customs duty to the CIF prices and rejecting the wrong grade, C wins only line 9. The
winners are B on lines 1, 2 and 6, D on 3, 4, 7, 8 and 10, A on 5 and C on 9. On line 3, D wins only
because of its 3% discount.

## How it works

```
quote file → read → extract (LLM) → verify → normalise → compare → Excel / web page
```

1. **Read** (`qc/extract.py`). PDFs with a text layer give text. Scanned PDFs are rendered to page images.
   Emails are read as text.
2. **Extract** (`qc/extract.py`). One call per quote to Claude Sonnet 5.5 through OpenRouter, at
   temperature 0. The model returns fixed JSON fields (currency, VAT treatment, discount, validity, price
   basis, and per line: RFQ line number, grade, quantity, unit, pack size, unit price, printed total, lead
   time). Every value comes with `source_text`, copied character for character from the document. The
   model does no arithmetic and no conversion. Answers are cached on disk, keyed by file hash and prompt
   version.
3. **Verify** (`qc/verify.py`). Two checks per value: the source text must appear in the document (whitespace
   and case ignored), and the value must appear in its own source text, so the model can't quote one place
   and report a different number. Scans are checked against OCR text (RapidOCR), never against the model's
   own transcription. Where OCR misreads the page, the value is marked "check by eye".
4. **Normalise** (`qc/normalise.py`). Unit factors (kg → MT, box of 50 → pcs, 20 L drum → L), USD → AED at
   the 3.6725 peg, VAT removal, quote-level discount, and 5% customs duty on CIF prices.
5. **Compare** (`qc/compare.py`). The cheapest compliant landed price wins each line. A grade that doesn't
   match the RFQ makes an offer non-compliant. Flags are raised for problems that need a buyer's attention.
6. **Report** (`qc/excel.py`, `app.py`). An Excel workbook with three sheets (Comparison, Suppliers, Source
   text) and a Streamlit page where clicking any price shows its source text and the calculation.

![Source text behind scanned quote D, line 5: each value, the text it was copied from, the check result and the calculation](docs/images/source-text.png)

The normalisation rules and design choices are in [docs/design.md](docs/design.md).

## Results

Field-level extraction accuracy against the answer keys in `data/truth/`:

| Quotes | Fields correct |
| --- | --- |
| A-D (three PDFs and one scan), used while writing the prompt | 301 / 301 |
| E (plain email), held out: never used for prompt work | 49 / 49 |

- The prompt was written once and never changed. Three independent runs gave the same result
  (`results/runs/`).
- Using the extracted data, the pipeline picks the answer key's winner on 10/10 lines and raises the same 13
  flags.
- 355 of 357 stated values were found in their documents. The two misses are OCR misreads on the scan
  ("21 days" read as "2I days"), and the app shows them as "check by eye" instead of trusting them.
- One run over all five quotes costs about USD 0.20 in API calls.

Five clean, generated documents are an easy test. The result shows the pipeline works end to end. It does not
show that it would score 100% on real supplier paperwork (handwriting, multi-page scans, merged cells,
several quotes in one email). Method and limits are in [docs/evaluation.md](docs/evaluation.md).

## Quick start

Requires Python 3.12 and an [OpenRouter API key](https://openrouter.ai/keys).

```bash
git clone https://github.com/ali-dazai/quote-compare.git
cd quote-compare
python -m venv .venv && source .venv/bin/activate   # or: uv venv && source .venv/bin/activate
pip install -r requirements-dev.txt                 # or: uv pip install -r requirements-dev.txt
cp .env.example .env                 # then add your OPENROUTER_API_KEY

pytest -q                            # unit tests; no API calls
streamlit run app.py                 # web page: "Load sample quotes", then "Run comparison"
python -m qc.pipeline                # command line: writes out/comparison.xlsx
python -m eval.score                 # accuracy against the answer keys (--fresh to call the API again)
```

The first run calls the API once per quote; later runs reuse the cache in `out/cache/`. Your own quotes can be
uploaded on the web page, but the RFQ is fixed to the sample in `data/rfq/`.

## Project layout

```
app.py                  Streamlit page
qc/extract.py           document loading and the LLM extraction call
qc/verify.py            source-text checks and OCR for scans
qc/normalise.py         unit, currency, VAT, discount and duty rules
qc/compare.py           per-line winner and flags
qc/excel.py             Excel workbook
qc/pipeline.py          the whole flow, also as a command-line tool
eval/score.py           accuracy against the answer keys
data/                   fictional RFQ, quotes and answer keys (see data/README.md)
results/                accuracy results and the raw extractions from each run
scripts/make_samples.py generates the sample documents and answer keys
tests/                  unit tests
```

## Security and limitations

- **Quotes are untrusted input.** A document could contain text aimed at the model. The model's output is
  treated as data: it's parsed defensively, checked against the document, and escaped before it's shown on
  the page. Text written to Excel is always stored as text, never as a formula.
- **Local use.** The Streamlit server listens on localhost only, with a 20 MB upload limit. Uploaded file names
  are sanitised. Scanned PDFs over 10 pages are rejected. There is no login, so it isn't meant to be exposed
  to the internet as is.
- **The API key** is read from `.env` (gitignored) and sent only to OpenRouter. Quote contents are sent to
  OpenRouter and the model provider, so real supplier documents need a provider agreement or a self-hosted
  model.
- **Scope.** One fixed RFQ, AED and USD only, units in the conversion table, and the grade check is an exact
  match (no equivalence table for grades).

## In a company setting

The same flow maps onto Microsoft Power Platform: Power Automate watches a mailbox or SharePoint folder for
quotes, AI Builder document processing does the extraction, and the normalisation rules run as a flow step or
an Azure Function. The comparison then lands in Excel or Dataverse for the buyer to approve.
