#!/usr/bin/env python3
"""
Normalize all CMS MS-DRG text files into CSV format.
Uses file-specific parsers for each input file type.
"""

import os
import re
import csv
from pathlib import Path
from collections import defaultdict
from extract_procedure_to_drg import extract_procedure_to_drg_mapping


def normalize_code(code):
    """Normalize code: uppercase, remove dots."""
    if not code:
        return ""
    return code.upper().replace(".", "").strip()


def parse_appendix_b(filepath):
    """Parse Appendix B: Diagnosis Code/MDC/MS-DRG Index with per-MDC rows."""
    rows_parsed = 0
    rows_skipped = 0
    data = []
    
    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
        lines = f.readlines()
    
    current_code = None
    # Accumulate drg_ranges per MDC for the current code
    mdc_to_ranges = {}
    
    code_line_re = re.compile(r'^\s*([A-Z]\d{2,7})\s+(Pre|\d{2})\s+([0-9\-\s]+)')
    cont_line_re = re.compile(r'^\s+(Pre|\d{2})\s+([0-9\-\s]+)')
    
    def flush_current():
        nonlocal current_code, mdc_to_ranges, rows_parsed
        if not current_code:
            return
        for mdc, parts in mdc_to_ranges.items():
            drg_ranges = ' '.join(parts).strip()
            if drg_ranges:
                data.append({
                    'icd10_cm_code': normalize_code(current_code),
                    'mdc': mdc,
                    'drg_ranges': drg_ranges
                })
                rows_parsed += 1
        current_code = None
        mdc_to_ranges = {}
    
    started = False
    for line in lines:
        line = line.rstrip()
        if not line.strip():
            continue
        if '=' in line or 'Appendix' in line or 'I10 Dx' in line:
            continue
        
        m = code_line_re.match(line)
        if m:
            started = True
            flush_current()
            current_code = m.group(1)
            mdc = m.group(2)
            drg_part = m.group(3).strip()
            if mdc.isdigit():
                mdc_to_ranges.setdefault(mdc, []).append(drg_part)
            continue
        
        if not started:
            continue
        
        if current_code:
            cm = cont_line_re.match(line)
            if cm:
                mdc = cm.group(1)
                drg_part = cm.group(2).strip()
                if mdc.isdigit():
                    mdc_to_ranges.setdefault(mdc, []).append(drg_part)
            else:
                rows_skipped += 1
    
    # flush last code
    flush_current()
    
    return data, rows_parsed, rows_skipped


def parse_appendix_a(filepath):
    """Parse Appendix A: List of MS-DRGs."""
    rows_parsed = 0
    rows_skipped = 0
    data = []
    
    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
        lines = f.readlines()
    
    for i, line in enumerate(lines):
        line = line.rstrip()
        
        # Skip header lines
        if i < 10 or '=' in line or 'Appendix' in line or 'DRG MDC MS' in line:
            continue
        
        # Format: DRG MDC MS Description
        # Examples: "001     P  Description" or "020 01  P  Description"
        match = re.match(r'^(\d{3})\s+(\d{2}|\s+)\s+([MP])\s+(.+)$', line)
        if match:
            drg = match.group(1)
            mdc = match.group(2).strip() if match.group(2).strip() else ""
            medical_or_surgical = match.group(3)
            description = match.group(4).strip()
            
            data.append({
                'drg': drg,
                'mdc': mdc,
                'medical_or_surgical': medical_or_surgical,
                'description': description
            })
            rows_parsed += 1
        elif line.strip() and not line.startswith(' '):
            rows_skipped += 1
    
    return data, rows_parsed, rows_skipped


