"""
Data models for MS-DRG grouper.
"""

from dataclasses import dataclass
from typing import List, Optional, Dict, Set
from enum import Enum


class SeverityTier(Enum):
    """Severity tier for DRG assignment."""
    MCC = "MCC"  # Major Complication or Comorbidity
    CC = "CC"    # Complication or Comorbidity
    NON_CC = "NON_CC"  # No CC/MCC


class PathType(Enum):
    """Grouping path type."""
    SURGICAL = "SURGICAL"
    MEDICAL = "MEDICAL"
    PRE_MDC = "PRE_MDC"


@dataclass
class Claim:
    """Represents a claim with diagnoses and procedures."""
    principal_dx: str  # Principal diagnosis code (normalized)
    secondary_dx: List[str]  # Secondary diagnosis codes (normalized)
    procedures: List[str]  # Procedure codes (normalized)
    poa_map: Optional[Dict[str, str]] = None  # Optional POA indicators {dx: 'Y'/'N'}
    discharge_disposition: Optional[str] = None  # Optional discharge disposition code
    
    def __post_init__(self):
        """Normalize codes."""
        self.principal_dx = self.principal_dx.upper().replace(".", "").strip()
        self.secondary_dx = [dx.upper().replace(".", "").strip() for dx in self.secondary_dx]
        self.procedures = [proc.upper().replace(".", "").strip() for proc in self.procedures]
        if self.poa_map:
            # Normalize POA map keys to match normalized diagnosis codes
            self.poa_map = {k.upper().replace(".", "").strip(): v for k, v in self.poa_map.items()}


@dataclass
class DRGDefinition:
    """DRG definition from drg_definitions.csv."""
    drg: str
    mdc: str
    medical_or_surgical: str  # "M" or "P"
    description: str


@dataclass
class PreMDCRule:
    """Pre-MDC rule from pre_mdc_rules.csv."""
    code: str
    code_type: str  # "DX" or "PCS"
    pre_mdc_drg: str


@dataclass
class SurgicalHierarchyEntry:
    """Surgical hierarchy entry from surgical_hierarchy.csv."""
    mdc: str
    rank: int
    drg: str  # Can be range like "001-002"
    description: str


@dataclass
class CCExclusion:
    """CC exclusion rule from cc_exclusion.csv."""
    pdx_code: str  # Principal diagnosis code
    sdx_code: str  # Secondary diagnosis code that is excluded


@dataclass
class DecisionStep:
    """A step in the decision trace."""
    step: str  # Step name
    decision: str  # Decision made
    reason: str  # Reason for decision
    data: Optional[Dict] = None  # Additional data


@dataclass
class GroupingResult:
    """Final grouping result."""
    drg: Optional[str]
    mdc: Optional[str]
    severity_tier: Optional[SeverityTier]
    path_type: PathType
    trace: List[DecisionStep]
    
    def add_step(self, step: str, decision: str, reason: str, data: Optional[Dict] = None):
        """Add a decision step to trace."""
        self.trace.append(DecisionStep(step=step, decision=decision, reason=reason, data=data))
    
    def __str__(self):
        """String representation."""
        return f"DRG: {self.drg}, MDC: {self.mdc}, Severity: {self.severity_tier.value if self.severity_tier else 'N/A'}, Path: {self.path_type.value}"


def create_ungroupable_result(reason: str, stage: str) -> GroupingResult:
    """
    Create a standardized Ungroupable result (DRG 999).
    
    Args:
        reason: Reason why claim is ungroupable
        stage: Stage where ungroupable was determined (e.g., "Pre-Flight Validation", "Demographic Validation")
    
    Returns:
        GroupingResult with DRG 999 and standardized structure
    """
    result = GroupingResult(
        drg="999",
        mdc=None,
        severity_tier=None,
        path_type=PathType.MEDICAL,  # Default, doesn't matter for ungroupable
        trace=[]
    )
    
    result.add_step(
        step=stage,
        decision="Claim is ungroupable - DRG 999 assigned",
        reason=reason,
        data={
            "cms_reference": "MS-DRG Definitions Manual v43"
        }
    )
    
    return result


@dataclass
class CandidateValidationResult:
    """Result of candidate DRG validation."""
    mdc_match: bool
    path_match: bool
    severity_match: bool
    hierarchy_consistency: bool  # Only for surgical
    demographic_ok: bool
    passed_checks: int
    total_checks: int
    acceptance_score: float  # passed_checks / total_checks


@dataclass
class AICandidate:
    """A single AI-suggested DRG candidate."""
    drg: int
    label: str  # Description from drg_definitions.csv
    acceptance_score: float  # 0..1, deterministic
    explanation: str  # Short explanation
    evidence: Dict  # Structured JSON evidence
    patient_story: str  # Short narrative (no PHI)


@dataclass
class AISuggestionsResult:
    """Result from AI suggestion engine."""
    candidates: List[AICandidate]  # Top 3 candidates
    candidate_pool_size: int  # Total candidates considered
    used_ai: bool  # Whether OpenAI was used for ranking/narrative
    ai_error: Optional[str] = None  # Error message if AI failed

