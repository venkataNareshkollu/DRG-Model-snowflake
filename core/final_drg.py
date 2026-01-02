"""
Final DRG Resolver - Resolves final MS-DRG from DRG family and severity tier.
Deterministic implementation using CMS DRG definitions.
"""

from typing import Set, Optional, Dict, List
from pathlib import Path
import pandas as pd
from dataclasses import dataclass


@dataclass
class FinalDRGResult:
    """Result from final DRG resolution."""
    final_drg: Optional[int]  # Final DRG number
    description: Optional[str]  # DRG description
    decision_trace: list[Dict[str, str]]  # Step-by-step trace


class FinalDRGResolver:
    """Resolves final MS-DRG from DRG family and severity tier."""
    
    def __init__(
        self,
        drg_definitions_path: Optional[str] = None,
        procedure_to_drg_path: Optional[str] = None
    ):
        """
        Initialize final DRG resolver.
        
        Args:
            drg_definitions_path: Path to drg_definitions.csv
            procedure_to_drg_path: Path to procedure_to_drg_family.csv
        
        Raises:
            FileNotFoundError: If required CSV file is missing
            ValueError: If CSV file is malformed
        """
        base_path = Path("data/normalized_tables")
        drg_path = Path(drg_definitions_path) if drg_definitions_path else base_path / "drg_definitions.csv"
        proc_path = Path(procedure_to_drg_path) if procedure_to_drg_path else base_path / "procedure_to_drg_family.csv"
        
        if not drg_path.exists():
            raise FileNotFoundError(f"DRG definitions file not found: {drg_path}")
        if not proc_path.exists():
            raise FileNotFoundError(f"Procedure-to-DRG mapping file not found: {proc_path}")
        
        # Load DRG definitions
        self.drg_df = pd.read_csv(drg_path)
        required_cols = ['drg', 'mdc', 'medical_or_surgical', 'description']
        if not all(col in self.drg_df.columns for col in required_cols):
            raise ValueError(f"DRG definitions CSV must have columns: {required_cols}")
        
        # Normalize DRG to int
        self.drg_df['drg'] = self.drg_df['drg'].astype(int)
        # Normalize MDC to string (handle NaN and float values)
        # Convert float MDCs to int then string (e.g., 1.0 -> "1" -> "01")
        self.drg_df['mdc'] = self.drg_df['mdc'].apply(
            lambda x: str(int(x)).zfill(2) if pd.notna(x) and not pd.isna(x) else ''
        )
        
        # Load procedure-to-DRG mapping
        self.proc_to_drg_df = pd.read_csv(proc_path)
        required_proc_cols = ['pcs_code', 'mdc', 'drg_start', 'drg_end']
        if not all(col in self.proc_to_drg_df.columns for col in required_proc_cols):
            raise ValueError(f"Procedure-to-DRG CSV must have columns: {required_proc_cols}")
        
        # Normalize MDC to string
        self.proc_to_drg_df['mdc'] = self.proc_to_drg_df['mdc'].astype(str).str.zfill(2)
    
    def resolve_surgical_final_drg(
        self,
        mdc: str,
        selected_family_drg: int,
        severity: str,
        matched_pcs_codes: List[str],
        hierarchy_family_label: Optional[str] = None
    ) -> FinalDRGResult:
        """
        Resolve final MS-DRG from DRG family and severity tier.
        
        Args:
            mdc: MDC code (string, e.g., "01")
            selected_family_drg: Starting DRG number of the selected family (e.g., 31)
            severity: Severity tier ("MCC", "CC", or "NON_CC")
            matched_pcs_codes: List of PCS codes that matched in hierarchy resolution
        
        Returns:
            FinalDRGResult with final DRG, description, and trace
        
        Raises:
            ValueError: If resolution is ambiguous or fails
        """
        trace = []
        
        # Normalize inputs
        mdc = str(mdc).zfill(2)
        severity = severity.upper().strip()
        
        if severity not in ['MCC', 'CC', 'NON_CC']:
            raise ValueError(f"Invalid severity tier: {severity}. Must be MCC, CC, or NON_CC")
        
        trace.append({
            "step": "Input",
            "decision": f"MDC: {mdc}, Family DRG: {selected_family_drg}, Severity: {severity}",
            "reason": f"Matched PCS codes: {matched_pcs_codes}"
        })
        
        # Step 1: Derive DRG family candidates from procedure-to-DRG mapping
        # For each matched PCS code, filter procedure_to_drg_family by pcs_code AND mdc
        # Expand drg_start..drg_end inclusive and union all DRGs
        family_candidate_drgs: Set[int] = set()
        mapping_details = []
        
        trace.append({
            "step": "Family Candidate Derivation",
            "decision": f"Looking up DRG families for {len(matched_pcs_codes)} matched PCS code(s)",
            "reason": f"Using procedure_to_drg_family.csv filtered by MDC {mdc}"
        })
        
        for pcs_code in matched_pcs_codes:
            # Filter by pcs_code AND mdc
            matches = self.proc_to_drg_df[
                (self.proc_to_drg_df['pcs_code'] == pcs_code) &
                (self.proc_to_drg_df['mdc'] == mdc)
            ]
            
            if len(matches) == 0:
                trace.append({
                    "step": "PCS Mapping",
                    "decision": f"No mapping found for {pcs_code}",
                    "reason": f"PCS code {pcs_code} does not map to any DRG family in MDC {mdc}"
                })
                continue
            
            # Expand drg_start..drg_end inclusive
            pcs_drgs = set()
            for _, row in matches.iterrows():
                drg_start = int(row['drg_start'])
                drg_end = int(row['drg_end'])
                drg_range = set(range(drg_start, drg_end + 1))
                pcs_drgs.update(drg_range)
                mapping_details.append({
                    'pcs_code': pcs_code,
                    'drg_start': drg_start,
                    'drg_end': drg_end,
                    'drgs': sorted(drg_range)
                })
            
            family_candidate_drgs.update(pcs_drgs)
            
            trace.append({
                "step": "PCS Mapping",
                "decision": f"Found {len(pcs_drgs)} DRG(s) for {pcs_code}",
                "reason": f"DRGs: {sorted(pcs_drgs)[:20]}{'...' if len(pcs_drgs) > 20 else ''}"
            })
        
        if not family_candidate_drgs:
            missing_info = []
            for pcs_code in matched_pcs_codes:
                missing_info.append(f"PCS {pcs_code} in MDC {mdc}")
            raise ValueError(
                f"No DRG family candidates found from procedure mapping. "
                f"Missing mappings for: {', '.join(missing_info)}"
            )
        
        trace.append({
            "step": "Family Candidate Set",
            "decision": f"Derived {len(family_candidate_drgs)} candidate DRG number(s) from procedure mapping",
            "reason": f"Candidate DRGs: {sorted(family_candidate_drgs)[:30]}{'...' if len(family_candidate_drgs) > 30 else ''}",
            "data": {"mapping_details": mapping_details}
        })
        
        # Step 2: Narrow down to hierarchy-selected family if hierarchy_family_label provided
        # This handles cases where a procedure maps to multiple DRG families
        if hierarchy_family_label:
            # Parse hierarchy family label (e.g., "783-785" or "783")
            if '-' in hierarchy_family_label:
                hier_start, hier_end = map(int, hierarchy_family_label.split('-'))
                hier_family_drgs = set(range(hier_start, hier_end + 1))
            else:
                hier_family_drgs = {int(hierarchy_family_label)}
            
            # Intersect with candidate set
            family_candidate_drgs = family_candidate_drgs & hier_family_drgs
            
            trace.append({
                "step": "Hierarchy Family Filter",
                "decision": f"Narrowed to hierarchy-selected family {hierarchy_family_label}",
                "reason": f"Intersected with candidate set: {sorted(family_candidate_drgs)}"
            })
            
            if not family_candidate_drgs:
                raise ValueError(
                    f"No overlap between procedure mapping candidates and hierarchy family {hierarchy_family_label}"
                )
        
        # Step 3: Filter DRG definitions by MDC, surgical, and candidate set
        mdc_normalized = str(mdc).zfill(2)
        family_definitions = self.drg_df[
            (self.drg_df['mdc'] == mdc_normalized) &
            (self.drg_df['medical_or_surgical'] == 'P') &
            (self.drg_df['drg'].isin(family_candidate_drgs))
        ]
        
        if len(family_definitions) == 0:
            raise ValueError(
                f"No DRG definitions found for candidate DRGs {sorted(family_candidate_drgs)[:20]} "
                f"in MDC {mdc_normalized}"
            )

        # If exactly one DRG definition remains, select it regardless of severity text patterns.
        if len(family_definitions) == 1:
            only_row = family_definitions.iloc[0]
            trace.append({
                "step": "Family Definitions",
                "decision": "Single DRG definition found; selecting directly",
                "reason": f"DRG {only_row['drg']} is the only candidate in MDC {mdc}"
            })
            return FinalDRGResult(
                final_drg=int(only_row['drg']),
                description=str(only_row['description']),
                decision_trace=trace
            )

        trace.append({
            "step": "Family Definitions",
            "decision": f"Found {len(family_definitions)} DRG definition(s) in candidate set",
            "reason": f"DRGs: {sorted(family_definitions['drg'].tolist())}"
        })
        
        # Step 4: Select DRG based on severity
        # Priority: MCC > CC > NON_CC
        
        if severity == "MCC":
            # Look for "with MCC" in description
            mcc_drgs = family_definitions[
                family_definitions['description'].str.contains('with MCC', case=False, na=False)
            ]
            
            if len(mcc_drgs) == 0:
                raise ValueError(
                    f"No MCC DRG found in candidate set {sorted(family_candidate_drgs)[:20]} "
                    f"for MDC {mdc}"
                )
            if len(mcc_drgs) > 1:
                raise ValueError(
                    f"Ambiguous MCC resolution: {len(mcc_drgs)} MCC DRGs found in candidate set. "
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
                # Fallback: Check for "with CC/MCC" pattern
                cc_drgs = family_definitions[
                    family_definitions['description'].str.contains('with CC/MCC', case=False, na=False) &
                    ~family_definitions['description'].str.contains('with MCC', case=False, na=False)
                ]
            # If still nothing, fall back to NON_CC bucket (common for 2-level families MCC vs non-MCC)
            if len(cc_drgs) == 0:
                non_cc_like = family_definitions[
                    family_definitions['description'].str.contains('without MCC', case=False, na=False) |
                    family_definitions['description'].str.contains('without CC/MCC', case=False, na=False)
                ]
                if len(non_cc_like) == 1:
                    selected_drg_row = non_cc_like.iloc[0]
                    trace.append({
                        "step": "Severity Selection",
                        "decision": f"Selected DRG {selected_drg_row['drg']} (treated CC -> non-MCC fallback)",
                        "reason": "No explicit CC DRG; using non-MCC family definition"
                    })
                    trace.append({
                        "step": "Final Result",
                        "decision": f"Final DRG: {selected_drg_row['drg']}",
                        "reason": f"Resolved from candidate set {sorted(family_candidate_drgs)[:10]}{'...' if len(family_candidate_drgs) > 10 else ''} with severity {severity}"
                    })
                    return FinalDRGResult(
                        final_drg=int(selected_drg_row['drg']),
                        description=str(selected_drg_row['description']),
                        decision_trace=trace
                    )
            
            if len(cc_drgs) == 0:
                raise ValueError(
                    f"No CC DRG found in candidate set {sorted(family_candidate_drgs)[:20]} "
                    f"for MDC {mdc}"
                )
            if len(cc_drgs) > 1:
                raise ValueError(
                    f"Ambiguous CC resolution: {len(cc_drgs)} CC DRGs found in candidate set. "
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
                    f"No NON_CC DRG found in candidate set {sorted(family_candidate_drgs)[:20]} "
                    f"for MDC {mdc}"
                )
            if len(non_cc_drgs) > 1:
                raise ValueError(
                    f"Ambiguous NON_CC resolution: {len(non_cc_drgs)} NON_CC DRGs found in candidate set. "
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
            "reason": f"Resolved from candidate set {sorted(family_candidate_drgs)[:10]}{'...' if len(family_candidate_drgs) > 10 else ''} with severity {severity}"
        })
        
        return FinalDRGResult(
            final_drg=int(selected_drg_row['drg']),
            description=str(selected_drg_row['description']),
            decision_trace=trace
        )

