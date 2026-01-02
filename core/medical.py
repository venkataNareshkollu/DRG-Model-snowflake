"""
Medical DRG Resolver - Resolves final MS-DRG for medical cases.
Deterministic implementation using CMS medical diagnosis-to-DRG mappings.
"""

from typing import Optional, Dict, List, Set
from pathlib import Path
import pandas as pd
from dataclasses import dataclass

from config.paths import NORMALIZED_TABLES_DIR
from core.models import SeverityTier


@dataclass
class MedicalDRGResult:
    """Result from medical DRG resolution."""
    final_drg: Optional[int]
    description: Optional[str]
    decision_trace: List[Dict[str, str]]


class MedicalDRGResolver:
    """Resolves final MS-DRG for medical cases based on principal diagnosis and severity."""
    
    def __init__(
        self,
        medical_dx_to_drg_path: Optional[str] = None,
        drg_definitions_path: Optional[str] = None,
        dx_to_mdc_path: Optional[str] = None
    ):
        """
        Initialize Medical DRG Resolver.
        
        Args:
            medical_dx_to_drg_path: Path to medical_dx_to_drg_family.csv
            drg_definitions_path: Path to drg_definitions.csv
            dx_to_mdc_path: Path to dx_to_mdc.csv (for fallback)
        
        Raises:
            FileNotFoundError: If required CSV file is missing
            ValueError: If CSV file is malformed
        """
        base_path = NORMALIZED_TABLES_DIR
        medical_path = Path(medical_dx_to_drg_path) if medical_dx_to_drg_path else base_path / "medical_dx_to_drg_family.csv"
        drg_path = Path(drg_definitions_path) if drg_definitions_path else base_path / "drg_definitions.csv"
        dx_to_mdc_path_obj = Path(dx_to_mdc_path) if dx_to_mdc_path else base_path / "dx_to_mdc.csv"
        
        if not medical_path.exists():
            raise FileNotFoundError(f"Medical diagnosis-to-DRG mapping file not found: {medical_path}")
        if not drg_path.exists():
            raise FileNotFoundError(f"DRG definitions file not found: {drg_path}")
        if not dx_to_mdc_path_obj.exists():
            raise FileNotFoundError(f"DX-to-MDC mapping file not found: {dx_to_mdc_path_obj}")
        
        # Load medical diagnosis-to-DRG mappings
        self.medical_df = pd.read_csv(medical_path)
        required_cols = ['icd10_cm_code', 'mdc', 'drg_start', 'drg_end', 'rule_type', 'source_file']
        if not all(col in self.medical_df.columns for col in required_cols):
            raise ValueError(f"Medical mapping CSV must have columns: {required_cols}")
        
        # Normalize codes
        self.medical_df['icd10_cm_code'] = self.medical_df['icd10_cm_code'].str.upper().str.replace('.', '', regex=False).str.strip()
        self.medical_df['mdc'] = self.medical_df['mdc'].astype(str).str.zfill(2)
        
        # Load DRG definitions
        self.drg_df = pd.read_csv(drg_path)
        required_drg_cols = ['drg', 'mdc', 'medical_or_surgical', 'description']
        if not all(col in self.drg_df.columns for col in required_drg_cols):
            raise ValueError(f"DRG definitions CSV must have columns: {required_drg_cols}")
        
        # Normalize DRG to int
        self.drg_df['drg'] = self.drg_df['drg'].astype(int)
        # Normalize MDC to string
        self.drg_df['mdc'] = self.drg_df['mdc'].apply(
            lambda x: str(int(x)).zfill(2) if pd.notna(x) and not pd.isna(x) else ''
        )
        
        # Load dx_to_mdc for fallback (when MDC not explicitly supported)
        self.dx_to_mdc_df = pd.read_csv(dx_to_mdc_path_obj)
        required_dx_cols = ['icd10_cm_code', 'mdc', 'drg_ranges']
        if not all(col in self.dx_to_mdc_df.columns for col in required_dx_cols):
            raise ValueError(f"DX-to-MDC CSV must have columns: {required_dx_cols}")
        
        # Normalize codes
        self.dx_to_mdc_df['icd10_cm_code'] = self.dx_to_mdc_df['icd10_cm_code'].str.upper().str.replace('.', '', regex=False).str.strip()
        self.dx_to_mdc_df['mdc'] = self.dx_to_mdc_df['mdc'].astype(str).str.zfill(2)
    
    def get_supported_mdcs(self) -> Set[str]:
        """Get set of MDCs that have medical mappings."""
        return set(self.medical_df['mdc'].unique())
    
    def _parse_drg_ranges_string(self, drg_ranges_str: str) -> Set[int]:
        """
        Parse DRG ranges string from dx_to_mdc.csv.
        
        Format: "177-179 791 793 974-976" (space-separated ranges or single DRGs)
        
        Args:
            drg_ranges_str: String containing DRG ranges
        
        Returns:
            Set of DRG numbers
        """
        candidate_drgs = set()
        
        if not drg_ranges_str or not str(drg_ranges_str).strip():
            return candidate_drgs
        
        # Split by spaces and process each part
        for part in str(drg_ranges_str).strip().split():
            part = part.strip()
            if not part:
                continue
            
            if '-' in part:
                # Range format: "177-179"
                try:
                    start, end = map(int, part.split('-'))
                    candidate_drgs.update(range(start, end + 1))
                except ValueError:
                    # Skip invalid ranges
                    continue
            else:
                # Single DRG: "791"
                try:
                    candidate_drgs.add(int(part))
                except ValueError:
                    # Skip invalid DRG numbers
                    continue
        
        return candidate_drgs
    
    def resolve(
        self,
        mdc: str,
        principal_dx: str,
        severity: str
    ) -> MedicalDRGResult:
        """
        Resolve final MS-DRG for medical case.
        
        Args:
            mdc: MDC code (string, e.g., "08")
            principal_dx: Principal diagnosis code (ICD-10-CM)
            severity: Severity tier ("MCC", "CC", or "NON_CC")
        
        Returns:
            MedicalDRGResult with final DRG, description, and trace
        
        Raises:
            ValueError: If resolution is ambiguous or fails
        """
        trace = []
        
        # Normalize inputs
        mdc = str(mdc).zfill(2)
        principal_dx = principal_dx.upper().replace(".", "").strip()
        severity = severity.upper().strip()
        
        if severity not in ['MCC', 'CC', 'NON_CC']:
            raise ValueError(f"Invalid severity tier: {severity}. Must be MCC, CC, or NON_CC")
        
        trace.append({
            "step": "Input",
            "decision": f"MDC: {mdc}, Principal DX: {principal_dx}, Severity: {severity}",
            "reason": "Starting medical DRG resolution"
        })
        
        # Check if MDC is explicitly supported (has medical_dx_to_drg_family.csv entry)
        supported_mdcs = self.get_supported_mdcs()
        use_fallback = mdc not in supported_mdcs
        
        if use_fallback:
            trace.append({
                "step": "MDC Support Check",
                "decision": f"MDC {mdc} not explicitly supported, using fallback",
                "reason": f"Using dx_to_mdc.csv as fallback for MDC {mdc}"
            })
            
            # Fallback: Use dx_to_mdc.csv
            dx_matches = self.dx_to_mdc_df[
                (self.dx_to_mdc_df['icd10_cm_code'] == principal_dx) &
                (self.dx_to_mdc_df['mdc'] == mdc)
            ]
            
            if len(dx_matches) == 0:
                trace.append({
                    "step": "Fallback Diagnosis Lookup",
                    "decision": f"No mapping found for {principal_dx} in MDC {mdc}",
                    "reason": f"Principal diagnosis {principal_dx} not found in dx_to_mdc.csv for MDC {mdc}"
                })
                raise ValueError(
                    f"No medical DRG mapping found for principal diagnosis {principal_dx} in MDC {mdc}. "
                    f"Not found in medical_dx_to_drg_family.csv or dx_to_mdc.csv."
                )
            
            # Parse DRG ranges from drg_ranges column
            drg_ranges_str = dx_matches.iloc[0]['drg_ranges']
            candidate_drgs = self._parse_drg_ranges_string(drg_ranges_str)
            
            trace.append({
                "step": "Fallback Diagnosis Lookup",
                "decision": f"Found mapping: {principal_dx} → DRG ranges {drg_ranges_str}",
                "reason": f"Using dx_to_mdc.csv fallback",
                "data": {
                    "drg_ranges_string": drg_ranges_str
                }
            })
            
            # Log candidate DRG set
            trace.append({
                "step": "Candidate DRG Set",
                "decision": f"Identified {len(candidate_drgs)} candidate DRG(s) from DRG ranges",
                "reason": f"Candidate DRGs: {sorted(list(candidate_drgs))[:30]}{'...' if len(candidate_drgs) > 30 else ''}"
            })
        else:
            trace.append({
                "step": "MDC Support Check",
                "decision": f"MDC {mdc} is explicitly supported",
                "reason": f"Medical mappings available for this MDC"
            })
            
            # Step 1: Look up principal diagnosis in medical mappings
            dx_mappings = self.medical_df[
                (self.medical_df['icd10_cm_code'] == principal_dx) &
                (self.medical_df['mdc'] == mdc)
            ]
            
            if len(dx_mappings) == 0:
                trace.append({
                    "step": "Diagnosis Lookup",
                    "decision": f"No medical mapping found for {principal_dx}",
                    "reason": f"Principal diagnosis {principal_dx} does not map to any medical DRG family in MDC {mdc}"
                })
                raise ValueError(
                    f"No medical DRG mapping found for principal diagnosis {principal_dx} in MDC {mdc}"
                )
            
            # Get DRG range (should be consistent across mappings for same DX)
            drg_ranges = dx_mappings[['drg_start', 'drg_end', 'rule_type', 'source_file']].drop_duplicates()
            
            if len(drg_ranges) > 1:
                trace.append({
                    "step": "Diagnosis Lookup",
                    "decision": f"Multiple DRG ranges found for {principal_dx}",
                    "reason": f"Found {len(drg_ranges)} different DRG ranges: {drg_ranges.to_dict('records')}"
                })
                # Use the first one (or could raise error - for now, use first)
                drg_start = int(drg_ranges.iloc[0]['drg_start'])
                drg_end = int(drg_ranges.iloc[0]['drg_end'])
                rule_type = drg_ranges.iloc[0]['rule_type']
                source_file = drg_ranges.iloc[0]['source_file']
            else:
                drg_start = int(drg_ranges.iloc[0]['drg_start'])
                drg_end = int(drg_ranges.iloc[0]['drg_end'])
                rule_type = drg_ranges.iloc[0]['rule_type']
                source_file = drg_ranges.iloc[0]['source_file']
            
            trace.append({
                "step": "Diagnosis Lookup",
                "decision": f"Found mapping: {principal_dx} → DRG {drg_start}-{drg_end}",
                "reason": f"Rule type: {rule_type}, Source: {source_file}",
                "data": {
                    "rule_type": rule_type,
                    "source_file": source_file,
                    "drg_range": f"{drg_start}-{drg_end}"
                }
            })
            
            # Step 2: Get candidate DRG set
            candidate_drgs = set(range(drg_start, drg_end + 1))
        
        trace.append({
            "step": "Candidate DRG Set",
            "decision": f"Identified {len(candidate_drgs)} candidate DRG(s)",
            "reason": f"Candidate DRGs: {sorted(candidate_drgs)}"
        })
        
        # Step 3: Filter DRG definitions by MDC, medical, and candidate set
        mdc_normalized = str(mdc).zfill(2)
        family_definitions = self.drg_df[
            (self.drg_df['mdc'] == mdc_normalized) &
            (self.drg_df['medical_or_surgical'] == 'M') &  # Medical
            (self.drg_df['drg'].isin(candidate_drgs))
        ]
        
        if len(family_definitions) == 0:
            trace.append({
                "step": "DRG Definitions",
                "decision": f"No medical DRG definitions found for candidate DRGs",
                "reason": f"Candidate DRGs {sorted(candidate_drgs)} not found in drg_definitions.csv for MDC {mdc}"
            })
            raise ValueError(
                f"No medical DRG definitions found for candidate DRGs {sorted(candidate_drgs)} "
                f"in MDC {mdc_normalized}"
            )
        
        trace.append({
            "step": "DRG Definitions",
            "decision": f"Found {len(family_definitions)} DRG definition(s) in candidate set",
            "reason": f"DRGs: {sorted(family_definitions['drg'].tolist())}"
        })
        
        # Step 4: Select DRG based on severity
        if severity == "MCC":
            # Look for "with MCC" in description
            mcc_drgs = family_definitions[
                family_definitions['description'].str.contains('with MCC', case=False, na=False)
            ]
            
            if len(mcc_drgs) == 0:
                raise ValueError(
                    f"No MCC DRG found in candidate set {sorted(candidate_drgs)} "
                    f"for MDC {mdc}"
                )
            if len(mcc_drgs) > 1:
                raise ValueError(
                    f"Ambiguous MCC resolution: {len(mcc_drgs)} MCC DRGs found. "
                    f"DRGs: {sorted(mcc_drgs['drg'].tolist())}"
                )
            
            selected_drg_row = mcc_drgs.iloc[0]
            trace.append({
                "step": "Severity Selection",
                "decision": f"Selected DRG {selected_drg_row['drg']} (MCC)",
                "reason": f"Description contains 'with MCC': {selected_drg_row['description']}"
            })
        
        elif severity == "CC":
            # Look for "with CC" but NOT "with MCC"
            cc_drgs = family_definitions[
                family_definitions['description'].str.contains('with CC', case=False, na=False) &
                ~family_definitions['description'].str.contains('with MCC', case=False, na=False)
            ]
            
            if len(cc_drgs) == 0:
                raise ValueError(
                    f"No CC DRG found in candidate set {sorted(candidate_drgs)} "
                    f"for MDC {mdc}"
                )
            if len(cc_drgs) > 1:
                raise ValueError(
                    f"Ambiguous CC resolution: {len(cc_drgs)} CC DRGs found. "
                    f"DRGs: {sorted(cc_drgs['drg'].tolist())}"
                )
            
            selected_drg_row = cc_drgs.iloc[0]
            trace.append({
                "step": "Severity Selection",
                "decision": f"Selected DRG {selected_drg_row['drg']} (CC)",
                "reason": f"Description contains 'with CC' but not 'with MCC': {selected_drg_row['description']}"
            })
        
        else:  # NON_CC
            # Look for "without CC/MCC" or "without MCC" or "without CC"
            non_cc_drgs = family_definitions[
                family_definitions['description'].str.contains('without CC/MCC', case=False, na=False) |
                family_definitions['description'].str.contains('without MCC', case=False, na=False) |
                family_definitions['description'].str.contains('without CC', case=False, na=False)
            ]
            
            if len(non_cc_drgs) == 0:
                raise ValueError(
                    f"No NON_CC DRG found in candidate set {sorted(candidate_drgs)} "
                    f"for MDC {mdc}"
                )
            if len(non_cc_drgs) > 1:
                raise ValueError(
                    f"Ambiguous NON_CC resolution: {len(non_cc_drgs)} NON_CC DRGs found. "
                    f"DRGs: {sorted(non_cc_drgs['drg'].tolist())}"
                )
            
            selected_drg_row = non_cc_drgs.iloc[0]
            trace.append({
                "step": "Severity Selection",
                "decision": f"Selected DRG {selected_drg_row['drg']} (NON_CC)",
                "reason": f"Description contains 'without CC/MCC' or 'without MCC' or 'without CC': {selected_drg_row['description']}"
            })
        
        trace.append({
            "step": "Final Result",
            "decision": f"Final DRG: {selected_drg_row['drg']}",
            "reason": f"Resolved from candidate set {sorted(candidate_drgs)} with severity {severity}"
        })
        
        return MedicalDRGResult(
            final_drg=int(selected_drg_row['drg']),
            description=str(selected_drg_row['description']),
            decision_trace=trace
        )

