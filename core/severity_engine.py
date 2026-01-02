"""
Severity Engine wrapper for UI use.
Simplifies the interface for Streamlit app.
"""

from typing import List, Dict, Optional
from core.models import Claim, GroupingResult, PathType, SeverityTier
from core.severity import SeverityGrouper


class SeverityEngine:
    """Simplified severity engine interface for UI."""
    
    def __init__(self, severity_grouper: SeverityGrouper):
        """
        Initialize severity engine.
        
        Args:
            severity_grouper: Initialized SeverityGrouper instance
        """
        self.grouper = severity_grouper
    
    def determine(
        self,
        principal_dx: str,
        secondary_dx: List[str],
        poa_map: Optional[Dict[str, str]] = None
    ) -> Dict:
        """
        Determine severity tier.
        
        Args:
            principal_dx: Principal diagnosis code
            secondary_dx: List of secondary diagnosis codes
            poa_map: Optional map of {code: 'Y'/'N'} for POA status
                    If None, assumes all POA = 'Y'
        
        Returns:
            Dictionary with:
                - severity: SeverityTier
                - trace: List[Dict] (decision trace)
        """
        # Normalize codes
        principal_dx = principal_dx.upper().replace(".", "").strip()
        secondary_dx = [dx.upper().replace(".", "").strip() for dx in secondary_dx]

        normalized_poa = None
        if poa_map:
            normalized_poa = {k.upper().replace(".", "").strip(): v for k, v in poa_map.items()}
        
        # Filter by POA if provided
        if normalized_poa:
            filtered_secondary_dx = [
                dx for dx in secondary_dx
                if normalized_poa.get(dx, 'Y') == 'Y'
            ]
        else:
            # Default: all POA = 'Y'
            filtered_secondary_dx = secondary_dx
        
        # Create claim
        claim = Claim(
            principal_dx=principal_dx,
            secondary_dx=filtered_secondary_dx,
            procedures=[]  # Not needed for severity
        )
        
        # Create result object for trace
        result = GroupingResult(
            drg=None,
            mdc=None,
            severity_tier=None,
            path_type=PathType.MEDICAL,
            trace=[]
        )
        
        # Determine severity
        severity = self.grouper.determine_severity(claim, "000", result)
        
        # Convert trace to dict format for UI
        trace_dicts = []
        for step in result.trace:
            trace_dicts.append({
                "step": step.step,
                "decision": step.decision,
                "reason": step.reason,
                "data": step.data
            })
        
        return {
            "severity": severity.value,  # Return string value for UI
            "trace": trace_dicts
        }

