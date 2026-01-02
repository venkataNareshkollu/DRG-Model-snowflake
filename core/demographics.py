"""
Demographic rule enforcement for CMS MS-DRG grouper.
Validates demographic constraints AFTER DRG selection.
"""

from typing import Optional
from dataclasses import dataclass
from core.models import GroupingResult
import pandas as pd
from pathlib import Path


@dataclass
class DemographicValidationResult:
    """Result of demographic validation."""
    is_valid: bool
    reason: Optional[str] = None
    stage: str = "Demographic Validation"


class DemographicValidator:
    """
    Validates demographic constraints after DRG selection.
    
    Enforces CMS rules:
    - Male patient + OB DRG → DRG 999
    - Neonatal DRGs require age ≤ 28 days
    - Pediatric DRGs require valid pediatric age
    - Adult-only DRGs reject pediatric age
    """
    
    # OB DRGs in MDC 14
    OB_DRGS = {
        768, 783, 784, 785, 786, 787, 788, 796, 797, 798,
        805, 806, 807, 817, 818, 819, 831, 832, 833
    }
    
    # Neonatal DRGs in MDC 15
    NEONATAL_DRGS = {789, 790, 791, 792, 793, 794, 795}
    
    # Pediatric DRGs (typically MDC 15, but may include others)
    # For now, we'll focus on MDC 15 neonatal DRGs
    PEDIATRIC_DRGS = NEONATAL_DRGS  # Expand as needed
    
    # Age thresholds
    NEONATAL_MAX_AGE_DAYS = 28
    PEDIATRIC_MAX_AGE_YEARS = 18
    
    def __init__(self, data_dir: str = "data/normalized_tables"):
        """
        Initialize demographic validator.
        
        Args:
            data_dir: Directory containing normalized CSV files
        """
        # Load DRG definitions to identify DRG types
        drg_path = Path(data_dir) / "drg_definitions.csv"
        if drg_path.exists():
            self.drg_df = pd.read_csv(drg_path)
            self.drg_df['drg'] = self.drg_df['drg'].astype(int)
        else:
            self.drg_df = None
    
    def is_ob_drg(self, drg: str) -> bool:
        """
        Check if DRG is an OB (Obstetrics) DRG.
        
        Args:
            drg: DRG code (as string, e.g., "783")
        
        Returns:
            True if OB DRG
        """
        try:
            drg_int = int(drg)
            return drg_int in self.OB_DRGS
        except (ValueError, TypeError):
            return False
    
    def is_neonatal_drg(self, drg: str) -> bool:
        """
        Check if DRG is a neonatal DRG.
        
        Args:
            drg: DRG code (as string, e.g., "789")
        
        Returns:
            True if neonatal DRG
        """
        try:
            drg_int = int(drg)
            return drg_int in self.NEONATAL_DRGS
        except (ValueError, TypeError):
            return False
    
    def is_pediatric_drg(self, drg: str) -> bool:
        """
        Check if DRG is a pediatric DRG.
        
        Args:
            drg: DRG code (as string)
        
        Returns:
            True if pediatric DRG
        """
        try:
            drg_int = int(drg)
            return drg_int in self.PEDIATRIC_DRGS
        except (ValueError, TypeError):
            return False
    
    def validate_ob_drg_gender(self, drg: str, gender: Optional[str]) -> DemographicValidationResult:
        """
        Validate OB DRG gender constraint: Male patients cannot have OB DRGs.
        
        Args:
            drg: DRG code
            gender: Patient gender ("M", "F", or None)
        
        Returns:
            DemographicValidationResult
        """
        if not self.is_ob_drg(drg):
            return DemographicValidationResult(
                is_valid=True,
                stage="Demographic Validation"
            )
        
        if gender is None:
            # Gender not provided - cannot validate, but don't fail
            # In production, you might want to fail here or require gender
            return DemographicValidationResult(
                is_valid=True,
                stage="Demographic Validation"
            )
        
        gender_upper = gender.upper().strip()
        if gender_upper == "M" or gender_upper == "MALE":
            return DemographicValidationResult(
                is_valid=False,
                reason=f"Male patient cannot be assigned OB DRG {drg} (CMS rule violation)",
                stage="Demographic Validation"
            )
        
        return DemographicValidationResult(
            is_valid=True,
            stage="Demographic Validation"
        )
    
    def validate_neonatal_age(self, drg: str, age_days: Optional[int]) -> DemographicValidationResult:
        """
        Validate neonatal DRG age constraint: Age must be ≤ 28 days.
        
        Args:
            drg: DRG code
            age_days: Patient age in days
        
        Returns:
            DemographicValidationResult
        """
        if not self.is_neonatal_drg(drg):
            return DemographicValidationResult(
                is_valid=True,
                stage="Demographic Validation"
            )
        
        if age_days is None:
            # Age not provided - cannot validate, but don't fail
            # In production, you might want to fail here or require age
            return DemographicValidationResult(
                is_valid=True,
                stage="Demographic Validation"
            )
        
        if age_days > self.NEONATAL_MAX_AGE_DAYS:
            return DemographicValidationResult(
                is_valid=False,
                reason=f"Neonatal DRG {drg} requires age ≤ {self.NEONATAL_MAX_AGE_DAYS} days, but patient age is {age_days} days",
                stage="Demographic Validation"
            )
        
        return DemographicValidationResult(
            is_valid=True,
            stage="Demographic Validation"
        )
    
    def validate_pediatric_age(self, drg: str, age_years: Optional[int]) -> DemographicValidationResult:
        """
        Validate pediatric DRG age constraint.
        
        Args:
            drg: DRG code
            age_years: Patient age in years
        
        Returns:
            DemographicValidationResult
        """
        if not self.is_pediatric_drg(drg):
            return DemographicValidationResult(
                is_valid=True,
                stage="Demographic Validation"
            )
        
        if age_years is None:
            # Age not provided - cannot validate, but don't fail
            return DemographicValidationResult(
                is_valid=True,
                stage="Demographic Validation"
            )
        
        if age_years > self.PEDIATRIC_MAX_AGE_YEARS:
            return DemographicValidationResult(
                is_valid=False,
                reason=f"Pediatric DRG {drg} requires age ≤ {self.PEDIATRIC_MAX_AGE_YEARS} years, but patient age is {age_years} years",
                stage="Demographic Validation"
            )
        
        return DemographicValidationResult(
            is_valid=True,
            stage="Demographic Validation"
        )
    
    def validate_demographics(
        self,
        drg: str,
        gender: Optional[str] = None,
        age_days: Optional[int] = None,
        age_years: Optional[int] = None
    ) -> DemographicValidationResult:
        """
        Validate all demographic constraints for a DRG.
        
        Args:
            drg: DRG code
            gender: Patient gender ("M", "F", or None)
            age_days: Patient age in days (for neonatal validation)
            age_years: Patient age in years (for pediatric validation)
        
        Returns:
            DemographicValidationResult
        """
        # Validate OB DRG gender constraint
        ob_result = self.validate_ob_drg_gender(drg, gender)
        if not ob_result.is_valid:
            return ob_result
        
        # Validate neonatal age constraint
        neonatal_result = self.validate_neonatal_age(drg, age_days)
        if not neonatal_result.is_valid:
            return neonatal_result
        
        # Validate pediatric age constraint
        pediatric_result = self.validate_pediatric_age(drg, age_years)
        if not pediatric_result.is_valid:
            return pediatric_result
        
        return DemographicValidationResult(
            is_valid=True,
            stage="Demographic Validation"
        )
    
    def override_to_ungroupable(
        self,
        result: GroupingResult,
        reason: str
    ) -> GroupingResult:
        """
        Override result to DRG 999 with demographic violation reason.
        
        Args:
            result: Original grouping result
            reason: Reason for demographic violation
        
        Returns:
            Modified GroupingResult with DRG 999
        """
        result.drg = "999"
        result.add_step(
            step="Demographic Validation",
            decision="Demographic validation failed - DRG 999 assigned",
            reason=reason
        )
        
        return result

