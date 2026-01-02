#!/usr/bin/env python3
"""
Regression tests for secondary diagnosis parsing bug fix.
Ensures multiple SDx are parsed correctly and passed to severity engine.
"""

import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent))

from engine import MSDRGGrouper
from models import Claim, SeverityTier
import re


def normalize_code(code: str) -> str:
    """Normalize code: uppercase, remove dots."""
    return code.upper().replace(".", "").strip()


def parse_code_list(code_string: str):
    """
    Parse code list from text input.
    Handles multiple delimiters: commas, newlines, tabs, spaces.
    """
    if not code_string or not code_string.strip():
        return []
    
    # Split on multiple delimiters: comma, newline, tab, or multiple spaces
    raw_codes = re.split(r'[,;\n\r\t\s]+', code_string)
    
    # Normalize and filter
    codes = []
    seen = set()  # Track duplicates while preserving order
    for raw_code in raw_codes:
        normalized = normalize_code(raw_code)
        if normalized and normalized not in seen:
            codes.append(normalized)
            seen.add(normalized)
    
    return codes


def test_parse_code_list_comma_separated():
    """Test parsing comma-separated codes."""
    print("\n" + "=" * 80)
    print("TEST: Parse Comma-Separated Codes")
    print("=" * 80)
    
    input_str = "J96.21, I50.42, J44.9, I11.0"
    result = parse_code_list(input_str)
    
    expected = ["J9621", "I5042", "J449", "I110"]
    passed = result == expected
    
    print(f"Input: {input_str}")
    print(f"Expected: {expected}")
    print(f"Got: {result}")
    print(f"Count: {len(result)}")
    print(f"✅ PASS" if passed else "❌ FAIL")
    
    return passed


def test_parse_code_list_newline_separated():
    """Test parsing newline-separated codes."""
    print("\n" + "=" * 80)
    print("TEST: Parse Newline-Separated Codes")
    print("=" * 80)
    
    input_str = "J96.21\nI50.42\nJ44.9\nI11.0"
    result = parse_code_list(input_str)
    
    expected = ["J9621", "I5042", "J449", "I110"]
    passed = result == expected
    
    print(f"Input: {repr(input_str)}")
    print(f"Expected: {expected}")
    print(f"Got: {result}")
    print(f"Count: {len(result)}")
    print(f"✅ PASS" if passed else "❌ FAIL")
    
    return passed


def test_parse_code_list_space_separated():
    """Test parsing space-separated codes."""
    print("\n" + "=" * 80)
    print("TEST: Parse Space-Separated Codes")
    print("=" * 80)
    
    input_str = "J96.21 I50.42 J44.9 I11.0"
    result = parse_code_list(input_str)
    
    expected = ["J9621", "I5042", "J449", "I110"]
    passed = result == expected
    
    print(f"Input: {input_str}")
    print(f"Expected: {expected}")
    print(f"Got: {result}")
    print(f"Count: {len(result)}")
    print(f"✅ PASS" if passed else "❌ FAIL")
    
    return passed


def test_parse_code_list_mixed_delimiters():
    """Test parsing codes with mixed delimiters."""
    print("\n" + "=" * 80)
    print("TEST: Parse Mixed Delimiters")
    print("=" * 80)
    
    input_str = "J96.21, I50.42\nJ44.9 I11.0"
    result = parse_code_list(input_str)
    
    expected = ["J9621", "I5042", "J449", "I110"]
    passed = result == expected
    
    print(f"Input: {repr(input_str)}")
    print(f"Expected: {expected}")
    print(f"Got: {result}")
    print(f"Count: {len(result)}")
    print(f"✅ PASS" if passed else "❌ FAIL")
    
    return passed


