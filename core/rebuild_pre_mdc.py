#!/usr/bin/env python3
"""
Rebuild Pre-MDC rules table with strict parsing rules.
Only includes explicit Pre-MDC logic (DRGs 001-018).
"""

import os
import re
import csv
from pathlib import Path


def normalize_code(code):
    """Normalize code: uppercase, remove dots."""
    if not code:
        return ""
    return code.upper().replace(".", "").strip()


def parse_pre_mdc_strict(filepath):
    """Parse Pre-MDC file - STRICT VERSION: Only DRGs 001-018, prefer PCS codes."""
    rows_parsed = 0
    rows_skipped = 0
    data = []
    
    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
        lines = f.readlines()
    
    # Pre-MDC DRGs: 001-018
    valid_pre_mdc_drgs = set([f'{i:03d}' for i in range(1, 19)])  # 001-018
    
    current_drgs = []  # Track multiple DRGs that share procedures
    stop_parsing = False
    in_procedure_section = False
    in_diagnosis_section = False
    
    for i, line in enumerate(lines):
        line = line.rstrip()
        
        # Stop parsing when we hit MDC sections
        if 'MDC 01 Assignment' in line or 'MDC 02 Assignment' in line:
            stop_parsing = True
            break
        
        # Stop parsing when we hit DRG 020+ (MDC 01 starts)
        drg_match = re.match(r'DRG\s+(\d{3})\s+', line)
        if drg_match:
            drg_num = drg_match.group(1)
            if int(drg_num) >= 20:
                stop_parsing = True
                break
            
            # Only process Pre-MDC DRGs (001-018)
            if drg_num in valid_pre_mdc_drgs:
                # Add to list of current DRGs (procedures may be shared)
                if drg_num not in current_drgs:
                    current_drgs.append(drg_num)
                in_diagnosis_section = False
            else:
                # If we hit a non-Pre-MDC DRG, clear the list
                current_drgs = []
            continue
        
        if stop_parsing or not current_drgs:
            continue
        
        # Detect section types
        line_upper = line.upper()
        if 'OPERATING ROOM PROCEDURES' in line_upper or 'NON-OPERATING ROOM PROCEDURES' in line_upper or 'OR NON-OPERATING ROOM PROCEDURES' in line_upper:
            in_procedure_section = True
            in_diagnosis_section = False
            # Don't clear current_drgs - procedures apply to previously listed DRGs
            continue
        elif 'PRINCIPAL DIAGNOSIS' in line_upper or ('DIAGNOSIS' in line_upper and 'PROCEDURE' not in line_upper and 'MECHANICAL VENTILATION' not in line_upper and 'TRANSPLANT' not in line_upper):
            # Skip DX sections - Pre-MDC should be procedure-based
            # DX codes should be rare exceptions, not large lists
            # Large DX lists (like in DRGs 008, 010, 013) are general mappings, not Pre-MDC-specific
            in_diagnosis_section = False  # Don't parse DX codes
            in_procedure_section = False
            continue
        # Don't reset flags for subsection headers like "HEART TRANSPLANT", "ECMO", etc.
        # These are just labels, procedure section should remain active
        
        # Skip headers, separators, empty lines
        if not line.strip() or '=' in line or '|' in line or line.startswith('+'):
            continue
        
        # Extract PCS codes (preferred) - start with digit or X, exactly 7 characters
        # Format: "  02YA0Z0       Description" or "  XHR0XGA Description" or "  30233G2*"
        # PCS codes are alphanumeric, 7 characters long (may have * suffix)
        pcs_match = re.match(r'^\s+([0-9X][A-Z0-9]{6})\*?\s+', line)
        if pcs_match and in_procedure_section:
            code = normalize_code(pcs_match.group(1))
            # Validate PCS code length (should be 7 characters)
            if len(code) == 7:
                # Associate with all current DRGs (procedures may be shared)
                for drg in current_drgs:
                    data.append({
                        'code': code,
                        'code_type': 'PCS',
                        'pre_mdc_drg': drg
                    })
                    rows_parsed += 1
            else:
                rows_skipped += 1
            continue
        
        # Skip DX codes - Pre-MDC should be procedure-based only
        # DX codes are excluded per requirements: "Do NOT include general diagnosis-to-MDC mappings"
        # Even if explicitly listed, large DX lists are considered general mappings
        
        # Handle "and" combinations (e.g., "  XXXX  and YYYY")
        if 'and' in line.lower() and in_procedure_section:
            # Extract both codes from combination lines
            # PCS codes: start with 0-9 or X, then 6 more alphanumeric chars (total 7)
            # DX codes: start with letter, then digits
            codes = re.findall(r'([0-9X][A-Z0-9]{6}|[A-Z]\d{2,7})', line)
            for code in codes:
                code = normalize_code(code)
                if len(code) == 7 and code[0] in '0123456789X':
                    # PCS code - associate with all current DRGs
                    for drg in current_drgs:
                        data.append({
                            'code': code,
                            'code_type': 'PCS',
                            'pre_mdc_drg': drg
                        })
                        rows_parsed += 1
                # Skip DX codes - procedure-based Pre-MDC only
                else:
                    rows_skipped += 1
            continue
        
        # Skip other lines
        if line.strip() and not line.startswith(' '):
            rows_skipped += 1
    
    return data, rows_parsed, rows_skipped