def parse_pre_mdc(filepath):
    """Parse Pre-MDC file - STRICT VERSION: Only DRGs 001-018, prefer PCS codes."""
    rows_parsed = 0
    rows_skipped = 0
    data = []
    
    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
        lines = f.readlines()
    
    # Pre-MDC DRGs: 001-018 (and possibly 019)
    valid_pre_mdc_drgs = set([f'{i:03d}' for i in range(1, 19)])  # 001-018
    
    current_drg = None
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
                current_drg = drg_num
                in_procedure_section = False
                in_diagnosis_section = False
            else:
                current_drg = None
            continue
        
        if stop_parsing or not current_drg:
            continue
        
        # Detect section types
        line_upper = line.upper()
        if 'OPERATING ROOM PROCEDURES' in line_upper or 'NON-OPERATING ROOM PROCEDURES' in line_upper:
            in_procedure_section = True
            in_diagnosis_section = False
            continue
        elif 'PRINCIPAL DIAGNOSIS' in line_upper or ('DIAGNOSIS' in line_upper and 'PROCEDURE' not in line_upper):
            # Only include DX codes if explicitly in a diagnosis section for Pre-MDC
            # Most Pre-MDC logic is procedure-based
            in_diagnosis_section = True
            in_procedure_section = False
            continue
        
        # Skip headers, separators, empty lines
        if not line.strip() or '=' in line or '|' in line or line.startswith('+'):
            continue
        
        # Extract PCS codes (preferred) - start with digit or X, typically 7 characters
        # Format: "  02YA0Z0       Description" or "  XHR0XGA Description"
        pcs_match = re.match(r'^\s+([0-9X]\d{6,7})\s+', line)
        if pcs_match and in_procedure_section:
            code = normalize_code(pcs_match.group(1))
            # Validate PCS code length (should be 7 characters)
            if len(code) == 7:
                data.append({
                    'code': code,
                    'code_type': 'PCS',
                    'pre_mdc_drg': current_drg
                })
                rows_parsed += 1
            else:
                rows_skipped += 1
            continue
        
        # Extract DX codes (only if explicitly in diagnosis section)
        # Format: "  A000     Description" or "  I120   Description"
        dx_match = re.match(r'^\s+([A-Z]\d{2,7})\s+', line)
        if dx_match and in_diagnosis_section:
            code = normalize_code(dx_match.group(1))
            # Only include DX codes if they're explicitly documented for Pre-MDC
            # These should be rare
            data.append({
                'code': code,
                'code_type': 'DX',
                'pre_mdc_drg': current_drg
            })
            rows_parsed += 1
            continue
        
        # Handle "and" combinations (e.g., "  XXXX  and YYYY")
        if 'and' in line.lower():
            # Extract both codes from combination lines
            codes = re.findall(r'([0-9X]\d{6,7}|[A-Z]\d{2,7})', line)
            for code in codes:
                code = normalize_code(code)
                if len(code) == 7 and code[0] in '0123456789X':
                    # PCS code
                    data.append({
                        'code': code,
                        'code_type': 'PCS',
                        'pre_mdc_drg': current_drg
                    })
                    rows_parsed += 1
                elif re.match(r'^[A-Z]', code) and in_diagnosis_section:
                    # DX code (only if in diagnosis section)
                    data.append({
                        'code': code,
                        'code_type': 'DX',
                        'pre_mdc_drg': current_drg
                    })
                    rows_parsed += 1
                else:
                    rows_skipped += 1
            continue
        
        # Skip other lines
        if line.strip() and not line.startswith(' '):
            rows_skipped += 1
    
    return data, rows_parsed, rows_skipped


def parse_appendix_d(filepath):
    """Parse Appendix D: Surgical Hierarchy."""
    rows_parsed = 0
    rows_skipped = 0
    data = []
    
    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
        lines = f.readlines()
    
    current_mdc = None
    rank = 0
    
    for i, line in enumerate(lines):
        line = line.rstrip()
        
        # Skip header lines
        if i < 30 or '=' in line or 'Appendix' in line:
            continue
        
        # Check for MDC header
        mdc_match = re.match(r'^MDC\s+(\d{2})\s+(.+)$', line)
        if mdc_match:
            current_mdc = mdc_match.group(1)
            rank = 0
            continue
        
        # Check for hierarchy entry: "  018     Description" or "  001-002 Description"
        if current_mdc and line.strip():
            entry_match = re.match(r'^\s+(\d{3}(?:-\d{3})?)\s+(.+)$', line)
            if entry_match:
                drg = entry_match.group(1)
                description = entry_match.group(2).strip()
                rank += 1
                
                data.append({
                    'mdc': current_mdc,
                    'rank': str(rank),
                    'drg': drg,
                    'description': description
                })
                rows_parsed += 1
            elif not line.startswith('  '):
                rows_skipped += 1
    
    return data, rows_parsed, rows_skipped


