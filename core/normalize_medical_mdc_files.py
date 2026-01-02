#!/usr/bin/env python3
"""
Extract medical diagnosis-to-DRG family mappings from CMS MDC text files.
Parses explicit ICD-10-CM codes from "PRINCIPAL DIAGNOSIS" sections
that map to medical DRG families shown in logic tables.
"""

import re
import csv
from pathlib import Path
from typing import List, Dict, Tuple, Set
from collections import defaultdict


def normalize_code(code: str) -> str:
    """Normalize code: uppercase, remove dots."""
    return code.upper().replace(".", "").strip()


def extract_mdc_number(filepath: str) -> str:
    """Extract MDC number from filename."""
    match = re.search(r'mdcs_(\d+)_', filepath)
    if match:
        return match.group(1).zfill(2)
    
    # Try alternative pattern
    match = re.search(r'MDC (\d+)', filepath)
    if match:
        return match.group(1).zfill(2)
    
    return ""


def parse_medical_table_section(
    content: str,
    mdc: str,
    source_file: str
) -> List[Dict]:
    """
    Parse medical DRG logic tables and extract diagnosis-to-DRG mappings.
    
    Args:
        content: File content
        mdc: MDC number
        source_file: Source filename
    
    Returns:
        List of mapping dictionaries
    """
    mappings = []
    rows_parsed = 0
    rows_skipped = 0
    
    # Find all "Medical XXXX" table sections
    # Pattern: table header, DRG definitions, PRINCIPAL DIAGNOSIS section
    
    # Split content into sections
    lines = content.split('\n')
    
    i = 0
    while i < len(lines):
        line = lines[i]
        
        # Check for medical table header: "| Medical XXXX |"
        table_match = re.match(r'^\| Medical ([^|]+) \|', line)
        if not table_match:
            i += 1
            continue
        
        table_name = table_match.group(1).strip()
        rule_type = f"Medical {table_name}"
        
        # Find DRG definitions in the next 20 lines
        drgs = []
        j = i + 1
        while j < len(lines) and j < i + 30:
            drg_match = re.match(r'^DRG (\d+)', lines[j])
            if drg_match:
                drgs.append(int(drg_match.group(1)))
            j += 1
        
        if not drgs:
            rows_skipped += 1
            i += 1
            continue
        
        # Determine DRG range
        drg_start = min(drgs)
        drg_end = max(drgs)
        
        # Find PRINCIPAL DIAGNOSIS section
        dx_section_start = None
        k = i
        while k < len(lines) and k < i + 150:
            if "PRINCIPAL DIAGNOSIS" in lines[k]:
                dx_section_start = k + 1
                break
            k += 1
        
        if dx_section_start is None:
            rows_skipped += 1
            i += 1
            continue
        
        # Extract diagnosis codes from PRINCIPAL DIAGNOSIS section
        dx_codes = []
        m = dx_section_start
        consecutive_empty = 0
        while m < len(lines) and m < dx_section_start + 2000:  # Limit to prevent runaway
            line_content = lines[m]
            line_stripped = line_content.strip()
            
            # Stop if we hit a new section header
            if line_stripped.startswith('|') or line_stripped.startswith('DRG'):
                break
            
            # Stop if we hit another PRINCIPAL DIAGNOSIS section
            if "PRINCIPAL DIAGNOSIS" in line_content and m > dx_section_start:
                break
            
            # Extract ICD-10-CM code
            # Format: "  M2578   Osteophyte, vertebrae" or "  M4000   Postural kyphosis"
            # Code starts with letter, followed by 2-6 alphanumeric characters
            code_match = re.match(r'^  ([A-Z][0-9A-Z]{2,6})\s+', line_content)
            if code_match:
                code = normalize_code(code_match.group(1))
                # Validate: ICD-10-CM codes are 3-7 characters
                if 3 <= len(code) <= 7:
                    dx_codes.append(code)
                    consecutive_empty = 0
            elif line_stripped == "":
                consecutive_empty += 1
                # If we've seen several empty lines after finding codes, might be end of section
                if consecutive_empty > 3 and len(dx_codes) > 0:
                    # Check if next non-empty line is a new section
                    next_non_empty = m + 1
                    while next_non_empty < len(lines) and not lines[next_non_empty].strip():
                        next_non_empty += 1
                    if (next_non_empty < len(lines) and 
                        (lines[next_non_empty].startswith('|') or 
                         lines[next_non_empty].startswith('DRG') or
                         "PRINCIPAL DIAGNOSIS" in lines[next_non_empty])):
                        break
            
            m += 1
        
        if not dx_codes:
            rows_skipped += len(drgs)  # Count skipped
            i += 1
            continue
        
        # Create mapping for each diagnosis code
        for dx_code in dx_codes:
            mappings.append({
                'icd10_cm_code': dx_code,
                'mdc': mdc,
                'drg_start': drg_start,
                'drg_end': drg_end,
                'rule_type': rule_type,
                'source_file': source_file
            })
            rows_parsed += 1
        
        i = m  # Continue from where we left off
    
    return mappings, rows_parsed, rows_skipped


