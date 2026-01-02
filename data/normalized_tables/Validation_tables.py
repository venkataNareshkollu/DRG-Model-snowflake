import pandas as pd
from pathlib import Path

BASE = Path("normalized_tables")

files = {
    "dx_to_mdc.csv": ["icd10_cm_code", "mdc", "drg_ranges"],
    "drg_definitions.csv": ["drg", "mdc", "medical_or_surgical", "description"],
    "pre_mdc_rules.csv": ["code", "code_type", "pre_mdc_drg"],
    "surgical_hierarchy.csv": ["mdc", "rank", "drg", "description"],
    "cc_exclusion.csv": ["pdx_code", "sdx_code"],
    "unrelated_or_rules.csv": ["drg", "mcc_required", "cc_required", "extensive_or_flag"],
}

print("=== SCHEMA VALIDATION ===")

for fname, cols in files.items():
    df = pd.read_csv(BASE / fname)
    missing = set(cols) - set(df.columns)
    print(f"\n{fname}")
    print("Rows:", len(df))
    if missing:
        print("❌ Missing columns:", missing)
    else:
        print("✅ Schema OK")

print("\n=== PRE-MDC VALIDATION ===")

pre = pd.read_csv(BASE / "pre_mdc_rules.csv")

# PCS vs DX distribution
print(pre["code_type"].value_counts())

# Validate code lengths
invalid_pcs = pre[(pre.code_type == "PCS") & (pre.code.str.len() != 7)]
invalid_dx = pre[(pre.code_type == "DX") & (pre.code.str.len() < 3)]

print("Invalid PCS rows:", len(invalid_pcs))
print("Invalid DX rows:", len(invalid_dx))

# DRG sanity
print("Unique Pre-MDC DRGs:", sorted(pre.pre_mdc_drg.unique()))
