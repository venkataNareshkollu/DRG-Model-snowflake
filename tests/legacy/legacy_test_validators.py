#!/usr/bin/env python3
"""
Tests for claim validators and demographic validation.
"""

from models import Claim
from engine import MSDRGGrouper
from validators import ClaimValidator
from demographics import DemographicValidator


def test_missing_principal_dx():
    """Test: Missing PDx → DRG 999"""
    print("=" * 80)
    print("TEST: Missing Principal Diagnosis → DRG 999")
    print("=" * 80)
    
    grouper = MSDRGGrouper()
    
    # Create claim with empty principal DX
    claim = Claim(
        principal_dx="",
        secondary_dx=[],
        procedures=[]
    )
    
    result = grouper.group_claim(claim)
    
    print(f"\nPrincipal DX: '{claim.principal_dx}'")
    print(f"Expected: DRG 999")
    print(f"Actual: DRG {result.drg}")
    
    passed = result.drg == "999"
    print(f"\n✅ PASS" if passed else "❌ FAIL")
    
    if result.trace:
        print("\nTrace:")
        for step in result.trace:
            print(f"  - {step.step}: {step.decision}")
    
    return passed


def test_invalid_icd_format():
    """Test: Invalid ICD format → DRG 999"""
    print("\n" + "=" * 80)
    print("TEST: Invalid ICD-10-CM Format → DRG 999")
    print("=" * 80)
    
    grouper = MSDRGGrouper()
    
    # Create claim with invalid ICD format (too short)
    claim = Claim(
        principal_dx="AB",  # Too short, must be 3-7 characters
        secondary_dx=[],
        procedures=[]
    )
    
    result = grouper.group_claim(claim)
    
    print(f"\nPrincipal DX: '{claim.principal_dx}'")
    print(f"Expected: DRG 999")
    print(f"Actual: DRG {result.drg}")
    
    passed = result.drg == "999"
    print(f"\n✅ PASS" if passed else "❌ FAIL")
    
    if result.trace:
        print("\nTrace:")
        for step in result.trace:
            print(f"  - {step.step}: {step.decision}")
    
    return passed


def test_invalid_pcs_format():
    """Test: Invalid PCS format → DRG 999"""
    print("\n" + "=" * 80)
    print("TEST: Invalid ICD-10-PCS Format → DRG 999")
    print("=" * 80)
    
    grouper = MSDRGGrouper()
    
    # Create claim with invalid PCS format (wrong length)
    claim = Claim(
        principal_dx="I2101",  # Valid DX
        secondary_dx=[],
        procedures=["00160"]  # Too short, must be exactly 7 characters
    )
    
    result = grouper.group_claim(claim)
    
    print(f"\nPrincipal DX: {claim.principal_dx}")
    print(f"Procedures: {claim.procedures}")
    print(f"Expected: DRG 999")
    print(f"Actual: DRG {result.drg}")
    
    passed = result.drg == "999"
    print(f"\n✅ PASS" if passed else "❌ FAIL")
    
    if result.trace:
        print("\nTrace:")
        for step in result.trace:
            print(f"  - {step.step}: {step.decision}")
    
    return passed


def test_invalid_secondary_dx():
    """Test: Invalid secondary DX → DRG 999"""
    print("\n" + "=" * 80)
    print("TEST: Invalid Secondary Diagnosis Format → DRG 999")
    print("=" * 80)
    
    grouper = MSDRGGrouper()
    
    # Create claim with invalid secondary DX
    claim = Claim(
        principal_dx="I2101",  # Valid DX
        secondary_dx=["XY"],  # Invalid format
        procedures=[]
    )
    
    result = grouper.group_claim(claim)
    
    print(f"\nPrincipal DX: {claim.principal_dx}")
    print(f"Secondary DX: {claim.secondary_dx}")
    print(f"Expected: DRG 999")
    print(f"Actual: DRG {result.drg}")
    
    passed = result.drg == "999"
    print(f"\n✅ PASS" if passed else "❌ FAIL")
    
    return passed


def test_male_ob_drg():
    """Test: Male + OB DRG → DRG 999"""
    print("\n" + "=" * 80)
    print("TEST: Male Patient + OB DRG → DRG 999")
    print("=" * 80)
    
    grouper = MSDRGGrouper()
    
    # OB case that would normally resolve to DRG 785
    claim = Claim(
        principal_dx="O82",  # Single delivery by cesarean section
        secondary_dx=[],
        procedures=["10D00Z0"]  # Extraction of Products of Conception
    )
    
    # Group with male gender
    result = grouper.group_claim(claim, gender="M")
    
    print(f"\nPrincipal DX: {claim.principal_dx}")
    print(f"Gender: M")
    print(f"Expected: DRG 999 (demographic violation)")
    print(f"Actual: DRG {result.drg}")
    
    passed = result.drg == "999"
    print(f"\n✅ PASS" if passed else "❌ FAIL")
    
    if result.trace:
        print("\nTrace (last 3 steps):")
        for step in result.trace[-3:]:
            print(f"  - {step.step}: {step.decision}")
    
    return passed


