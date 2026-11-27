# Evaluation

## Test set

`scripts/make_samples.py` generates the RFQ, five supplier quotes and their answer keys from one table of
items and prices, so the keys are exactly what a perfect extractor should return. All companies, references
and prices are fictional, and each document carries a "SAMPLE DOCUMENT - FICTIONAL COMPANY" footer.

- **Development set, A-D**: three text PDFs in different layouts and one scanned letter. These were used while
  writing the prompt.
- **Held-out set, E**: a plain-text email in a format not seen during development. It was run only after the
  prompt was final, and the prompt was not changed afterwards.

## Metric

`eval/score.py` compares the extracted quote with the answer key field by field.

- Header fields (7): quote reference, date, currency, VAT treatment, discount, validity days, and whether
  the price basis is CIF.
- Line fields (7 per answer-key line): grade, quantity, unit, unit price, printed line total, lead time, and
  the unit conversion factor. The factor is computed in code but depends on the extracted unit and pack size.
- A line the model misses counts all its fields as wrong. A line the model invents counts as one extra error.
- Text is compared ignoring whitespace and case. Numbers must match exactly.

It also reports two end-to-end checks: whether the comparison built from the extracted data picks the same
winner per line as the answer key, and whether it raises the same flags.

## Results

`anthropic/claude-sonnet-5.5`, temperature 0, prompt version 1. Raw model answers for each run are in
`results/runs/`.

| Run | A-D fields | E fields (held out) | Winners | Flags |
| --- | --- | --- | --- | --- |
| 1 | 301 / 301 | 49 / 49 | 10 / 10 | 13 / 13 |
| 2 | 301 / 301 | 49 / 49 | 10 / 10 | 13 / 13 |
| 3 | 301 / 301 | 49 / 49 | 10 / 10 | 13 / 13 |

The source-text check found 355 of 357 stated values in their documents. Both misses are on the scanned quote D,
where OCR read "Validity: 21 days" as "2I days" and dropped a letter from "Jebel Ali". The extracted values
were correct; the check correctly declined to confirm them.

## Answer-key correction

The first held-out run returned no line totals for E, while the key listed totals such as 37,440.00. The email
gives unit rates only; the generator had filled `line_total_printed` with computed totals. The key was
corrected to `null` (the model was right). The prompt was not changed, and the expected comparison is
unaffected because E prints no totals to check.

## Limits

- Five documents, all generated from clean HTML, is a small and easy test set. It shows the pipeline works end
  to end and that the checks behave as designed. It does not estimate accuracy on real supplier paperwork:
  handwriting, multi-page scans, merged table cells, several quotes in one email, or quotes that answer a
  different revision of the RFQ.
- Zero errors means the error rate can't be estimated from this set: with 350 fields, an underlying error
  rate of about 1% would still produce no errors in a run about 3% of the time.
- Runs at temperature 0 are not guaranteed to be deterministic, which is why three fresh runs are reported.
