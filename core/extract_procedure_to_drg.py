#!/usr/bin/env python3
"""
Deterministic parser for CMS Appendix E (Procedure Code / MS-DRG Index) v43.
- One row per (PCS code, MDC, DRG range)
- or_flag from '*' (NON_OR) else OR
- cluster_flag from '+'
- No inference or guessing; only parsed rows are emitted.
"""

import re
import csv
from pathlib import Path
from typing import List, Tuple

SOURCE = "CMS_APPENDIX_E_V43"


def normalize_code(code: str) -> str:
    """Normalize code: uppercase, remove dots."""
    return code.upper().replace(".", "").strip()


def parse_drg_range(drg_str: str) -> Tuple[int, int]:
    """Parse DRG range string to start/end integers."""
    drg_str = drg_str.strip()
    if "-" in drg_str:
        parts = drg_str.split("-")
        if len(parts) != 2:
            raise ValueError(f"Invalid DRG range format: {drg_str}")
        start = int(parts[0].strip())
        end = int(parts[1].strip())
    else:
        start = int(drg_str)
        end = start
    return start, end


def extract_procedure_to_drg_mapping(filepath: str) -> List[dict]:
    """
    Extract procedure-to-DRG-family mapping from Appendix E (Procedure Code/MS-DRG Index).
    - OR vs NON_OR from '*' suffix
    - cluster_flag from '+' suffix
    - One row per PCS/MDC/DRG range
    """
    mappings: List[dict] = []

    with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
        lines = f.readlines()

    current_pcs = None
    current_or_flag = None
    current_cluster_flag = None

    new_code_re = re.compile(r"^\s*([0-9A-Z][0-9A-Z0-9]{6})([*+])?\s+(\d{2})\s+(\d{3}(?:-\d{3})?)\b")
    cont_re = re.compile(r"^\s+(\d{2})\s+(\d{3}(?:-\d{3})?)\b")

    for raw in lines:
        line = raw.rstrip("\n")

        m = new_code_re.match(line)
        if m:
            pcs_code = normalize_code(m.group(1))
            suffix = m.group(2) or ""
            mdc = m.group(3)
            drg_str = m.group(4)

            if len(pcs_code) != 7:
                current_pcs = None
                continue

            or_flag = "NON_OR" if suffix == "*" else "OR"
            cluster_flag = "Y" if suffix == "+" else "N"

            try:
                drg_start, drg_end = parse_drg_range(drg_str)
            except ValueError:
                current_pcs = None
                continue

            mappings.append({
                "pcs_code": pcs_code,
                "mdc": mdc,
                "drg_start": drg_start,
                "drg_end": drg_end,
                "or_flag": or_flag,
                "cluster_flag": cluster_flag,
                "source": SOURCE,
            })

            current_pcs = pcs_code
            current_or_flag = or_flag
            current_cluster_flag = cluster_flag
            continue

        cm = cont_re.match(line)
        if cm and current_pcs:
            mdc = cm.group(1)
            drg_str = cm.group(2)
            try:
                drg_start, drg_end = parse_drg_range(drg_str)
            except ValueError:
                continue
            mappings.append({
                "pcs_code": current_pcs,
                "mdc": mdc,
                "drg_start": drg_start,
                "drg_end": drg_end,
                "or_flag": current_or_flag,
                "cluster_flag": current_cluster_flag,
                "source": SOURCE,
            })

    return mappings


def write_csv(mappings: List[dict], output_path: str):
    fieldnames = ["pcs_code", "mdc", "drg_start", "drg_end", "or_flag", "cluster_flag", "source"]
    with open(output_path, "w", newline="", encoding="utf-8") as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        writer.writeheader()
        for row in mappings:
            writer.writerow(row)


def main():
    base_dir = Path(__file__).parent
    input_path = base_dir / "raw_cms_txt" / "Appendix E Procedure Code MS-DRG Index v43.txt"
    output_path = base_dir / "normalized_tables" / "procedure_to_drg_family.csv"

    mappings = extract_procedure_to_drg_mapping(str(input_path))
    write_csv(mappings, str(output_path))


if __name__ == "__main__":
    main()
