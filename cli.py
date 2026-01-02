#!/usr/bin/env python3
"""
Command-line interface for MS-DRG grouper.
"""

import sys
import json
from pathlib import Path
from core.models import Claim
from core.engine import MSDRGGrouper
from core.load_data import load_all_data


def normalize_code(code: str) -> str:
    """Normalize code."""
    return code.upper().replace(".", "").strip()


def main():
    """Main CLI function."""
    if len(sys.argv) < 2:
        print("Usage: python cli.py <principal_dx> [secondary_dx1] [secondary_dx2] ... [--procedures proc1 proc2 ...]")
        print("\nExample:")
        print("  python cli.py A000 B001 B002 --procedures 02YA0Z0")
        print("  python cli.py I2101 --procedures")
        sys.exit(1)
    
    # Parse arguments
    principal_dx = normalize_code(sys.argv[1])
    secondary_dx = []
    procedures = []
    
    i = 2
    while i < len(sys.argv):
        arg = sys.argv[i]
        if arg == "--procedures":
            i += 1
            while i < len(sys.argv) and not sys.argv[i].startswith("--"):
                procedures.append(normalize_code(sys.argv[i]))
                i += 1
            continue
        else:
            secondary_dx.append(normalize_code(arg))
        i += 1
    
    # Create claim
    claim = Claim(
        principal_dx=principal_dx,
        secondary_dx=secondary_dx,
        procedures=procedures
    )
    
    print("=" * 80)
    print("MS-DRG GROUPER")
    print("=" * 80)
    print(f"\nPrincipal DX: {claim.principal_dx}")
    print(f"Secondary DX: {claim.secondary_dx}")
    print(f"Procedures: {claim.procedures}")
    print()
    
    # Load data
    print("Loading data...")
    try:
        data = load_all_data()
        print("✓ Data loaded successfully")
    except Exception as e:
        print(f"✗ Error loading data: {e}")
        sys.exit(1)
    
    # Create grouper
    grouper = MSDRGGrouper(
        dx_to_mdc_df=data['dx_to_mdc'],
        drg_definitions=data['drg_definitions'],
        pre_mdc_rules=data['pre_mdc_rules'],
        hierarchy_entries=data['hierarchy_entries'],
        cc_exclusions=data['cc_exclusions'],
        unrelated_or_rules_df=data['unrelated_or_rules']
    )
    
    # Group claim
    print("\nGrouping claim...")
    print("-" * 80)
    result = grouper.group(claim)
    
    # Print results
    print("\n" + "=" * 80)
    print("GROUPING RESULT")
    print("=" * 80)
    print(f"\nDRG: {result.drg}")
    print(f"MDC: {result.mdc}")
    print(f"Severity: {result.severity_tier.value if result.severity_tier else 'N/A'}")
    print(f"Path: {result.path_type.value}")
    
    # Print trace
    print("\n" + "=" * 80)
    print("DECISION TRACE")
    print("=" * 80)
    for i, step in enumerate(result.trace, 1):
        print(f"\n{i}. {step.step}")
        print(f"   Decision: {step.decision}")
        print(f"   Reason: {step.reason}")
        if step.data:
            print(f"   Data: {json.dumps(step.data, indent=6)}")
    
    print("\n" + "=" * 80)


if __name__ == "__main__":
    main()

