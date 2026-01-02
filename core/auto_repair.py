"""
Auto-Repair Module for MS-DRG Grouper.
Extracts missing data from CMS source files and updates normalized tables.
"""

import pandas as pd
from pathlib import Path
from typing import List, Dict, Set, Optional
from datetime import datetime
import shutil
import re

# Import existing parsers
from normalize_all import parse_appendix_b, parse_appendix_d, normalize_code
from extract_procedure_to_drg import extract_procedure_to_drg_mapping
from normalize_medical_mdc_files import parse_medical_table_section, extract_mdc_number


class AutoRepair:
    """Auto-repair engine for missing CMS data."""
    
    def __init__(self, data_dir: str = "data/normalized_tables", raw_dir: str = "data/raw_cms_txt"):
        """
        Initialize auto-repair engine.
        
        Args:
            data_dir: Directory containing normalized CSV files
            raw_dir: Directory containing raw CMS text files
        """
        self.data_dir = Path(data_dir)
        self.raw_dir = Path(raw_dir)
        self.backup_dir = Path("backups")
        self.backup_dir.mkdir(exist_ok=True)
        
        # Track repairs
        self.repairs_applied = []
        self.rows_added = {}
        self.files_modified = set()
    
    def backup_normalized_tables(self) -> str:
        """
        Create timestamped backup of normalized tables.
        
        Returns:
            Backup directory path
        """
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = self.backup_dir / f"normalized_tables_{timestamp}"
        backup_path.mkdir(exist_ok=True)
        
        # Copy all CSV files
        for csv_file in self.data_dir.glob("*.csv"):
            shutil.copy2(csv_file, backup_path / csv_file.name)
        
        print(f"Created backup: {backup_path}")
        return str(backup_path)
    
    def repair_missing_mdc(self, failures: List[Dict]) -> int:
        """
        Repair missing MDC mappings from Appendix B.
        
        Args:
            failures: List of failure classifications with MISSING_MDC category
        
        Returns:
            Number of rows added
        """
        missing_mdc_failures = [
            f for f in failures
            if f["classification"]["category"] == "MISSING_MDC"
        ]
        
        if not missing_mdc_failures:
            return 0
        
        print(f"Repairing {len(missing_mdc_failures)} missing MDC mappings...")
        
        # Load Appendix B
        appendix_b_path = self.raw_dir / "Appendix B Diagnosis Code_MDC_MS-DRG Index.txt"
        if not appendix_b_path.exists():
            print(f"Warning: {appendix_b_path} not found, skipping MDC repairs")
            return 0
        
        # Parse Appendix B
        appendix_b_data, _, _ = parse_appendix_b(str(appendix_b_path))
        
        # Create lookup
        appendix_b_lookup = {}
        for entry in appendix_b_data:
            dx = entry['icd10_cm_code']
            if dx not in appendix_b_lookup:
                appendix_b_lookup[dx] = []
            appendix_b_lookup[dx].append(entry)
        
        # Load current dx_to_mdc.csv
        dx_to_mdc_path = self.data_dir / "dx_to_mdc.csv"
        current_df = pd.read_csv(dx_to_mdc_path)
        current_df['icd10_cm_code'] = current_df['icd10_cm_code'].str.upper().str.replace('.', '', regex=False).str.strip()
        current_df['mdc'] = current_df['mdc'].astype(str).str.zfill(2)
        
        existing_dx = set(current_df['icd10_cm_code'].unique())
        
        # Find missing entries
        new_rows = []
        for failure in missing_mdc_failures:
            dx = failure["test_case"]["principal_dx"]
            normalized_dx = normalize_code(dx)
            
            if normalized_dx in existing_dx:
                continue  # Already exists
            
            if normalized_dx in appendix_b_lookup:
                # Add all MDC mappings for this DX
                for entry in appendix_b_lookup[normalized_dx]:
                    new_rows.append({
                        'icd10_cm_code': entry['icd10_cm_code'],
                        'mdc': str(entry['mdc']).zfill(2),
                        'drg_ranges': entry.get('drg_ranges', '')
                    })
                    self.repairs_applied.append({
                        "type": "MISSING_MDC",
                        "dx": normalized_dx,
                        "mdc": entry['mdc'],
                        "source": "Appendix B"
                    })
        
        if new_rows:
            # Remove duplicates
            new_df = pd.DataFrame(new_rows)
            new_df = new_df.drop_duplicates(subset=['icd10_cm_code', 'mdc'])
            
            # Append to existing
            combined_df = pd.concat([current_df, new_df], ignore_index=True)
            combined_df = combined_df.drop_duplicates(subset=['icd10_cm_code', 'mdc'], keep='first')
            
            # Save
            combined_df.to_csv(dx_to_mdc_path, index=False)
            self.files_modified.add(str(dx_to_mdc_path))
            self.rows_added[str(dx_to_mdc_path)] = len(new_df)
            
            print(f"Added {len(new_df)} MDC mappings")
            return len(new_df)
        
        return 0
    
    def repair_missing_procedures(self, failures: List[Dict]) -> int:
        """
        Repair missing procedure mappings from Appendix E.
        
        Args:
            failures: List of failure classifications with MISSING_PROCEDURE_MAPPING category
        
        Returns:
            Number of rows added
        """
        missing_proc_failures = [
            f for f in failures
            if f["classification"]["category"] == "MISSING_PROCEDURE_MAPPING"
        ]
        
        if not missing_proc_failures:
            return 0
        
        print(f"Repairing {len(missing_proc_failures)} missing procedure mappings...")
        
        # Find Appendix E file (may be in different locations)
        appendix_e_files = list(self.raw_dir.glob("*Appendix E*"))
        if not appendix_e_files:
            # Try looking in parent directory
            parent_raw = self.raw_dir.parent / "raw_cms_txt"
            appendix_e_files = list(parent_raw.glob("*Appendix E*")) if parent_raw.exists() else []
        
        if not appendix_e_files:
            print("Warning: Appendix E file not found, skipping procedure repairs")
            return 0
        
        # Use first found Appendix E file
        appendix_e_path = appendix_e_files[0]
        
        # Extract procedure mappings
        try:
            procedure_mappings = extract_procedure_to_drg_mapping(str(appendix_e_path))
        except Exception as e:
            print(f"Error extracting procedure mappings: {e}")
            return 0
        
        # Load current procedure_to_drg_family.csv
        proc_path = self.data_dir / "procedure_to_drg_family.csv"
        current_df = pd.read_csv(proc_path)
        current_df['mdc'] = current_df['mdc'].astype(str).str.zfill(2)
        current_df['pcs_code'] = current_df['pcs_code'].str.upper().str.replace('.', '', regex=False).str.strip()
        
        # Create lookup of existing mappings
        existing_mappings = set()
        for _, row in current_df.iterrows():
            key = (row['pcs_code'], row['mdc'], row['drg_start'], row['drg_end'])
            existing_mappings.add(key)
        
        # Find missing entries
        new_rows = []
        missing_procs = set()
        for failure in missing_proc_failures:
            missing_data = failure["classification"]["missing_data"]
            pcs_code = missing_data.get("pcs_code")
            mdc = missing_data.get("mdc")
            
            if pcs_code and mdc:
                missing_procs.add((normalize_code(pcs_code), str(mdc).zfill(2)))
        
        # Find mappings for missing procedures
        for mapping in procedure_mappings:
            pcs = normalize_code(mapping['pcs_code'])
            mdc = str(mapping['mdc']).zfill(2)
            key = (pcs, mdc, mapping['drg_start'], mapping['drg_end'])
            
            if (pcs, mdc) in missing_procs and key not in existing_mappings:
                new_rows.append(mapping)
                self.repairs_applied.append({
                    "type": "MISSING_PROCEDURE_MAPPING",
                    "pcs_code": pcs,
                    "mdc": mdc,
                    "drg_start": mapping['drg_start'],
                    "drg_end": mapping['drg_end'],
                    "source": "Appendix E"
                })
        
        if new_rows:
            new_df = pd.DataFrame(new_rows)
            combined_df = pd.concat([current_df, new_df], ignore_index=True)
            combined_df = combined_df.drop_duplicates(subset=['pcs_code', 'mdc', 'drg_start', 'drg_end'], keep='first')
            
            combined_df.to_csv(proc_path, index=False)
            self.files_modified.add(str(proc_path))
            self.rows_added[str(proc_path)] = len(new_df)
            
            print(f"Added {len(new_df)} procedure mappings")
            return len(new_df)
        
        return 0
    
    def repair_missing_hierarchy(self, failures: List[Dict]) -> int:
        """
        Repair missing hierarchy entries from Appendix D.
        
        Args:
            failures: List of failure classifications with MISSING_HIERARCHY category
        
        Returns:
            Number of rows added
        """
        missing_hier_failures = [
            f for f in failures
            if f["classification"]["category"] == "MISSING_HIERARCHY"
        ]
        
        if not missing_hier_failures:
            return 0
        
        print(f"Repairing {len(missing_hier_failures)} missing hierarchy entries...")
        
        # Load Appendix D
        appendix_d_path = self.raw_dir / "Appendix D MS-DRG Surgical Hierarchy by MDC and MS-DRG .txt"
        if not appendix_d_path.exists():
            print(f"Warning: {appendix_d_path} not found, skipping hierarchy repairs")
            return 0
        
        # Parse Appendix D
        appendix_d_data, _, _ = parse_appendix_d(str(appendix_d_path))
        
        # Create lookup by MDC
        hierarchy_lookup = {}
        for entry in appendix_d_data:
            mdc = str(entry['mdc']).zfill(2)
            if mdc not in hierarchy_lookup:
                hierarchy_lookup[mdc] = []
            hierarchy_lookup[mdc].append(entry)
        
        # Load current surgical_hierarchy.csv
        hier_path = self.data_dir / "surgical_hierarchy.csv"
        current_df = pd.read_csv(hier_path)
        current_df['mdc'] = current_df['mdc'].astype(str).str.zfill(2)
        
        # Create lookup of existing entries
        existing_entries = set()
        for _, row in current_df.iterrows():
            key = (row['mdc'], row['drg'], row['rank'])
            existing_entries.add(key)
        
        # Find missing entries
        new_rows = []
        missing_mdcs = set()
        for failure in missing_hier_failures:
            missing_data = failure["classification"]["missing_data"]
            mdc = missing_data.get("mdc")
            if mdc:
                missing_mdcs.add(str(mdc).zfill(2))
        
        # Add all hierarchy entries for missing MDCs
        for mdc in missing_mdcs:
            if mdc in hierarchy_lookup:
                for entry in hierarchy_lookup[mdc]:
                    key = (entry['mdc'], entry['drg'], entry['rank'])
                    if key not in existing_entries:
                        new_rows.append(entry)
                        self.repairs_applied.append({
                            "type": "MISSING_HIERARCHY",
                            "mdc": mdc,
                            "drg": entry['drg'],
                            "rank": entry['rank'],
                            "source": "Appendix D"
                        })
        
        if new_rows:
            new_df = pd.DataFrame(new_rows)
            combined_df = pd.concat([current_df, new_df], ignore_index=True)
            combined_df = combined_df.drop_duplicates(subset=['mdc', 'drg', 'rank'], keep='first')
            combined_df = combined_df.sort_values(['mdc', 'rank'])
            
            combined_df.to_csv(hier_path, index=False)
            self.files_modified.add(str(hier_path))
            self.rows_added[str(hier_path)] = len(new_df)
            
            print(f"Added {len(new_df)} hierarchy entries")
            return len(new_df)
        
        return 0
    
    def repair_missing_medical(self, failures: List[Dict]) -> int:
        """
        Repair missing medical mappings from MDC-specific files.
        
        Args:
            failures: List of failure classifications with MISSING_MEDICAL_MAPPING category
        
        Returns:
            Number of rows added
        """
        missing_medical_failures = [
            f for f in failures
            if f["classification"]["category"] == "MISSING_MEDICAL_MAPPING"
        ]
        
        if not missing_medical_failures:
            return 0
        
        print(f"Repairing {len(missing_medical_failures)} missing medical mappings...")
        
        # Find MDC-specific files
        mdc_files = list(self.raw_dir.glob("mdcs_*.txt"))
        
        if not mdc_files:
            print("Warning: MDC-specific files not found, skipping medical repairs")
            return 0
        
        # Load current medical_dx_to_drg_family.csv
        medical_path = self.data_dir / "medical_dx_to_drg_family.csv"
        if medical_path.exists():
            current_df = pd.read_csv(medical_path)
            current_df['mdc'] = current_df['mdc'].astype(str).str.zfill(2)
            current_df['icd10_cm_code'] = current_df['icd10_cm_code'].str.upper().str.replace('.', '', regex=False).str.strip()
        else:
            # Create empty dataframe with correct columns
            current_df = pd.DataFrame(columns=['icd10_cm_code', 'mdc', 'drg_start', 'drg_end', 'rule_type', 'source_file'])
        
        # Create lookup of existing mappings
        existing_mappings = set()
        for _, row in current_df.iterrows():
            key = (row['icd10_cm_code'], row['mdc'], row['drg_start'], row['drg_end'])
            existing_mappings.add(key)
        
        # Group failures by MDC
        failures_by_mdc = {}
        for failure in missing_medical_failures:
            missing_data = failure["classification"]["missing_data"]
            mdc = missing_data.get("mdc")
            if mdc:
                mdc_normalized = str(mdc).zfill(2)
                if mdc_normalized not in failures_by_mdc:
                    failures_by_mdc[mdc_normalized] = []
                failures_by_mdc[mdc_normalized].append(failure)
        
        # Process each MDC file
        new_rows = []
        for mdc_file in mdc_files:
            mdc_num = extract_mdc_number(str(mdc_file))
            if not mdc_num or mdc_num not in failures_by_mdc:
                continue
            
            print(f"Processing MDC {mdc_num} file: {mdc_file.name}")
            
            try:
                with open(mdc_file, 'r', encoding='utf-8', errors='ignore') as f:
                    content = f.read()
                
                # Parse medical mappings
                mappings = parse_medical_table_section(content, mdc_num, mdc_file.name)
                
                # Add mappings that don't already exist
                for mapping in mappings:
                    key = (
                        mapping['icd10_cm_code'],
                        mapping['mdc'],
                        mapping['drg_start'],
                        mapping['drg_end']
                    )
                    if key not in existing_mappings:
                        new_rows.append(mapping)
                        existing_mappings.add(key)
                        self.repairs_applied.append({
                            "type": "MISSING_MEDICAL_MAPPING",
                            "dx": mapping['icd10_cm_code'],
                            "mdc": mapping['mdc'],
                            "drg_start": mapping['drg_start'],
                            "drg_end": mapping['drg_end'],
                            "source": mdc_file.name
                        })
            
            except Exception as e:
                print(f"Error processing {mdc_file}: {e}")
                continue
        
        if new_rows:
            new_df = pd.DataFrame(new_rows)
            combined_df = pd.concat([current_df, new_df], ignore_index=True)
            combined_df = combined_df.drop_duplicates(subset=['icd10_cm_code', 'mdc', 'drg_start', 'drg_end'], keep='first')
            
            combined_df.to_csv(medical_path, index=False)
            self.files_modified.add(str(medical_path))
            self.rows_added[str(medical_path)] = len(new_df)
            
            print(f"Added {len(new_df)} medical mappings")
            return len(new_df)
        
        return 0
    
    def repair_missing_fallback(self, failures: List[Dict]) -> int:
        """
        Repair missing fallback mappings (update drg_ranges in dx_to_mdc.csv).
        
        Args:
            failures: List of failure classifications with MISSING_FALLBACK category
        
        Returns:
            Number of rows updated
        """
        missing_fallback_failures = [
            f for f in failures
            if f["classification"]["category"] == "MISSING_FALLBACK"
        ]
        
        if not missing_fallback_failures:
            return 0
        
        print(f"Repairing {len(missing_fallback_failures)} missing fallback mappings...")
        
        # Load Appendix B
        appendix_b_path = self.raw_dir / "Appendix B Diagnosis Code_MDC_MS-DRG Index.txt"
        if not appendix_b_path.exists():
            print(f"Warning: {appendix_b_path} not found, skipping fallback repairs")
            return 0
        
        # Parse Appendix B
        appendix_b_data, _, _ = parse_appendix_b(str(appendix_b_path))
        
        # Create lookup
        appendix_b_lookup = {}
        for entry in appendix_b_data:
            dx = entry['icd10_cm_code']
            mdc = str(entry['mdc']).zfill(2)
            key = (dx, mdc)
            if key not in appendix_b_lookup:
                appendix_b_lookup[key] = []
            appendix_b_lookup[key].append(entry['drg_ranges'])
        
        # Load current dx_to_mdc.csv
        dx_to_mdc_path = self.data_dir / "dx_to_mdc.csv"
        current_df = pd.read_csv(dx_to_mdc_path)
        current_df['icd10_cm_code'] = current_df['icd10_cm_code'].str.upper().str.replace('.', '', regex=False).str.strip()
        current_df['mdc'] = current_df['mdc'].astype(str).str.zfill(2)
        
        # Update rows with missing or empty drg_ranges
        rows_updated = 0
        for failure in missing_fallback_failures:
            missing_data = failure["classification"]["missing_data"]
            dx = normalize_code(missing_data.get("principal_dx"))
            mdc = str(missing_data.get("mdc")).zfill(2)
            
            key = (dx, mdc)
            if key in appendix_b_lookup:
                # Update drg_ranges
                drg_ranges = ' '.join(appendix_b_lookup[key])
                
                # Find matching rows
                mask = (current_df['icd10_cm_code'] == dx) & (current_df['mdc'] == mdc)
                if mask.any():
                    # Update drg_ranges if empty or missing
                    current_df.loc[mask, 'drg_ranges'] = drg_ranges
                    rows_updated += mask.sum()
                    
                    self.repairs_applied.append({
                        "type": "MISSING_FALLBACK",
                        "dx": dx,
                        "mdc": mdc,
                        "drg_ranges": drg_ranges,
                        "source": "Appendix B"
                    })
        
        if rows_updated > 0:
            current_df.to_csv(dx_to_mdc_path, index=False)
            self.files_modified.add(str(dx_to_mdc_path))
            self.rows_added[str(dx_to_mdc_path)] = rows_updated
            
            print(f"Updated {rows_updated} fallback mappings")
            return rows_updated
        
        return 0
    
    def apply_repairs(self, failures: List[Dict]) -> Dict:
        """
        Apply all repairs based on failure classifications.
        
        Args:
            failures: List of failure classifications
        
        Returns:
            Dictionary with repair summary
        """
        print("\n" + "=" * 80)
        print("APPLYING REPAIRS")
        print("=" * 80)
        
        # Backup first
        backup_path = self.backup_normalized_tables()
        
        # Group failures by category
        failures_by_category = {}
        for failure in failures:
            category = failure["classification"]["category"]
            if category not in failures_by_category:
                failures_by_category[category] = []
            failures_by_category[category].append(failure)
        
        # Apply repairs in order
        total_rows_added = 0
        
        # 1. Missing MDC
        if "MISSING_MDC" in failures_by_category:
            rows = self.repair_missing_mdc(failures_by_category["MISSING_MDC"])
            total_rows_added += rows
        
        # 2. Missing procedures
        if "MISSING_PROCEDURE_MAPPING" in failures_by_category:
            rows = self.repair_missing_procedures(failures_by_category["MISSING_PROCEDURE_MAPPING"])
            total_rows_added += rows
        
        # 3. Missing hierarchy
        if "MISSING_HIERARCHY" in failures_by_category:
            rows = self.repair_missing_hierarchy(failures_by_category["MISSING_HIERARCHY"])
            total_rows_added += rows
        
        # 4. Missing medical mappings
        if "MISSING_MEDICAL_MAPPING" in failures_by_category:
            rows = self.repair_missing_medical(failures_by_category["MISSING_MEDICAL_MAPPING"])
            total_rows_added += rows
        
        # 5. Missing fallback
        if "MISSING_FALLBACK" in failures_by_category:
            rows = self.repair_missing_fallback(failures_by_category["MISSING_FALLBACK"])
            total_rows_added += rows
        
        return {
            "backup_path": backup_path,
            "repairs_applied": len(self.repairs_applied),
            "rows_added": total_rows_added,
            "files_modified": list(self.files_modified),
            "rows_by_file": self.rows_added,
            "repair_details": self.repairs_applied
        }


def main():
    """Main execution function."""
    import argparse
    import json
    
    parser = argparse.ArgumentParser(description="Auto-repair missing CMS data")
    parser.add_argument("--classifications", type=str, required=True, help="Failure classifications JSON file")
    parser.add_argument("--output", type=str, default="repair_log.json", help="Repair log output file")
    
    args = parser.parse_args()
    
    # Load classifications
    with open(args.classifications, 'r') as f:
        classifications = json.load(f)
    
    # Initialize repair engine
    repair_engine = AutoRepair()
    
    # Apply repairs
    repair_summary = repair_engine.apply_repairs(classifications)
    
    # Save repair log
    with open(args.output, 'w') as f:
        json.dump(repair_summary, f, indent=2)
    
    print(f"\nRepair summary saved to {args.output}")
    print(f"Total repairs applied: {repair_summary['repairs_applied']}")
    print(f"Total rows added: {repair_summary['rows_added']}")
    print(f"Files modified: {len(repair_summary['files_modified'])}")


if __name__ == "__main__":
    main()






