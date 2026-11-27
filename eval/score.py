"""Measure extraction accuracy against the answer keys in data/truth/.

Field-level: each header field and each line field counts once. A line the model missed counts every one of
its fields as wrong; an extra line the model invented counts as one extra error.
A-D (used while writing the prompt) and E (hold-out, never used for prompt work) are reported apart.

Run: python -m eval.score            (uses the cached extractions in out/cache)
     python -m eval.score --fresh    (calls the API again, about USD 0.20)
"""

import json
import sys
from pathlib import Path

from qc.compare import compare
from qc.extract import MODEL, PROMPT_VERSION, extract, read_document, to_quote
from qc.normalise import is_cif
from qc.verify import squash, summary, verify

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RESULTS = ROOT / "results"
HEADER = ["quote_ref", "quote_date", "currency", "vat_treatment", "discount_pct", "validity_days", "is_cif"]
LINE = ["grade", "quantity", "unit", "unit_price", "line_total_printed", "lead_time", "rfq_units_per_quoted_unit"]


def same(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return abs(a - b) < 1e-6
    if isinstance(a, str) and isinstance(b, str):
        return squash(a) == squash(b)
    return a == b


def score_quote(got: dict, truth: dict) -> dict:
    errors, total = [], 0
    got, truth = dict(got), dict(truth)
    got["is_cif"], truth["is_cif"] = is_cif(got), is_cif(truth)
    for f in HEADER:
        total += 1
        if not same(got.get(f), truth[f]):
            errors.append({"field": f, "got": got.get(f), "expected": truth[f]})
    got_lines = {ln["rfq_line"]: ln for ln in got["lines"]}
    for t in truth["lines"]:
        g = got_lines.pop(t["rfq_line"], None)
        for f in LINE:
            total += 1
            if g is None or not same(g.get(f), t[f]):
                errors.append({"line": t["rfq_line"], "field": f, "got": g and g.get(f), "expected": t[f]})
    for n in got_lines:  # lines the model returned that the quote doesn't have
        total += 1
        errors.append({"line": n, "field": "extra_line"})
    return {"fields": total, "correct": total - len(errors), "errors": errors}


def pct(correct: int, total: int) -> float:
    return round(100 * correct / total, 1)


def main(fresh: bool = False) -> dict:
    rfq = json.loads((DATA / "rfq" / "RFQ-PR3-118.json").read_text())
    expected = json.loads((DATA / "truth" / "expected_comparison.json").read_text())
    (RESULTS / "extractions").mkdir(parents=True, exist_ok=True)
    per_quote, quotes = {}, []
    for qid in "ABCDE":
        truth = json.loads((DATA / "truth" / f"{qid}.json").read_text())
        doc = read_document(DATA / truth["file"])
        answer = extract(doc, rfq, use_cache=not fresh)
        (RESULTS / "extractions" / f"{qid}.json").write_text(json.dumps(answer, indent=2))
        quote = to_quote(answer, rfq, qid)
        quotes.append(quote)
        per_quote[qid] = score_quote(quote, truth) | {"doc_kind": doc["kind"],
                                                      "source_check": summary(verify(answer, doc))}
        per_quote[qid]["accuracy_pct"] = pct(per_quote[qid]["correct"], per_quote[qid]["fields"])

    def group(ids):
        c = sum(per_quote[i]["correct"] for i in ids)
        t = sum(per_quote[i]["fields"] for i in ids)
        return {"quotes": list(ids), "correct": c, "fields": t, "accuracy_pct": pct(c, t)}

    result = compare(rfq, quotes)
    winners = [ln["cheapest_compliant"] for ln in result["lines"]]
    want = [ln["cheapest_compliant"] for ln in expected["lines"]]
    out = {
        "model": MODEL, "prompt_version": PROMPT_VERSION,
        "dev_A_to_D": group("ABCD"), "holdout_E": group("E"), "all": group("ABCDE"),
        "end_to_end": {
            "winners_matching_answer_key": sum(a == b for a, b in zip(winners, want, strict=True)), "lines": len(want),
            "flags_matching_answer_key": result["flags"] == expected["flags"],
        },
        "per_quote": per_quote,
    }
    (RESULTS / "accuracy.json").write_text(json.dumps(out, indent=2))
    return out


if __name__ == "__main__":
    r = main(fresh="--fresh" in sys.argv)
    for k in ("dev_A_to_D", "holdout_E", "all"):
        print(f"{k:12} {r[k]['correct']}/{r[k]['fields']} fields = {r[k]['accuracy_pct']}%")
    for qid, q in r["per_quote"].items():
        print(f"  {qid} ({q['doc_kind']}): {q['correct']}/{q['fields']}  source check {q['source_check']}")
        for e in q["errors"]:
            print("     ", e)
    print("end to end:", r["end_to_end"])
