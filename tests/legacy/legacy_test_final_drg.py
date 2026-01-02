#!/usr/bin/env python3
"""
Test cases for Final DRG Resolver.
"""

from final_drg import FinalDRGResolver
from hierarchy import SurgicalHierarchyEngine


def test_case_1_mcc_resolution():
    """Test Case 1: Known family 031-033 resolves to correct DRG by severity (MCC)."""
    print("=" * 80)
    print("TEST CASE 1: MCC Resolution (DRG Family 031-033)")
    print("=" * 80)
    
    resolver = FinalDRGResolver()
    
    # DRG family 031-033:
    # - DRG 31: "with MCC"
    # - DRG 32: "with CC"
    # - DRG 33: "without CC/MCC"
    
    result = resolver.resolve_surgical_final_drg(
        mdc="01",
        selected_family_drg=31,
        severity="MCC",
        candidate_drg_set={31, 32, 33}
    )
    
    print(f"\nMDC: 01")
    print(f"Family DRG: 31 (031-033)")
    print(f"Severity: MCC")
    print(f"Candidate DRGs: {{31, 32, 33}}")
    print(f"\nExpected: DRG 31 (with MCC)")
    print(f"Actual: DRG {result.final_drg}")
    print(f"Description: {result.description}")
    print(f"\n✅ PASS" if result.final_drg == 31 else "❌ FAIL")
    
    print("\nDecision Trace:")
    for i, step in enumerate(result.decision_trace, 1):
        print(f"  {i}. {step['step']}: {step['decision']}")
    
    return result.final_drg == 31


def test_case_2_cc_resolution():
    """Test Case 2: CC resolution (DRG Family 031-033)."""
    print("\n" + "=" * 80)
    print("TEST CASE 2: CC Resolution (DRG Family 031-033)")
    print("=" * 80)
    
    resolver = FinalDRGResolver()
    
    result = resolver.resolve_surgical_final_drg(
        mdc="01",
        selected_family_drg=31,
        severity="CC",
        candidate_drg_set={31, 32, 33}
    )
    
    print(f"\nMDC: 01")
    print(f"Family DRG: 31 (031-033)")
    print(f"Severity: CC")
    print(f"\nExpected: DRG 32 (with CC)")
    print(f"Actual: DRG {result.final_drg}")
    print(f"Description: {result.description}")
    print(f"\n✅ PASS" if result.final_drg == 32 else "❌ FAIL")
    
    return result.final_drg == 32


def test_case_3_non_cc_resolution():
    """Test Case 3: NON_CC resolution (DRG Family 031-033)."""
    print("\n" + "=" * 80)
    print("TEST CASE 3: NON_CC Resolution (DRG Family 031-033)")
    print("=" * 80)
    
    resolver = FinalDRGResolver()
    
    result = resolver.resolve_surgical_final_drg(
        mdc="01",
        selected_family_drg=31,
        severity="NON_CC",
        candidate_drg_set={31, 32, 33}
    )
    
    print(f"\nMDC: 01")
    print(f"Family DRG: 31 (031-033)")
    print(f"Severity: NON_CC")
    print(f"\nExpected: DRG 33 (without CC/MCC)")
    print(f"Actual: DRG {result.final_drg}")
    print(f"Description: {result.description}")
    print(f"\n✅ PASS" if result.final_drg == 33 else "❌ FAIL")
    
    return result.final_drg == 33