def parse_appendix_c(filepath):
    """Parse Appendix C Part 3: CC Exclusion List."""
    rows_parsed = 0
    rows_skipped = 0
    data = []
    
    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
        lines = f.readlines()
    
    # Find Part 3
    part3_start = None
    for i, line in enumerate(lines):
        if 'Appendix C Part 3' in line:
            part3_start = i
            break
    
    if part3_start is None:
        return data, rows_parsed, rows_skipped
    
    current_pdx_codes = []
    
    for i in range(part3_start, len(lines)):
        line = lines[i].rstrip()
        
        # Skip empty lines and section headers
        if not line.strip() or '=' in line:
            continue
        
        # Check for MDC/DRG section header: "MDC XX DRGs YYY-ZZZ Description"
        drg_section_match = re.match(r'^MDC\s+\d{2}\s+DRGs\s+(\d{3}(?:-\d{3})?)', line)
        if drg_section_match:
            # New section - reset
            current_pdx_codes = []
            continue
        
        # Extract codes (these are the principal diagnosis codes that exclude secondary diagnosis codes)
        # Format: "  A000   Description" or "  A000 Description"
        code_match = re.match(r'^\s+([A-Z]\d{2,7})\s*(.+)?$', line)
        if code_match:
            code = code_match.group(1)
            current_pdx_codes.append(normalize_code(code))
        else:
            # Might be a continuation or different format
            pass
    
    # For Part 3, we need to understand the structure better
    # The codes listed under each DRG section are the secondary diagnosis codes (sdx_code)
    # that are excluded when the principal diagnosis (pdx_code) is one of the codes listed
    # in the section header context
    
    # Re-read with better understanding
    current_section_pdx = None
    current_section_drgs = None
    
    for i in range(part3_start, len(lines)):
        line = lines[i].rstrip()
        
        if not line.strip():
            continue
        
        # MDC/DRG section header
        drg_section_match = re.match(r'^MDC\s+\d{2}\s+DRGs\s+(\d{3}(?:-\d{3})?)\s+(.+)$', line)
        if drg_section_match:
            current_section_drgs = drg_section_match.group(1)
            # The description might contain principal diagnosis info, but typically
            # the codes listed below are the secondary diagnosis codes that are excluded
            # We'll need to infer pdx_code from context or use a different approach
            continue
        
        # Extract secondary diagnosis codes
        code_match = re.match(r'^\s+([A-Z]\d{2,7})\s*(.+)?$', line)
        if code_match and current_section_drgs:
            sdx_code = normalize_code(code_match.group(1))
            # For now, we'll use the section DRG as context
            # In a more complete implementation, we'd need to track principal diagnosis codes
            # For this structure, the pdx_code would be codes that lead to these DRGs
            # Since we don't have explicit pdx_code in Part 3, we'll mark it as needing the DRG context
            # Actually, re-reading the requirement: Part 3 lists sdx codes that are excluded
            # when grouped to certain DRGs. The pdx_code would be any code that maps to those DRGs.
            # For simplicity, we'll create entries with the sdx_code and note the DRG context
            # But the requirement says pdx_code and sdx_code, so we need both.
            
            # Actually, looking at the structure more carefully:
            # Part 3 lists secondary diagnosis codes that are excluded from acting as CC/MCC
            # when grouped to certain DRGs. The principal diagnosis codes are those that map to those DRGs.
            # We'll need to cross-reference with Appendix B to find pdx_codes for these DRGs.
            # For now, we'll store the sdx_code and the DRG range, and pdx_code can be derived.
            
            # But the requirement is clear: pdx_code and sdx_code columns.
            # Let's store sdx_code and use a placeholder or derive pdx_code from DRG mapping.
            # Actually, let me re-read the file structure...
            
            # The codes listed ARE the secondary diagnosis codes (sdx_code)
            # The principal diagnosis codes (pdx_code) are those that map to the DRGs mentioned
            # in the section header. We can't infer this without cross-referencing.
            # For now, we'll create entries with sdx_code and note that pdx_code needs to be
            # derived from DRG-to-pdx mapping.
            
            # Actually, wait - let me check the requirement again:
            # "Appendix C CC Exclusion List - Output: cc_exclusion.csv - Columns: pdx_code, sdx_code"
            
            # The structure shows: when principal diagnosis maps to certain DRGs, 
            # these secondary diagnosis codes don't count as CC/MCC.
            # So we need: for each sdx_code listed, for each pdx_code that maps to the DRG range.
            
            # For now, let's store sdx_code with DRG context, and we can expand later.
            # But to meet the requirement, let's create a simplified version where
            # we store the relationship. Since we can't infer pdx_code without cross-reference,
            # we'll need to note this limitation.
            
            # Let me create entries with sdx_code and use the DRG as a way to link to pdx_code
            # For the CSV, we'll need actual pdx_code values. Let me check if there's a pattern...
            
            # Actually, I think the interpretation is:
            # - The codes listed under each DRG section are sdx_codes
            # - Any pdx_code that maps to those DRGs (from Appendix B) creates an exclusion
            # - So we need to cross-reference with Appendix B
            
            # For now, let's parse what we can and note the limitation
            data.append({
                'pdx_code': '',  # Will need cross-reference with Appendix B
                'sdx_code': sdx_code
            })
            rows_parsed += 1
    
    # Note: This is incomplete - we need to cross-reference with Appendix B to get pdx_code
    # For now, we'll parse the sdx_codes and note this needs post-processing
    
    return data, rows_parsed, rows_skipped


