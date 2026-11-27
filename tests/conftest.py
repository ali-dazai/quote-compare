import json
from pathlib import Path

import pytest

DATA = Path(__file__).resolve().parents[1] / "data"


@pytest.fixture(scope="session")
def rfq() -> dict:
    return json.loads((DATA / "rfq" / "RFQ-PR3-118.json").read_text())


@pytest.fixture(scope="session")
def truth() -> dict:
    return {k: json.loads((DATA / "truth" / f"{k}.json").read_text()) for k in "ABCDE"}


@pytest.fixture(scope="session")
def expected() -> dict:
    return json.loads((DATA / "truth" / "expected_comparison.json").read_text())