def test_case_4_severity_priority():
    """Test Case 4: Ensure MCC > CC > NON_CC priority."""
    print("\n" + "=" * 80)
    print("TEST CASE 4: Severity Priority (MCC > CC > NON_CC)")
    print("=" * 80)
    
    resolver = FinalDRGResolver()
    
    # Test all three severities for same family
    mcc_result = resolver.resolve_surgical_final_drg(
        mdc="01", selected_family_drg=31, severity="MCC", candidate_drg_set={31, 32, 33}
    )
    cc_result = resolver.resolve_surgical_final_drg(
        mdc="01", selected_family_drg=31, severity="CC", candidate_drg_set={31, 32, 33}
    )
    non_cc_result = resolver.resolve_surgical_final_drg(
        mdc="01", selected_family_drg=31, severity="NON_CC", candidate_drg_set={31, 32, 33}
    )
    
    print(f"\nMCC → DRG {mcc_result.final_drg}")
    print(f"CC → DRG {cc_result.final_drg}")
    print(f"NON_CC → DRG {non_cc_result.final_drg}")
    
    # Verify they're different and in correct order
    passed = (
        mcc_result.final_drg == 31 and
        cc_result.final_drg == 32 and
        non_cc_result.final_drg == 33 and
        mcc_result.final_drg < cc_result.final_drg < non_cc_result.final_drg
    )
    
    print(f"\n✅ PASS" if passed else "❌ FAIL")
    return passed


def test_case_5_ambiguous_family():
    """Test Case 5: Ambiguous family fails loudly."""
    print("\n" + "=" * 80)
    print("TEST CASE 5: Ambiguous Family Fails Loudly")
    print("=" * 80)
    
    resolver = FinalDRGResolver()
    
    # Try with a family that doesn't exist or has issues
    try:
        result = resolver.resolve_surgical_final_drg(
            mdc="01",
            selected_family_drg=999,  # Non-existent DRG
            severity="MCC",
            candidate_drg_set={999}  # Not in actual definitions
        )
        print(f"\n❌ FAIL: Should have raised ValueError, but got DRG {result.final_drg}")
        return False
    except ValueError as e:
        print(f"\n✅ PASS: Correctly raised ValueError")
        print(f"  Error: {e}")
        return True
    except Exception as e:
        print(f"\n❌ FAIL: Raised unexpected exception: {type(e).__name__}: {e}")
        return False


def test_case_6_integration_with_hierarchy():
    """Test Case 6: Integration with hierarchy engine."""
    print("\n" + "=" * 80)
    print("TEST CASE 6: Integration with Hierarchy Engine")
    print("=" * 80)
    
    hier_engine = SurgicalHierarchyEngine()
    drg_resolver = FinalDRGResolver()
    
    # Resolve hierarchy
    hier_result = hier_engine.resolve(mdc="01", or_procedures=["0016070"])
    
    if hier_result.selected_drg_family is None:
        print("❌ FAIL: Hierarchy resolution failed")
        return False
    
    print(f"Hierarchy result: Family DRG {hier_result.selected_drg_family}, Rank {hier_result.rank}")
    
    # Get candidate DRG set from procedure mapping
    # For procedure 0016070 in MDC 01, it maps to DRGs 31-33
    candidate_drgs = {31, 32, 33}
    
    # Resolve final DRG for each severity
    for severity in ["MCC", "CC", "NON_CC"]:
        try:
            final_result = drg_resolver.resolve_surgical_final_drg(
                mdc="01",
                selected_family_drg=hier_result.selected_drg_family,
                severity=severity,
                candidate_drg_set=candidate_drgs
            )
            print(f"  {severity} → DRG {final_result.final_drg}")
        except Exception as e:
            print(f"  ❌ FAIL: {severity} resolution failed: {e}")
            return False
    
    print(f"\n✅ PASS")
    return True


def main():
    """Run all test cases."""
    print("\n" + "=" * 80)
    print("FINAL DRG RESOLVER TEST SUITE")
    print("=" * 80)
    
    results = []
    
    try:
        results.append(("Test 1: MCC Resolution", test_case_1_mcc_resolution()))
        results.append(("Test 2: CC Resolution", test_case_2_cc_resolution()))
        results.append(("Test 3: NON_CC Resolution", test_case_3_non_cc_resolution()))
        results.append(("Test 4: Severity Priority", test_case_4_severity_priority()))
        results.append(("Test 5: Ambiguous Family", test_case_5_ambiguous_family()))
        results.append(("Test 6: Integration", test_case_6_integration_with_hierarchy()))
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