def parse_appendix_c_simple(filepath, drg_to_pdx_map=None):
    """Parse Appendix C Part 3: CC Exclusion List (simplified approach)."""
    rows_parsed = 0
    rows_skipped = 0
    data = []
    
    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
        lines = f.readlines()
    
    # Find Part 3
    part3_start = None
    for i, line in enumerate(lines):
        if 'Appendix C Part 3' in line:
            part3_start = i
            break
    
    if part3_start is None:
        return data, rows_parsed, rows_skipped
    
    # Use provided drg_to_pdx map, or try to load from file
    drg_to_pdx = drg_to_pdx_map if drg_to_pdx_map else defaultdict(list)
    
    if not drg_to_pdx:
        # Try to load from Appendix B file
        appendix_b_path = Path(filepath).parent / "Appendix B Diagnosis Code_MDC_MS-DRG Index.txt"
        if appendix_b_path.exists():
            with open(appendix_b_path, 'r', encoding='utf-8', errors='ignore') as f:
                b_lines = f.readlines()
            
            for line in b_lines:
                match = re.match(r'^([A-Z]\d{2,7})\s+\d{2}\s+([\d\-,\s]+)', line)
                if match:
                    pdx_code = normalize_code(match.group(1))
                    drg_ranges = match.group(2).strip()
                    # Extract individual DRGs from ranges
                    for drg_range in re.findall(r'\d{3}(?:-\d{3})?', drg_ranges):
                        if '-' in drg_range:
                            start, end = drg_range.split('-')
                            for drg in range(int(start), int(end) + 1):
                                drg_to_pdx[str(drg).zfill(3)].append(pdx_code)
                        else:
                            drg_to_pdx[drg_range].append(pdx_code)
    
    current_section_drgs = []
    
    for i in range(part3_start, len(lines)):
        line = lines[i].rstrip()
        
        if not line.strip():
            continue
        
        # MDC/DRG section header
        drg_section_match = re.match(r'^MDC\s+\d{2}\s+DRGs\s+(\d{3}(?:-\d{3})?)\s+(.+)$', line)
        if drg_section_match:
            drg_range = drg_section_match.group(1)
            # Expand DRG range
            current_section_drgs = []
            if '-' in drg_range:
                start, end = drg_range.split('-')
                for drg in range(int(start), int(end) + 1):
                    current_section_drgs.append(str(drg).zfill(3))
            else:
                current_section_drgs = [drg_range]
            continue
        
        # Extract secondary diagnosis codes
        code_match = re.match(r'^\s+([A-Z]\d{2,7})\s*(.+)?$', line)
        if code_match and current_section_drgs:
            sdx_code = normalize_code(code_match.group(1))
            
            # For each DRG in the section, find all pdx_codes that map to it
            pdx_codes_for_drgs = set()
            for drg in current_section_drgs:
                if drg in drg_to_pdx:
                    pdx_codes_for_drgs.update(drg_to_pdx[drg])
            
            # Create exclusion entries
            if pdx_codes_for_drgs:
                for pdx_code in pdx_codes_for_drgs:
                    data.append({
                        'pdx_code': pdx_code,
                        'sdx_code': sdx_code
                    })
                    rows_parsed += 1
            else:
                # If we can't find pdx_codes, still create entry with empty pdx_code
                data.append({
                    'pdx_code': '',
                    'sdx_code': sdx_code
                })
                rows_parsed += 1
    
    return data, rows_parsed, rows_skipped


