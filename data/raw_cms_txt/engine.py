"""
Main MS-DRG grouping engine.
Implements strict CMS rule order.
"""

from typing import Optional, Dict, List
import pandas as pd
from models import (
    Claim, DRGDefinition, PreMDCRule, SurgicalHierarchyEntry,
    CCExclusion, GroupingResult, PathType, SeverityTier
)
from pre_mdc import PreMDCGrouper
from severity import SeverityGrouper
from hierarchy import HierarchyResolver


class MSDRGGrouper:
    """Main MS-DRG grouping engine."""
    
    def __init__(
        self,
        dx_to_mdc_df: pd.DataFrame,
        drg_definitions: List[DRGDefinition],
        pre_mdc_rules: List[PreMDCRule],
        hierarchy_entries: List[SurgicalHierarchyEntry],
        cc_exclusions: List[CCExclusion],
        unrelated_or_rules_df: pd.DataFrame
    ):
        """
        Initialize MS-DRG grouper.
        
        Args:
            dx_to_mdc_df: DataFrame with columns: icd10_cm_code, mdc, drg_ranges
            drg_definitions: List of DRG definitions
            pre_mdc_rules: List of Pre-MDC rules
            hierarchy_entries: List of surgical hierarchy entries
            cc_exclusions: List of CC exclusion rules
            unrelated_or_rules_df: DataFrame with unrelated OR rules
        """
        self.dx_to_mdc_df = dx_to_mdc_df
        self.drg_definitions = {d.drg: d for d in drg_definitions}
        self.pre_mdc_grouper = PreMDCGrouper(pre_mdc_rules)
        self.severity_grouper = SeverityGrouper(cc_exclusions, dx_to_mdc_df)
        self.hierarchy_resolver = HierarchyResolver(hierarchy_entries)
        self.unrelated_or_rules_df = unrelated_or_rules_df
    
    def normalize_code(self, code: str) -> str:
        """Normalize code: uppercase, remove dots."""
        return code.upper().replace(".", "").strip()
    
    def assign_mdc(self, principal_dx: str, result: GroupingResult) -> Optional[str]:
        """
        Assign MDC based on principal diagnosis.
        
        Args:
            principal_dx: Principal diagnosis code (normalized)
            result: Grouping result to add trace steps
        
        Returns:
            MDC code or None
        """
        result.add_step(
            step="MDC Assignment",
            decision=f"Looking up MDC for principal DX {principal_dx}",
            reason="MDC assignment based on principal diagnosis"
        )
        
        # Look up in dx_to_mdc
        matches = self.dx_to_mdc_df[
            self.dx_to_mdc_df['icd10_cm_code'] == principal_dx
        ]
        
        if len(matches) == 0:
            result.add_step(
                step="MDC Assignment",
                decision="No MDC found",
                reason=f"Principal diagnosis {principal_dx} not found in MDC mapping"
            )
            return None
        
        # Get first match (there may be multiple MDCs for same DX)
        mdc_val = matches.iloc[0]['mdc']
        # Convert to string, handle both string and numeric
        if isinstance(mdc_val, (int, float)):
            mdc = f"{int(mdc_val):02d}"
        else:
            mdc = str(mdc_val).zfill(2) if mdc_val else ""
        drg_ranges = matches.iloc[0]['drg_ranges']
        
        result.add_step(
            step="MDC Assignment",
            decision=f"Assigned MDC {mdc}",
            reason=f"Principal diagnosis {principal_dx} maps to MDC {mdc}, DRG ranges: {drg_ranges}",
            data={"drg_ranges": drg_ranges}
        )
        
        return mdc
    
    def determine_path(
        self,
        mdc: str,
        procedures: List[str],
        result: GroupingResult
    ) -> PathType:
        """
        Determine grouping path: Surgical vs Medical.
        
        Args:
            mdc: Assigned MDC
            procedures: List of procedure codes
            result: Grouping result to add trace steps
        
        Returns:
            Path type (SURGICAL or MEDICAL)
        """
        result.add_step(
            step="Path Determination",
            decision="Determining surgical vs medical path",
            reason=f"MDC {mdc}, {len(procedures)} procedures"
        )
        
        # If procedures exist, check if they're surgical
        # This is simplified - actual logic requires checking procedure lists
        # For now, assume procedures indicate surgical path
        if procedures:
            # Check if procedures match surgical DRGs in this MDC
            # Get DRGs for this MDC
            # Normalize MDC comparison
            mdc_normalized = mdc.zfill(2) if mdc else ""
            mdc_drgs = [
                d for d in self.drg_definitions.values()
                if d.mdc == mdc_normalized and d.medical_or_surgical == "P"
            ]
            
            if mdc_drgs:
                result.add_step(
                    step="Path Determination",
                    decision="SURGICAL path",
                    reason=f"Found {len(procedures)} procedures and {len(mdc_drgs)} surgical DRGs in MDC {mdc}"
                )
                return PathType.SURGICAL
        
        result.add_step(
            step="Path Determination",
            decision="MEDICAL path",
            reason="No surgical procedures found or no surgical DRGs in MDC"
        )
        return PathType.MEDICAL
    
    def group(self, claim: Claim) -> GroupingResult:
        """
        Group a claim to MS-DRG.
        
        Args:
            claim: The claim to group
        
        Returns:
            Grouping result with DRG, MDC, severity, and trace
        """
        result = GroupingResult(
            drg=None,
            mdc=None,
            severity_tier=None,
            path_type=PathType.MEDICAL,
            trace=[]
        )
        
        # Step 1: Pre-MDC override
        pre_mdc_drg = self.pre_mdc_grouper.check_pre_mdc(claim, result)
        if pre_mdc_drg:
            result.drg = pre_mdc_drg
            result.path_type = PathType.PRE_MDC
            # Get MDC from DRG definition (may be empty for Pre-MDC)
            if pre_mdc_drg in self.drg_definitions:
                result.mdc = self.drg_definitions[pre_mdc_drg].mdc
            result.add_step(
                step="Final Result",
                decision=f"Pre-MDC DRG {pre_mdc_drg} assigned",
                reason="Pre-MDC override - no further processing needed"
            )
            return result
        
        # Step 2: MDC assignment
        mdc = self.assign_mdc(claim.principal_dx, result)
        if not mdc:
            result.add_step(
                step="Final Result",
                decision="No DRG assigned",
                reason="Could not assign MDC"
            )
            return result
        
        result.mdc = mdc
        
        # Step 3: Determine surgical vs medical path
        path_type = self.determine_path(mdc, claim.procedures, result)
        result.path_type = path_type
        
        # Step 4: Surgical hierarchy resolution (if surgical) or Medical DRG assignment
        base_drg = None
        if path_type == PathType.SURGICAL:
            base_drg = self.hierarchy_resolver.resolve_hierarchy(
                claim, mdc, claim.procedures, result
            )
        else:
            # Medical path - match principal diagnosis to medical DRG
            result.add_step(
                step="Medical Path",
                decision="Matching principal diagnosis to medical DRG",
                reason="Medical path - matching principal DX to medical DRG in MDC"
            )
            
            # Get medical DRGs for this MDC
            # Normalize MDC comparison (handle both "06" and "6")
            mdc_normalized = mdc.zfill(2) if mdc else ""
            medical_drgs = [
                d for d in self.drg_definitions.values()
                if d.mdc == mdc_normalized and d.medical_or_surgical == "M"
            ]
            
            if medical_drgs:
                # Get DRG ranges from dx_to_mdc for this principal DX
                dx_matches = self.dx_to_mdc_df[
                    self.dx_to_mdc_df['icd10_cm_code'] == claim.principal_dx
                ]
                
                if len(dx_matches) > 0:
                    drg_ranges_str = dx_matches.iloc[0]['drg_ranges']
                    # Parse DRG ranges (e.g., "371-373")
                    # Find matching medical DRG
                    found = False
                    for drg_range in drg_ranges_str.split():
                        if found:
                            break
                        if '-' in drg_range:
                            start, end = drg_range.split('-')
                            # Check if any medical DRG falls in this range
                            for drg_def in medical_drgs:
                                drg_num = int(drg_def.drg)
                                if int(start) <= drg_num <= int(end):
                                    base_drg = drg_def.drg
                                    result.add_step(
                                        step="Medical DRG Match",
                                        decision=f"Matched to DRG {base_drg}",
                                        reason=f"Principal DX {claim.principal_dx} maps to DRG range {drg_range}, found medical DRG {base_drg}"
                                    )
                                    found = True
                                    break
                        else:
                            # Single DRG number
                            for drg_def in medical_drgs:
                                if drg_def.drg == drg_range.zfill(3):
                                    base_drg = drg_def.drg
                                    result.add_step(
                                        step="Medical DRG Match",
                                        decision=f"Matched to DRG {base_drg}",
                                        reason=f"Principal DX {claim.principal_dx} maps to DRG {drg_range}"
                                    )
                                    found = True
                                    break
                
                if not base_drg:
                    # Fallback: use first medical DRG (simplified)
                    base_drg = medical_drgs[0].drg
                    result.add_step(
                        step="Medical DRG Match",
                        decision=f"Using first medical DRG {base_drg}",
                        reason=f"Could not match to specific DRG, using first medical DRG in MDC {mdc}"
                    )
            else:
                result.add_step(
                    step="Medical Path",
                    decision="No medical DRGs found",
                    reason=f"No medical DRGs found in MDC {mdc}"
                )
        
        if not base_drg:
            result.add_step(
                step="Final Result",
                decision="No DRG assigned",
                reason="Could not determine base DRG"
            )
            return result
        
        # Step 5: CC/MCC severity logic
        severity = self.severity_grouper.determine_severity(
            claim, base_drg, result
        )
        result.severity_tier = severity
        
        # Step 6: Final DRG resolution
        final_drg = self.severity_grouper.resolve_drg_with_severity(
            base_drg, severity, self.drg_definitions, result
        )
        result.drg = final_drg
        
        result.add_step(
            step="Final Result",
            decision=f"Final DRG: {final_drg}",
            reason=f"MDC: {mdc}, Path: {path_type.value}, Severity: {severity.value}"
        )
        
        return result

