import json
import csv
from pathlib import Path
from core.engine import MSDRGGrouper
from core.models import Claim, SeverityTier, PathType

BASE = Path(__file__).parent
INPUTS = BASE / "test_inputs.json"
EXPECTED = BASE / "expected_outputs.json"
RESULTS_DIR = BASE / "results"
RESULTS_DIR.mkdir(exist_ok=True)

FULL_CSV = RESULTS_DIR / "drg_results_full.csv"
FAIL_CSV = RESULTS_DIR / "drg_failures_only.csv"
SUMMARY_CSV = RESULTS_DIR / "drg_results_summary.csv"


def load_cases():
    with open(INPUTS, "r", encoding="utf-8") as f:
        cases = json.load(f)
    with open(EXPECTED, "r", encoding="utf-8") as f:
        expected = json.load(f)
    return cases, expected


def run_case(grouper, case):
    poa = case.get("poa") or None
    claim = Claim(
        principal_dx=case["pdx"],
        secondary_dx=case.get("sdx", []),
        procedures=case.get("pcs", [])
    )
    res = grouper.group_claim(
        claim,
        poa_map=poa,
        gender=case.get("sex"),
        age_years=case.get("age"),
        discharge_disposition=case.get("discharge_disposition")
    )
    return res


def classify(case_id, res, exp):
    # Expected status can be OK or EXPECTED_999
    if exp["expected_status"] == "EXPECTED_999":
        return "EXPECTED_999" if res.drg == "999" else "FAIL"
    # Otherwise we expect a valid DRG
    if exp["expected_drg"].startswith("VALID_"):
        # Check path and MDC alignment only
        path_match = (res.path_type.value if res.path_type else None) == exp["expected_path"]
        mdc_match = (res.mdc == exp["expected_mdc"]) if exp["expected_mdc"] else True
        if res.drg != "999" and path_match and mdc_match:
            return "PASS"
        return "FAIL"
    # Exact DRG expected
    if res.drg == exp["expected_drg"]:
        return "PASS"
    return "FAIL"


def flatten_trace(res):
    if not res.trace:
        return ""
    # Concise trace: last step reason
    return res.trace[-1].reason or ""


def main():
    cases, expected = load_cases()
    g = MSDRGGrouper()

    full_rows = []
    fail_rows = []
    counts = {"PASS": 0, "EXPECTED_999": 0, "FAIL": 0}

    for case in cases:
        cid = case["case_id"]
        exp = expected[cid]
        res = run_case(g, case)
        status = classify(cid, res, exp)
        counts[status] = counts.get(status, 0) + 1
        row = {
            "case_id": cid,
            "expected_status": exp["expected_status"],
            "expected_mdc": exp["expected_mdc"],
            "expected_path": exp["expected_path"],
            "expected_severity": exp["expected_severity"],
            "expected_drg": exp["expected_drg"],
            "actual_drg": res.drg,
            "actual_mdc": res.mdc,
            "actual_path": res.path_type.value if res.path_type else None,
            "actual_severity": res.severity_tier.value if res.severity_tier else None,
            "status": status,
            "notes": exp["notes"],
            "trace_reason": flatten_trace(res)
        }
        full_rows.append(row)
        if status == "FAIL":
            fail_rows.append(row)

    # Write full CSV
    fieldnames = [
        "case_id","expected_status","expected_mdc","expected_path","expected_severity","expected_drg",
        "actual_drg","actual_mdc","actual_path","actual_severity","status","notes","trace_reason"
    ]
    with open(FULL_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(full_rows)

    # Write failures CSV
    with open(FAIL_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(fail_rows)

    # Summary CSV
    total = sum(counts.values())
    with open(SUMMARY_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["metric", "value"])
        writer.writeheader()
        writer.writerow({"metric": "PASS", "value": counts.get("PASS", 0)})
        writer.writerow({"metric": "EXPECTED_999", "value": counts.get("EXPECTED_999", 0)})
        writer.writerow({"metric": "FAIL", "value": counts.get("FAIL", 0)})
        writer.writerow({"metric": "TOTAL", "value": total})

    # Console summary
    print(f"PASS: {counts.get('PASS',0)}")
    print(f"EXPECTED_999: {counts.get('EXPECTED_999',0)}")
    print(f"FAIL: {counts.get('FAIL',0)}")
    print(f"TOTAL: {total}")


if __name__ == "__main__":
    main()