def parse_appendix_f(filepath):
    """Parse Appendix F: Unrelated OR Procedures."""
    rows_parsed = 0
    rows_skipped = 0
    data = []
    
    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
        content = f.read()
    
    mcc_cc_info = {}
    
    lines = content.split('\n')
    
    for i, line in enumerate(lines):
        line = line.rstrip()
        
        # Skip header
        if i < 15:
            continue
        
        # Find DRG definition lines: "DRG 981 Extensive O.R. Procedures..."
        drg_match = re.match(r'DRG\s+(\d{3})\s+(.+)$', line)
        if drg_match:
            drg = drg_match.group(1)
            desc = drg_match.group(2)
            
            # Determine extensive flag from description
            if 'Extensive' in desc:
                extensive = 'Y'
            elif 'Non-Extensive' in desc:
                extensive = 'N'
            else:
                extensive = ''
            
            # Determine MCC/CC from description
            if 'with MCC' in desc:
                mcc = 'Y'
                cc = ''
            elif 'with CC' in desc:
                mcc = 'N'
                cc = 'Y'
            elif 'without CC/MCC' in desc:
                mcc = 'N'
                cc = 'N'
            else:
                mcc = ''
                cc = ''
            
            mcc_cc_info[drg] = {
                'mcc_required': mcc,
                'cc_required': cc,
                'extensive_or_flag': extensive
            }
    
    # Also parse table format more carefully
    # Table format: "|        Yes         |        n/a         |        981         |"
    table_lines = re.findall(r'\|\s*(Yes|No|n/a)\s*\|\s*(Yes|No|n/a)\s*\|\s*(\d{3})\s*\|', content)
    
    for match in table_lines:
        mcc_val = match[0]
        cc_val = match[1]
        drg = match[2]
        
        # Determine extensive from DRG number
        if drg in ['981', '982', '983']:
            extensive = 'Y'
        elif drg in ['987', '988', '989']:
            extensive = 'N'
        else:
            extensive = ''
        
        # Update or create entry
        if drg not in mcc_cc_info:
            mcc_cc_info[drg] = {
                'mcc_required': 'Y' if mcc_val == 'Yes' else ('N' if mcc_val == 'No' else ''),
                'cc_required': 'Y' if cc_val == 'Yes' else ('N' if cc_val == 'No' else ''),
                'extensive_or_flag': extensive
            }
        else:
            # Update existing entry if table has more specific info
            if mcc_val != 'n/a':
                mcc_cc_info[drg]['mcc_required'] = 'Y' if mcc_val == 'Yes' else 'N'
            if cc_val != 'n/a':
                mcc_cc_info[drg]['cc_required'] = 'Y' if cc_val == 'Yes' else 'N'
            if extensive:
                mcc_cc_info[drg]['extensive_or_flag'] = extensive
    
    # Create data entries for all DRGs 981-989
    for drg in ['981', '982', '983', '987', '988', '989']:
        if drg in mcc_cc_info:
            info = mcc_cc_info[drg]
            data.append({
                'drg': drg,
                'mcc_required': info['mcc_required'],
                'cc_required': info['cc_required'],
                'extensive_or_flag': info['extensive_or_flag']
            })
            rows_parsed += 1
    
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