def test_multiple_sdx_severity_evaluation():
    """Test that multiple SDx are correctly evaluated for CC/MCC."""
    print("\n" + "=" * 80)
    print("TEST: Multiple SDx Severity Evaluation")
    print("=" * 80)
    
    grouper = MSDRGGrouper()
    
    # Test case from user: Multiple SDx that should result in MCC or CC
    claim = Claim(
        principal_dx="U071",  # COVID-19
        secondary_dx=["J9621", "I5042", "J449", "I110"],  # Multiple SDx
        procedures=[]  # Medical path
    )
    
    result = grouper.group_claim(claim)
    
    print(f"Input SDx count: {len(claim.secondary_dx)}")
    print(f"Input SDx: {claim.secondary_dx}")
    
    # Check severity trace for SDx count
    severity_steps = [s for s in result.trace if "Secondary DX Input" in s.step]
    passed = False
    if severity_steps:
        step = severity_steps[0]
        print(f"\nSeverity trace step: {step.decision}")
        
        # Extract count from decision text
        import re
        match = re.search(r'Processing (\d+) secondary diagnoses', step.decision)
        if match:
            trace_count = int(match.group(1))
            print(f"Trace reports SDx count: {trace_count}")
            passed = trace_count == len(claim.secondary_dx)
        elif step.data and "total_secondary_dx" in step.data:
            trace_count = step.data["total_secondary_dx"]
            print(f"Trace reports SDx count (from data): {trace_count}")
            passed = trace_count == len(claim.secondary_dx)
        else:
            print(f"Could not extract SDx count from trace")
            passed = False
    else:
        print(f"No severity trace step found")
        passed = False
    
    # Verify severity was evaluated correctly
    print(f"\nFinal Severity: {result.severity_tier.value if result.severity_tier else 'N/A'}")
    
    # The severity should be evaluated (MCC, CC, or NON_CC based on actual codes)
    # Just verify it's not None
    severity_evaluated = result.severity_tier is not None
    passed = passed and severity_evaluated
    
    print(f"✅ PASS" if passed else "❌ FAIL")
    return passed


def test_sdx_count_preservation():
    """Test that SDx count is preserved through the entire pipeline."""
    print("\n" + "=" * 80)
    print("TEST: SDx Count Preservation")
    print("=" * 80)
    
    grouper = MSDRGGrouper()
    
    # Test with various SDx counts
    test_cases = [
        (["J9621"], 1),
        (["J9621", "I5042"], 2),
        (["J9621", "I5042", "J449"], 3),
        (["J9621", "I5042", "J449", "I110"], 4),
    ]
    
    all_passed = True
    for sdx_list, expected_count in test_cases:
        claim = Claim(
            principal_dx="U071",
            secondary_dx=sdx_list,
            procedures=[]
        )
        
        result = grouper.group_claim(claim)
        
        # Check trace - look for "Severity: Secondary DX Input" step
        severity_steps = [s for s in result.trace if "Secondary DX Input" in s.step]
        if severity_steps:
            step = severity_steps[0]
            # Check decision text for count
            if f"Processing {expected_count} secondary diagnoses" in step.decision:
                trace_count = expected_count
                passed = True
            elif step.data and "total_secondary_dx" in step.data:
                trace_count = step.data["total_secondary_dx"]
                passed = trace_count == expected_count
            else:
                # Extract count from decision text
                import re
                match = re.search(r'Processing (\d+) secondary diagnoses', step.decision)
                if match:
                    trace_count = int(match.group(1))
                    passed = trace_count == expected_count
                else:
                    print(f"  ❌ FAIL: Could not extract SDx count from trace for SDx: {sdx_list}")
                    print(f"    Decision: {step.decision}")
                    all_passed = False
                    continue
            
            if not passed:
                print(f"  ❌ FAIL: Expected {expected_count}, got {trace_count} for SDx: {sdx_list}")
                all_passed = False
        else:
            print(f"  ❌ FAIL: No severity trace step for SDx: {sdx_list}")
            all_passed = False
    
    print(f"\n✅ PASS" if all_passed else "❌ FAIL")
    return all_passed


def main():
    """Run all regression tests."""
    print("\n" + "=" * 80)
    print("SECONDARY DIAGNOSIS PARSING REGRESSION TESTS")
    print("=" * 80)
    
    results = []
    
    try:
        results.append(("Parse Comma-Separated", test_parse_code_list_comma_separated()))
        results.append(("Parse Newline-Separated", test_parse_code_list_newline_separated()))
        results.append(("Parse Space-Separated", test_parse_code_list_space_separated()))
        results.append(("Parse Mixed Delimiters", test_parse_code_list_mixed_delimiters()))
        results.append(("Multiple SDx Severity", test_multiple_sdx_severity_evaluation()))
        results.append(("SDx Count Preservation", test_sdx_count_preservation()))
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

