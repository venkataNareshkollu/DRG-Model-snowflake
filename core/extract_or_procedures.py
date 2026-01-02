#!/usr/bin/env python3
"""
Extract Operating Room (OR) ICD-10-PCS procedure codes from Appendix E.
Only extracts codes WITHOUT '*' (OR procedures).
Excludes codes WITH '*' (NON-OR procedures).
"""

import re
import csv
from pathlib import Path


def normalize_code(code: str) -> str:
    """Normalize code: uppercase, remove dots."""
    return code.upper().replace(".", "").strip()


def extract_or_procedures(filepath: str) -> tuple:
    """
    Extract OR procedure codes from Appendix E.
    
    Args:
        filepath: Path to the file containing Appendix E
    
    Returns:
        Tuple of (or_codes_set, skipped_count)
    """
    or_codes = set()
    skipped_with_asterisk = 0
    
    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
        lines = f.readlines()
    
    # Find Appendix E start (line 226)
    appendix_e_start = None
    appendix_e_end = None
    
    for i, line in enumerate(lines, 1):
        if i == 226 and "Appendix E Operating Room Procedures" in line:
            appendix_e_start = i
        if i > 226 and "Appendix E Part 3" in line:
            appendix_e_end = i
            break
    
    if appendix_e_start is None:
        raise ValueError("Could not find 'Appendix E Operating Room Procedures' section")
    
    if appendix_e_end is None:
        # Use end of file if Part 3 not found
        appendix_e_end = len(lines)
    
    print(f"Appendix E Part 1: lines {appendix_e_start} to {appendix_e_end}")
    
    # Extract codes from Appendix E Part 1
    for i in range(appendix_e_start - 1, appendix_e_end - 1):  # Convert to 0-based index
        line = lines[i].rstrip()
        
        # Skip header lines
        if i < appendix_e_start + 15:  # Skip first few lines after header
            if "CODE" in line and "MDC" in line:
                continue
            if "Procedure Code/MS-DRG Index" in line:
                continue
            if "=" in line or "Appendix" in line:
                continue
        
        # Pattern: codes start with spaces, then 7-character PCS code
        # Format: "  0016070   01  031-033 ..." or "  00H004Z*  01  ..."
        # Match: 7-character code (alphanumeric) optionally followed by * or +
        match = re.match(r'^\s+([0-9X][A-Z0-9]{6})(\*|\+)?\s+', line)
        
        if match:
            code = match.group(1)
            suffix = match.group(2) if match.group(2) else ""
            
            # Normalize code
            code = normalize_code(code)
            
            # Validate: must be exactly 7 characters
            if len(code) != 7:
                continue
            
            # Check for asterisk (NON-OR) - skip these
            if suffix == '*':
                skipped_with_asterisk += 1
                continue
            
            # Code without asterisk is OR procedure
            or_codes.add(code)
    
    return or_codes, skipped_with_asterisk


def write_csv(codes: set, output_path: str):
    """Write codes to CSV file."""
    sorted_codes = sorted(codes)
    
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['pcs_code'])  # Header
        for code in sorted_codes:
            writer.writerow([code])


def main():
    """Main function."""
    input_file = Path("raw_cms_txt/Appendix D MS-DRG Surgical Hierarchy by MDC and MS-DRG .txt")
    output_file = Path("normalized_tables/or_procedure_codes.csv")
    
    if not input_file.exists():
        raise FileNotFoundError(f"Input file not found: {input_file}")
    
    print("=" * 80)
    print("EXTRACTING OR PROCEDURE CODES FROM APPENDIX E")
    print("=" * 80)
    print(f"\nInput: {input_file}")
    print(f"Output: {output_file}")
    print("\nRules:")
    print("  - Extract ICD-10-PCS codes (exactly 7 characters)")
    print("  - Include codes WITHOUT '*' (OR procedures)")
    print("  - Exclude codes WITH '*' (NON-OR procedures)")
    print("  - Uppercase, remove duplicates")
    print()
    
    try:
        or_codes, skipped = extract_or_procedures(str(input_file))
        
        write_csv(or_codes, str(output_file))
        
        print("=" * 80)
        print("EXTRACTION RESULTS")
        print("=" * 80)
        print(f"\nTotal OR codes extracted: {len(or_codes):,}")
        print(f"Codes skipped (with '*'): {skipped:,}")
        print(f"Output: {output_file}")
        
        # Validation
        print("\n" + "=" * 80)
        print("VALIDATION")
        print("=" * 80)
        
        # Check code lengths
        invalid_lengths = [c for c in or_codes if len(c) != 7]
        if invalid_lengths:
            print(f"❌ Found {len(invalid_lengths)} codes with invalid length")
        else:
            print("✅ All codes are exactly 7 characters")
        
        # Check for asterisks (should be none)
        codes_with_asterisk = [c for c in or_codes if '*' in c]
        if codes_with_asterisk:
            print(f"❌ Found {len(codes_with_asterisk)} codes with asterisk (should be 0)")
        else:
            print("✅ No codes with asterisk (all are OR procedures)")
        
        # Preview
        print("\n" + "=" * 80)
        print("PREVIEW - First 10 OR Procedure Codes")
        print("=" * 80)
        print("pcs_code")
        print("-" * 10)
        for code in sorted(or_codes)[:10]:
            print(code)
        
        print("\n" + "=" * 80)
        print("COMPLETE")
        print("=" * 80)
        
    except Exception as e:
        print(f"\n❌ ERROR: {e}")
        import traceback
        traceback.print_exc()
        return


if __name__ == "__main__":
    main()

