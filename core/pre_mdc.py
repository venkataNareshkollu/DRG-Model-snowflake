"""
Pre-MDC grouping logic.
Pre-MDC rules override all other grouping logic.
"""

from typing import List, Optional, Set, Dict
from core.models import Claim, PreMDCRule, GroupingResult, PathType, DecisionStep


class PreMDCGrouper:
    """Handles Pre-MDC grouping logic."""
    
    def __init__(self, pre_mdc_rules: List[PreMDCRule]):
        """
        Initialize Pre-MDC grouper.
        
        Args:
            pre_mdc_rules: List of Pre-MDC rules from CSV
        """
        # Build lookup structures
        self.pcs_to_drg: Dict[str, Set[str]] = {}
        self.dx_to_drg: Dict[str, Set[str]] = {}
        
        for rule in pre_mdc_rules:
            if rule.code_type == "PCS":
                if rule.code not in self.pcs_to_drg:
                    self.pcs_to_drg[rule.code] = set()
                self.pcs_to_drg[rule.code].add(rule.pre_mdc_drg)
            elif rule.code_type == "DX":
                if rule.code not in self.dx_to_drg:
                    self.dx_to_drg[rule.code] = set()
                self.dx_to_drg[rule.code].add(rule.pre_mdc_drg)
    
    def check_pre_mdc(self, claim: Claim, result: GroupingResult) -> Optional[str]:
        """
        Check if claim matches Pre-MDC rules.
        
        Args:
            claim: The claim to check
            result: Grouping result to add trace steps
        
        Returns:
            Pre-MDC DRG if matched, None otherwise
        """
        # Step 1: Check Pre-MDC override
        result.add_step(
            step="Pre-MDC Check",
            decision="Checking for Pre-MDC procedures/diagnoses",
            reason="Pre-MDC rules override all other grouping logic"
        )
        
        # Check procedures first (PCS codes)
        matched_drgs = set()
        matched_procedures = []
        
        for proc in claim.procedures:
            if proc in self.pcs_to_drg:
                drgs = self.pcs_to_drg[proc]
                matched_drgs.update(drgs)
                matched_procedures.append(proc)
        
        # Check principal diagnosis
        matched_dx = []
        if claim.principal_dx in self.dx_to_drg:
            drgs = self.dx_to_drg[claim.principal_dx]
            matched_drgs.update(drgs)
            matched_dx.append(claim.principal_dx)
        
        if matched_drgs:
            # Pre-MDC matched - need to resolve to single DRG
            # For now, return the first matched DRG
            # In production, would need more sophisticated logic based on MCC/CC
            pre_mdc_drg = sorted(matched_drgs)[0]
            
            result.add_step(
                step="Pre-MDC Match",
                decision=f"Pre-MDC DRG {pre_mdc_drg} matched",
                reason=f"Matched procedures: {matched_procedures}, matched DX: {matched_dx}",
                data={"matched_procedures": matched_procedures, "matched_dx": matched_dx, "possible_drgs": list(matched_drgs)}
            )
            
            return pre_mdc_drg
        
        result.add_step(
            step="Pre-MDC Check",
            decision="No Pre-MDC match",
            reason="No Pre-MDC procedures or diagnoses found"
        )
        
        return None

