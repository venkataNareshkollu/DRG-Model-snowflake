"""
Pre-flight claim validator for CMS MS-DRG grouper.
Validates claim data BEFORE any DRG logic runs.
"""

import re
from typing import Optional, Tuple
from dataclasses import dataclass
from core.models import Claim, GroupingResult, PathType
from core.load_data import load_dx_to_mdc


@dataclass
class ValidationResult:
    """Result of claim validation."""
    is_valid: bool
    reason: Optional[str] = None
    stage: str = "Pre-Flight Validation"


class ClaimValidator:
    """
    Validates claims before DRG grouping logic runs.
    
    Validates:
    - Principal DX is present and valid ICD-10-CM format
    - Secondary DX codes (if present) are valid ICD-10-CM
    - PCS codes (if present) are exactly 7 characters
    - No empty or malformed codes
    - MDC can be resolved from principal DX
    """
    
    # ICD-10-CM format: 3-7 alphanumeric characters, may include decimal
    # After normalization (no dots): 3-7 alphanumeric characters
    ICD10_CM_PATTERN = re.compile(r'^[A-Z0-9]{3,7}$')
    
    # ICD-10-PCS format: Exactly 7 alphanumeric characters
    ICD10_PCS_PATTERN = re.compile(r'^[A-Z0-9]{7}$')
    
    def __init__(self, data_dir: str = "data/normalized_tables"):
        """
        Initialize claim validator.
        
        Args:
            data_dir: Directory containing normalized CSV files
        """
        self.dx_to_mdc_df = load_dx_to_mdc(f"{data_dir}/dx_to_mdc.csv")
    
    def normalize_code(self, code: str) -> str:
        """Normalize code: uppercase, remove dots."""
        return code.upper().replace(".", "").strip()
    
    def validate_icd10_cm_format(self, code: str) -> bool:
        """
        Validate ICD-10-CM code format.
        
        Args:
            code: Normalized ICD-10-CM code (no dots)
        
        Returns:
            True if format is valid
        """
        if not code:
            return False
        return bool(self.ICD10_CM_PATTERN.match(code))
    
    def validate_icd10_pcs_format(self, code: str) -> bool:
        """
        Validate ICD-10-PCS code format.
        
        Args:
            code: Normalized ICD-10-PCS code
        
        Returns:
            True if format is valid (exactly 7 characters)
        """
        if not code:
            return False
        return bool(self.ICD10_PCS_PATTERN.match(code))
    
    def validate_principal_dx(self, principal_dx: str) -> Tuple[bool, Optional[str]]:
        """
        Validate principal diagnosis.
        
        Args:
            principal_dx: Principal diagnosis code
        
        Returns:
            (is_valid, reason) tuple
        """
        if not principal_dx or not principal_dx.strip():
            return False, "Principal diagnosis is missing or empty"
        
        normalized = self.normalize_code(principal_dx)
        
        if not self.validate_icd10_cm_format(normalized):
            return False, f"Principal diagnosis '{principal_dx}' has invalid ICD-10-CM format (must be 3-7 alphanumeric characters)"
        
        return True, None
    
    def validate_secondary_dx(self, secondary_dx: list[str]) -> Tuple[bool, Optional[str]]:
        """
        Validate secondary diagnoses.
        
        Args:
            secondary_dx: List of secondary diagnosis codes
        
        Returns:
            (is_valid, reason) tuple
        """
        if not secondary_dx:
            return True, None  # Secondary DX is optional
        
        for idx, dx in enumerate(secondary_dx):
            if not dx or not dx.strip():
                return False, f"Secondary diagnosis at index {idx} is empty or malformed"
            
            normalized = self.normalize_code(dx)
            
            if not self.validate_icd10_cm_format(normalized):
                return False, f"Secondary diagnosis '{dx}' at index {idx} has invalid ICD-10-CM format (must be 3-7 alphanumeric characters)"
        
        return True, None
    
    def validate_procedures(self, procedures: list[str]) -> Tuple[bool, Optional[str]]:
        """
        Validate procedure codes.
        
        Args:
            procedures: List of procedure codes
        
        Returns:
            (is_valid, reason) tuple
        """
        if not procedures:
            return True, None  # Procedures are optional
        
        for idx, proc in enumerate(procedures):
            if not proc or not proc.strip():
                return False, f"Procedure code at index {idx} is empty or malformed"
            
            normalized = self.normalize_code(proc)
            
            if not self.validate_icd10_pcs_format(normalized):
                return False, f"Procedure code '{proc}' at index {idx} has invalid ICD-10-PCS format (must be exactly 7 alphanumeric characters)"
        
        return True, None
    
    def validate_mdc_resolvable(self, principal_dx: str) -> Tuple[bool, Optional[str]]:
        """
        Validate that MDC can be resolved from principal diagnosis.
        
        Args:
            principal_dx: Principal diagnosis code
        
        Returns:
            (is_valid, reason) tuple
        """
        normalized = self.normalize_code(principal_dx)
        
        matches = self.dx_to_mdc_df[self.dx_to_mdc_df['icd10_cm_code'] == normalized]
        
        if len(matches) == 0:
            return False, f"Principal diagnosis '{principal_dx}' does not map to any MDC in dx_to_mdc.csv"
        
        return True, None
    
    def validate_claim(self, claim: Claim) -> ValidationResult:
        """
        Validate entire claim.
        
        Args:
            claim: Claim to validate
        
        Returns:
            ValidationResult with is_valid flag and reason if invalid
        """
        # Validate principal DX presence and format
        is_valid, reason = self.validate_principal_dx(claim.principal_dx)
        if not is_valid:
            return ValidationResult(is_valid=False, reason=reason, stage="Pre-Flight Validation")
        
        # Validate secondary DX format
        is_valid, reason = self.validate_secondary_dx(claim.secondary_dx)
        if not is_valid:
            return ValidationResult(is_valid=False, reason=reason, stage="Pre-Flight Validation")
        
        # Validate procedure format
        is_valid, reason = self.validate_procedures(claim.procedures)
        if not is_valid:
            return ValidationResult(is_valid=False, reason=reason, stage="Pre-Flight Validation")
        
        return ValidationResult(is_valid=True, stage="Pre-Flight Validation")
    
    def create_ungroupable_result(self, reason: str) -> GroupingResult:
        """
        Create an Ungroupable result (DRG 999) with validation failure reason.
        
        Args:
            reason: Reason for validation failure
        
        Returns:
            GroupingResult with DRG 999
        """
        result = GroupingResult(
            drg="999",
            mdc=None,
            severity_tier=None,
            path_type=PathType.MEDICAL,  # Default, doesn't matter for ungroupable
            trace=[]
        )
        
        result.add_step(
            step="Pre-Flight Validation",
            decision="Claim validation failed - DRG 999 assigned",
            reason=reason
        )
        
        return result




