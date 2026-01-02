"""
OR Procedure Engine - Determines if procedures are Operating Room (OR) procedures.
Uses official CMS Appendix E OR procedure list.
"""

from typing import List, Set, Dict
from pathlib import Path
import pandas as pd
from config.paths import NORMALIZED_TABLES_DIR


class ORProcedureEngine:
    """Determines if procedures are OR procedures using CMS Appendix E."""
    
    def __init__(self, or_procedure_codes_path: str = None):
        """
        Initialize OR procedure engine.
        
        Args:
            or_procedure_codes_path: Path to OR procedure codes CSV
                                    (default: normalized_tables/or_procedure_codes.csv)
        
        Raises:
            FileNotFoundError: If OR procedure codes file is missing
        """
        base_path = NORMALIZED_TABLES_DIR
        or_path = Path(or_procedure_codes_path) if or_procedure_codes_path else base_path / "or_procedure_codes.csv"
        if not or_path.exists():
            raise FileNotFoundError(f"OR procedure codes file not found: {or_path}")
        
        # Load OR procedure codes
        or_df = pd.read_csv(or_path)
        if 'pcs_code' not in or_df.columns:
            raise ValueError(f"OR procedure codes file must have 'pcs_code' column: {or_path}")
        
        self.or_codes: Set[str] = set(
            or_df['pcs_code'].str.upper().str.replace('.', '', regex=False).str.strip()
        )
    
    def normalize_code(self, code: str) -> str:
        """Normalize procedure code: uppercase, remove dots."""
        return code.upper().replace(".", "").strip()
    
    def evaluate(self, procedure_list: List[str]) -> Dict:
        """
        Evaluate procedures to determine OR status.
        
        Args:
            procedure_list: List of procedure codes (ICD-10-PCS)
        
        Returns:
            Dictionary with:
                - is_surgical: bool (True if any procedure is OR)
                - or_procedures: List[str] (OR procedure codes found)
                - non_or_procedures: List[str] (non-OR procedure codes)
                - trace: List[Dict] (decision trace)
        """
        trace = []
        trace.append({
            "step": "OR Procedure Check",
            "decision": f"Evaluating {len(procedure_list)} procedure(s)",
            "reason": "Checking against CMS Appendix E OR procedure list"
        })
        
        normalized_procedures = [self.normalize_code(p) for p in procedure_list]
        
        or_procedures = []
        non_or_procedures = []
        
        for proc in normalized_procedures:
            # Validate length (PCS codes are 7 characters)
            if len(proc) != 7:
                trace.append({
                    "step": "Code Validation",
                    "decision": f"Skipped {proc}",
                    "reason": f"Invalid length: {len(proc)} (must be 7 characters)"
                })
                non_or_procedures.append(proc)
                continue
            
            if proc in self.or_codes:
                or_procedures.append(proc)
            else:
                non_or_procedures.append(proc)
        
        is_surgical = len(or_procedures) > 0
        
        trace.append({
            "step": "OR Procedure Result",
            "decision": f"Found {len(or_procedures)} OR procedure(s), {len(non_or_procedures)} non-OR procedure(s)",
            "reason": f"OR procedures: {or_procedures[:10]}{'...' if len(or_procedures) > 10 else ''}" if or_procedures else "No OR procedures found"
        })
        
        trace.append({
            "step": "Path Determination",
            "decision": "SURGICAL" if is_surgical else "MEDICAL",
            "reason": f"{'OR procedures found' if is_surgical else 'No OR procedures found'}"
        })
        
        return {
            "is_surgical": is_surgical,
            "or_procedures": or_procedures,
            "non_or_procedures": non_or_procedures,
            "trace": trace
        }