def parse_mdc_file(filepath: str) -> Tuple[List[Dict], int, int]:
    """
    Parse a single MDC file for medical DRG mappings.
    
    Args:
        filepath: Path to MDC file
    
    Returns:
        Tuple of (mappings, rows_parsed, rows_skipped)
    """
    filepath_obj = Path(filepath)
    if not filepath_obj.exists():
        raise FileNotFoundError(f"File not found: {filepath}")
    
    # Extract MDC number
    mdc = extract_mdc_number(str(filepath_obj))
    if not mdc:
        raise ValueError(f"Could not extract MDC number from filename: {filepath}")
    
    source_file = filepath_obj.name
    
    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
        content = f.read()
    
    mappings, rows_parsed, rows_skipped = parse_medical_table_section(
        content, mdc, source_file
    )
    
    return mappings, rows_parsed, rows_skipped


def write_csv(mappings: List[Dict], output_path: str):
    """Write mappings to CSV file."""
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    
    # Remove duplicates (keep first occurrence)
    seen = set()
    unique_mappings = []
    for mapping in mappings:
        key = (mapping['icd10_cm_code'], mapping['mdc'], mapping['drg_start'], mapping['drg_end'])
        if key not in seen:
            seen.add(key)
            unique_mappings.append(mapping)
    
    # Sort by MDC, then code
    unique_mappings.sort(key=lambda x: (x['mdc'], x['icd10_cm_code']))
    
    with open(output_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(
            f,
            fieldnames=['icd10_cm_code', 'mdc', 'drg_start', 'drg_end', 'rule_type', 'source_file']
        )
        writer.writeheader()
        writer.writerows(unique_mappings)
    
    return len(unique_mappings)


def main():
    """Main function."""
    input_dir = Path("raw_cms_txt")
    output_file = Path("normalized_tables/medical_dx_to_drg_family.csv")
    
    # MDC files to parse (08-11, 12, 22-25)
    mdc_files = [
        "mdcs_08_11_MDC 08 Diseases and Disorders of the Musculoskeletal System and Connective Tissue.txt",
        "mdcs_12_21_MDC 12 Diseases and Disorders of the Male Reproductive System.txt",
        "mdcs_22_25_MDC 22 Burns.txt",
    ]
    
    print("=" * 80)
    print("EXTRACTING MEDICAL DIAGNOSIS-TO-DRG MAPPINGS FROM MDC FILES")
    print("=" * 80)
    print(f"\nInput directory: {input_dir}")
    print(f"Output: {output_file}")
    print("\nMDC files to parse:")
    for f in mdc_files:
        print(f"  - {f}")
    print()
    
    all_mappings = []
    total_parsed = 0
    total_skipped = 0
    
    for mdc_file in mdc_files:
        filepath = input_dir / mdc_file
        
        if not filepath.exists():
            print(f"⚠️  File not found: {filepath}")
            continue
        
        print(f"\nProcessing: {mdc_file}")
        print("-" * 80)
        
        try:
            mappings, rows_parsed, rows_skipped = parse_mdc_file(str(filepath))
            all_mappings.extend(mappings)
            total_parsed += rows_parsed
            total_skipped += rows_skipped
            
            print(f"  Rows parsed: {rows_parsed:,}")
            print(f"  Rows skipped: {rows_skipped:,}")
            
            # Show sample mappings
            if mappings:
                unique_codes = len(set(m['icd10_cm_code'] for m in mappings))
                unique_drg_ranges = len(set((m['drg_start'], m['drg_end']) for m in mappings))
                print(f"  Unique diagnosis codes: {unique_codes:,}")
                print(f"  Unique DRG ranges: {unique_drg_ranges}")
                print(f"  Sample mappings:")
                for m in mappings[:5]:
                    print(f"    {m['icd10_cm_code']} → MDC {m['mdc']} → DRG {m['drg_start']}-{m['drg_end']} ({m['rule_type']})")
        
        except Exception as e:
            print(f"  ❌ Error: {e}")
            import traceback
            traceback.print_exc()
            continue
    
    if not all_mappings:
        print("\n❌ No mappings extracted. Check file format.")
        return
    
    # Write CSV
    unique_count = write_csv(all_mappings, str(output_file))
    
    print("\n" + "=" * 80)
    print("EXTRACTION RESULTS")
    print("=" * 80)
    print(f"\nTotal mappings extracted: {len(all_mappings):,}")
    print(f"Unique mappings (after deduplication): {unique_count:,}")
    print(f"Total rows parsed: {total_parsed:,}")
    print(f"Total rows skipped: {total_skipped:,}")
    print(f"\nOutput: {output_file}")
    
    # Preview
    print("\n" + "=" * 80)
    print("PREVIEW - First 10 Rows")
    print("=" * 80)
    print("icd10_cm_code | mdc | drg_start | drg_end | rule_type | source_file")
    print("-" * 100)
    for mapping in all_mappings[:10]:
        print(f"{mapping['icd10_cm_code']:15} | {mapping['mdc']:3} | {mapping['drg_start']:9} | {mapping['drg_end']:7} | {mapping['rule_type'][:30]:30} | {mapping['source_file'][:20]}")
    
    # Statistics by MDC
    print("\n" + "=" * 80)
    print("STATISTICS BY MDC")
    print("=" * 80)
    mdc_counts = defaultdict(int)
    for m in all_mappings:
        mdc_counts[m['mdc']] += 1
    
    for mdc in sorted(mdc_counts.keys()):
        print(f"MDC {mdc}: {mdc_counts[mdc]:,} mappings")
    
    print("\n" + "=" * 80)
    print("COMPLETE")
    print("=" * 80)


if __name__ == "__main__":
    main()

