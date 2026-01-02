import os
import sys
import csv
from pathlib import Path

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
CORE = os.path.join(ROOT, "core")
if CORE not in sys.path:
    sys.path.insert(0, CORE)

from core.engine import MSDRGGrouper  # noqa: E402
from core.models import Claim  # noqa: E402


def test_b003_dx_to_mdc_rows():
    path = Path("data/normalized_tables/dx_to_mdc.csv")
    assert path.exists(), "dx_to_mdc.csv missing"
    rows = []
    with path.open() as f:
        reader = csv.DictReader(f)
        for r in reader:
            if r["icd10_cm_code"] == "B003":
                rows.append((r["mdc"], r["drg_ranges"]))
    assert set(rows) == {
        ("01", "023-024 075-076"),
        ("15", "791 793"),
        ("25", "974-976"),
    }


def test_b003_grouper_mdc_deterministic():
    g = MSDRGGrouper()
    claim = Claim(principal_dx="B003", secondary_dx=[], procedures=[])
    res = g.group_claim(claim)
    # Deterministic choice: should pick one MDC row; ensure it is in the allowed set
    assert res.mdc in {"01", "15", "25"}
    assert res.drg in {None, "999"} or res.drg.isdigit()

