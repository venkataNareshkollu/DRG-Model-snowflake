"""
Failure Classifier for MS-DRG Grouper.
Analyzes failures and categorizes root causes.
"""

import pandas as pd
from pathlib import Path
from typing import Optional, Dict, List, Any
from dataclasses import dataclass
from enum import Enum

# TestResult will be passed as parameter, avoiding circular import
# Using Any type hint to avoid circular dependency


class FailureCategory(Enum):
    """Failure category types."""
    MISSING_MDC = "MISSING_MDC"
    MISSING_PROCEDURE_MAPPING = "MISSING_PROCEDURE_MAPPING"
    MISSING_HIERARCHY = "MISSING_HIERARCHY"
    MISSING_MEDICAL_MAPPING = "MISSING_MEDICAL_MAPPING"
    MISSING_FALLBACK = "MISSING_FALLBACK"
    VALIDATION_FAILURE = "VALIDATION_FAILURE"
    RESOLUTION_FAILURE = "RESOLUTION_FAILURE"
    DATA_NORMALIZATION = "DATA_NORMALIZATION"
    UNKNOWN = "UNKNOWN"


@dataclass
class FailureClassification:
    """Classification of a failure."""
    category: FailureCategory
    subcategory: Optional[str] = None
    missing_data: Optional[Dict] = None
    cms_source: Optional[str] = None
    repairable: bool = True
    reason: str = ""
    
    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "category": self.category.value,
            "subcategory": self.subcategory,
            "missing_data": self.missing_data,
            "cms_source": self.cms_source,
            "repairable": self.repairable,
            "reason": self.reason
        }