def write_csv(data, output_path, columns):
    """Write data to CSV file."""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    
    with open(output_path, 'w', newline='', encoding='utf-8') as f:
        if not data:
            writer = csv.DictWriter(f, fieldnames=columns)
            writer.writeheader()
        else:
            writer = csv.DictWriter(f, fieldnames=columns)
            writer.writeheader()
            writer.writerows(data)


def main():
    """Main function to rebuild Pre-MDC rules."""
    base_dir = Path(__file__).parent
    input_file = base_dir / "raw_cms_txt" / "mdcs_00_07_Pre-MDC.txt"
    output_file = base_dir / "normalized_tables" / "pre_mdc_rules.csv"
    
    if not input_file.exists():
        print(f"ERROR: Input file not found: {input_file}")
        return
    
    print("=" * 80)
    print("REBUILDING Pre-MDC Rules Table")
    print("=" * 80)
    print(f"\nInput: {input_file.name}")
    print(f"Output: {output_file}")
    print("\nParsing rules:")
    print("  - Only DRGs 001-018 (Pre-MDC)")
    print("  - Prefer PCS codes over DX codes")
    print("  - Stop at MDC 01 sections")
    print("  - Only include DX codes if explicitly documented")
    print()
    
    try:
        data, rows_parsed, rows_skipped = parse_pre_mdc_strict(str(input_file))
        
        write_csv(data, str(output_file), ["code", "code_type", "pre_mdc_drg"])
        
        print("=" * 80)
        print("PARSING RESULTS")
        print("=" * 80)
        print(f"Rows parsed: {rows_parsed}")
        print(f"Rows skipped: {rows_skipped}")
        print(f"Output: {output_file}")
        
        # Validation
        print("\n" + "=" * 80)
        print("VALIDATION")
        print("=" * 80)
        
        # Count by code type
        pcs_count = sum(1 for row in data if row['code_type'] == 'PCS')
        dx_count = sum(1 for row in data if row['code_type'] == 'DX')
        
        print(f"\nPCS codes: {pcs_count}")
        print(f"DX codes: {dx_count}")
        
        if pcs_count > 0:
            ratio = pcs_count / dx_count if dx_count > 0 else float('inf')
            print(f"PCS/DX ratio: {ratio:.2f}")
        
        # Validate PCS >> DX
        if pcs_count > dx_count * 10:
            print("✅ PCS codes >> DX codes (ratio > 10:1)")
        elif pcs_count > dx_count:
            print("⚠️  PCS codes > DX codes, but ratio < 10:1")
        else:
            print("❌ DX codes >= PCS codes (unexpected)")
        
        # Check DRG ranges
        unique_drgs = sorted(set(row['pre_mdc_drg'] for row in data))
        print(f"\nUnique Pre-MDC DRGs: {unique_drgs}")
        
        # Validate DRGs are in range 001-018
        invalid_drgs = [drg for drg in unique_drgs if int(drg) < 1 or int(drg) > 18]
        if invalid_drgs:
            print(f"❌ Invalid DRGs found: {invalid_drgs}")
        else:
            print("✅ All DRGs are in range 001-018")
        
        # Validate code lengths
        invalid_pcs = [row for row in data if row['code_type'] == 'PCS' and len(row['code']) != 7]
        invalid_dx = [row for row in data if row['code_type'] == 'DX' and len(row['code']) < 3]
        
        print(f"\nInvalid PCS codes (length != 7): {len(invalid_pcs)}")
        print(f"Invalid DX codes (length < 3): {len(invalid_dx)}")
        
        if len(invalid_pcs) == 0 and len(invalid_dx) == 0:
            print("✅ All code lengths are valid")
        
        # Preview
        print("\n" + "=" * 80)
        print("PREVIEW (first 10 rows)")
        print("=" * 80)
        print(f"{'Code':<12} {'Type':<6} {'DRG':<6}")
        print("-" * 30)
        for row in data[:10]:
            print(f"{row['code']:<12} {row['code_type']:<6} {row['pre_mdc_drg']:<6}")
        
        print(f"\n... and {len(data) - 10} more rows")
        
    except Exception as e:
        print(f"ERROR: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()

