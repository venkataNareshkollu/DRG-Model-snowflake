"""
Load CSV data into data structures.
"""

import pandas as pd
from pathlib import Path
from typing import List
from config.paths import NORMALIZED_TABLES_DIR
from core.models import (
    DRGDefinition, PreMDCRule, SurgicalHierarchyEntry,
    CCExclusion
)


def load_dx_to_mdc(csv_path: str) -> pd.DataFrame:
    """Load dx_to_mdc.csv."""
    df = pd.read_csv(csv_path)
    # Normalize codes
    df['icd10_cm_code'] = df['icd10_cm_code'].str.upper().str.replace('.', '', regex=False).str.strip()
    return df


def load_drg_definitions(csv_path: str) -> List[DRGDefinition]:
    """Load drg_definitions.csv."""
    df = pd.read_csv(csv_path)
    definitions = []
    for _, row in df.iterrows():
        mdc_val = row['mdc']
        if pd.notna(mdc_val):
            # Handle both string and numeric MDC values
            if isinstance(mdc_val, float):
                mdc_str = f"{int(mdc_val):02d}"
            else:
                mdc_str = str(mdc_val).zfill(2) if str(mdc_val).strip() else ""
        else:
            mdc_str = ""
        definitions.append(DRGDefinition(
            drg=str(int(row['drg'])).zfill(3),
            mdc=mdc_str,
            medical_or_surgical=row['medical_or_surgical'],
            description=row['description']
        ))
    return definitions


def load_pre_mdc_rules(csv_path: str) -> List[PreMDCRule]:
    """Load pre_mdc_rules.csv."""
    df = pd.read_csv(csv_path)
    rules = []
    for _, row in df.iterrows():
        rules.append(PreMDCRule(
            code=row['code'].upper().replace('.', '').strip(),
            code_type=row['code_type'],
            pre_mdc_drg=str(row['pre_mdc_drg']).zfill(3)
        ))
    return rules


def load_surgical_hierarchy(csv_path: str) -> List[SurgicalHierarchyEntry]:
    """Load surgical_hierarchy.csv."""
    df = pd.read_csv(csv_path)
    entries = []
    for _, row in df.iterrows():
        entries.append(SurgicalHierarchyEntry(
            mdc=str(row['mdc']).zfill(2),
            rank=int(row['rank']),
            drg=str(row['drg']),
            description=row['description']
        ))
    return entries


def load_cc_exclusions(csv_path: str) -> List[CCExclusion]:
    """Load cc_exclusion.csv."""
    df = pd.read_csv(csv_path)
    exclusions = []
    for _, row in df.iterrows():
        pdx = str(row['pdx_code']).upper().replace('.', '').strip() if pd.notna(row['pdx_code']) else ""
        sdx = str(row['sdx_code']).upper().replace('.', '').strip() if pd.notna(row['sdx_code']) else ""
        if pdx and sdx:
            exclusions.append(CCExclusion(
                pdx_code=pdx,
                sdx_code=sdx
            ))
    return exclusions


def load_unrelated_or_rules(csv_path: str) -> pd.DataFrame:
    """Load unrelated_or_rules.csv."""
    return pd.read_csv(csv_path)


def load_all_data(data_dir: str = str(NORMALIZED_TABLES_DIR)) -> dict:
    """Load all CSV data."""
    base_path = Path(data_dir)
    
    return {
        'dx_to_mdc': load_dx_to_mdc(str(base_path / "dx_to_mdc.csv")),
        'drg_definitions': load_drg_definitions(str(base_path / "drg_definitions.csv")),
        'pre_mdc_rules': load_pre_mdc_rules(str(base_path / "pre_mdc_rules.csv")),
        'hierarchy_entries': load_surgical_hierarchy(str(base_path / "surgical_hierarchy.csv")),
        'cc_exclusions': load_cc_exclusions(str(base_path / "cc_exclusion.csv")),
        'unrelated_or_rules': load_unrelated_or_rules(str(base_path / "unrelated_or_rules.csv"))
    }

