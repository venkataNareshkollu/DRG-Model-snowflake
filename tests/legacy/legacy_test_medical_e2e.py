#!/usr/bin/env python3
"""
End-to-end tests for medical MS-DRG grouping.
Tests medical path resolution using extracted CMS mappings.
"""

from engine import MSDRGGrouper
from models import Claim, PathType, SeverityTier


def test_case_a_medical_non_cc():
    """Test Case A: Medical case with NON_CC severity."""
    print("\n" + "=" * 80)
    print("TEST CASE A: Medical NON_CC (MDC 08)")
    print("=" * 80)
    
    grouper = MSDRGGrouper()
    
    claim = Claim(
        principal_dx="M4000",  # Postural kyphosis
        secondary_dx=[],  # No secondary diagnoses
        procedures=[]  # No procedures = medical path
    )
    
    result = grouper.group_claim(claim)
    
    print(f"\nPrincipal DX: {claim.principal_dx}")
    print(f"Secondary DX: {claim.secondary_dx}")
    print(f"Procedures: {claim.procedures}")
    print(f"\nPath: {result.path_type.value}")
    print(f"DRG: {result.drg}")
    print(f"MDC: {result.mdc}")
    print(f"Severity: {result.severity_tier.value if result.severity_tier else 'N/A'}")
    print(f"Description: {result.final_drg_description}")
    
    passed = (
        result.path_type == PathType.MEDICAL and
        result.drg == "552" and
        result.mdc == "08" and
        result.severity_tier == SeverityTier.NON_CC
    )
    
    print(f"\n✅ PASS" if passed else "❌ FAIL")
    return passed


def test_case_b_medical_mcc():
    """Test Case B: Medical case with MCC severity."""
    print("\n" + "=" * 80)
    print("TEST CASE B: Medical MCC (MDC 08)")
    print("=" * 80)
    
    grouper = MSDRGGrouper()
    
    claim = Claim(
        principal_dx="M4000",  # Postural kyphosis
        secondary_dx=["A021"],  # MCC
        procedures=[]  # No procedures = medical path
    )
    
    result = grouper.group_claim(claim)
    
    print(f"\nPrincipal DX: {claim.principal_dx}")
    print(f"Secondary DX: {claim.secondary_dx} (MCC)")
    print(f"Procedures: {claim.procedures}")
    print(f"\nPath: {result.path_type.value}")
    print(f"DRG: {result.drg}")
    print(f"Severity: {result.severity_tier.value if result.severity_tier else 'N/A'}")
    print(f"Description: {result.final_drg_description}")
    
    passed = (
        result.path_type == PathType.MEDICAL and
        result.drg == "551" and
        result.severity_tier == SeverityTier.MCC
    )
    
    print(f"\n✅ PASS" if passed else "❌ FAIL")
    return passed


def test_case_c_medical_cc():
    """Test Case C: Medical case with CC severity."""
    print("\n" + "=" * 80)
    print("TEST CASE C: Medical CC (MDC 08)")
    print("=" * 80)
    
    grouper = MSDRGGrouper()
    
    claim = Claim(
        principal_dx="M4000",  # Postural kyphosis
        secondary_dx=["A000"],  # CC
        procedures=[]  # No procedures = medical path
    )
    
    result = grouper.group_claim(claim)
    
    print(f"\nPrincipal DX: {claim.principal_dx}")
    print(f"Secondary DX: {claim.secondary_dx} (CC)")
    print(f"Procedures: {claim.procedures}")
    print(f"\nPath: {result.path_type.value}")
    print(f"DRG: {result.drg}")
    print(f"Severity: {result.severity_tier.value if result.severity_tier else 'N/A'}")
    
    # Note: MDC 08 medical Back Problems only has MCC (551) and NON_CC (552) tiers
    # When severity is CC but no CC DRG exists, resolution should fail clearly
    passed = (
        result.path_type == PathType.MEDICAL and
        result.drg is None and
        result.severity_tier == SeverityTier.CC
    )
    
    # Check trace for failure reason
    final_steps = [s for s in result.trace if "Final Result" in s.step or "Medical" in s.step]
    if final_steps:
        print(f"\nResolution trace: {final_steps[-1].decision}")
        print(f"Reason: {final_steps[-1].reason}")
        # Check if error mentions CC DRG or resolution failed
        has_failure_message = any(
            "No CC DRG" in s.decision or 
            "No CC DRG" in s.reason or
            "failed" in s.decision.lower() or
            "failed" in s.reason.lower() or
            "No DRG assigned" in s.decision
            for s in final_steps
        )
        passed = passed and has_failure_message
    
    print(f"\n✅ PASS: CC severity correctly fails when no CC DRG exists" if passed else "❌ FAIL")
    return passed


