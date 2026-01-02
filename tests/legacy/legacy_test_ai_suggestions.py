#!/usr/bin/env python3
"""
Tests for AI suggestion layer.
Focuses on deterministic acceptance scoring and structure.
"""

from models import Claim, GroupingResult, PathType, SeverityTier
from engine import MSDRGGrouper
from ai_suggester import AISuggester


def test_acceptance_scoring_deterministic():
    """Test: Acceptance scoring is deterministic."""
    print("=" * 80)
    print("TEST: Deterministic Acceptance Scoring")
    print("=" * 80)
    
    grouper = MSDRGGrouper()
    suggester = AISuggester()
    
    # Create a surgical claim
    claim = Claim(
        principal_dx="G930",
        secondary_dx=["A021"],  # MCC
        procedures=["0016070"]
    )
    
    # Get rules engine result
    result = grouper.group_claim(claim)
    
    print(f"\nRules Engine Result:")
    print(f"  DRG: {result.drg}")
    print(f"  MDC: {result.mdc}")
    print(f"  Path: {result.path_type.value}")
    print(f"  Severity: {result.severity_tier.value if result.severity_tier else 'N/A'}")
    
    if not result.drg or result.drg == "999":
        print("\n❌ FAIL: Rules engine did not produce valid DRG")
        return False
    
    # Get AI suggestions
    computed_context = {
        'or_procedures': ['0016070'],
        'hierarchy_result': {'selected_drg_family': 31}
    }
    
    ai_result = suggester.suggest_top3(
        claim=claim,
        rules_engine_result=result,
        computed_context=computed_context
    )
    
    print(f"\nAI Suggestions:")
    print(f"  Candidate Pool Size: {ai_result.candidate_pool_size}")
    print(f"  Candidates Returned: {len(ai_result.candidates)}")
    print(f"  Used AI: {ai_result.used_ai}")
    
    # Validate structure
    if len(ai_result.candidates) == 0:
        print("\n❌ FAIL: No candidates returned")
        return False
    
    # Check that all candidates have required fields
    for idx, candidate in enumerate(ai_result.candidates, 1):
        print(f"\n  Candidate #{idx}:")
        print(f"    DRG: {candidate.drg}")
        print(f"    Label: {candidate.label[:50]}...")
        print(f"    Acceptance Score: {candidate.acceptance_score:.2f}")
        print(f"    Explanation: {candidate.explanation[:50]}...")
        print(f"    Evidence Keys: {list(candidate.evidence.keys())}")
        
        # Validate structure
        if not isinstance(candidate.drg, int):
            print(f"\n❌ FAIL: Candidate {idx} DRG is not int")
            return False
        if not isinstance(candidate.acceptance_score, float):
            print(f"\n❌ FAIL: Candidate {idx} acceptance_score is not float")
            return False
        if not (0.0 <= candidate.acceptance_score <= 1.0):
            print(f"\n❌ FAIL: Candidate {idx} acceptance_score out of range: {candidate.acceptance_score}")
            return False
        if not isinstance(candidate.evidence, dict):
            print(f"\n❌ FAIL: Candidate {idx} evidence is not dict")
            return False
    
    # Test determinism: run twice, should get same scores
    ai_result2 = suggester.suggest_top3(
        claim=claim,
        rules_engine_result=result,
        computed_context=computed_context
    )
    
    if len(ai_result.candidates) != len(ai_result2.candidates):
        print("\n❌ FAIL: Non-deterministic - different number of candidates")
        return False
    
    for c1, c2 in zip(ai_result.candidates, ai_result2.candidates):
        if c1.drg != c2.drg:
            print(f"\n❌ FAIL: Non-deterministic - different DRG order")
            return False
        if abs(c1.acceptance_score - c2.acceptance_score) > 0.001:
            print(f"\n❌ FAIL: Non-deterministic - different acceptance scores")
            return False
    
    print("\n✅ PASS: Deterministic acceptance scoring")
    return True


def test_validate_candidate_structure():
    """Test: validate_candidate returns correct structure."""
    print("\n" + "=" * 80)
    print("TEST: validate_candidate Structure")
    print("=" * 80)
    
    suggester = AISuggester()
    
    claim = Claim(
        principal_dx="G930",
        secondary_dx=["A021"],
        procedures=["0016070"]
    )
    
    result = GroupingResult(
        drg="031",
        mdc="01",
        severity_tier=SeverityTier.MCC,
        path_type=PathType.SURGICAL,
        trace=[]
    )
    
    computed_context = {
        'hierarchy_result': {'selected_drg_family': 31}
    }
    
    validation = suggester.validate_candidate(
        drg=31,
        claim=claim,
        result=result,
        computed_context=computed_context
    )
    
    print(f"\nValidation Result:")
    print(f"  MDC Match: {validation.mdc_match}")
    print(f"  Path Match: {validation.path_match}")
    print(f"  Severity Match: {validation.severity_match}")
    print(f"  Hierarchy Consistency: {validation.hierarchy_consistency}")
    print(f"  Demographic OK: {validation.demographic_ok}")
    print(f"  Passed Checks: {validation.passed_checks}/{validation.total_checks}")
    print(f"  Acceptance Score: {validation.acceptance_score:.2f}")
    
    # Validate structure
    if not isinstance(validation.mdc_match, bool):
        print("\n❌ FAIL: mdc_match is not bool")
        return False
    if not isinstance(validation.acceptance_score, float):
        print("\n❌ FAIL: acceptance_score is not float")
        return False
    if not (0.0 <= validation.acceptance_score <= 1.0):
        print("\n❌ FAIL: acceptance_score out of range")
        return False
    if validation.total_checks != 5:
        print(f"\n❌ FAIL: Expected 5 total checks, got {validation.total_checks}")
        return False
    
    print("\n✅ PASS: validate_candidate structure correct")
    return True


