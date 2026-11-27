"""Run the whole flow for a set of quote files: read, extract (LLM), verify, normalise and compare, Excel.

CLI: python -m qc.pipeline [quote files...] [-o out/comparison.xlsx]   (default: the sample quotes)
"""

import argparse
import json
import string
from pathlib import Path

from qc.compare import compare
from qc.excel import build_workbook
from qc.extract import extract, read_document, to_quote
from qc.verify import verify

ROOT = Path(__file__).resolve().parents[1]
RFQ_FILE = ROOT / "data" / "rfq" / "RFQ-PR3-118.json"
SAMPLES = sorted((ROOT / "data" / "quotes").glob("*.pdf")) + sorted((ROOT / "data" / "holdout").glob("*.txt"))


def load_rfq() -> dict:
    return json.loads(RFQ_FILE.read_text())


def run(paths: list[Path], rfq: dict, on_progress=None) -> dict:
    """Quotes get IDs A, B, C... in the order given."""
    if len(paths) > len(string.ascii_uppercase):
        raise ValueError(f"At most {len(string.ascii_uppercase)} quotes per comparison")
    quotes, checked, docs = [], {}, {}
    for qid, path in zip(string.ascii_uppercase[:len(paths)], paths, strict=True):
        if on_progress:
            on_progress(qid, Path(path).name)
        doc = read_document(path)
        answer = extract(doc, rfq)
        quotes.append(to_quote(answer, rfq, qid))
        checked[qid] = verify(answer, doc)
        docs[qid] = {"name": doc["name"], "kind": doc["kind"]}
    result = compare(rfq, quotes)
    return {"rfq": rfq, "quotes": quotes, "checked": checked, "docs": docs, "result": result,
            "excel": build_workbook(rfq, quotes, result, checked)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*", type=Path)
    ap.add_argument("-o", "--out", type=Path, default=ROOT / "out" / "comparison.xlsx")
    args = ap.parse_args()
    out = run(args.files or SAMPLES, load_rfq(), lambda q, n: print("reading", q, n))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(out["excel"])
    print("winners:", [ln["cheapest_compliant"] for ln in out["result"]["lines"]], "->", args.out)