def test_neonatal_drg_adult_age():
    """Test: Neonatal DRG + adult age → DRG 999"""
    print("\n" + "=" * 80)
    print("TEST: Neonatal DRG + Adult Age → DRG 999")
    print("=" * 80)
    
    grouper = MSDRGGrouper()
    
    # This test requires a claim that would resolve to a neonatal DRG
    # Neonatal DRGs are in MDC 15 (789-795)
    # We need a principal DX that maps to MDC 15
    # For testing, we'll simulate by checking if we can create a scenario
    
    # Note: This test may be limited by available data
    # In a real scenario, we'd need a claim that resolves to DRG 789-795
    # For now, we test the demographic validator directly
    
    demo_validator = DemographicValidator()
    
    # Test neonatal DRG with adult age
    demo_result = demo_validator.validate_neonatal_age("790", age_days=365)  # 1 year old
    
    print(f"\nDRG: 790 (Neonatal)")
    print(f"Age: 365 days (1 year)")
    print(f"Expected: Invalid (age > 28 days)")
    print(f"Actual: Valid = {demo_result.is_valid}")
    
    passed = not demo_result.is_valid
    print(f"\n✅ PASS" if passed else "❌ FAIL")
    
    if not demo_result.is_valid:
        print(f"Reason: {demo_result.reason}")
    
    return passed


def test_valid_claim_still_works():
    """Test: Valid claims still resolve correctly"""
    print("\n" + "=" * 80)
    print("TEST: Valid Claim Still Resolves Correctly")
    print("=" * 80)
    
    grouper = MSDRGGrouper()
    
    # Valid surgical case
    claim = Claim(
        principal_dx="G930",  # MDC 01 diagnosis
        secondary_dx=["A021"],  # MCC
        procedures=["0016070"]  # OR procedure
    )
    
    result = grouper.group_claim(claim)
    
    print(f"\nPrincipal DX: {claim.principal_dx}")
    print(f"Secondary DX: {claim.secondary_dx}")
    print(f"Procedures: {claim.procedures}")
    print(f"Expected: DRG 031 (not 999)")
    print(f"Actual: DRG {result.drg}")
    
    passed = result.drg is not None and result.drg != "999"
    print(f"\n✅ PASS: DRG {result.drg} assigned" if passed else "❌ FAIL")
    
    return passed


def test_female_ob_drg_allowed():
    """Test: Female + OB DRG → Allowed (not DRG 999)"""
    print("\n" + "=" * 80)
    print("TEST: Female Patient + OB DRG → Allowed")
    print("=" * 80)
    
    grouper = MSDRGGrouper()
    
    # OB case with female gender
    claim = Claim(
        principal_dx="O82",
        secondary_dx=[],
        procedures=["10D00Z0"]
    )
    
    result = grouper.group_claim(claim, gender="F")
    
    print(f"\nPrincipal DX: {claim.principal_dx}")
    print(f"Gender: F")
    print(f"Expected: Valid OB DRG (not 999)")
    print(f"Actual: DRG {result.drg}")
    
    passed = result.drg is not None and result.drg != "999"
    print(f"\n✅ PASS: DRG {result.drg} assigned" if passed else "❌ FAIL")
    
    return passed


def test_neonatal_drg_valid_age():
    """Test: Neonatal DRG + valid neonatal age → Allowed"""
    print("\n" + "=" * 80)
    print("TEST: Neonatal DRG + Valid Neonatal Age → Allowed")
    print("=" * 80)
    
    demo_validator = DemographicValidator()
    
    # Test neonatal DRG with valid age
    demo_result = demo_validator.validate_neonatal_age("790", age_days=14)  # 14 days old
    
    print(f"\nDRG: 790 (Neonatal)")
    print(f"Age: 14 days")
    print(f"Expected: Valid (age ≤ 28 days)")
    print(f"Actual: Valid = {demo_result.is_valid}")
    
    passed = demo_result.is_valid
    print(f"\n✅ PASS" if passed else "❌ FAIL")
    
    return passed


def main():
    """Run all validation tests."""
    print("\n" + "=" * 80)
    print("VALIDATION & DEMOGRAPHIC RULE TEST SUITE")
    print("=" * 80)
    
    results = []
    
    try:
        results.append(("Missing Principal DX", test_missing_principal_dx()))
        results.append(("Invalid ICD Format", test_invalid_icd_format()))
        results.append(("Invalid PCS Format", test_invalid_pcs_format()))
        results.append(("Invalid Secondary DX", test_invalid_secondary_dx()))
        results.append(("Male + OB DRG", test_male_ob_drg()))
        results.append(("Neonatal DRG + Adult Age", test_neonatal_drg_adult_age()))
        results.append(("Valid Claim Still Works", test_valid_claim_still_works()))
        results.append(("Female + OB DRG Allowed", test_female_ob_drg_allowed()))
        results.append(("Neonatal DRG + Valid Age", test_neonatal_drg_valid_age()))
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