class FailureClassifier:
    """Classifies failures into root cause categories."""
    
    def __init__(self, data_dir: str = "data/normalized_tables"):
        """
        Initialize failure classifier.
        
        Args:
            data_dir: Directory containing normalized CSV files
        """
        self.data_dir = Path(data_dir)
        self._load_data()
    
    def _load_data(self):
        """Load data needed for classification."""
        # Load dx_to_mdc.csv
        dx_path = self.data_dir / "dx_to_mdc.csv"
        if dx_path.exists():
            self.dx_to_mdc_df = pd.read_csv(dx_path)
            self.dx_to_mdc_df['icd10_cm_code'] = self.dx_to_mdc_df['icd10_cm_code'].str.upper().str.replace('.', '', regex=False).str.strip()
            self.dx_to_mdc_df['mdc'] = self.dx_to_mdc_df['mdc'].astype(str).str.zfill(2)
        else:
            self.dx_to_mdc_df = pd.DataFrame()
        
        # Load procedure_to_drg_family.csv
        proc_path = self.data_dir / "procedure_to_drg_family.csv"
        if proc_path.exists():
            self.proc_to_drg_df = pd.read_csv(proc_path)
            self.proc_to_drg_df['mdc'] = self.proc_to_drg_df['mdc'].astype(str).str.zfill(2)
            self.proc_to_drg_df['pcs_code'] = self.proc_to_drg_df['pcs_code'].str.upper().str.replace('.', '', regex=False).str.strip()
        else:
            self.proc_to_drg_df = pd.DataFrame()
        
        # Load surgical_hierarchy.csv
        hier_path = self.data_dir / "surgical_hierarchy.csv"
        if hier_path.exists():
            self.hierarchy_df = pd.read_csv(hier_path)
            self.hierarchy_df['mdc'] = self.hierarchy_df['mdc'].astype(str).str.zfill(2)
        else:
            self.hierarchy_df = pd.DataFrame()
        
        # Load medical_dx_to_drg_family.csv
        medical_path = self.data_dir / "medical_dx_to_drg_family.csv"
        if medical_path.exists():
            self.medical_df = pd.read_csv(medical_path)
            self.medical_df['mdc'] = self.medical_df['mdc'].astype(str).str.zfill(2)
            self.medical_df['icd10_cm_code'] = self.medical_df['icd10_cm_code'].str.upper().str.replace('.', '', regex=False).str.strip()
        else:
            self.medical_df = pd.DataFrame()
    
    def classify_failure(self, result: Any) -> FailureClassification:
        """
        Classify a failure into root cause category.
        
        Args:
            result: Test result that failed
        
        Returns:
            FailureClassification object
        """
        test_case = result.test_case
        
        # Check for validation failures first (DRG 999)
        if result.final_drg == "999":
            if "Pre-Flight Validation" in result.failure_reason or "validation" in result.failure_reason.lower():
                return FailureClassification(
                    category=FailureCategory.VALIDATION_FAILURE,
                    subcategory="Pre-Flight Validation",
                    repairable=False,
                    reason=result.failure_reason,
                    cms_source="MS-DRG Definitions Manual v43"
                )
            elif "Demographic" in result.failure_reason:
                return FailureClassification(
                    category=FailureCategory.VALIDATION_FAILURE,
                    subcategory="Demographic Validation",
                    repairable=False,
                    reason=result.failure_reason,
                    cms_source="MS-DRG Definitions Manual v43"
                )
        
        # Check for missing MDC
        if result.mdc is None:
            if not self.check_mdc_coverage(test_case.principal_dx):
                return FailureClassification(
                    category=FailureCategory.MISSING_MDC,
                    subcategory="Principal DX not in dx_to_mdc.csv",
                    missing_data={"principal_dx": test_case.principal_dx},
                    repairable=True,
                    reason=result.failure_reason or "No MDC found",
                    cms_source="raw_cms_txt/Appendix B Diagnosis Code_MDC_MS-DRG Index.txt"
                )
        
        # Check for missing procedure mapping (surgical path)
        if result.path_type == "SURGICAL" and test_case.procedures:
            for proc in test_case.procedures:
                if result.mdc and not self.check_procedure_coverage(proc, result.mdc):
                    return FailureClassification(
                        category=FailureCategory.MISSING_PROCEDURE_MAPPING,
                        subcategory=f"Procedure {proc} not mapped for MDC {result.mdc}",
                        missing_data={
                            "pcs_code": proc,
                            "mdc": result.mdc
                        },
                        repairable=True,
                        reason=result.failure_reason or f"No procedure mapping for {proc} in MDC {result.mdc}",
                        cms_source="raw_cms_txt/Appendix E Section 1"
                    )
        
        # Check for missing hierarchy (surgical path)
        if result.path_type == "SURGICAL":
            if "No hierarchy match" in result.failure_reason or "hierarchy" in result.failure_reason.lower():
                # Try to extract candidate DRGs from trace
                candidate_drgs = self._extract_candidate_drgs_from_trace(result)
                if result.mdc and candidate_drgs:
                    missing_hierarchy = self.check_hierarchy_coverage(result.mdc, candidate_drgs)
                    if missing_hierarchy:
                        return FailureClassification(
                            category=FailureCategory.MISSING_HIERARCHY,
                            subcategory=f"No hierarchy entry for MDC {result.mdc}",
                            missing_data={
                                "mdc": result.mdc,
                                "candidate_drgs": candidate_drgs,
                                "missing_hierarchy": missing_hierarchy
                            },
                            repairable=True,
                            reason=result.failure_reason,
                            cms_source="raw_cms_txt/Appendix D MS-DRG Surgical Hierarchy by MDC and MS-DRG .txt"
                        )
        
        # Check for missing medical mapping
        if result.path_type == "MEDICAL":
            if "not supported" in result.failure_reason.lower() or "Medical DRG resolution failed" in result.failure_reason:
                if result.mdc:
                    if not self.check_medical_coverage(result.mdc, test_case.principal_dx):
                        return FailureClassification(
                            category=FailureCategory.MISSING_MEDICAL_MAPPING,
                            subcategory=f"MDC {result.mdc} not in medical_dx_to_drg_family.csv and fallback fails",
                            missing_data={
                                "mdc": result.mdc,
                                "principal_dx": test_case.principal_dx
                            },
                            repairable=True,
                            reason=result.failure_reason,
                            cms_source=f"raw_cms_txt/mdcs_*_MDC {result.mdc}.txt"
                        )
        
        # Check for missing fallback
        if result.path_type == "MEDICAL" and result.mdc:
            if "No medical DRG mapping" in result.failure_reason or "fallback" in result.failure_reason.lower():
                if not self.check_fallback_coverage(test_case.principal_dx, result.mdc):
                    return FailureClassification(
                        category=FailureCategory.MISSING_FALLBACK,
                        subcategory=f"DX {test_case.principal_dx} not in dx_to_mdc.csv drg_ranges for MDC {result.mdc}",
                        missing_data={
                            "principal_dx": test_case.principal_dx,
                            "mdc": result.mdc
                        },
                        repairable=True,
                        reason=result.failure_reason,
                        cms_source="raw_cms_txt/Appendix B Diagnosis Code_MDC_MS-DRG Index.txt"
                    )
        
        # Check for resolution failure
        if result.mdc and result.path_type and "Final DRG resolution failed" in result.failure_reason:
            return FailureClassification(
                category=FailureCategory.RESOLUTION_FAILURE,
                subcategory="Cannot match severity tier to DRG family",
                missing_data={
                    "mdc": result.mdc,
                    "path_type": result.path_type,
                    "severity": result.severity_tier
                },
                repairable=False,  # May be data issue or logic issue
                reason=result.failure_reason,
                cms_source="normalized_tables/drg_definitions.csv"
            )
        
        # Check for data normalization issues
        if "format" in result.failure_reason.lower() or "invalid" in result.failure_reason.lower():
            return FailureClassification(
                category=FailureCategory.DATA_NORMALIZATION,
                subcategory="Code format mismatch",
                repairable=True,
                reason=result.failure_reason,
                cms_source="Input data"
            )
        
        # Unknown failure
        return FailureClassification(
            category=FailureCategory.UNKNOWN,
            repairable=False,
            reason=result.failure_reason or "Unknown failure",
            cms_source="Unknown"
        )
    
    def check_mdc_coverage(self, dx: str) -> bool:
        """Check if diagnosis is in dx_to_mdc.csv."""
        normalized_dx = dx.upper().replace(".", "").strip()
        matches = self.dx_to_mdc_df[self.dx_to_mdc_df['icd10_cm_code'] == normalized_dx]
        return len(matches) > 0
    
    def check_procedure_coverage(self, pcs: str, mdc: str) -> bool:
        """Check if procedure is mapped for MDC."""
        normalized_pcs = pcs.upper().replace(".", "").strip()
        mdc_normalized = str(mdc).zfill(2)
        matches = self.proc_to_drg_df[
            (self.proc_to_drg_df['pcs_code'] == normalized_pcs) &
            (self.proc_to_drg_df['mdc'] == mdc_normalized)
        ]
        return len(matches) > 0
    
    def check_hierarchy_coverage(self, mdc: str, candidate_drgs: List[int]) -> Optional[List[int]]:
        """
        Check if hierarchy entries exist for candidate DRGs.
        
        Returns:
            List of missing DRG numbers, or None if all covered
        """
        mdc_normalized = str(mdc).zfill(2)
        mdc_hierarchy = self.hierarchy_df[self.hierarchy_df['mdc'] == mdc_normalized]
        
        if len(mdc_hierarchy) == 0:
            return candidate_drgs  # No hierarchy entries at all
        
        # Expand DRG ranges in hierarchy
        hierarchy_drgs = set()
        for _, row in mdc_hierarchy.iterrows():
            drg_str = str(row['drg']).strip()
            if '-' in drg_str:
                parts = drg_str.split('-')
                start = int(parts[0])
                end = int(parts[1])
                hierarchy_drgs.update(range(start, end + 1))
            else:
                hierarchy_drgs.add(int(drg_str))
        
        # Find missing DRGs
        missing = [drg for drg in candidate_drgs if drg not in hierarchy_drgs]
        return missing if missing else None
    
    def check_medical_coverage(self, mdc: str, dx: str) -> bool:
        """Check if medical mapping exists (either explicit or fallback)."""
        mdc_normalized = str(mdc).zfill(2)
        normalized_dx = dx.upper().replace(".", "").strip()
        
        # Check explicit medical mapping
        if len(self.medical_df) > 0:
            medical_matches = self.medical_df[
                (self.medical_df['icd10_cm_code'] == normalized_dx) &
                (self.medical_df['mdc'] == mdc_normalized)
            ]
            if len(medical_matches) > 0:
                return True
        
        # Check fallback (dx_to_mdc.csv)
        fallback_matches = self.dx_to_mdc_df[
            (self.dx_to_mdc_df['icd10_cm_code'] == normalized_dx) &
            (self.dx_to_mdc_df['mdc'] == mdc_normalized)
        ]
        return len(fallback_matches) > 0
    
    def check_fallback_coverage(self, dx: str, mdc: str) -> bool:
        """Check if fallback mapping exists in dx_to_mdc.csv."""
        normalized_dx = dx.upper().replace(".", "").strip()
        mdc_normalized = str(mdc).zfill(2)
        matches = self.dx_to_mdc_df[
            (self.dx_to_mdc_df['icd10_cm_code'] == normalized_dx) &
            (self.dx_to_mdc_df['mdc'] == mdc_normalized)
        ]
        return len(matches) > 0
    
    def _extract_candidate_drgs_from_trace(self, result: Any) -> List[int]:
        """Try to extract candidate DRGs from trace summary."""
        candidate_drgs = []
        
        for trace_line in result.trace_summary:
            # Look for "Candidate DRG Set" or similar
            if "candidate" in trace_line.lower() or "DRG" in trace_line:
                # Try to extract DRG numbers
                import re
                drg_matches = re.findall(r'\b(\d{3})\b', trace_line)
                for match in drg_matches:
                    try:
                        drg_num = int(match)
                        if 1 <= drg_num <= 999:
                            candidate_drgs.append(drg_num)
                    except ValueError:
                        pass
        
        return list(set(candidate_drgs))  # Remove duplicates

