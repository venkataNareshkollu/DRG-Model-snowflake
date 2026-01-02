"""
CC/MCC severity determination logic using official CMS sources.
Deterministic implementation following CMS rules.
"""

from typing import List, Set, Dict, Optional
from core.models import Claim, CCExclusion, SeverityTier, GroupingResult, DRGDefinition
import pandas as pd
from pathlib import Path
from config.paths import NORMALIZED_TABLES_DIR


class SeverityGrouper:
    """Handles CC/MCC severity determination using official CMS lists."""
    
    def __init__(
        self, 
        cc_exclusions: List[CCExclusion],
        mcc_list_path: Optional[str] = None,
        cc_list_path: Optional[str] = None
    ):
        """
        Initialize severity grouper.
        
        Args:
            cc_exclusions: List of CC exclusion rules from Appendix C
            mcc_list_path: Path to MCC list CSV (default: normalized_tables/mcc_list.csv)
            cc_list_path: Path to CC list CSV (default: normalized_tables/cc_list.csv)
        
        Raises:
            FileNotFoundError: If required CSV files are missing
        """
        # Build exclusion lookup: (pdx_code, sdx_code) -> excluded
        self.exclusions: Set[tuple] = set()
        for excl in cc_exclusions:
            if excl.pdx_code and excl.sdx_code:
                self.exclusions.add((excl.pdx_code, excl.sdx_code))
        
        # Load official MCC and CC lists (with project-root fallback)
        base_path = NORMALIZED_TABLES_DIR
        mcc_path = Path(mcc_list_path) if mcc_list_path else base_path / "mcc_list.csv"
        cc_path = Path(cc_list_path) if cc_list_path else base_path / "cc_list.csv"
        
        if not mcc_path.exists():
            raise FileNotFoundError(f"MCC list not found: {mcc_path}")
        if not cc_path.exists():
            raise FileNotFoundError(f"CC list not found: {cc_path}")
        
        # Load MCC codes
        mcc_df = pd.read_csv(mcc_path)
        if 'icd10_cm_code' not in mcc_df.columns:
            raise ValueError(f"MCC list must have 'icd10_cm_code' column: {mcc_path}")
        self.mcc_codes: Set[str] = set(mcc_df['icd10_cm_code'].str.upper().str.replace('.', '', regex=False).str.strip())
        
        # Load CC codes
        cc_df = pd.read_csv(cc_path)
        if 'icd10_cm_code' not in cc_df.columns:
            raise ValueError(f"CC list must have 'icd10_cm_code' column: {cc_path}")
        self.cc_codes: Set[str] = set(cc_df['icd10_cm_code'].str.upper().str.replace('.', '', regex=False).str.strip())
        
        # Validate mutual exclusivity
        overlap = self.mcc_codes & self.cc_codes
        if overlap:
            raise ValueError(f"MCC and CC lists must be mutually exclusive. Found {len(overlap)} overlapping codes.")
    
    def determine_severity(
        self, 
        claim: Claim, 
        assigned_drg: str,
        result: GroupingResult
    ) -> SeverityTier:
        """
        Determine CC/MCC severity tier using official CMS logic.
        
        CMS Rules:
        1. Ignore principal diagnosis (not used for severity)
        2. Ignore POA != 'Y' (present on admission)
        3. Apply Appendix C exclusions
        4. If any SDx ∈ MCC → severity=MCC
        5. Else if any SDx ∈ CC → severity=CC
        6. Else → severity=NON_CC
        
        Args:
            claim: The claim (principal_dx is ignored for severity)
            assigned_drg: The DRG that was assigned (before severity adjustment)
            result: Grouping result to add trace steps
        
        Returns:
            Severity tier (MCC, CC, or NON_CC)
        """
        result.add_step(
            step="Severity Determination",
            decision="Starting CC/MCC severity determination",
            reason="Using official CMS MCC/CC lists and Appendix C exclusions"
        )
        
        # Step 1: Filter secondary diagnoses
        # Note: POA filtering would happen here if POA data were available
        # For now, we process all secondary diagnoses
        secondary_dx = claim.secondary_dx
        
        result.add_step(
            step="Secondary DX Input",
            decision=f"Processing {len(secondary_dx)} secondary diagnoses",
            reason=f"Secondary DX codes: {secondary_dx[:10]}{'...' if len(secondary_dx) > 10 else ''}",
            data={"total_secondary_dx": len(secondary_dx)}
        )
        
        # Step 2: Apply Appendix C exclusions
        # Exclude secondary diagnoses that are excluded for this principal diagnosis
        valid_secondary_dx = []
        excluded_dx = []
        
        for sdx in secondary_dx:
            # Check if this secondary DX is excluded for this principal DX
            if (claim.principal_dx, sdx) in self.exclusions:
                excluded_dx.append(sdx)
            else:
                valid_secondary_dx.append(sdx)
        
        if excluded_dx:
            result.add_step(
                step="Appendix C Exclusion",
                decision=f"Excluded {len(excluded_dx)} secondary diagnoses",
                reason=f"Secondary DX codes excluded per Appendix C for principal DX {claim.principal_dx}",
                data={"excluded_dx": excluded_dx, "principal_dx": claim.principal_dx}
            )
        
        result.add_step(
            step="Valid Secondary DX",
            decision=f"{len(valid_secondary_dx)} valid secondary diagnoses after exclusions",
            reason=f"Valid secondary DX: {valid_secondary_dx[:10]}{'...' if len(valid_secondary_dx) > 10 else ''}",
            data={"valid_secondary_dx": valid_secondary_dx}
        )
        
        # Step 3: Check for MCC (highest priority)
        mcc_found = []
        for sdx in valid_secondary_dx:
            if sdx in self.mcc_codes:
                mcc_found.append(sdx)
        
        if mcc_found:
            result.add_step(
                step="MCC Check",
                decision="MCC found",
                reason=f"Secondary DX codes in MCC list: {mcc_found}",
                data={"mcc_codes": mcc_found}
            )
            result.add_step(
                step="Severity Result",
                decision="Severity tier: MCC",
                reason=f"Found {len(mcc_found)} secondary diagnosis(es) in MCC list"
            )
            return SeverityTier.MCC
        
        # Step 4: Check for CC (second priority)
        cc_found = []
        for sdx in valid_secondary_dx:
            if sdx in self.cc_codes:
                cc_found.append(sdx)
        
        if cc_found:
            result.add_step(
                step="CC Check",
                decision="CC found (no MCC)",
                reason=f"Secondary DX codes in CC list: {cc_found}",
                data={"cc_codes": cc_found}
            )
            result.add_step(
                step="Severity Result",
                decision="Severity tier: CC",
                reason=f"Found {len(cc_found)} secondary diagnosis(es) in CC list, no MCC found"
            )
            return SeverityTier.CC
        
        # Step 5: No CC/MCC found
        result.add_step(
            step="CC Check",
            decision="No CC found",
            reason="No secondary diagnoses found in CC list"
        )
        result.add_step(
            step="Severity Result",
            decision="Severity tier: NON_CC",
            reason="No secondary diagnoses in MCC or CC lists"
        )
        return SeverityTier.NON_CC
    
    def resolve_drg_with_severity(
        self,
        base_drg: str,
        severity: SeverityTier,
        drg_definitions: Dict[str, 'DRGDefinition'],
        result: GroupingResult
    ) -> Optional[str]:
        """
        Resolve final DRG based on severity tier.
        
        Args:
            base_drg: Base DRG (may be a range like "001-002")
            severity: Severity tier
            drg_definitions: Dictionary of DRG definitions
            
        Returns:
            Final DRG code
        """
        # Check if base_drg is a range
        if "-" in base_drg:
            # Parse range (e.g., "001-002")
            start, end = base_drg.split("-")
            start_num = int(start)
            end_num = int(end)
            
            # Try to find DRG with matching severity
            # DRGs are typically organized as:
            # - With MCC: lower number
            # - With CC: middle number  
            # - Without CC/MCC: higher number
            
            # This is simplified - actual logic depends on DRG structure
            # For now, use a heuristic based on severity
            if severity == SeverityTier.MCC:
                candidate_drg = f"{start_num:03d}"
            elif severity == SeverityTier.CC:
                # Middle DRG in range
                mid = (start_num + end_num) // 2
                candidate_drg = f"{mid:03d}"
            else:
                candidate_drg = f"{end_num:03d}"
            
            # Check if candidate exists
            if candidate_drg in drg_definitions:
                result.add_step(
                    step="DRG Resolution",
                    decision=f"Resolved {base_drg} to {candidate_drg}",
                    reason=f"Based on severity tier {severity.value}"
                )
                return candidate_drg
            else:
                # Fallback to start of range
                result.add_step(
                    step="DRG Resolution",
                    decision=f"Resolved {base_drg} to {start_num:03d}",
                    reason=f"Candidate {candidate_drg} not found, using start of range"
                )
                return f"{start_num:03d}"
        else:
            # Single DRG - return as is
            result.add_step(
                step="DRG Resolution",
                decision=f"Using DRG {base_drg}",
                reason="Single DRG, no range to resolve"
            )
            return base_drg
