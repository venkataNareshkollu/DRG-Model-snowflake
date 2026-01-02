"""
AI suggestion layer for CMS MS-DRG grouper.
Provides Top 3 DRG candidates with acceptance scores and patient storytelling.
Rules engine remains the final authority.
"""

import os
import json
from typing import List, Set, Dict, Optional, Tuple
from pathlib import Path
import pandas as pd

from core.models import (
    Claim, GroupingResult, PathType, SeverityTier,
    AISuggestionsResult, AICandidate, CandidateValidationResult
)
from core.demographics import DemographicValidator
from config.paths import NORMALIZED_TABLES_DIR

# Try to import OpenAI, but don't fail if not available
try:
    from openai import OpenAI
    OPENAI_AVAILABLE = True
except ImportError:
    OPENAI_AVAILABLE = False


class AISuggester:
    """
    AI suggestion engine for DRG candidates.
    Provides Top 3 suggestions with acceptance scores and narratives.
    """
    
    def __init__(self, data_dir: str = str(NORMALIZED_TABLES_DIR)):
        """
        Initialize AI suggester.
        
        Args:
            data_dir: Directory containing normalized CSV files
        """
        self.data_dir = data_dir
        base_path = Path(data_dir)
        
        # Load DRG definitions
        drg_path = base_path / "drg_definitions.csv"
        if not drg_path.exists():
            raise FileNotFoundError(f"DRG definitions file not found: {drg_path}")
        self.drg_df = pd.read_csv(drg_path)
        self.drg_df['drg'] = self.drg_df['drg'].astype(int)
        self.drg_df['mdc'] = self.drg_df['mdc'].apply(
            lambda x: str(int(x)).zfill(2) if pd.notna(x) and not pd.isna(x) else ''
        )
        
        # Load procedure-to-DRG mapping
        proc_path = base_path / "procedure_to_drg_family.csv"
        if proc_path.exists():
            self.proc_to_drg_df = pd.read_csv(proc_path)
            self.proc_to_drg_df['mdc'] = self.proc_to_drg_df['mdc'].astype(str).str.zfill(2)
        else:
            self.proc_to_drg_df = None
        
        # Load medical diagnosis-to-DRG mapping
        medical_path = base_path / "medical_dx_to_drg_family.csv"
        if medical_path.exists():
            self.medical_df = pd.read_csv(medical_path)
            self.medical_df['icd10_cm_code'] = self.medical_df['icd10_cm_code'].str.upper().str.replace('.', '', regex=False).str.strip()
            self.medical_df['mdc'] = self.medical_df['mdc'].astype(str).str.zfill(2)
        else:
            self.medical_df = None
        
        # Initialize demographic validator
        self.demographic_validator = DemographicValidator(data_dir=data_dir)
        
        # OpenAI client (if available and key is set)
        self.openai_client = None
        if OPENAI_AVAILABLE:
            api_key = os.getenv("OPENAI_API_KEY")
            if api_key:
                self.openai_client = OpenAI(api_key=api_key)
    
    def get_drg_description(self, drg: int) -> str:
        """Get DRG description from definitions."""
        matches = self.drg_df[self.drg_df['drg'] == drg]
        if len(matches) > 0:
            return str(matches.iloc[0]['description'])
        return f"DRG {drg:03d}"
    
    def derive_surgical_candidate_pool(
        self,
        claim: Claim,
        result: GroupingResult,
        or_procedures: List[str],
        hierarchy_result: Optional[Dict] = None
    ) -> Set[int]:
        """
        Derive candidate DRG pool for surgical path.
        
        Args:
            claim: The claim
            result: Rules engine result
            or_procedures: List of OR procedure codes
            hierarchy_result: Optional hierarchy result with selected family
        
        Returns:
            Set of candidate DRG numbers
        """
        if not result.mdc or self.proc_to_drg_df is None:
            return set()
        
        mdc = str(result.mdc).zfill(2)
        candidate_drgs: Set[int] = set()
        
        # Step 1: Get DRGs from procedure-to-DRG mapping
        for proc in or_procedures:
            normalized_proc = proc.upper().replace(".", "").strip()
            matches = self.proc_to_drg_df[
                (self.proc_to_drg_df['pcs_code'] == normalized_proc) &
                (self.proc_to_drg_df['mdc'] == mdc)
            ]
            
            for _, row in matches.iterrows():
                drg_start = int(row['drg_start'])
                drg_end = int(row['drg_end'])
                candidate_drgs.update(range(drg_start, drg_end + 1))
        
        # Step 2: If hierarchy result provided, narrow to selected family
        if hierarchy_result and hierarchy_result.get('selected_drg_family'):
            selected_family = hierarchy_result['selected_drg_family']
            # Filter to DRGs in the selected family (typically 3 DRGs: MCC, CC, NON_CC)
            family_drgs = {selected_family, selected_family + 1, selected_family + 2}
            candidate_drgs = candidate_drgs & family_drgs
        
        # Step 3: Filter by MDC and surgical path
        mdc_drgs = set(self.drg_df[
            (self.drg_df['mdc'] == mdc) &
            (self.drg_df['medical_or_surgical'] == 'P')
        ]['drg'].tolist())
        
        candidate_drgs = candidate_drgs & mdc_drgs
        
        # Step 4: Add near-neighbors within MDC (same severity tier)
        if result.severity_tier:
            severity_str = result.severity_tier.value
            # Get all surgical DRGs in MDC with matching severity pattern
            severity_drgs = set()
            for drg in mdc_drgs:
                desc = self.get_drg_description(drg)
                if severity_str == "MCC" and "with MCC" in desc:
                    severity_drgs.add(drg)
                elif severity_str == "CC" and "with CC" in desc and "with MCC" not in desc:
                    severity_drgs.add(drg)
                elif severity_str == "NON_CC" and ("without CC/MCC" in desc or "without MCC" in desc or "without CC" in desc):
                    severity_drgs.add(drg)
            
            # Add neighbors (within ±5 DRG numbers)
            neighbors = set()
            for drg in candidate_drgs:
                for offset in range(-5, 6):
                    neighbor = drg + offset
                    if neighbor in severity_drgs:
                        neighbors.add(neighbor)
            
            candidate_drgs.update(neighbors)
        
        return candidate_drgs
    
    def derive_medical_candidate_pool(
        self,
        claim: Claim,
        result: GroupingResult
    ) -> Set[int]:
        """
        Derive candidate DRG pool for medical path.
        
        Args:
            claim: The claim
            result: Rules engine result
        
        Returns:
            Set of candidate DRG numbers
        """
        if not result.mdc:
            return set()
        
        mdc = str(result.mdc).zfill(2)
        candidate_drgs: Set[int] = set()
        
        # Step 1: Get DRGs from medical diagnosis-to-DRG mapping
        if self.medical_df is not None:
            normalized_dx = claim.principal_dx.upper().replace(".", "").strip()
            matches = self.medical_df[
                (self.medical_df['icd10_cm_code'] == normalized_dx) &
                (self.medical_df['mdc'] == mdc)
            ]
            
            for _, row in matches.iterrows():
                drg_start = int(row['drg_start'])
                drg_end = int(row['drg_end'])
                candidate_drgs.update(range(drg_start, drg_end + 1))
        
        # Step 2: Fallback to dx_to_mdc.csv if needed
        if not candidate_drgs:
            # Use Appendix B fallback - get all medical DRGs in MDC
            mdc_drgs = set(self.drg_df[
                (self.drg_df['mdc'] == mdc) &
                (self.drg_df['medical_or_surgical'] == 'M')
            ]['drg'].tolist())
            candidate_drgs = mdc_drgs
        
        # Step 3: Filter by severity tier
        if result.severity_tier:
            severity_str = result.severity_tier.value
            severity_filtered = set()
            for drg in candidate_drgs:
                desc = self.get_drg_description(drg)
                if severity_str == "MCC" and "with MCC" in desc:
                    severity_filtered.add(drg)
                elif severity_str == "CC" and "with CC" in desc and "with MCC" not in desc:
                    severity_filtered.add(drg)
                elif severity_str == "NON_CC" and ("without CC/MCC" in desc or "without MCC" in desc or "without CC" in desc):
                    severity_filtered.add(drg)
            
            candidate_drgs = severity_filtered
        
        # Step 4: Add near-neighbors within MDC (same severity tier)
        if result.severity_tier:
            severity_str = result.severity_tier.value
            all_medical_drgs = set(self.drg_df[
                (self.drg_df['mdc'] == mdc) &
                (self.drg_df['medical_or_surgical'] == 'M')
            ]['drg'].tolist())
            
            severity_drgs = set()
            for drg in all_medical_drgs:
                desc = self.get_drg_description(drg)
                if severity_str == "MCC" and "with MCC" in desc:
                    severity_drgs.add(drg)
                elif severity_str == "CC" and "with CC" in desc and "with MCC" not in desc:
                    severity_drgs.add(drg)
                elif severity_str == "NON_CC" and ("without CC/MCC" in desc or "without MCC" in desc or "without CC" in desc):
                    severity_drgs.add(drg)
            
            neighbors = set()
            for drg in candidate_drgs:
                for offset in range(-5, 6):
                    neighbor = drg + offset
                    if neighbor in severity_drgs:
                        neighbors.add(neighbor)
            
            candidate_drgs.update(neighbors)
        
        return candidate_drgs
    
    def validate_candidate(
        self,
        drg: int,
        claim: Claim,
        result: GroupingResult,
        computed_context: Dict
    ) -> CandidateValidationResult:
        """
        Validate a candidate DRG deterministically.
        
        Args:
            drg: DRG number to validate
            claim: The claim
            result: Rules engine result
            computed_context: Additional computed context (hierarchy, etc.)
        
        Returns:
            CandidateValidationResult with validation checks
        """
        checks = {
            'mdc_match': False,
            'path_match': False,
            'severity_match': False,
            'hierarchy_consistency': True,  # Default True (only checked for surgical)
            'demographic_ok': True  # Default True (checked separately)
        }
        
        # Get DRG definition
        drg_matches = self.drg_df[self.drg_df['drg'] == drg]
        if len(drg_matches) == 0:
            # DRG doesn't exist
            return CandidateValidationResult(
                mdc_match=False,
                path_match=False,
                severity_match=False,
                hierarchy_consistency=False,
                demographic_ok=False,
                passed_checks=0,
                total_checks=5,
                acceptance_score=0.0
            )
        
        drg_row = drg_matches.iloc[0]
        drg_mdc = str(drg_row['mdc']).zfill(2) if pd.notna(drg_row['mdc']) else ''
        drg_path = drg_row['medical_or_surgical']
        drg_desc = str(drg_row['description'])
        
        # Check 1: MDC match
        if result.mdc:
            checks['mdc_match'] = (drg_mdc == str(result.mdc).zfill(2))
        else:
            checks['mdc_match'] = False
        
        # Check 2: Path match
        if result.path_type == PathType.SURGICAL:
            checks['path_match'] = (drg_path == 'P')
        elif result.path_type == PathType.MEDICAL:
            checks['path_match'] = (drg_path == 'M')
        elif result.path_type == PathType.PRE_MDC:
            checks['path_match'] = True  # Pre-MDC can be either
        
        # Check 3: Severity match
        if result.severity_tier:
            severity_str = result.severity_tier.value
            if severity_str == "MCC":
                checks['severity_match'] = "with MCC" in drg_desc
            elif severity_str == "CC":
                checks['severity_match'] = ("with CC" in drg_desc and "with MCC" not in drg_desc)
            elif severity_str == "NON_CC":
                checks['severity_match'] = ("without CC/MCC" in drg_desc or "without MCC" in drg_desc or "without CC" in drg_desc)
        else:
            checks['severity_match'] = True  # No severity requirement
        
        # Check 4: Hierarchy consistency (surgical only)
        if result.path_type == PathType.SURGICAL and computed_context.get('hierarchy_result'):
            hier_result = computed_context['hierarchy_result']
            if hier_result.get('selected_drg_family'):
                selected_family = hier_result['selected_drg_family']
                # Check if DRG is in the selected family (typically ±2 from family start)
                checks['hierarchy_consistency'] = abs(drg - selected_family) <= 2
        else:
            checks['hierarchy_consistency'] = True
        
        # Check 5: Demographic validation
        demo_result = self.demographic_validator.validate_demographics(
            drg=str(drg),
            gender=computed_context.get('gender'),
            age_days=computed_context.get('age_days'),
            age_years=computed_context.get('age_years')
        )
        checks['demographic_ok'] = demo_result.is_valid
        
        # Calculate acceptance score
        passed = sum(checks.values())
        total = len(checks)
        score = passed / total if total > 0 else 0.0
        
        return CandidateValidationResult(
            mdc_match=checks['mdc_match'],
            path_match=checks['path_match'],
            severity_match=checks['severity_match'],
            hierarchy_consistency=checks['hierarchy_consistency'],
            demographic_ok=checks['demographic_ok'],
            passed_checks=passed,
            total_checks=total,
            acceptance_score=score
        )
    
    def _generate_ai_explanation(
        self,
        drg: int,
        claim: Claim,
        result: GroupingResult,
        validation: CandidateValidationResult
    ) -> Tuple[str, str]:
        """
        Generate AI explanation and patient story using OpenAI.
        
        Args:
            drg: DRG number
            claim: The claim
            result: Rules engine result
            validation: Validation result
        
        Returns:
            (explanation, patient_story) tuple
        """
        if not self.openai_client:
            # Fallback to rules-based explanation
            return self._generate_rules_explanation(drg, claim, result, validation), ""
        
        try:
            drg_desc = self.get_drg_description(drg)
            
            # Build prompt (no PHI)
            prompt = f"""You are a medical coding assistant helping explain DRG assignment.

DRG {drg:03d}: {drg_desc}

Claim context:
- Principal diagnosis: {claim.principal_dx}
- Secondary diagnoses: {', '.join(claim.secondary_dx[:5]) if claim.secondary_dx else 'None'}
- Procedures: {', '.join(claim.procedures[:5]) if claim.procedures else 'None'}
- MDC: {result.mdc}
- Path: {result.path_type.value}
- Severity: {result.severity_tier.value if result.severity_tier else 'N/A'}

Validation checks:
- MDC match: {validation.mdc_match}
- Path match: {validation.path_match}
- Severity match: {validation.severity_match}
- Acceptance score: {validation.acceptance_score:.2f}

Provide:
1. A short explanation (1-2 sentences) of why this DRG is a candidate, citing specific codes.
2. A brief patient story (2-3 sentences, NO PHI - no names, DOB, exact dates, MRN) describing a typical patient scenario.

Format as JSON:
{{
  "explanation": "...",
  "patient_story": "..."
}}

CRITICAL: Do NOT hallucinate. Only cite codes and facts provided. Do NOT include any PHI."""
            
            response = self.openai_client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a medical coding assistant. Provide accurate, factual explanations without PHI."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.3,
                max_tokens=300
            )
            
            content = response.choices[0].message.content
            # Try to parse JSON
            try:
                parsed = json.loads(content)
                explanation = parsed.get('explanation', '')
                patient_story = parsed.get('patient_story', '')
                return explanation, patient_story
            except json.JSONDecodeError:
                # Fallback if JSON parsing fails
                return content[:200], ""
        
        except Exception as e:
            # Fallback to rules-based
            return self._generate_rules_explanation(drg, claim, result, validation), ""
    
    def _generate_rules_explanation(
        self,
        drg: int,
        claim: Claim,
        result: GroupingResult,
        validation: CandidateValidationResult
    ) -> str:
        """Generate rules-based explanation (no AI)."""
        drg_desc = self.get_drg_description(drg)
        parts = [f"DRG {drg:03d}: {drg_desc}"]
        
        if validation.mdc_match:
            parts.append(f"Matches MDC {result.mdc}")
        if validation.path_match:
            parts.append(f"Matches {result.path_type.value} path")
        if validation.severity_match and result.severity_tier:
            parts.append(f"Matches {result.severity_tier.value} severity")
        
        if claim.principal_dx:
            parts.append(f"Principal DX: {claim.principal_dx}")
        if claim.procedures:
            parts.append(f"Procedures: {', '.join(claim.procedures[:3])}")
        
        return ". ".join(parts) + "."
    
    def suggest_top3(
        self,
        claim: Claim,
        rules_engine_result: GroupingResult,
        computed_context: Optional[Dict] = None
    ) -> AISuggestionsResult:
        """
        Suggest Top 3 DRG candidates with acceptance scores.
        
        Args:
            claim: The claim
            rules_engine_result: Result from rules engine
            computed_context: Additional context (hierarchy_result, gender, age, etc.)
        
        Returns:
            AISuggestionsResult with top 3 candidates
        """
        if computed_context is None:
            computed_context = {}
        
        # Skip if rules engine failed
        if rules_engine_result.drg == "999" or not rules_engine_result.mdc:
            return AISuggestionsResult(
                candidates=[],
                candidate_pool_size=0,
                used_ai=False
            )
        
        # Derive candidate pool based on path
        if rules_engine_result.path_type == PathType.SURGICAL:
            candidate_pool = self.derive_surgical_candidate_pool(
                claim=claim,
                result=rules_engine_result,
                or_procedures=computed_context.get('or_procedures', []),
                hierarchy_result=computed_context.get('hierarchy_result')
            )
        elif rules_engine_result.path_type == PathType.MEDICAL:
            candidate_pool = self.derive_medical_candidate_pool(
                claim=claim,
                result=rules_engine_result
            )
        else:
            # Pre-MDC: limited candidates
            if rules_engine_result.drg:
                candidate_pool = {int(rules_engine_result.drg)}
            else:
                candidate_pool = set()
        
        if not candidate_pool:
            return AISuggestionsResult(
                candidates=[],
                candidate_pool_size=0,
                used_ai=False
            )
        
        # Validate all candidates and compute acceptance scores
        candidates_with_scores = []
        for drg in candidate_pool:
            validation = self.validate_candidate(
                drg=drg,
                claim=claim,
                result=rules_engine_result,
                computed_context=computed_context
            )
            
            candidates_with_scores.append((drg, validation))
        
        # Sort by acceptance score (descending)
        candidates_with_scores.sort(key=lambda x: x[1].acceptance_score, reverse=True)
        
        # Take top 3
        top3 = candidates_with_scores[:3]
        
        # Generate AI explanations (if available)
        used_ai = False
        ai_error = None
        
        candidates = []
        for drg, validation in top3:
            drg_desc = self.get_drg_description(drg)
            
            # Try AI explanation
            explanation, patient_story = self._generate_ai_explanation(
                drg=drg,
                claim=claim,
                result=rules_engine_result,
                validation=validation
            )
            
            if patient_story:  # If we got a patient story, AI was used
                used_ai = True
            
            # Build evidence
            evidence = {
                "mdc_match": validation.mdc_match,
                "path_match": validation.path_match,
                "severity_match": validation.severity_match,
                "hierarchy_consistency": validation.hierarchy_consistency,
                "demographic_ok": validation.demographic_ok,
                "principal_dx": claim.principal_dx,
                "secondary_dx_count": len(claim.secondary_dx),
                "procedure_count": len(claim.procedures)
            }
            
            candidates.append(AICandidate(
                drg=drg,
                label=drg_desc,
                acceptance_score=validation.acceptance_score,
                explanation=explanation,
                evidence=evidence,
                patient_story=patient_story
            ))
        
        return AISuggestionsResult(
            candidates=candidates,
            candidate_pool_size=len(candidate_pool),
            used_ai=used_ai,
            ai_error=ai_error
        )