def test_candidate_pool_derivation():
    """Test: Candidate pool is derived correctly."""
    print("\n" + "=" * 80)
    print("TEST: Candidate Pool Derivation")
    print("=" * 80)
    
    suggester = AISuggester()
    
    # Surgical case
    claim_surgical = Claim(
        principal_dx="G930",
        secondary_dx=["A021"],
        procedures=["0016070"]
    )
    
    result_surgical = GroupingResult(
        drg="031",
        mdc="01",
        severity_tier=SeverityTier.MCC,
        path_type=PathType.SURGICAL,
        trace=[]
    )
    
    pool_surgical = suggester.derive_surgical_candidate_pool(
        claim=claim_surgical,
        result=result_surgical,
        or_procedures=['0016070'],
        hierarchy_result={'selected_drg_family': 31}
    )
    
    print(f"\nSurgical Candidate Pool:")
    print(f"  Size: {len(pool_surgical)}")
    print(f"  DRGs: {sorted(list(pool_surgical))[:10]}{'...' if len(pool_surgical) > 10 else ''}")
    
    if len(pool_surgical) == 0:
        print("\n❌ FAIL: Empty surgical candidate pool")
        return False
    
    # Medical case
    claim_medical = Claim(
        principal_dx="G930",
        secondary_dx=["A021"],
        procedures=[]
    )
    
    result_medical = GroupingResult(
        drg="052",
        mdc="01",
        severity_tier=SeverityTier.MCC,
        path_type=PathType.MEDICAL,
        trace=[]
    )
    
    pool_medical = suggester.derive_medical_candidate_pool(
        claim=claim_medical,
        result=result_medical
    )
    
    print(f"\nMedical Candidate Pool:")
    print(f"  Size: {len(pool_medical)}")
    print(f"  DRGs: {sorted(list(pool_medical))[:10]}{'...' if len(pool_medical) > 10 else ''}")
    
    if len(pool_medical) == 0:
        print("\n❌ FAIL: Empty medical candidate pool")
        return False
    
    print("\n✅ PASS: Candidate pools derived correctly")
    return True


def test_no_ai_fallback():
    """Test: System works without OpenAI API key."""
    print("\n" + "=" * 80)
    print("TEST: No AI Fallback")
    print("=" * 80)
    
    # Temporarily remove API key if set
    import os
    original_key = os.environ.get('OPENAI_API_KEY')
    if original_key:
        del os.environ['OPENAI_API_KEY']
    
    try:
        suggester = AISuggester()
        
        # Force OpenAI client to None
        suggester.openai_client = None
        
        claim = Claim(
            principal_dx="G930",
            secondary_dx=["A021"],
            procedures=["0016070"]
        )
        
        grouper = MSDRGGrouper()
        result = grouper.group_claim(claim)
        
        computed_context = {
            'or_procedures': ['0016070'],
            'hierarchy_result': {'selected_drg_family': 31}
        }
        
        ai_result = suggester.suggest_top3(
            claim=claim,
            rules_engine_result=result,
            computed_context=computed_context
        )
        
        print(f"\nAI Result (no API key):")
        print(f"  Used AI: {ai_result.used_ai}")
        print(f"  Candidates: {len(ai_result.candidates)}")
        
        if ai_result.used_ai:
            print("\n❌ FAIL: Should not use AI without API key")
            return False
        
        if len(ai_result.candidates) == 0:
            print("\n❌ FAIL: Should still return candidates without AI")
            return False
        
        # Check that explanations exist (rules-based)
        for candidate in ai_result.candidates:
            if not candidate.explanation:
                print("\n❌ FAIL: Missing rules-based explanation")
                return False
        
        print("\n✅ PASS: System works without OpenAI API key")
        return True
    
    finally:
        # Restore API key if it was set
        if original_key:
            os.environ['OPENAI_API_KEY'] = original_key


def main():
    """Run all AI suggestion tests."""
    print("\n" + "=" * 80)
    print("AI SUGGESTION LAYER TEST SUITE")
    print("=" * 80)
    
    results = []
    
    try:
        results.append(("Deterministic Acceptance Scoring", test_acceptance_scoring_deterministic()))
        results.append(("validate_candidate Structure", test_validate_candidate_structure()))
        results.append(("Candidate Pool Derivation", test_candidate_pool_derivation()))
        results.append(("No AI Fallback", test_no_ai_fallback()))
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