def test_case_d_medical_different_dx():
    """Test Case D: Medical case with different diagnosis code."""
    print("\n" + "=" * 80)
    print("TEST CASE D: Medical Different DX (MDC 08)")
    print("=" * 80)
    
    grouper = MSDRGGrouper()
    
    claim = Claim(
        principal_dx="M2578",  # Osteophyte, vertebrae
        secondary_dx=["A021"],  # MCC
        procedures=[]  # No procedures = medical path
    )
    
    result = grouper.group_claim(claim)
    
    print(f"\nPrincipal DX: {claim.principal_dx}")
    print(f"Secondary DX: {claim.secondary_dx}")
    print(f"Procedures: {claim.procedures}")
    print(f"\nPath: {result.path_type.value}")
    print(f"DRG: {result.drg}")
    print(f"Severity: {result.severity_tier.value if result.severity_tier else 'N/A'}")
    
    passed = (
        result.path_type == PathType.MEDICAL and
        result.drg == "551" and  # MCC
        result.mdc == "08"
    )
    
    print(f"\n✅ PASS" if passed else "❌ FAIL")
    return passed


def test_case_e_unsupported_mdc():
    """Test Case E: Unsupported MDC (should fail clearly)."""
    print("\n" + "=" * 80)
    print("TEST CASE E: Unsupported MDC")
    print("=" * 80)
    
    grouper = MSDRGGrouper()
    
    # Use a diagnosis that maps to MDC 01 (not in our medical mappings)
    claim = Claim(
        principal_dx="G930",  # Cyst of brain (MDC 01)
        secondary_dx=[],
        procedures=[]  # No procedures = medical path
    )
    
    result = grouper.group_claim(claim)
    
    print(f"\nPrincipal DX: {claim.principal_dx}")
    print(f"MDC: {result.mdc}")
    print(f"Path: {result.path_type.value}")
    print(f"DRG: {result.drg}")
    
    # Check final trace step for unsupported MDC message
    final_steps = [s for s in result.trace if "Final Result" in s.step]
    has_unsupported_message = any(
        "not supported" in s.decision.lower() or 
        "Missing source file" in s.reason
        for s in final_steps
    )
    
    passed = (
        result.path_type == PathType.MEDICAL and
        result.drg is None and
        has_unsupported_message
    )
    
    print(f"\nFinal trace step: {final_steps[-1].decision if final_steps else 'N/A'}")
    print(f"✅ PASS: Unsupported MDC handled correctly" if passed else "❌ FAIL")
    return passed


def main():
    """Run all test cases."""
    print("\n" + "=" * 80)
    print("MEDICAL MS-DRG GROUPER TEST SUITE")
    print("=" * 80)
    
    results = []
    
    try:
        results.append(("Test A: Medical NON_CC", test_case_a_medical_non_cc()))
        results.append(("Test B: Medical MCC", test_case_b_medical_mcc()))
        results.append(("Test C: Medical CC", test_case_c_medical_cc()))
        results.append(("Test D: Different DX", test_case_d_medical_different_dx()))
        results.append(("Test E: Unsupported MDC", test_case_e_unsupported_mdc()))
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

