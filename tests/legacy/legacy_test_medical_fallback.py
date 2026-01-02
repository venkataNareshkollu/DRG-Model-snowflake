#!/usr/bin/env python3
"""
Tests for medical DRG fallback mechanism using dx_to_mdc.csv.
Tests U07.1 (COVID-19) which maps to MDC 25 (not explicitly supported).
"""

from engine import MSDRGGrouper
from models import Claim, PathType, SeverityTier


def test_u071_mcc():
    """Test Case: U07.1 with MCC severity."""
    print("\n" + "=" * 80)
    print("TEST: U07.1 + MCC")
    print("=" * 80)
    
    grouper = MSDRGGrouper()
    
    # Use an MCC code that is NOT excluded for U07.1
    # A021 is excluded by Appendix C for U07.1, so use E40 (MCC, not excluded)
    claim = Claim(
        principal_dx="U071",  # COVID-19
        secondary_dx=["E40"],  # MCC - Unspecified severe protein-calorie malnutrition (not excluded for U07.1)
        procedures=[]  # Medical path
    )
    
    result = grouper.group_claim(claim)
    
    print(f"\nPrincipal DX: {claim.principal_dx}")
    print(f"Secondary DX: {claim.secondary_dx} (MCC)")
    print(f"Procedures: {claim.procedures}")
    print(f"\nPath: {result.path_type.value}")
    print(f"DRG: {result.drg}")
    print(f"MDC: {result.mdc}")
    print(f"Severity: {result.severity_tier.value if result.severity_tier else 'N/A'}")
    print(f"Description: {result.final_drg_description}")
    
    # U07.1 maps to MDC 25, DRG ranges include 974-976
    # MCC should resolve to DRG 974
    passed = (
        result.path_type == PathType.MEDICAL and
        result.drg == "974" and
        result.mdc == "25" and
        result.severity_tier == SeverityTier.MCC
    )
    
    print(f"\n✅ PASS" if passed else "❌ FAIL")
    
    # Show key trace steps
    print("\nKey trace steps:")
    for step in result.trace:
        if "Fallback" in step.step or "Severity Selection" in step.step or "Final" in step.step:
            print(f"  {step.step}: {step.decision}")
    
    return passed


def test_u071_cc():
    """Test Case: U07.1 with CC severity."""
    print("\n" + "=" * 80)
    print("TEST: U07.1 + CC")
    print("=" * 80)
    
    grouper = MSDRGGrouper()
    
    claim = Claim(
        principal_dx="U071",  # COVID-19
        secondary_dx=["A000"],  # CC
        procedures=[]  # Medical path
    )
    
    result = grouper.group_claim(claim)
    
    print(f"\nPrincipal DX: {claim.principal_dx}")
    print(f"Secondary DX: {claim.secondary_dx} (CC)")
    print(f"Procedures: {claim.procedures}")
    print(f"\nPath: {result.path_type.value}")
    print(f"DRG: {result.drg}")
    print(f"Severity: {result.severity_tier.value if result.severity_tier else 'N/A'}")
    
    # CC should resolve to DRG 975
    passed = (
        result.path_type == PathType.MEDICAL and
        result.drg == "975" and
        result.severity_tier == SeverityTier.CC
    )
    
    print(f"\n✅ PASS" if passed else "❌ FAIL")
    return passed


def test_u071_non_cc():
    """Test Case: U07.1 with NON_CC severity."""
    print("\n" + "=" * 80)
    print("TEST: U07.1 + NON_CC")
    print("=" * 80)
    
    grouper = MSDRGGrouper()
    
    claim = Claim(
        principal_dx="U071",  # COVID-19
        secondary_dx=[],  # No secondary diagnoses
        procedures=[]  # Medical path
    )
    
    result = grouper.group_claim(claim)
    
    print(f"\nPrincipal DX: {claim.principal_dx}")
    print(f"Secondary DX: {claim.secondary_dx}")
    print(f"Procedures: {claim.procedures}")
    print(f"\nPath: {result.path_type.value}")
    print(f"DRG: {result.drg}")
    print(f"Severity: {result.severity_tier.value if result.severity_tier else 'N/A'}")
    
    # NON_CC should resolve to DRG 976
    passed = (
        result.path_type == PathType.MEDICAL and
        result.drg == "976" and
        result.severity_tier == SeverityTier.NON_CC
    )
    
    print(f"\n✅ PASS" if passed else "❌ FAIL")
    return passed


def test_fallback_trace():
    """Test that fallback mechanism produces correct trace."""
    print("\n" + "=" * 80)
    print("TEST: Fallback Trace Verification")
    print("=" * 80)
    
    grouper = MSDRGGrouper()
    
    claim = Claim(
        principal_dx="U071",
        secondary_dx=["A021"],
        procedures=[]
    )
    
    result = grouper.group_claim(claim)
    
    # Check for fallback trace steps
    has_fallback_step = any("Fallback" in step.step for step in result.trace)
    has_candidate_step = any("Candidate DRG Set" in step.step for step in result.trace)
    
    passed = has_fallback_step and has_candidate_step
    
    print(f"\nHas fallback step: {has_fallback_step}")
    print(f"Has candidate DRG set step: {has_candidate_step}")
    print(f"✅ PASS" if passed else "❌ FAIL")
    
    return passed


def main():
    """Run all fallback tests."""
    print("\n" + "=" * 80)
    print("MEDICAL DRG FALLBACK TEST SUITE")
    print("=" * 80)
    
    results = []
    
    try:
        results.append(("U07.1 + MCC", test_u071_mcc()))
        results.append(("U07.1 + CC", test_u071_cc()))
        results.append(("U07.1 + NON_CC", test_u071_non_cc()))
        results.append(("Fallback Trace", test_fallback_trace()))
    except Exception as e:
        print(f"\n❌ Test suite error: {e}")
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

