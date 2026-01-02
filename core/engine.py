"""
End-to-end MS-DRG grouping engine.
Integrates all components: Pre-MDC, MDC, OR path, Hierarchy, Severity, Final DRG.
"""

from typing import Optional, Set, Dict, Tuple
import pandas as pd
from pathlib import Path

from core.models import Claim, GroupingResult, PathType, SeverityTier, create_ungroupable_result
from core.pre_mdc import PreMDCGrouper
from core.or_logic import ORProcedureEngine
from core.hierarchy import SurgicalHierarchyEngine
from core.severity_engine import SeverityEngine
from core.severity import SeverityGrouper
from core.final_drg import FinalDRGResolver
from core.medical import MedicalDRGResolver
from core.load_data import (
    load_dx_to_mdc, load_pre_mdc_rules, load_cc_exclusions,
    load_surgical_hierarchy, load_unrelated_or_rules
)
from core.validators import ClaimValidator
from core.demographics import DemographicValidator
from config.paths import NORMALIZED_TABLES_DIR, ensure_required_files


class MSDRGGrouper:
    """End-to-end MS-DRG grouping engine."""
    
    def __init__(self, data_dir: str = str(NORMALIZED_TABLES_DIR)):
        """
        Initialize MS-DRG grouper with all required data.
        
        Args:
            data_dir: Directory containing normalized CSV files
        
        Raises:
            FileNotFoundError: If required CSV files are missing
        """
        ensure_required_files()
        base_path = Path(data_dir).expanduser().resolve()
        
        # Load all required data
        self.dx_to_mdc_df = load_dx_to_mdc(str(base_path / "dx_to_mdc.csv"))
        if 'mdc' in self.dx_to_mdc_df.columns:
            self.dx_to_mdc_df['mdc_int'] = self.dx_to_mdc_df['mdc'].astype(int)
        self.pre_mdc_rules = load_pre_mdc_rules(str(base_path / "pre_mdc_rules.csv"))
        self.cc_exclusions = load_cc_exclusions(str(base_path / "cc_exclusion.csv"))
        self.hierarchy_entries = load_surgical_hierarchy(str(base_path / "surgical_hierarchy.csv"))
        self.unrelated_or_rules = load_unrelated_or_rules(str(base_path / "unrelated_or_rules.csv"))
        
        # Load procedure-to-DRG mapping for candidate DRG set
        proc_to_drg_path = base_path / "procedure_to_drg_family.csv"
        if not proc_to_drg_path.exists():
            project_root = Path(__file__).resolve().parent.parent
            alt_proc_path = project_root / "data" / "normalized_tables" / "procedure_to_drg_family.csv"
            if alt_proc_path.exists():
                proc_to_drg_path = alt_proc_path
        if not proc_to_drg_path.exists():
            raise FileNotFoundError(f"Procedure-to-DRG mapping not found: {proc_to_drg_path}")
        self.proc_to_drg_df = pd.read_csv(proc_to_drg_path)
        self.proc_to_drg_df['mdc_int'] = self.proc_to_drg_df['mdc'].astype(int)
        self.proc_to_drg_df['mdc'] = self.proc_to_drg_df['mdc_int'].astype(str).str.zfill(2)
        
        # Initialize engines
        self.pre_mdc_grouper = PreMDCGrouper(self.pre_mdc_rules)
        self.or_engine = ORProcedureEngine()
        
        severity_grouper = SeverityGrouper(
            cc_exclusions=self.cc_exclusions,
            mcc_list_path=str(base_path / "mcc_list.csv"),
            cc_list_path=str(base_path / "cc_list.csv")
        )
        self.severity_engine = SeverityEngine(severity_grouper)
        
        self.hierarchy_engine = SurgicalHierarchyEngine()
        self.final_drg_resolver = FinalDRGResolver()
        self.medical_resolver = MedicalDRGResolver(
            dx_to_mdc_path=str(base_path / "dx_to_mdc.csv")  # Enable fallback
        )
        
        # Initialize validators
        self.claim_validator = ClaimValidator(data_dir=data_dir)
        self.demographic_validator = DemographicValidator(data_dir=data_dir)
    
    def normalize_code(self, code: str) -> str:
        """Normalize code: uppercase, remove dots."""
        return code.upper().replace(".", "").strip()
    
    def normalize_poa_map(self, poa_map: Optional[Dict[str, str]]) -> Optional[Dict[str, str]]:
        """Normalize POA map keys to uppercase/dotless."""
        if not poa_map:
            return poa_map
        return {self.normalize_code(k): v for k, v in poa_map.items()}
    
    def assign_mdc(self, principal_dx: str, result: GroupingResult) -> Optional[str]:
        """
        Assign MDC based on principal diagnosis.
        
        Args:
            principal_dx: Principal diagnosis code
            result: Grouping result to add trace steps
        
        Returns:
            MDC code or None if not found
        """
        normalized_dx = self.normalize_code(principal_dx)
        
        result.add_step(
            step="MDC Assignment",
            decision=f"Looking up MDC for principal diagnosis {normalized_dx}",
            reason="Using dx_to_mdc.csv mapping"
        )
        
        # Find MDC for this diagnosis
        matches = self.dx_to_mdc_df[self.dx_to_mdc_df['icd10_cm_code'] == normalized_dx]
        
        if len(matches) == 0:
            result.add_step(
                step="MDC Assignment",
                decision="No MDC found",
                reason=f"Principal diagnosis {normalized_dx} not found in dx_to_mdc.csv"
            )
            return None
        
        # Get first MDC (most cases have single MDC per DX)
        mdc = str(matches.iloc[0]['mdc']).zfill(2)
        
        result.add_step(
            step="MDC Assignment",
            decision=f"Assigned MDC {mdc}",
            reason=f"Found {len(matches)} mapping(s) for {normalized_dx}"
        )
        
        return mdc
    
    def get_candidate_drg_set(
        self,
        mdc: str,
        or_procedures: list[str],
        result: GroupingResult
    ) -> Set[int]:
        """
        Get candidate DRG set from procedure-to-DRG mapping.
        
        Args:
            mdc: MDC code
            or_procedures: List of OR procedure codes
            result: Grouping result to add trace steps
        
        Returns:
            Set of candidate DRG numbers
        """
        mdc_normalized = str(mdc).zfill(2)
        mdc_int = int(mdc)
        candidate_drgs: Set[int] = set()
        
        result.add_step(
            step="Candidate DRG Set",
            decision=f"Looking up DRG families for {len(or_procedures)} OR procedure(s)",
            reason=f"Filtering procedure_to_drg_family.csv by MDC {mdc_normalized}"
        )
        
        for proc in or_procedures:
            normalized_proc = self.normalize_code(proc)
            
            # Filter by procedure code and MDC
            matches = self.proc_to_drg_df[
                (self.proc_to_drg_df['pcs_code'] == normalized_proc) &
                (self.proc_to_drg_df['mdc_int'] == mdc_int)
            ]
            
            if len(matches) > 0:
                # Collect all DRGs from drg_start to drg_end (inclusive)
                for _, row in matches.iterrows():
                    drg_start = int(row['drg_start'])
                    drg_end = int(row['drg_end'])
                    candidate_drgs.update(range(drg_start, drg_end + 1))
        
        result.add_step(
            step="Candidate DRG Set",
            decision=f"Found {len(candidate_drgs)} candidate DRG number(s)",
            reason=f"Candidate DRGs: {sorted(candidate_drgs)[:20]}{'...' if len(candidate_drgs) > 20 else ''}"
        )
        
        return candidate_drgs
    
    def group_claim(
        self,
        claim: Claim,
        gender: Optional[str] = None,
        age_days: Optional[int] = None,
        age_years: Optional[int] = None,
        poa_map: Optional[Dict[str, str]] = None,
        discharge_disposition: Optional[str] = None
    ) -> GroupingResult:
        """
        Group a claim to final MS-DRG following strict CMS rule order.
        
        Args:
            claim: The claim to group
            gender: Patient gender ("M", "F", or None) for demographic validation
            age_days: Patient age in days (for neonatal validation)
            age_years: Patient age in years (for pediatric validation)
        
        Returns:
            GroupingResult with final DRG, MDC, severity, path type, and full trace
        """
        result = GroupingResult(
            drg=None,
            mdc=None,
            severity_tier=None,
            path_type=PathType.MEDICAL,
            trace=[]
        )
        
        # Default to claim-provided POA/discharge when not passed explicitly
        if poa_map is None:
            poa_map = claim.poa_map
        poa_map = self.normalize_poa_map(poa_map)
        if discharge_disposition is None:
            discharge_disposition = claim.discharge_disposition

        # Step 0: Pre-flight validation (HIGHEST PRIORITY)
        result.add_step(
            step="Initialization",
            decision="Starting MS-DRG grouping",
            reason="Following strict CMS rule order"
        )
        
        validation_result = self.claim_validator.validate_claim(claim)
        if not validation_result.is_valid:
            # Short-circuit immediately on validation failure
            return create_ungroupable_result(
                reason=validation_result.reason,
                stage=validation_result.stage
            )
        
        result.add_step(
            step="Pre-Flight Validation",
            decision="Claim validation passed",
            reason="All claim data validated successfully"
        )
        
        # Step 1: Pre-MDC override
        
        pre_mdc_drg = self.pre_mdc_grouper.check_pre_mdc(claim, result)
        if pre_mdc_drg:
            result.drg = pre_mdc_drg
            result.path_type = PathType.PRE_MDC
            result.add_step(
                step="Final Result",
                decision=f"Pre-MDC DRG {pre_mdc_drg} assigned",
                reason="Pre-MDC override - no further processing needed"
            )
            
            # Demographic validation for Pre-MDC DRGs
            if result.drg:
                demo_result = self.demographic_validator.validate_demographics(
                    drg=result.drg,
                    gender=gender,
                    age_days=age_days,
                    age_years=age_years
                )
                
                if not demo_result.is_valid:
                    # Override to DRG 999 with demographic violation reason
                    result = self.demographic_validator.override_to_ungroupable(
                        result=result,
                        reason=demo_result.reason
                    )
                    return result
                
                result.add_step(
                    step="Demographic Validation",
                    decision="Demographic validation passed",
                    reason="All demographic constraints satisfied"
                )
            
            return result
        
        # Step 2: MDC assignment
        mdc = self.assign_mdc(claim.principal_dx, result)
        if not mdc:
            return create_ungroupable_result(
                reason=f"Principal diagnosis {claim.principal_dx} does not map to any MDC",
                stage="MDC Assignment"
            )
        
        result.mdc = mdc
        
        # Step 3: Determine OR vs Medical path
        result.add_step(
            step="Path Determination",
            decision="Checking for OR procedures",
            reason="Determining surgical vs medical path"
        )
        
        or_result = self.or_engine.evaluate(claim.procedures)
        
        # Add OR trace steps
        for step in or_result['trace']:
            result.add_step(
                step=f"OR Logic: {step['step']}",
                decision=step['decision'],
                reason=step['reason']
            )
        
        if not or_result['is_surgical']:
            result.path_type = PathType.MEDICAL
            
            # Step 4b: Determine severity for medical case
            severity_result = self.severity_engine.determine(
                principal_dx=claim.principal_dx,
                secondary_dx=claim.secondary_dx,
                poa_map=poa_map
            )
            
            # Add severity trace steps
            for step in severity_result['trace']:
                result.add_step(
                    step=f"Severity: {step['step']}",
                    decision=step['decision'],
                    reason=step['reason']
                )
            
            severity_str = severity_result['severity']
            
            # Map severity string to SeverityTier enum
            if severity_str == "MCC":
                result.severity_tier = SeverityTier.MCC
            elif severity_str == "CC":
                result.severity_tier = SeverityTier.CC
            else:
                result.severity_tier = SeverityTier.NON_CC
            
            # Step 5: Resolve medical DRG
            try:
                medical_result = self.medical_resolver.resolve(
                    mdc=mdc,
                    principal_dx=claim.principal_dx,
                    severity=severity_str
                )
                
                # Add medical trace steps
                for step in medical_result.decision_trace:
                    result.add_step(
                        step=f"Medical: {step['step']}",
                        decision=step['decision'],
                        reason=step['reason']
                    )
                
                result.drg = str(medical_result.final_drg).zfill(3)
                result.final_drg_description = medical_result.description
                
                result.add_step(
                    step="Final Result",
                    decision=f"Final DRG {result.drg} assigned",
                    reason=f"Medical path: Resolved from principal diagnosis {claim.principal_dx} with severity {severity_str}"
                )
                
                # Step 6: Demographic validation (AFTER DRG selection, BEFORE final output)
                if result.drg:
                    demo_result = self.demographic_validator.validate_demographics(
                        drg=result.drg,
                        gender=gender,
                        age_days=age_days,
                        age_years=age_years
                    )
                    
                    if not demo_result.is_valid:
                        # Override to DRG 999 with demographic violation reason
                        result = self.demographic_validator.override_to_ungroupable(
                            result=result,
                            reason=demo_result.reason
                        )
                        return result
                    
                    result.add_step(
                        step="Demographic Validation",
                        decision="Demographic validation passed",
                        reason="All demographic constraints satisfied"
                    )
                
                return result
                
            except ValueError as e:
                return create_ungroupable_result(
                    reason=f"Medical DRG resolution failed: {e}",
                    stage="Medical DRG Resolution"
                )
        
        result.path_type = PathType.SURGICAL

        # Step 4: Get candidate DRG set from procedure mapping
        candidate_drg_set = self.get_candidate_drg_set(
            mdc=mdc,
            or_procedures=or_result['or_procedures'],
            result=result
        )
        
        # CABG sufficiency gate: require bypass (02*) for DRG families 231-236
        if candidate_drg_set:
            has_bypass = any(proc.startswith('021') for proc in claim.procedures)  # CABG bypass root ops use 021....
            cabg_families = {231, 232, 233, 234, 235, 236}
            if not has_bypass and candidate_drg_set & cabg_families:
                candidate_drg_set = {d for d in candidate_drg_set if d not in cabg_families}
                result.add_step(
                    step="CABG Sufficiency Gate",
                    decision="Removed CABG families 231-236 (no 02* bypass procedure present)",
                    reason=f"Remaining candidates: {sorted(candidate_drg_set)}"
                )
            if not candidate_drg_set:
                result.drg = "999"
                result.add_step(
                    step="CABG Sufficiency",
                    decision="Ungroupable - no qualifying surgical DRG after bypass gate",
                    reason="Removed CABG families and no candidates remain"
                )
                return result
        
        if not candidate_drg_set:
            return create_ungroupable_result(
                reason=f"No procedure-to-DRG mappings found for MDC {mdc} and procedures {or_result['or_procedures']}",
                stage="Procedure-to-DRG Mapping"
            )

        # Skip unrelated OR routing when mappings exist or for MDC 14 pregnancy guardrail.
        # If mappings are missing, we fail closed to DRG 999 instead of routing to 981-989.
        
        # Step 5: Resolve surgical hierarchy
        hier_result = self.hierarchy_engine.resolve(
            mdc=mdc,
            or_procedures=or_result['or_procedures']
        )
        
        # Add hierarchy trace steps
        for step in hier_result.decision_trace:
            result.add_step(
                step=f"Hierarchy: {step['step']}",
                decision=step['decision'],
                reason=step['reason']
            )
        
        if hier_result.selected_drg_family is None:
            return create_ungroupable_result(
                reason=f"No hierarchy match found for MDC {mdc} with candidate DRGs {sorted(candidate_drg_set)[:10]}",
                stage="Surgical Hierarchy"
            )

        # Step 6: Determine severity (after hierarchy is resolved)
        severity_result = self.severity_engine.determine(
            principal_dx=claim.principal_dx,
            secondary_dx=claim.secondary_dx,
            poa_map=poa_map
        )

        for step in severity_result['trace']:
            result.add_step(
                step=f"Severity: {step['step']}",
                decision=step['decision'],
                reason=step['reason']
            )

        severity_str = severity_result['severity']

        if severity_str == "MCC":
            result.severity_tier = SeverityTier.MCC
        elif severity_str == "CC":
            result.severity_tier = SeverityTier.CC
        else:
            result.severity_tier = SeverityTier.NON_CC
        
        # Step 7: Resolve final DRG
        try:
            final_drg_result = self.final_drg_resolver.resolve_surgical_final_drg(
                mdc=mdc,
                selected_family_drg=hier_result.selected_drg_family,
                severity=severity_str,
                matched_pcs_codes=hier_result.matched_pcs_codes,
                hierarchy_family_label=hier_result.family_label
            )
            
            # Add final DRG trace steps
            for step in final_drg_result.decision_trace:
                result.add_step(
                    step=f"Final DRG: {step['step']}",
                    decision=step['decision'],
                    reason=step['reason']
                )
            
            result.drg = str(final_drg_result.final_drg).zfill(3)
            result.add_step(
                step="Final Result",
                decision=f"Final DRG {result.drg} assigned",
                reason=f"Resolved from family {hier_result.family_label} with severity {severity_str}"
            )
            
        except ValueError as e:
            # Fail-closed to DRG 999 on any resolution error
            ungroupable = create_ungroupable_result(
                reason=f"Final DRG resolution failed: {str(e)}",
                stage="Final DRG Resolution"
            )
            ungroupable.trace = result.trace  # preserve prior trace
            ungroupable.add_step(
                step="Final Result",
                decision="Ungroupable (DRG 999)",
                reason=f"Final DRG resolution failed: {str(e)}"
            )
            return ungroupable
        
        # Step 8: Demographic validation (AFTER DRG selection, BEFORE final output)
        return self._run_demographic_validation(
            result=result,
            gender=gender,
            age_days=age_days,
            age_years=age_years,
            discharge_disposition=discharge_disposition
        )
        return self._run_demographic_validation(
            result=result,
            gender=gender,
            age_days=age_days,
            age_years=age_years,
            discharge_disposition=discharge_disposition
        )

    def _run_demographic_validation(
        self,
        result: GroupingResult,
        gender: Optional[str],
        age_days: Optional[int],
        age_years: Optional[int],
        discharge_disposition: Optional[str]
    ) -> GroupingResult:
        """Run demographic validation and override to DRG 999 if invalid."""
        if not result.drg:
            return result

        if discharge_disposition:
            result.add_step(
                step="Discharge Disposition",
                decision="No modifier applied",
                reason=f"Discharge disposition {discharge_disposition} provided but no disposition-specific rules implemented"
            )

        demo_result = self.demographic_validator.validate_demographics(
            drg=result.drg,
            gender=gender,
            age_days=age_days,
            age_years=age_years
        )

        if not demo_result.is_valid:
            return self.demographic_validator.override_to_ungroupable(
                result=result,
                reason=demo_result.reason
            )

        result.add_step(
            step="Demographic Validation",
            decision="Demographic validation passed",
            reason="All demographic constraints satisfied"
        )
        return result

    def _check_unrelated_or(
        self,
        mdc: str,
        or_procedures: list[str],
        severity: str,
        result: GroupingResult
    ) -> Optional[str]:
        """
        Determine if OR procedures are unrelated to the principal DX MDC.
        NOTE: Disabled for safety unless explicit CMS unrelated-OR rules per procedure exist.
        Returns None to avoid non-deterministic routing; missing mappings fail closed to DRG 999.
        """
        return None

    def _select_unrelated_or_drg(self, extensive: bool, severity: str) -> str:
        """Select DRG 981-989 based on extensive flag and severity."""
        severity = severity.upper()
        if extensive:
            if severity == "MCC":
                return "981"
            if severity == "CC":
                return "982"
            return "983"
        else:
            if severity == "MCC":
                return "987"
            if severity == "CC":
                return "988"
            return "989"

