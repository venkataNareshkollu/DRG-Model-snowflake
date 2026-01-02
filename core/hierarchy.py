"""
Surgical Hierarchy Engine - Resolves winning surgical DRG family using CMS hierarchy.
Deterministic implementation using procedure-to-DRG mapping and hierarchy priority.
"""

from typing import List, Set, Dict, Optional
from pathlib import Path
import pandas as pd
from dataclasses import dataclass


@dataclass
class HierarchyResult:
    """Result from surgical hierarchy resolution."""
    selected_drg_family: Optional[int]  # Starting DRG number of the family (e.g., 31 for "031-033")
    family_label: Optional[str]  # Display label for the family (e.g., "031-033")
    mdc: str
    rank: Optional[int]  # Rank in hierarchy (1 = highest priority)
    matched_pcs_codes: List[str]  # PCS codes that contributed to this match
    decision_trace: List[Dict[str, str]]  # Step-by-step trace


class SurgicalHierarchyEngine:
    """Resolves surgical hierarchy using CMS procedure-to-DRG mapping and hierarchy."""
    
    def __init__(
        self,
        procedure_to_drg_path: Optional[str] = None,
        surgical_hierarchy_path: Optional[str] = None
    ):
        """
        Initialize surgical hierarchy engine.
        
        Args:
            procedure_to_drg_path: Path to procedure_to_drg_family.csv
            surgical_hierarchy_path: Path to surgical_hierarchy.csv
        
        Raises:
            FileNotFoundError: If required CSV files are missing
            ValueError: If CSV files are malformed
        """
        base_path = Path("data/normalized_tables")
        
        proc_path = Path(procedure_to_drg_path) if procedure_to_drg_path else base_path / "procedure_to_drg_family.csv"
        hier_path = Path(surgical_hierarchy_path) if surgical_hierarchy_path else base_path / "surgical_hierarchy.csv"
        
        if not proc_path.exists():
            raise FileNotFoundError(f"Procedure-to-DRG mapping file not found: {proc_path}")
        if not hier_path.exists():
            raise FileNotFoundError(f"Surgical hierarchy file not found: {hier_path}")
        
        # Load procedure-to-DRG mapping
        self.proc_df = pd.read_csv(proc_path)
        required_proc_cols = ['pcs_code', 'mdc', 'drg_start', 'drg_end']
        if not all(col in self.proc_df.columns for col in required_proc_cols):
            raise ValueError(f"Procedure-to-DRG CSV must have columns: {required_proc_cols}")
        
        # Normalize MDC to string for consistent comparison
        self.proc_df['mdc'] = self.proc_df['mdc'].astype(str).str.zfill(2)
        
        # Load surgical hierarchy
        self.hier_df = pd.read_csv(hier_path)
        required_hier_cols = ['mdc', 'rank', 'drg', 'description']
        if not all(col in self.hier_df.columns for col in required_hier_cols):
            raise ValueError(f"Surgical hierarchy CSV must have columns: {required_hier_cols}")
        
        # Normalize MDC to string
        self.hier_df['mdc'] = self.hier_df['mdc'].astype(str).str.zfill(2)
        
        # Sort hierarchy by MDC and rank
        self.hier_df = self.hier_df.sort_values(['mdc', 'rank'])
    
    def normalize_code(self, code: str) -> str:
        """Normalize procedure code: uppercase, remove dots."""
        return code.upper().replace(".", "").strip()
    
    def expand_drg_range(self, drg_str: str) -> Set[int]:
        """
        Expand DRG range string to set of DRG numbers.
        
        Args:
            drg_str: DRG string like "031-033" or "115"
        
        Returns:
            Set of DRG numbers
        """
        drg_str = str(drg_str).strip()
        
        if '-' in drg_str:
            # Range format: "031-033"
            parts = drg_str.split('-')
            if len(parts) != 2:
                raise ValueError(f"Invalid DRG range format: {drg_str}")
            start = int(parts[0].strip())
            end = int(parts[1].strip())
            return set(range(start, end + 1))
        else:
            # Single DRG: "115"
            return {int(drg_str)}
    
    def resolve(
        self,
        mdc: str,
        or_procedures: List[str]
    ) -> HierarchyResult:
        """
        Resolve winning surgical DRG family for given MDC and OR procedures.
        
        Args:
            mdc: MDC code (string, e.g., "01" or "24")
            or_procedures: List of ICD-10-PCS procedure codes
        
        Returns:
            HierarchyResult with selected DRG family, rank, and trace
        """
        trace = []
        
        # Normalize inputs
        mdc = str(mdc).zfill(2)  # Ensure 2-digit format
        normalized_procedures = [self.normalize_code(p) for p in or_procedures]
        
        trace.append({
            "step": "Input",
            "decision": f"MDC: {mdc}, Procedures: {len(normalized_procedures)}",
            "reason": f"Processing {normalized_procedures[:5]}{'...' if len(normalized_procedures) > 5 else ''}"
        })
        
        # Step 1: Determine applicable DRG families
        trace.append({
            "step": "Procedure-to-DRG Mapping",
            "decision": "Looking up DRG families for procedures",
            "reason": f"Filtering by MDC {mdc} and {len(normalized_procedures)} procedure(s)"
        })
        
        applicable_drgs: Set[int] = set()
        matched_pcs_codes: List[str] = []
        
        for pcs_code in normalized_procedures:
            # Validate PCS code length
            if len(pcs_code) != 7:
                trace.append({
                    "step": "Code Validation",
                    "decision": f"Skipped {pcs_code}",
                    "reason": f"Invalid length: {len(pcs_code)} (must be 7 characters)"
                })
                continue
            
            # Filter procedure-to-DRG mapping by pcs_code AND mdc
            matches = self.proc_df[
                (self.proc_df['pcs_code'] == pcs_code) &
                (self.proc_df['mdc'] == mdc)
            ]
            
            if len(matches) == 0:
                trace.append({
                    "step": "Procedure Mapping",
                    "decision": f"No mapping found for {pcs_code}",
                    "reason": f"Procedure {pcs_code} does not map to any DRG family in MDC {mdc}"
                })
                continue
            
            # Collect all DRG numbers from drg_start to drg_end (inclusive)
            pcs_drgs: Set[int] = set()
            for _, row in matches.iterrows():
                drg_start = int(row['drg_start'])
                drg_end = int(row['drg_end'])
                pcs_drgs.update(range(drg_start, drg_end + 1))
            
            applicable_drgs.update(pcs_drgs)
            matched_pcs_codes.append(pcs_code)
            
            trace.append({
                "step": "Procedure Mapping",
                "decision": f"Found {len(pcs_drgs)} DRG(s) for {pcs_code}",
                "reason": f"DRGs: {sorted(pcs_drgs)[:10]}{'...' if len(pcs_drgs) > 10 else ''}"
            })
        
        if len(applicable_drgs) == 0:
            trace.append({
                "step": "Result",
                "decision": "No applicable DRG families found",
                "reason": f"No procedures mapped to any DRG family in MDC {mdc}"
            })
            return HierarchyResult(
                selected_drg_family=None,
                family_label=None,
                mdc=mdc,
                rank=None,
                matched_pcs_codes=[],
                decision_trace=trace
            )
        
        trace.append({
            "step": "Applicable DRGs",
            "decision": f"Found {len(applicable_drgs)} applicable DRG number(s)",
            "reason": f"DRGs: {sorted(applicable_drgs)[:20]}{'...' if len(applicable_drgs) > 20 else ''}"
        })
        
        # Step 2: Resolve hierarchy
        trace.append({
            "step": "Hierarchy Resolution",
            "decision": f"Checking hierarchy for MDC {mdc}",
            "reason": "Iterating hierarchy entries by rank (ascending)"
        })
        
        # Filter hierarchy by MDC
        mdc_hierarchy = self.hier_df[self.hier_df['mdc'] == mdc]
        
        if len(mdc_hierarchy) == 0:
            trace.append({
                "step": "Hierarchy Check",
                "decision": f"No hierarchy found for MDC {mdc}",
                "reason": "MDC not in surgical hierarchy"
            })
            return HierarchyResult(
                selected_drg_family=None,
                family_label=None,
                mdc=mdc,
                rank=None,
                matched_pcs_codes=matched_pcs_codes,
                decision_trace=trace
            )
        
        # Sort by rank ascending (rank 1 = highest priority)
        mdc_hierarchy = mdc_hierarchy.sort_values('rank')
        
        trace.append({
            "step": "Hierarchy Check",
            "decision": f"Found {len(mdc_hierarchy)} hierarchy entries for MDC {mdc}",
            "reason": f"Rank range: {mdc_hierarchy['rank'].min()} to {mdc_hierarchy['rank'].max()}"
        })
        
        # Iterate hierarchy rows (already sorted by rank)
        for _, hier_row in mdc_hierarchy.iterrows():
            hier_drg_str = str(hier_row['drg'])
            hier_rank = int(hier_row['rank'])
            
            # Expand hierarchy DRG range to set of DRG numbers
            hier_drgs = self.expand_drg_range(hier_drg_str)
            
            # Check if any DRG in hierarchy entry matches applicable DRGs
            if hier_drgs & applicable_drgs:  # Set intersection
                # Extract starting DRG number from the range
                if '-' in hier_drg_str:
                    start_drg = int(hier_drg_str.split('-')[0].strip())
                else:
                    start_drg = int(hier_drg_str)
                
                trace.append({
                    "step": "Match Found",
                    "decision": f"Selected DRG family {hier_drg_str} (rank {hier_rank})",
                    "reason": f"Hierarchy DRGs {sorted(hier_drgs)} intersect with applicable DRGs {sorted(applicable_drgs & hier_drgs)}"
                })
                
                return HierarchyResult(
                    selected_drg_family=start_drg,
                    family_label=hier_drg_str,
                    mdc=mdc,
                    rank=hier_rank,
                    matched_pcs_codes=matched_pcs_codes,
                    decision_trace=trace
                )
            else:
                trace.append({
                    "step": "Hierarchy Check",
                    "decision": f"Skipped {hier_drg_str} (rank {hier_rank})",
                    "reason": f"No overlap with applicable DRGs"
                })
        
        # No match found in hierarchy
        trace.append({
            "step": "Result",
            "decision": "No matching hierarchy entry found",
            "reason": f"None of the {len(mdc_hierarchy)} hierarchy entries matched applicable DRGs"
        })
        
        return HierarchyResult(
            selected_drg_family=None,
            family_label=None,
            mdc=mdc,
            rank=None,
            matched_pcs_codes=matched_pcs_codes,
            decision_trace=trace
        )
