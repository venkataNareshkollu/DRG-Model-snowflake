#!/usr/bin/env python3
"""
Test cases for CC/MCC severity determination.
"""

from models import Claim, GroupingResult, PathType, SeverityTier, CCExclusion
from severity import SeverityGrouper
import pandas as pd


def normalize_code(code: str) -> str:
    """Normalize code."""
    return code.upper().replace(".", "").strip()


def load_cc_exclusions(csv_path: str):
    """Load CC exclusions."""
    df = pd.read_csv(csv_path)
    exclusions = []
    for _, row in df.iterrows():
        pdx = str(row['pdx_code']).upper().replace('.', '').strip() if pd.notna(row['pdx_code']) else ""
        sdx = str(row['sdx_code']).upper().replace('.', '').strip() if pd.notna(row['sdx_code']) else ""
        if pdx and sdx:
            exclusions.append(CCExclusion(pdx_code=pdx, sdx_code=sdx))
    return exclusions


def test_case_1_mcc():
    """Test Case 1: MCC severity - secondary DX in MCC list."""
    print("=" * 80)
    print("TEST CASE 1: MCC Severity")
    print("=" * 80)
    
    # Load data
    exclusions = load_cc_exclusions("normalized_tables/cc_exclusion.csv")
    grouper = SeverityGrouper(cc_exclusions=exclusions)
    
    # Create claim with MCC secondary DX
    # A021 is in MCC list (Salmonella sepsis)
    claim = Claim(
        principal_dx="A000",  # Cholera
        secondary_dx=["A021"],  # Salmonella sepsis (MCC)
        procedures=[]
    )
    
    result = GroupingResult(
        drg=None,
        mdc=None,
        severity_tier=None,
        path_type=PathType.MEDICAL,
        trace=[]
    )
    
    severity = grouper.determine_severity(claim, "371", result)
    
    print(f"\nPrincipal DX: {claim.principal_dx}")
    print(f"Secondary DX: {claim.secondary_dx}")
    print(f"\nExpected: MCC")
    print(f"Actual: {severity.value}")
    print(f"\n✅ PASS" if severity == SeverityTier.MCC else "❌ FAIL")
    
    print("\nDecision Trace:")
    for i, step in enumerate(result.trace, 1):
        print(f"  {i}. {step.step}: {step.decision}")
    
    return severity == SeverityTier.MCC


def test_case_2_cc():
    """Test Case 2: CC severity - secondary DX in CC list (no MCC)."""
    print("\n" + "=" * 80)
    print("TEST CASE 2: CC Severity")
    print("=" * 80)
    
    # Load data
    exclusions = load_cc_exclusions("normalized_tables/cc_exclusion.csv")
    grouper = SeverityGrouper(cc_exclusions=exclusions)
    
    # Create claim with CC secondary DX
    # A000 is in CC list (Cholera)
    claim = Claim(
        principal_dx="I2101",  # STEMI
        secondary_dx=["A000"],  # Cholera (CC)
        procedures=[]
    )
    
    result = GroupingResult(
        drg=None,
        mdc=None,
        severity_tier=None,
        path_type=PathType.MEDICAL,
        trace=[]
    )
    
    severity = grouper.determine_severity(claim, "280", result)
    
    print(f"\nPrincipal DX: {claim.principal_dx}")
    print(f"Secondary DX: {claim.secondary_dx}")
    print(f"\nExpected: CC")
    print(f"Actual: {severity.value}")
    print(f"\n✅ PASS" if severity == SeverityTier.CC else "❌ FAIL")
    
    print("\nDecision Trace:")
    for i, step in enumerate(result.trace, 1):
        print(f"  {i}. {step.step}: {step.decision}")
    
    return severity == SeverityTier.CC


def test_case_3_exclusion():
    """Test Case 3: CC exclusion - secondary DX excluded per Appendix C."""
    print("\n" + "=" * 80)
    print("TEST CASE 3: CC Exclusion (Appendix C)")
    print("=" * 80)
    
    # Load data to find a real exclusion case
    excl_df = pd.read_csv("normalized_tables/cc_exclusion.csv")
    cc_codes = set(pd.read_csv("normalized_tables/cc_list.csv")["icd10_cm_code"])
    
    # Find a PDX-SDX pair where SDX is in CC list
    for _, row in excl_df.iterrows():
        pdx = str(row['pdx_code']).upper().replace('.', '').strip()
        sdx = str(row['sdx_code']).upper().replace('.', '').strip()
        if sdx in cc_codes:
            test_pdx = pdx
            test_sdx = sdx
            break
    else:
        print("⚠️  Could not find suitable exclusion test case")
        return False
    
    # Load data
    exclusions = load_cc_exclusions("normalized_tables/cc_exclusion.csv")
    grouper = SeverityGrouper(cc_exclusions=exclusions)
    
    # Create claim with excluded CC
    claim = Claim(
        principal_dx=test_pdx,  # Principal DX that causes exclusion
        secondary_dx=[test_sdx],  # Secondary DX that is CC but excluded
        procedures=[]
    )
    
    result = GroupingResult(
        drg=None,
        mdc=None,
        severity_tier=None,
        path_type=PathType.MEDICAL,
        trace=[]
    )
    
    severity = grouper.determine_severity(claim, "082", result)
    
    print(f"\nPrincipal DX: {claim.principal_dx}")
    print(f"Secondary DX: {claim.secondary_dx}")
    print(f"\nExpected: NON_CC (excluded per Appendix C)")
    print(f"Actual: {severity.value}")
    
    # Check if exclusion was applied
    exclusion_applied = any("Excluded" in step.decision for step in result.trace)
    print(f"\nExclusion applied: {exclusion_applied}")
    print(f"\n✅ PASS" if severity == SeverityTier.NON_CC and exclusion_applied else "❌ FAIL")
    
    print("\nDecision Trace:")
    for i, step in enumerate(result.trace, 1):
        print(f"  {i}. {step.step}: {step.decision}")
        if step.data:
            print(f"     Data: {step.data}")
    
    return severity == SeverityTier.NON_CC and exclusion_applied


def main():
    """Run all test cases."""
    print("\n" + "=" * 80)
    print("SEVERITY DETERMINATION TEST SUITE")
    print("=" * 80)
    
    results = []
    
    try:
        results.append(("Test 1: MCC", test_case_1_mcc()))
        results.append(("Test 2: CC", test_case_2_cc()))
        results.append(("Test 3: Exclusion", test_case_3_exclusion()))
    except Exception as e:
        print(f"\n❌ ERROR: {e}")
        import traceback
        traceback.print_exc()
        return
    
    print("\n" + "=" * 80)
    print("TEST SUMMARY")
    print("=" * 80)
    for test_name, passed in results:
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"{test_name}: {status}")
    
    all_passed = all(passed for _, passed in results)
    print(f"\nOverall: {'✅ ALL TESTS PASSED' if all_passed else '❌ SOME TESTS FAILED'}")


if __name__ == "__main__":
    main()