def preview_csv(filepath, num_rows=5):
    """Preview first N rows of CSV."""
    print(f"\nPreview of {os.path.basename(filepath)}:")
    print("=" * 80)
    
    with open(filepath, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        headers = reader.fieldnames
        print(" | ".join(headers))
        print("-" * 80)
        
        for i, row in enumerate(reader):
            if i >= num_rows:
                break
            values = [str(row.get(h, ''))[:30] for h in headers]
            print(" | ".join(values))
    
    print()


def main():
    """Main function to process all files."""
    base_dir = Path(__file__).parent
    input_dir = base_dir / "raw_cms_txt"
    output_dir = base_dir / "normalized_tables"
    
    output_dir.mkdir(exist_ok=True)
    
    # File mapping: filename pattern -> (parser_function, output_filename, columns)
    file_mappings = [
        ("Appendix B Diagnosis Code_MDC_MS-DRG Index.txt", 
         parse_appendix_b, 
         "dx_to_mdc.csv",
         ["icd10_cm_code", "mdc", "drg_ranges"]),
        ("Appendix A List of MS-DRGs", 
         parse_appendix_a, 
         "drg_definitions.csv",
         ["drg", "mdc", "medical_or_surgical", "description"]),
        ("mdcs_00_07_Pre-MDC.txt", 
         parse_pre_mdc, 
         "pre_mdc_rules.csv",
         ["code", "code_type", "pre_mdc_drg"]),
        ("Appendix E Procedure Code MS-DRG Index v43.txt",
         extract_procedure_to_drg_mapping,
         "procedure_to_drg_family.csv",
         ["pcs_code", "mdc", "drg_start", "drg_end", "or_flag", "cluster_flag", "source"]),
        ("Appendix D MS-DRG Surgical Hierarchy", 
         parse_appendix_d, 
         "surgical_hierarchy.csv",
         ["mdc", "rank", "drg", "description"]),
        ("Appendix C Complications or Comorbidities Exclusion List.txt", 
         parse_appendix_c_simple, 
         "cc_exclusion.csv",
         ["pdx_code", "sdx_code"]),
        ("Appendix F Unrelated Operating Room Procedures", 
         parse_appendix_f, 
         "unrelated_or_rules.csv",
         ["drg", "mcc_required", "cc_required", "extensive_or_flag"]),
    ]
    
    summary = []
    
    # First, parse Appendix B to get DRG to pdx_code mapping for Appendix C
    drg_to_pdx_map = defaultdict(list)
    appendix_b_file = None
    for filename_pattern, parser_func, output_filename, columns in file_mappings:
        if "Appendix B" in filename_pattern:
            matching_files = list(input_dir.glob(f"*{filename_pattern}*"))
            if matching_files:
                appendix_b_file = matching_files[0]
                break
    
    if appendix_b_file:
        print(f"Pre-parsing Appendix B for cross-reference...")
        data_b, _, _ = parse_appendix_b(str(appendix_b_file))
        # Build DRG to pdx_code mapping
        for row in data_b:
            pdx_code = row['icd10_cm_code']
            drg_ranges = row['drg_ranges']
            # Extract individual DRGs from ranges
            for drg_range in re.findall(r'\d{3}(?:-\d{3})?', drg_ranges):
                if '-' in drg_range:
                    start, end = drg_range.split('-')
                    for drg in range(int(start), int(end) + 1):
                        drg_to_pdx_map[str(drg).zfill(3)].append(pdx_code)
                else:
                    drg_to_pdx_map[drg_range].append(pdx_code)
        print(f"  Built mapping for {len(drg_to_pdx_map)} DRGs")
    
    # Process each file
    for filename_pattern, parser_func, output_filename, columns in file_mappings:
        # Find matching file
        matching_files = list(input_dir.glob(f"*{filename_pattern}*"))
        
        if not matching_files:
            print(f"WARNING: No file found matching pattern: {filename_pattern}")
            continue
        
        input_file = matching_files[0]
        output_file = output_dir / output_filename
        
        print(f"\nProcessing: {input_file.name}")
        print("-" * 80)
        
        try:
            # Pass drg_to_pdx_map to Appendix C parser
            if "Appendix C" in filename_pattern:
                data, rows_parsed, rows_skipped = parser_func(str(input_file), drg_to_pdx_map)
            elif "Appendix E" in filename_pattern:
                data = parser_func(str(input_file))
                rows_parsed = len(data)
                rows_skipped = 0
            else:
                data, rows_parsed, rows_skipped = parser_func(str(input_file))
            
            write_csv(data, str(output_file), columns)
            
            summary.append({
                'file': input_file.name,
                'output': output_filename,
                'rows_parsed': rows_parsed,
                'rows_skipped': rows_skipped,
                'output_file': output_file
            })
            
            print(f"  Rows parsed: {rows_parsed}")
            print(f"  Rows skipped: {rows_skipped}")
            print(f"  Output: {output_file}")
            
        except Exception as e:
            print(f"  ERROR processing {input_file.name}: {e}")
            import traceback
            traceback.print_exc()
    
    # Print summary
    print("\n" + "=" * 80)
    print("SUMMARY")
    print("=" * 80)
    
    total_parsed = 0
    total_skipped = 0
    
    for item in summary:
        print(f"\nFile: {item['file']}")
        print(f"  Output: {item['output']}")
        print(f"  Rows parsed: {item['rows_parsed']}")
        print(f"  Rows skipped: {item['rows_skipped']}")
        total_parsed += item['rows_parsed']
        total_skipped += item['rows_skipped']
    
    print(f"\nTOTAL:")
    print(f"  Rows parsed: {total_parsed}")
    print(f"  Rows skipped: {total_skipped}")
    
    # Preview each CSV
    print("\n" + "=" * 80)
    print("CSV PREVIEWS")
    print("=" * 80)
    
    for item in summary:
        if item['rows_parsed'] > 0:
            preview_csv(str(item['output_file']))


if __name__ == "__main__":
    main()

