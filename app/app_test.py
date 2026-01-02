"""
Streamlit UI for CMS MS-DRG Grouper - Professional Clinical Dashboard.
Clean, CMS-appropriate layout optimized for clinical and executive users.
"""

import streamlit as st
import pandas as pd
import pathlib
import sys
import re
import time
from typing import List, Dict, Optional

# Ensure project root on sys.path for core imports
ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.paths import NORMALIZED_TABLES_DIR, ensure_required_files
DATA_DIR = NORMALIZED_TABLES_DIR

from core.or_logic import ORProcedureEngine
from core.severity import SeverityGrouper
from core.severity_engine import SeverityEngine
from core.models import CCExclusion, Claim
from core.engine import MSDRGGrouper
from ai_suggester import AISuggester


# MDC Name Mapping (CMS Standard)
MDC_NAMES = {
    "00": "Pre-MDC",
    "01": "Diseases and Disorders of the Nervous System",
    "02": "Diseases and Disorders of the Eye",
    "03": "Diseases and Disorders of the Ear, Nose, Mouth and Throat",
    "04": "Diseases and Disorders of the Respiratory System",
    "05": "Diseases and Disorders of the Circulatory System",
    "06": "Diseases and Disorders of the Digestive System",
    "07": "Diseases and Disorders of the Hepatobiliary System and Pancreas",
    "08": "Diseases and Disorders of the Musculoskeletal System and Connective Tissue",
    "09": "Diseases and Disorders of the Skin, Subcutaneous Tissue and Breast",
    "10": "Endocrine, Nutritional and Metabolic Diseases and Disorders",
    "11": "Diseases and Disorders of the Kidney and Urinary Tract",
    "12": "Diseases and Disorders of the Male Reproductive System",
    "13": "Diseases and Disorders of the Female Reproductive System",
    "14": "Pregnancy, Childbirth and the Puerperium",
    "15": "Newborns and Other Neonates with Conditions Originating in Perinatal Period",
    "16": "Diseases and Disorders of Blood and Blood Forming Organs and Immunological Disorders",
    "17": "Myeloproliferative Diseases and Disorders, and Poorly Differentiated Neoplasms",
    "18": "Infectious and Parasitic Diseases (Systemic or Unspecified Sites)",
    "19": "Mental Diseases and Disorders",
    "20": "Alcohol/Drug Use and Alcohol/Drug Induced Organic Mental Disorders",
    "21": "Injuries, Poisonings and Toxic Effects of Drugs",
    "22": "Burns",
    "23": "Factors Influencing Health Status and Other Contacts with Health Services",
    "24": "Multiple Significant Trauma",
    "25": "Human Immunodeficiency Virus Infections"
}


def normalize_code(code: str) -> str:
    """Normalize code: uppercase, remove dots."""
    return code.upper().replace(".", "").strip()


def parse_code_list(code_string: str) -> List[str]:
    """Parse code list from text input."""
    if not code_string or not code_string.strip():
        return []
    
    raw_codes = re.split(r'[,;\n\r\t\s]+', code_string)
    codes = []
    seen = set()
    for raw_code in raw_codes:
        normalized = normalize_code(raw_code)
        if normalized and normalized not in seen:
            codes.append(normalized)
            seen.add(normalized)
    
    return codes


def get_drg_description(drg: str, drg_df: pd.DataFrame) -> str:
    """Get DRG description from definitions."""
    if not drg or drg == "999":
        return "Ungroupable"
    
    try:
        drg_int = int(drg)
        # Be defensive: accept either int or string column names
        if 'drg' in drg_df.columns:
            matches = drg_df[drg_df['drg'] == drg_int]
        elif 'DRG' in drg_df.columns:
            matches = drg_df[drg_df['DRG'] == drg_int]
        else:
            matches = pd.DataFrame()
        if len(matches) > 0:
            desc_col = 'description' if 'description' in matches.columns else ('Description' if 'Description' in matches.columns else None)
            return str(matches.iloc[0][desc_col]) if desc_col else f"DRG {drg}"
    except (ValueError, TypeError, KeyError):
        pass
    
    return f"DRG {drg}"


def get_mdc_name(mdc: str) -> str:
    """Get MDC name from number."""
    mdc_normalized = str(mdc).zfill(2) if mdc else "00"
    return MDC_NAMES.get(mdc_normalized, f"MDC {mdc_normalized}")


def generate_clinical_summary(
    claim: Claim,
    result,
    or_result: Dict,
    severity_result: Dict
) -> str:
    """Generate plain-English clinical summary from rule outputs."""
    parts = []
    
    # Principal diagnosis
    parts.append(f"Principal diagnosis {claim.principal_dx}")
    
    # MDC
    if result.mdc:
        mdc_name = get_mdc_name(result.mdc)
        parts.append(f"maps to {mdc_name} (MDC {result.mdc})")
    
    # Path determination
    if result.path_type.value == "SURGICAL":
        if or_result.get('or_procedures'):
            proc_count = len(or_result['or_procedures'])
            parts.append(f"with {proc_count} qualifying surgical procedure(s)")
        parts.append("classifying this as a surgical case")
    elif result.path_type.value == "MEDICAL":
        parts.append("with no qualifying surgical procedures, following the medical grouping path")
    elif result.path_type.value == "PRE_MDC":
        parts.append("qualifies for Pre-MDC assignment, bypassing standard MDC grouping")
    
    # Severity
    if result.severity_tier:
        severity = result.severity_tier.value
        if severity == "MCC":
            parts.append("with major complications or comorbidities (MCC) present")
        elif severity == "CC":
            parts.append("with complications or comorbidities (CC) present")
        else:
            parts.append("with no significant complications or comorbidities")
    
    # Final DRG
    if result.drg and result.drg != "999":
        drg_desc = get_drg_description(result.drg, st.session_state.get('drg_df'))
        parts.append(f"resulting in assignment to DRG {result.drg}: {drg_desc}")
    elif result.drg == "999":
        parts.append("could not be grouped due to validation failures")
    else:
        parts.append("could not be assigned a final DRG")
    
    return ". ".join(parts) + "."


def analyze_severity_by_diagnosis(
    secondary_dx: List[str],
    severity_result: Dict,
    severity_engine: SeverityEngine
) -> pd.DataFrame:
    """Analyze which secondary diagnoses contribute to MCC/CC/Non-CC."""
    if not secondary_dx:
        return pd.DataFrame(columns=['Diagnosis', 'Severity', 'Category'])
    
    # Load MCC and CC lists
    mcc_path = pathlib.Path("normalized_tables/mcc_list.csv")
    cc_path = pathlib.Path("normalized_tables/cc_list.csv")
    
    mcc_codes = set()
    cc_codes = set()
    
    if mcc_path.exists():
        mcc_df = pd.read_csv(mcc_path)
        if 'icd10_cm_code' in mcc_df.columns:
            mcc_codes = set(mcc_df['icd10_cm_code'].str.upper().str.replace('.', '', regex=False).str.strip())
    
    if cc_path.exists():
        cc_df = pd.read_csv(cc_path)
        if 'icd10_cm_code' in cc_df.columns:
            cc_codes = set(cc_df['icd10_cm_code'].str.upper().str.replace('.', '', regex=False).str.strip())
    
    # Categorize each secondary diagnosis
    severity_data = []
    for dx in secondary_dx:
        normalized_dx = normalize_code(dx)
        if normalized_dx in mcc_codes:
            severity_data.append({'Diagnosis': dx, 'Severity': 'MCC', 'Category': 'Major Complication/Comorbidity'})
        elif normalized_dx in cc_codes:
            severity_data.append({'Diagnosis': dx, 'Severity': 'CC', 'Category': 'Complication/Comorbidity'})
        else:
            severity_data.append({'Diagnosis': dx, 'Severity': 'Non-CC', 'Category': 'No CC/MCC'})
    
    return pd.DataFrame(severity_data)


def extract_hierarchy_family(trace) -> Optional[str]:
    """Extract selected surgical DRG family from grouping trace, if present."""
    for step in trace or []:
        if 'Hierarchy' in getattr(step, 'step', '') and 'Selected DRG family' in getattr(step, 'decision', ''):
            match = re.search(r'Selected DRG family ([\\d-]+)', step.decision)
            if match:
                return match.group(1)
    return None


def build_flow_steps(
    claim: Claim,
    grouping_result,
    or_result: Dict,
    severity_result: Dict
) -> List[Dict]:
    """Create structured flow steps for interactive leadership view."""
    steps: List[Dict] = []
    
    sec_count = len(claim.secondary_dx or [])
    proc_count = len(claim.procedures or [])
    path_type = grouping_result.path_type.value if grouping_result.path_type else None
    severity = grouping_result.severity_tier.value if grouping_result.severity_tier else severity_result.get('severity')
    drg = grouping_result.drg
    mdc_name = get_mdc_name(grouping_result.mdc) if grouping_result.mdc else "Unknown"
    hierarchy_family = extract_hierarchy_family(getattr(grouping_result, 'trace', []))
    
    blocked_reason = None
    if drg == "999":
        for step in getattr(grouping_result, 'trace', []):
            if '999' in getattr(step, 'decision', '') or '999' in getattr(step, 'reason', ''):
                blocked_reason = step.reason or step.decision
                break
        if not blocked_reason:
            blocked_reason = "Rule engine returned DRG 999 (ungroupable). See trace for details."
    
    def add_step(title: str, status: str, what: str, why: str, source: str):
        steps.append({
            "title": title,
            "status": status,
            "what": what,
            "why": why,
            "source": source
        })
    
    add_step(
        "Input captured",
        "ok",
        f"Principal DX {claim.principal_dx}; {sec_count} secondary DX; {proc_count} procedure(s).",
        "These fields drive CMS grouping decisions end-to-end.",
        "User input"
    )
    
    add_step(
        "Validate codes",
        "ok",
        "ICD-10 formats normalized (dots removed, uppercase) and duplicates dropped.",
        "Clean codes prevent false routing and mirror CMS ingestion requirements.",
        "validators.py"
    )
    
    if path_type == "PRE_MDC":
        add_step(
            "Pre-MDC check",
            "ok",
            "Matched a Pre-MDC rule (e.g., transplant/ECMO), DRG assigned before MDC.",
            "CMS routes life-critical cases ahead of standard MDC logic.",
            "pre_mdc_rules.csv"
        )
    else:
        add_step(
            "Pre-MDC check",
            "skip",
            "No Pre-MDC triggers found; continued to standard MDC assignment.",
            "Only specific transplant/ECMO/vent/trach scenarios bypass MDC.",
            "pre_mdc_rules.csv"
        )
    
    if grouping_result.mdc:
        add_step(
            "MDC assignment",
            "ok",
            f"MDC {grouping_result.mdc}: {mdc_name}",
            "MDC sets the clinical bucket used to select candidate DRG families.",
            "dx_to_mdc.csv"
        )
    else:
        add_step(
            "MDC assignment",
            "block",
            "Principal DX did not map to any MDC.",
            "Without MDC, CMS cannot select surgical or medical DRG families.",
            "dx_to_mdc.csv"
        )
    
    if path_type == "SURGICAL":
        or_count = len(or_result.get('or_procedures', []))
        add_step(
            "OR vs Medical",
            "ok",
            f"Surgical path chosen; {or_count} OR procedure(s) qualified.",
            "OR flag drives surgical grouping and hierarchy evaluation.",
            "or_procedure_codes.csv"
        )
        add_step(
            "Surgical mapping & hierarchy",
            "ok" if hierarchy_family else "info",
            f"Mapped procedures to DRG family {hierarchy_family or '—'} via CMS hierarchy.",
            "Hierarchy picks the highest-priority surgical family inside the MDC.",
            "procedure_to_drg_family.csv + surgical_hierarchy.csv"
        )
    elif path_type == "MEDICAL":
        add_step(
            "OR vs Medical",
            "ok",
            "No qualifying OR procedures; medical path selected.",
            "Medical path relies on principal DX within the MDC.",
            "or_procedure_codes.csv"
        )
        add_step(
            "Medical resolver",
            "ok",
            "Resolved DRG family from principal DX within the MDC medical tables.",
            "Medical mappings choose the DRG family when no surgery is present.",
            "medical_dx_to_drg_family.csv"
        )
    elif path_type == "PRE_MDC":
        add_step(
            "OR vs Medical",
            "skip",
            "Skipped; Pre-MDC already determined the path.",
            "Pre-MDC outcome makes OR/Medical routing unnecessary.",
            "pre_mdc_rules.csv"
        )
    else:
        add_step(
            "OR vs Medical",
            "block",
            "Path could not be determined.",
            "CMS requires surgical vs medical path to continue.",
            "or_procedure_codes.csv"
        )
    
    if severity:
        add_step(
            "Severity (CC/MCC)",
            "ok",
            f"Severity tier: {severity}.",
            "CC/MCC status determines which DRG within the family is chosen.",
            "mcc_list.csv + cc_list.csv + cc_exclusion.csv"
        )
    else:
        add_step(
            "Severity (CC/MCC)",
            "info",
            "No CC/MCC contributors identified.",
            "If no CC/MCC, NON_CC severity is used for DRG selection.",
            "mcc_list.csv + cc_list.csv"
        )
    
    if drg and drg != "999":
        add_step(
            "Final DRG + demographics",
            "ok",
            f"Assigned DRG {drg}; demographics check passed.",
            "Finalizes CMS-compliant DRG after age/sex validation.",
            "drg_definitions.csv + demographics.py"
        )
    else:
        add_step(
            "Final DRG + demographics",
            "block",
            blocked_reason or "DRG could not be assigned.",
            "Ungroupable cases (999) signal missing/invalid CMS data or demographic conflicts.",
            "drg_definitions.csv + demographics.py"
        )
    
    return steps


def render_grouping_results(
    claim: Claim,
    grouping_result,
    or_result: Dict,
    severity_result: Dict,
    procedures_list: List[str],
    enable_ai: bool,
    ai_suggester: Optional[AISuggester]
):
    """Render the full results/dashboard so interactions persist across reruns."""
    # ========== DASHBOARD METRICS SECTION ==========
    st.header("Grouping Summary")
    
    # HIGHLIGHTED DRG SECTION
    final_drg = grouping_result.drg if grouping_result.drg else "N/A"
    drg_desc = get_drg_description(
        grouping_result.drg,
        st.session_state.drg_df
    )
    
    # Create prominent DRG display box
    if final_drg != "N/A" and final_drg != "999":
        drg_bg = "linear-gradient(135deg, #667eea 0%, #764ba2 100%)"
    elif final_drg == "999":
        drg_bg = "linear-gradient(135deg, #f093fb 0%, #f5576c 100%)"
    else:
        drg_bg = "linear-gradient(135deg, #868f96 0%, #596164 100%)"
    
    st.markdown(f"""
    <div style="background: {drg_bg}; padding: 30px; border-radius: 15px; margin-bottom: 25px; box-shadow: 0 10px 30px rgba(0,0,0,0.2);">
        <div style="text-align: center; color: white;">
            <div style="font-size: 14px; font-weight: 600; text-transform: uppercase; letter-spacing: 2px; margin-bottom: 10px; opacity: 0.9;">Final DRG Assignment</div>
            <div style="font-size: 72px; font-weight: bold; margin: 15px 0; text-shadow: 2px 2px 4px rgba(0,0,0,0.3);">{final_drg}</div>
            <div style="font-size: 18px; font-weight: 500; margin-top: 15px; opacity: 0.95; line-height: 1.4; padding: 0 20px;">{drg_desc}</div>
        </div>
    </div>
    """, unsafe_allow_html=True)
    
    # DRG Description in readable format
    if final_drg != "N/A" and final_drg != "999":
        st.markdown("### 📋 DRG Description")
        st.info(f"**{drg_desc}**")
    
    st.markdown("---")
    
    # Other metrics row - Professional layout
    metric_cols = st.columns(4)
    
    with metric_cols[0]:
        mdc_display = f"{grouping_result.mdc}" if grouping_result.mdc else "N/A"
        mdc_name = get_mdc_name(grouping_result.mdc) if grouping_result.mdc else "N/A"
        st.metric("MDC", mdc_display)
        # Add MDC explanation
        if grouping_result.mdc:
            st.caption(f"**{mdc_name}**")
            st.caption("MDC = Major Diagnostic Category. Groups clinically related conditions for DRG assignment.")
    
    with metric_cols[1]:
        path_display = grouping_result.path_type.value if grouping_result.path_type else "N/A"
        path_icon = "🔪" if path_display == "SURGICAL" else "💊" if path_display == "MEDICAL" else "⚡"
        st.metric("Path", f"{path_icon} {path_display}")
    
    with metric_cols[2]:
        severity_display = grouping_result.severity_tier.value if grouping_result.severity_tier else "N/A"
        severity_icon = "🔴" if severity_display == "MCC" else "🟡" if severity_display == "CC" else "⚪"
        st.metric("Severity", f"{severity_icon} {severity_display}")
    
    with metric_cols[3]:
        # Calculate acceptance score if we have AI suggestions
        acceptance_score = "N/A"
        if enable_ai and ai_suggester and grouping_result.drg and grouping_result.drg != "999":
            computed_context = {
                'or_procedures': or_result.get('or_procedures', []),
                'hierarchy_result': None
            }
            # Extract hierarchy info
            for step in grouping_result.trace:
                if 'Hierarchy' in step.step and 'Match Found' in step.decision:
                    match = re.search(r'Selected DRG family ([\\d-]+)', step.decision)
                    if match:
                        drg_str = match.group(1)
                        if '-' in drg_str:
                            start_drg = int(drg_str.split('-')[0].strip())
                        else:
                            start_drg = int(drg_str)
                        computed_context['hierarchy_result'] = {'selected_drg_family': start_drg}
                        break
            
            try:
                ai_result = ai_suggester.suggest_top3(
                    claim=claim,
                    rules_engine_result=grouping_result,
                    computed_context=computed_context
                )
                if ai_result.candidates:
                    for candidate in ai_result.candidates:
                        if str(candidate.drg) == grouping_result.drg:
                            acceptance_score = f"{candidate.acceptance_score:.2f}"
                            break
            except:
                pass
        
        st.metric("Acceptance Score", acceptance_score)
    
    # MDC Detailed Information Section
    if grouping_result.mdc:
        st.markdown("---")
        st.markdown("### 📊 MDC Information")
        mdc_name_full = get_mdc_name(grouping_result.mdc)
        mdc_info_cols = st.columns([1, 2])
        
        with mdc_info_cols[0]:
            st.markdown(f"""
            <div style="background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); padding: 20px; border-radius: 10px; text-align: center; color: white;">
                <div style="font-size: 36px; font-weight: bold;">MDC</div>
                <div style="font-size: 48px; font-weight: bold; margin: 10px 0;">{grouping_result.mdc}</div>
            </div>
            """, unsafe_allow_html=True)
        
        with mdc_info_cols[1]:
            st.markdown(f"""
            **{mdc_name_full}**
            
            **What is MDC (1-line):** A Major Diagnostic Category groups related conditions so DRGs stay clinical and consistent.
            
            **Why it matters (short):**
            - Principal diagnosis → 1 MDC via CMS table.
            - DRG candidates are chosen inside that MDC only.
            - Keeps surgical/medical and severity choices clinically scoped.
            
            **Source:** dx_to_mdc.csv (CMS Appendix B)
            """)
    
    st.markdown("---")
    
    # Clinical Summary
    st.subheader("Clinical Summary")
    summary = generate_clinical_summary(
        claim=claim,
        result=grouping_result,
        or_result=or_result,
        severity_result=severity_result
    )
    st.info(summary)
    
    st.markdown("---")

    # Compact visual algorithm steps
    st.subheader("Algorithm Steps (visual)")
    steps_vis = []
    def badge(label, status, detail=""):
        color = {"ok": "#28a745", "info": "#17a2b8", "warn": "#ffc107", "fail": "#dc3545", "skip": "#6c757d"}.get(status, "#6c757d")
        return f"<div style='display:flex;flex-direction:column;align-items:center;gap:4px; padding:10px 12px; border-radius:10px; background:#fff; border:1px solid #e6e9f2; box-shadow:0 6px 16px rgba(31,42,68,0.05); min-width:150px; text-align:center;'><span style='font-weight:700;color:#1f2a44'>{label}</span><span style='padding:4px 10px; border-radius:999px; background:{color}; color:#fff; font-size:12px; font-weight:700;'>{status.upper()}</span><span style='color:#5f6a86; font-size:12px;'>{detail}</span></div>"
    # Pre-MDC
    if grouping_result.path_type and grouping_result.path_type.value == "PRE_MDC":
        steps_vis.append(badge("Pre-MDC", "ok", "Pre-MDC matched"))
    else:
        steps_vis.append(badge("Pre-MDC", "skip", "No Pre-MDC trigger"))
    # MDC
    steps_vis.append(badge("MDC", "ok" if grouping_result.mdc else "fail", f"MDC {grouping_result.mdc or '—'}"))
    # Path
    if grouping_result.path_type:
        steps_vis.append(badge("Path", "ok", grouping_result.path_type.value.title()))
    else:
        steps_vis.append(badge("Path", "fail", "Undetermined"))
    # Hierarchy
    if grouping_result.path_type and grouping_result.path_type.value == "SURGICAL":
        hier_status = "ok"
        hier_detail = "Hierarchy applied"
    elif grouping_result.path_type and grouping_result.path_type.value == "MEDICAL":
        hier_status = "skip"
        hier_detail = "Not surgical"
    else:
        hier_status = "skip"
        hier_detail = "—"
    steps_vis.append(badge("Hierarchy", hier_status, hier_detail))
    # Severity
    if grouping_result.severity_tier:
        steps_vis.append(badge("Severity", "ok", grouping_result.severity_tier.value))
    else:
        steps_vis.append(badge("Severity", "info", "Not resolved"))
    # Final DRG
    if grouping_result.drg and grouping_result.drg != "999":
        steps_vis.append(badge("Final DRG", "ok", grouping_result.drg))
    else:
        steps_vis.append(badge("Final DRG", "fail", grouping_result.drg or "—"))
    cols_vis = st.columns(len(steps_vis))
    for col, html in zip(cols_vis, steps_vis):
        with col:
            st.markdown(html, unsafe_allow_html=True)

    # Clickable step navigator (single-step details with next/prev)
    step_details = [
        ("Pre-MDC", "Matched a Pre-MDC rule" if grouping_result.path_type and grouping_result.path_type.value == "PRE_MDC" else "No Pre-MDC trigger"),
        ("MDC", f"MDC {grouping_result.mdc or '—'}"),
        ("Path", grouping_result.path_type.value if grouping_result.path_type else "Undetermined"),
        ("Hierarchy", "Hierarchy applied" if grouping_result.path_type and grouping_result.path_type.value == "SURGICAL" else "Not surgical"),
        ("Severity", grouping_result.severity_tier.value if grouping_result.severity_tier else "Not resolved"),
        ("Final DRG", grouping_result.drg or "—")
    ]
    st.markdown("### Step Navigator")
    step_names = [s[0] for s in step_details]
    current_step = st.session_state.get("algo_current_step", step_names[0])
    idx = step_names.index(current_step)
    nav_cols = st.columns(3)
    with nav_cols[0]:
        if st.button("Previous", disabled=idx == 0):
            st.session_state["algo_current_step"] = step_names[idx - 1]
            st.rerun()
    with nav_cols[1]:
        st.write(f"**Current:** {current_step}")
    with nav_cols[2]:
        if st.button("Next", disabled=idx == len(step_names) - 1):
            st.session_state["algo_current_step"] = step_names[idx + 1]
            st.rerun()
    current_detail = dict(step_details)[current_step]
    st.info(f"{current_step}: {current_detail}")
    if grouping_result.mdc:
        st.caption(f"MDC {grouping_result.mdc}: {get_mdc_name(grouping_result.mdc)}")
    # Add contextual detail for the current step
    context_lines = []
    if current_step == "Pre-MDC":
        if grouping_result.path_type and grouping_result.path_type.value == "PRE_MDC":
            context_lines.append("Pre-MDC rule matched; DRG set from pre-MDC tables.")
        else:
            context_lines.append("No Pre-MDC trigger found for the provided DX/PCS (most cases proceed to MDC).")
    elif current_step == "MDC":
        if grouping_result.mdc:
            context_lines.append(f"MDC {grouping_result.mdc}: {get_mdc_name(grouping_result.mdc)} — assigned from principal diagnosis.")
            context_lines.append("MDC is the clinical bucket; all downstream DRG choices stay within this MDC.")
        else:
            context_lines.append("MDC not assigned (principal DX not found in dx_to_mdc). Claim would fail-closed.")
    elif current_step == "Path":
        if grouping_result.path_type:
            context_lines.append(f"Path determined as {grouping_result.path_type.value.title()} based on OR procedure presence.")
        else:
            context_lines.append("Path not determined; check DX/PCS inputs.")
        if or_result:
            context_lines.append(f"OR check: {len(or_result.get('or_procedures', []))} OR procedure(s); {len(or_result.get('non_or_procedures', []))} non-OR.")
    elif current_step == "Hierarchy":
        if grouping_result.path_type and grouping_result.path_type.value == "SURGICAL":
            found = any("Hierarchy" in t.step and "Match Found" in t.decision for t in grouping_result.trace)
            context_lines.append("Hierarchy applied to prioritize surgical DRG family." if found else "No hierarchy match found for surgical path (would fall to 999).")
        else:
            context_lines.append("Hierarchy skipped (medical path).")
    elif current_step == "Severity":
        if grouping_result.severity_tier:
            context_lines.append(f"Severity tier: {grouping_result.severity_tier.value} (CC/MCC impact).")
        else:
            context_lines.append("Severity not resolved (no CC/MCC impact).")
    elif current_step == "Final DRG":
        if grouping_result.drg:
            context_lines.append(f"Final DRG: {grouping_result.drg}.")
            if grouping_result.path_type:
                context_lines.append(f"Path: {grouping_result.path_type.value.title()} | Severity: {grouping_result.severity_tier.value if grouping_result.severity_tier else 'None'}")
            context_lines.append("Result reflects CMS tables; if DRG=999, data/logic failed closed instead of guessing.")
        else:
            context_lines.append("Final DRG not assigned.")
    if context_lines:
        st.write(" • " + "\n • ".join(context_lines))
    
    # Rule Flow Visualization (existing concise flow)
    st.subheader("Grouping Flow")
    
    flow_steps_simple = []
    flow_steps_simple.append(("1", "Diagnosis", f"{claim.principal_dx}"))
    
    if grouping_result.mdc:
        mdc_name = get_mdc_name(grouping_result.mdc)
        flow_steps_simple.append(("2", "MDC", f"{grouping_result.mdc}: {mdc_name[:25]}..."))
    
    if procedures_list:
        or_status = "Surgical" if or_result.get('is_surgical') else "Medical"
        or_count = len(or_result.get('or_procedures', []))
        flow_steps_simple.append(("3", "OR Check", f"{or_status} ({or_count} procedures)"))
    else:
        flow_steps_simple.append(("3", "OR Check", "Medical (no procedures)"))
    
    if grouping_result.path_type and grouping_result.path_type.value == "SURGICAL":
        hierarchy_found = False
        for step in grouping_result.trace:
            if 'Hierarchy' in step.step and 'Match Found' in step.decision:
                match = re.search(r'Selected DRG family ([\\d-]+)', step.decision)
                if match:
                    flow_steps_simple.append(("4", "Hierarchy", f"Family {match.group(1)}"))
                    hierarchy_found = True
                    break
        if not hierarchy_found:
            flow_steps_simple.append(("4", "Hierarchy", "No match"))
    
    if grouping_result.severity_tier:
        severity = grouping_result.severity_tier.value
        flow_steps_simple.append(("5", "Severity", severity))
    
    if grouping_result.drg:
        flow_steps_simple.append(("6", "Final DRG", f"{grouping_result.drg}"))
    
    flow_cols = st.columns(len(flow_steps_simple))
    for idx, (num, label, value) in enumerate(flow_steps_simple):
        with flow_cols[idx]:
            st.markdown(f"""
            <div style="text-align: center; padding: 15px; border: 2px solid #e0e0e0; border-radius: 8px; background: linear-gradient(135deg, #f5f7fa 0%, #c3cfe2 100%); margin-bottom: 10px;">
                <div style="font-size: 18px; font-weight: bold; color: #2c3e50; margin-bottom: 5px;">{num}</div>
                <div style="font-weight: 600; color: #34495e; margin-bottom: 8px;">{label}</div>
                <div style="font-size: 11px; color: #7f8c8d; word-wrap: break-word;">{value}</div>
            </div>
            """, unsafe_allow_html=True)
            
            if idx < len(flow_steps_simple) - 1:
                st.markdown("<div style='text-align: center; font-size: 20px; color: #95a5a6;'>→</div>", unsafe_allow_html=True)
    
    st.markdown("---")
    
    # Severity Visualization
    if claim.secondary_dx:
        st.subheader("Secondary Diagnosis Severity Analysis")
        
        severity_df = analyze_severity_by_diagnosis(
            claim.secondary_dx,
            severity_result,
            None  # severity_engine not used inside analyze_severity_by_diagnosis
        )
        
        if not severity_df.empty:
            severity_counts = severity_df['Severity'].value_counts()
            chart_data = pd.DataFrame({
                'Severity': severity_counts.index,
                'Count': severity_counts.values
            })
            
            color_map = {
                'MCC': '#dc3545',
                'CC': '#ffc107',
                'Non-CC': '#6c757d'
            }
            
            st.bar_chart(
                chart_data.set_index('Severity'),
                color=[color_map.get(s, '#6c757d') for s in chart_data['Severity']]
            )
            
            with st.expander("View Detailed Severity Breakdown", expanded=False):
                st.dataframe(severity_df, use_container_width=True, hide_index=True)
        else:
            st.info("No secondary diagnoses to analyze")
    
    st.markdown("---")
    
    # AI Suggestions Section (Non-Authoritative, Collapsible)
    if enable_ai and ai_suggester and grouping_result.drg and grouping_result.drg != "999":
        with st.expander("**Non-Authoritative: AI Candidate Suggestions**", expanded=False):
            st.caption("These suggestions are for reference only. The rules engine result above is authoritative.")
            
            try:
                computed_context = {
                    'or_procedures': or_result.get('or_procedures', []),
                    'hierarchy_result': None
                }
                
                for step in grouping_result.trace:
                    if 'Hierarchy' in step.step and 'Match Found' in step.decision:
                        match = re.search(r'Selected DRG family ([\\d-]+)', step.decision)
                        if match:
                            drg_str = match.group(1)
                            if '-' in drg_str:
                                start_drg = int(drg_str.split('-')[0].strip())
                            else:
                                start_drg = int(drg_str)
                            computed_context['hierarchy_result'] = {'selected_drg_family': start_drg}
                            break
                
                ai_result = ai_suggester.suggest_top3(
                    claim=claim,
                    rules_engine_result=grouping_result,
                    computed_context=computed_context
                )
                
                if ai_result.candidates:
                    st.caption(f"Analyzed {ai_result.candidate_pool_size} candidate DRGs")
                    
                    comparison_data = []
                    for idx, candidate in enumerate(ai_result.candidates, 1):
                        comparison_data.append({
                            "Rank": idx,
                            "DRG": candidate.drg,
                            "Description": candidate.label[:55] + "..." if len(candidate.label) > 55 else candidate.label,
                            "Score": f"{candidate.acceptance_score:.2f}",
                            "MDC": "✓" if candidate.evidence['mdc_match'] else "✗",
                            "Path": "✓" if candidate.evidence['path_match'] else "✗",
                            "Severity": "✓" if candidate.evidence['severity_match'] else "✗"
                        })
                    
                    comparison_df = pd.DataFrame(comparison_data)
                    st.dataframe(comparison_df, use_container_width=True, hide_index=True)
                    
                    for idx, candidate in enumerate(ai_result.candidates, 1):
                        with st.expander(f"Candidate #{idx}: DRG {candidate.drg:03d} - {candidate.label[:45]}... (Score: {candidate.acceptance_score:.2f})"):
                            st.write(f"**Acceptance Score:** {candidate.acceptance_score:.2f}")
                            st.write(f"**Explanation:** {candidate.explanation}")
                            
                            st.write("**Validation Evidence:**")
                            evidence_cols = st.columns(2)
                            with evidence_cols[0]:
                                st.write(f"- MDC Match: {'✓' if candidate.evidence['mdc_match'] else '✗'}")
                                st.write(f"- Path Match: {'✓' if candidate.evidence['path_match'] else '✗'}")
                                st.write(f"- Severity Match: {'✓' if candidate.evidence['severity_match'] else '✗'}")
                            with evidence_cols[1]:
                                st.write(f"- Hierarchy Consistent: {'✓' if candidate.evidence['hierarchy_consistency'] else '✗'}")
                                st.write(f"- Demographic OK: {'✓' if candidate.evidence['demographic_ok'] else '✗'}")
                                st.write(f"- Secondary DX Count: {candidate.evidence['secondary_dx_count']}")
                            
                            if candidate.patient_story:
                                st.write("**Patient Story:**")
                                st.write(candidate.patient_story)
                else:
                    st.info("No AI suggestions available for this claim")
            
            except Exception as e:
                st.error(f"Error generating AI suggestions: {e}")
    
    st.markdown("---")
    
    # Decision Traces (Expandable)
    st.subheader("Detailed Decision Traces")
    
    with st.expander("Full Grouping Trace", expanded=False):
        for i, step in enumerate(grouping_result.trace, 1):
            st.write(f"**{i}. {step.step}**")
            st.write(f"  *Decision:* {step.decision}")
            st.write(f"  *Reason:* {step.reason}")
            if step.data:
                st.json(step.data)
            st.markdown("---")
    
    with st.expander("OR Procedure Logic Trace", expanded=False):
        if or_result.get('trace'):
            for i, step in enumerate(or_result['trace'], 1):
                st.write(f"**{i}. {step['step']}**")
                st.write(f"  *Decision:* {step['decision']}")
                st.write(f"  *Reason:* {step['reason']}")
                if step.get('data'):
                    st.json(step['data'])
                st.markdown("---")
        else:
            st.info("No OR procedures evaluated")
    
    with st.expander("Severity Determination Trace", expanded=False):
        if severity_result.get('trace'):
            for i, step in enumerate(severity_result['trace'], 1):
                st.write(f"**{i}. {step['step']}**")
                st.write(f"  *Decision:* {step['decision']}")
                st.write(f"  *Reason:* {step['reason']}")
                if step.get('data'):
                    st.json(step['data'])
                st.markdown("---")
        else:
            st.info("No severity determination trace available")


@st.cache_resource
def load_or_engine():
    """Load OR procedure engine (cached)."""
    try:
        return ORProcedureEngine(or_procedure_codes_path=str(DATA_DIR / "or_procedure_codes.csv"))
    except FileNotFoundError as e:
        st.error(f"Missing required file: {e}")
        st.stop()
    except Exception as e:
        st.error(f"Error loading OR engine: {e}")
        st.stop()


@st.cache_resource
def load_msdrg_grouper():
    """Load MS-DRG grouper (cached)."""
    try:
        return MSDRGGrouper(data_dir=str(DATA_DIR))
    except FileNotFoundError as e:
        st.error(f"Missing required file: {e}")
        st.stop()
    except Exception as e:
        st.error(f"Error loading MS-DRG grouper: {e}")
        st.stop()


@st.cache_resource
def load_ai_suggester():
    """Load AI suggester (cached)."""
    try:
        return AISuggester(data_dir=str(DATA_DIR))
    except Exception as e:
        return None


@st.cache_resource
def load_severity_engine():
    """Load severity engine (cached)."""
    try:
        excl_path = DATA_DIR / "cc_exclusion.csv"
        if not excl_path.exists():
            st.error(f"Missing required file: {excl_path}")
            st.stop()
        
        excl_df = pd.read_csv(excl_path)
        exclusions = []
        for _, row in excl_df.iterrows():
            pdx = str(row['pdx_code']).upper().replace('.', '').strip() if pd.notna(row['pdx_code']) else ""
            sdx = str(row['sdx_code']).upper().replace('.', '').strip() if pd.notna(row['sdx_code']) else ""
            if pdx and sdx:
                exclusions.append(CCExclusion(pdx_code=pdx, sdx_code=sdx))
        
        severity_grouper = SeverityGrouper(
            cc_exclusions=exclusions,
            mcc_list_path=str(DATA_DIR / "mcc_list.csv"),
            cc_list_path=str(DATA_DIR / "cc_list.csv")
        )
        return SeverityEngine(severity_grouper)
        
    except FileNotFoundError as e:
        st.error(f"Missing required file: {e}")
        st.stop()
    except Exception as e:
        st.error(f"Error loading severity engine: {e}")
        st.stop()


@st.cache_data
def load_drg_definitions():
    """Load DRG definitions for descriptions."""
    drg_path = DATA_DIR / "drg_definitions.csv"
    if not drg_path.exists():
        return pd.DataFrame()
    df = pd.read_csv(drg_path)
    # Normalize column names if needed
    if 'drg' not in df.columns and 'DRG' in df.columns:
        df = df.rename(columns={'DRG': 'drg'})
    if 'description' not in df.columns and 'Description' in df.columns:
        df = df.rename(columns={'Description': 'description'})
    if 'drg' in df.columns:
        df['drg'] = df['drg'].astype(int)
    return df


def main():
    """Main Streamlit app."""
    # Fail-fast on missing data files
    try:
        ensure_required_files()
    except FileNotFoundError as e:
        st.error(str(e))
        st.stop()
    favicon_path = pathlib.Path(__file__).parent / "static" / "assets" / "favicon.ico"
    st.set_page_config(
        page_title="EmpowerHealth MS-DRG Grouper",
        page_icon=str(favicon_path),
        layout="wide",
        initial_sidebar_state="collapsed"
    )
    
    # Logo is rendered in the header below; no hero logo here to avoid duplication.
    
    # Theme accents (blue/purple) and tighter card styling
    st.markdown(
        """
        <style>
        /* Constrain overall width and center content */
        .block-container {
            max-width: 1050px;
            padding-top: 2.5rem; /* lift content below Streamlit toolbar */
            padding-bottom: 1.5rem;
            margin-left: auto;
            margin-right: auto;
        }
        /* Body background */
        body {
            background: linear-gradient(180deg, #f7f9fc 0%, #eef1f8 100%);
        }
        /* Buttons */
        :root {
            --empower-primary: #3b60e4;
            --empower-accent: #7a4bff;
        }
        .stButton>button {
            background: linear-gradient(135deg, var(--empower-primary) 0%, var(--empower-accent) 100%) !important;
            color: #fff !important;
            border: none;
            border-radius: 10px;
            font-weight: 700;
            padding: 0.6rem 1rem;
            box-shadow: 0 6px 18px rgba(59,96,228,0.25);
            min-width: 180px;
        }
        .stMetric label, .stMetric span {
            color: #1f2a44 !important;
        }
        /* Header alignment */
        .empower-header {
            display: flex;
            align-items: center;
            gap: 14px;
            padding: 0.2rem 0 0.8rem 0;
            flex-wrap: wrap;
        }
        .empower-title {
            font-size: 34px;
            font-weight: 800;
            color: #1f2a44;
            margin: 0;
            line-height: 1.1;
        }
        .empower-subtitle {
            color: #5f6a86;
            font-size: 16px;
            margin: 2px 0 0 0;
        }
        /* Card-like sections */
        .empower-card {
            background: #fff;
            border-radius: 12px;
            padding: 18px 20px;
            box-shadow: 0 8px 24px rgba(31,42,68,0.06);
            border: 1px solid #e6e9f2;
            margin-bottom: 10px;
        }
        /* Hide default horizontal rules */
        hr {
            display: none;
        }
        .empower-section-title {
            margin-bottom: 8px;
            font-weight: 700;
            color: #1f2a44;
        }
        /* Form labels */
        label, .stTextInput label, .stTextArea label {
            color: #1f2a44 !important;
            font-weight: 600;
        }
        </style>
        """,
        unsafe_allow_html=True
    )
    
    # Load DRG definitions into session state
    if 'drg_df' not in st.session_state:
        st.session_state.drg_df = load_drg_definitions()
    
    # Clear sidebar (keep slim, no controls)
    st.sidebar.empty()

    # Header with branding (full-width bar for clear visibility)
    st.markdown(
        """
        <div style="
            width:100%;
            padding: 16px 18px 8px 18px;
            background: linear-gradient(135deg, #eef2ff 0%, #f4f7ff 100%);
            border-radius: 12px;
            border: 1px solid #e2e8f0;
            box-shadow: 0 8px 18px rgba(31,42,68,0.06);
            margin-bottom: 10px;
        ">
            <div style="font-size:34px; font-weight:800; color:#3b60e4; line-height:1.1;">
                EMPOWER <span style="color:#7a4bff;">Healthcare</span>
            </div>
            <div style="font-size:16px; font-weight:600; color:#4a5568; margin-top:4px;">
                CMS MS-DRG v43 | Clinical & Executive View
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )
    
    # Load engines
    grouper = load_msdrg_grouper()
    or_engine = load_or_engine()
    severity_engine = load_severity_engine()
    ai_suggester = load_ai_suggester()
    
    # (AI suggestions toggle hidden; use False by default)
    enable_ai = False
    
    # Input section
    st.header("Patient Information")
    
    # Raw import helper
    with st.expander("Import codes from a single pasted list"):
        raw_block = st.text_area(
            "Paste codes (principal first, then secondary DX, then PCS)",
            placeholder="I2101 E119 I10 0210093 ...",
            help="We will split by commas/space/newlines. First code = principal DX; subsequent DX until a 7-char PCS is seen; remaining 7-char codes treated as PCS."
        )
        if st.button("Import pasted codes"):
            tokens = parse_code_list(raw_block)
            principal_dx_prefill = ""
            secondary_prefill = []
            proc_prefill = []
            for i, tok in enumerate(tokens):
                if i == 0:
                    principal_dx_prefill = tok
                    continue
                if len(tok) == 7 and tok[0].isdigit():
                    proc_prefill.append(tok)
                else:
                    secondary_prefill.append(tok)
            st.session_state["principal_prefill"] = principal_dx_prefill
            st.session_state["secondary_prefill"] = ", ".join(secondary_prefill)
            st.session_state["procedures_prefill"] = ", ".join(proc_prefill)
            st.success("Imported. Scroll down to review/edit fields.")
    
    col1, col2 = st.columns(2)
    
    with col1:
        principal_dx = st.text_input(
            "Principal Diagnosis (ICD-10-CM)",
            value=st.session_state.get("principal_prefill", ""),
            placeholder="e.g., I2101",
            help="Enter principal diagnosis code"
        )
        
        secondary_dx_input = st.text_area(
            "Secondary Diagnoses (ICD-10-CM)",
            value=st.session_state.get("secondary_prefill", ""),
            placeholder="Enter codes separated by commas or newlines",
            help="Optional: Enter secondary diagnosis codes"
        )
        
        poa_input = st.text_area(
            "POA Map (Optional)",
            placeholder="Format: DX1:Y, DX2:N",
            help="Present on Admission map. Defaults to Y if not provided."
        )
    
    with col2:
        procedures_input = st.text_area(
            "Procedures (ICD-10-PCS)",
            value=st.session_state.get("procedures_prefill", ""),
            placeholder="Enter procedure codes separated by commas",
            help="Optional: Enter procedure codes"
        )
        
        age_years_text = st.text_input(
            "Age (years, optional)",
            value="",
            placeholder="e.g., 65",
            help="Leave blank if unknown; otherwise enter a whole number."
        )
        
        sex = st.selectbox(
            "Sex",
            options=["", "M", "F"],
            format_func=lambda x: {"": "Unspecified", "M": "Male", "F": "Female"}[x],
            help="Patient sex (used for demographic validation)"
        )
        
        discharge_disposition = st.text_input(
            "Discharge Disposition (Optional)",
            placeholder="e.g., 01",
            help="Logged only; no DRG impact yet."
        )
    
    st.markdown("---")
    
    # Run button
    if st.button("Group Claim", type="primary", use_container_width=True):
        # Parse inputs
        principal_dx_norm = normalize_code(principal_dx) if principal_dx else ""
        secondary_dx_list = parse_code_list(secondary_dx_input)
        procedures_list = parse_code_list(procedures_input)
        
        poa_map = None
        if poa_input and poa_input.strip():
            poa_map = {}
            for part in re.split(r'[;,\\n\\r]+', poa_input):
                if not part.strip():
                    continue
                if ':' in part:
                    code, val = part.split(':', 1)
                elif '=' in part:
                    code, val = part.split('=', 1)
                else:
                    continue
                code_norm = normalize_code(code)
                val_norm = val.strip().upper()
                if code_norm and val_norm in {"Y", "N"}:
                    poa_map[code_norm] = val_norm
        
        # Validation
        if not principal_dx_norm:
            st.warning("Please enter a principal diagnosis")
            st.stop()
        
        try:
            claim = Claim(
                principal_dx=principal_dx_norm,
                secondary_dx=secondary_dx_list,
                procedures=procedures_list
            )
            
            # Run grouping
            age_years_val = None
            if age_years_text and age_years_text.strip():
                try:
                    age_years_val = int(age_years_text.strip())
                except ValueError:
                    st.warning("Age must be a whole number if provided.")
                    st.stop()

            grouping_result = grouper.group_claim(
                claim,
                poa_map=poa_map,
                gender=sex if sex else None,
                age_years=age_years_val,
                age_days=None,
                discharge_disposition=discharge_disposition if discharge_disposition else None
            )
            
            # Get OR evaluation
            if procedures_list:
                or_result = or_engine.evaluate(procedures_list)
            else:
                or_result = {
                    "is_surgical": False,
                    "or_procedures": [],
                    "non_or_procedures": [],
                    "trace": []
                }
            
            # Get severity evaluation
            if secondary_dx_list:
                severity_result = severity_engine.determine(
                    principal_dx=principal_dx_norm,
                    secondary_dx=secondary_dx_list,
                    poa_map=poa_map
                )
            else:
                severity_result = {
                    "severity": "NON_CC",
                    "trace": []
                }
            
            st.session_state['last_run'] = {
                "claim": claim,
                "grouping_result": grouping_result,
                "or_result": or_result,
                "severity_result": severity_result,
                "procedures_list": procedures_list
            }
            st.session_state['flow_step_idx'] = 0
            st.session_state['flow_autoplay'] = False
            st.session_state['flow_step_slider'] = 0
            
            render_grouping_results(
                claim=claim,
                grouping_result=grouping_result,
                or_result=or_result,
                severity_result=severity_result,
                procedures_list=procedures_list,
                enable_ai=enable_ai,
                ai_suggester=ai_suggester
            )
            st.stop()
            
            # ========== DASHBOARD METRICS SECTION ==========
            st.header("Grouping Summary")
            
            # HIGHLIGHTED DRG SECTION
            final_drg = grouping_result.drg if grouping_result.drg else "N/A"
            drg_desc = get_drg_description(
                grouping_result.drg,
                st.session_state.drg_df
            )
            
            # Create prominent DRG display box
            if final_drg != "N/A" and final_drg != "999":
                drg_color = "#28a745"  # Green for valid DRG
                drg_bg = "linear-gradient(135deg, #667eea 0%, #764ba2 100%)"
            elif final_drg == "999":
                drg_color = "#dc3545"  # Red for ungroupable
                drg_bg = "linear-gradient(135deg, #f093fb 0%, #f5576c 100%)"
            else:
                drg_color = "#6c757d"  # Gray for N/A
                drg_bg = "linear-gradient(135deg, #868f96 0%, #596164 100%)"
            
            st.markdown(f"""
            <div style="background: {drg_bg}; padding: 30px; border-radius: 15px; margin-bottom: 25px; box-shadow: 0 10px 30px rgba(0,0,0,0.2);">
                <div style="text-align: center; color: white;">
                    <div style="font-size: 14px; font-weight: 600; text-transform: uppercase; letter-spacing: 2px; margin-bottom: 10px; opacity: 0.9;">Final DRG Assignment</div>
                    <div style="font-size: 72px; font-weight: bold; margin: 15px 0; text-shadow: 2px 2px 4px rgba(0,0,0,0.3);">{final_drg}</div>
                    <div style="font-size: 18px; font-weight: 500; margin-top: 15px; opacity: 0.95; line-height: 1.4; padding: 0 20px;">{drg_desc}</div>
                </div>
            </div>
            """, unsafe_allow_html=True)
            
            # DRG Description in readable format
            if final_drg != "N/A" and final_drg != "999":
                st.markdown("### 📋 DRG Description")
                st.info(f"**{drg_desc}**")
            
            st.markdown("---")
            
            # Other metrics row - Professional layout
            metric_cols = st.columns(4)
            
            with metric_cols[0]:
                mdc_display = f"{grouping_result.mdc}" if grouping_result.mdc else "N/A"
                mdc_name = get_mdc_name(grouping_result.mdc) if grouping_result.mdc else "N/A"
                st.metric("MDC", mdc_display)
                # Add MDC explanation
                if grouping_result.mdc:
                    st.caption(f"**{mdc_name}**")
                    st.caption("MDC = Major Diagnostic Category. Groups clinically related conditions for DRG assignment.")
            
            with metric_cols[1]:
                path_display = grouping_result.path_type.value if grouping_result.path_type else "N/A"
                path_icon = "🔪" if path_display == "SURGICAL" else "💊" if path_display == "MEDICAL" else "⚡"
                st.metric("Path", f"{path_icon} {path_display}")
            
            with metric_cols[2]:
                severity_display = grouping_result.severity_tier.value if grouping_result.severity_tier else "N/A"
                # Minimal emoji only for severity
                severity_icon = "🔴" if severity_display == "MCC" else "🟡" if severity_display == "CC" else "⚪"
                st.metric("Severity", f"{severity_icon} {severity_display}")
            
            with metric_cols[3]:
                # Calculate acceptance score if we have AI suggestions
                acceptance_score = "N/A"
                if enable_ai and ai_suggester and grouping_result.drg and grouping_result.drg != "999":
                    computed_context = {
                        'or_procedures': or_result.get('or_procedures', []),
                        'hierarchy_result': None
                    }
                    # Extract hierarchy info
                    for step in grouping_result.trace:
                        if 'Hierarchy' in step.step and 'Match Found' in step.decision:
                            # Match format: "Selected DRG family 031-033" or "Selected DRG family 31"
                            # Extract the starting DRG number
                            match = re.search(r'Selected DRG family ([\d-]+)', step.decision)
                            if match:
                                drg_str = match.group(1)
                                # Extract starting number (handle both "31" and "031-033" formats)
                                if '-' in drg_str:
                                    start_drg = int(drg_str.split('-')[0].strip())
                                else:
                                    start_drg = int(drg_str)
                                computed_context['hierarchy_result'] = {'selected_drg_family': start_drg}
                                break
                    
                    try:
                        ai_result = ai_suggester.suggest_top3(
                            claim=claim,
                            rules_engine_result=grouping_result,
                            computed_context=computed_context
                        )
                        if ai_result.candidates:
                            # Find the final DRG in candidates and get its score
                            for candidate in ai_result.candidates:
                                if str(candidate.drg) == grouping_result.drg:
                                    acceptance_score = f"{candidate.acceptance_score:.2f}"
                                    break
                    except:
                        pass
                
                st.metric("Acceptance Score", acceptance_score)
            
            # MDC Detailed Information Section
            if grouping_result.mdc:
                st.markdown("---")
                st.markdown("### 📊 MDC Information")
                mdc_name_full = get_mdc_name(grouping_result.mdc)
                mdc_info_cols = st.columns([1, 2])
                
                with mdc_info_cols[0]:
                    st.markdown(f"""
                    <div style="background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); padding: 20px; border-radius: 10px; text-align: center; color: white;">
                        <div style="font-size: 36px; font-weight: bold;">MDC</div>
                        <div style="font-size: 48px; font-weight: bold; margin: 10px 0;">{grouping_result.mdc}</div>
                    </div>
                    """, unsafe_allow_html=True)
                
                with mdc_info_cols[1]:
                    st.markdown(f"""
                    **{mdc_name_full}**
                    
                    **What is MDC?**
                    - **MDC** stands for **Major Diagnostic Category**
                    - MDCs are 25 broad categories that group clinically related conditions
                    - Each MDC contains multiple DRGs for different conditions and severity levels
                    - MDC assignment is based on the **principal diagnosis** code
                    - MDCs help organize DRGs into logical clinical groupings for Medicare reimbursement
                    
                    **How MDC is Determined:**
                    - The principal diagnosis code is mapped to an MDC using CMS lookup tables
                    - Each ICD-10-CM diagnosis code maps to exactly one MDC
                    - Once MDC is assigned, DRG selection occurs within that MDC's DRG families
                    """)
            
            st.markdown("---")
            
            # Clinical Summary
            st.subheader("Clinical Summary")
            summary = generate_clinical_summary(
                claim=claim,
                result=grouping_result,
                or_result=or_result,
                severity_result=severity_result
            )
            st.info(summary)
            
            st.markdown("---")
            
            # Interactive leadership-friendly flow
            st.subheader("Interactive Flow (Input → DRG)")
            st.caption("Step-through view for leaders: what happened, why it matters, and the CMS source used.")
            st.info(
                "Use Next/Previous or the slider to replay the CMS rule order for this claim. "
                "No logic is re-run; this simply walks the saved trace."
            )
            
            flow_steps = build_flow_steps(
                claim=claim,
                grouping_result=grouping_result,
                or_result=or_result,
                severity_result=severity_result
            )
            
            if flow_steps:
                if 'flow_step_idx' not in st.session_state:
                    st.session_state['flow_step_idx'] = 0
                status_colors = {
                    "ok": ("#28a745", "Passed"),
                    "info": ("#17a2b8", "Info"),
                    "skip": ("#6c757d", "Skipped"),
                    "block": ("#dc3545", "Blocked")
                }
                
                # Badges for quick scan
                badge_html_parts = []
                for idx, step in enumerate(flow_steps, 1):
                    color, label = status_colors.get(step["status"], ("#6c757d", "Info"))
                    badge_html_parts.append(
                        f"<span style='display:inline-block;margin:4px 6px;padding:6px 10px;border-radius:999px;font-size:12px;font-weight:600;color:white;background:{color};'>"
                        f"{idx}. {step['title']} ({label})"
                        f"</span>"
                    )
                st.markdown("".join(badge_html_parts), unsafe_allow_html=True)
                
                # Guided stepper controls
                step_indices = list(range(len(flow_steps)))
                current_idx = st.select_slider(
                    "Review each step",
                    options=step_indices,
                    value=min(st.session_state.get('flow_step_idx', 0), len(flow_steps) - 1),
                    format_func=lambda i: f"{i+1}. {flow_steps[i]['title']}",
                    key="flow_step_idx"
                )
                current_step = flow_steps[current_idx]
                
                controls = st.columns([1, 1, 2])
                with controls[0]:
                    if st.button("Previous", use_container_width=True, disabled=current_idx == 0):
                        st.session_state['flow_step_idx'] = max(0, current_idx - 1)
                        st.rerun()
                with controls[1]:
                    if st.button("Next", use_container_width=True, disabled=current_idx >= len(flow_steps) - 1):
                        st.session_state['flow_step_idx'] = min(len(flow_steps) - 1, current_idx + 1)
                        st.rerun()
                
                st.caption("Use Previous/Next for step-by-step or the slider to jump. No autoplay is used.")
                
                badge_color, badge_label = status_colors.get(current_step["status"], ("#6c757d", "Info"))
                if current_step.get("status") == "block":
                    st.error(f"Grouping halted at step {current_idx+1}: {current_step.get('title','')} — {current_step.get('why','')}")
                st.markdown(f"""
                <div style="border:1px solid #e0e0e0; border-radius:12px; padding:18px; background:#f8f9fa; box-shadow: 0 4px 12px rgba(0,0,0,0.04);">
                    <div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:10px;">
                        <div style="font-size:18px; font-weight:700; color:#2c3e50;">{current_idx+1}. {current_step['title']}</div>
                        <span style="padding:6px 12px; border-radius:999px; color:white; background:{badge_color}; font-size:12px; font-weight:700;">{badge_label}</span>
                    </div>
                    <div style="margin-bottom:8px; color:#2c3e50; font-weight:600;">What happened</div>
                    <div style="margin-bottom:12px; color:#4a4a4a;">{current_step['what']}</div>
                    <div style="margin-bottom:8px; color:#2c3e50; font-weight:600;">Why it matters</div>
                    <div style="margin-bottom:12px; color:#4a4a4a;">{current_step['why']}</div>
                    <div style="margin-bottom:8px; color:#2c3e50; font-weight:600;">Source of truth</div>
                    <div style="color:#4a4a4a;">{current_step['source']}</div>
                </div>
                """, unsafe_allow_html=True)
                
                # Final call-to-action summary
                st.markdown(f"""
                <div style="margin-top:16px; padding:18px; border-radius:12px; background:linear-gradient(135deg, #667eea 0%, #764ba2 100%); color:white;">
                    <div style="font-size:14px; text-transform:uppercase; letter-spacing:1px; opacity:0.85;">Outcome</div>
                    <div style="font-size:28px; font-weight:800; margin:6px 0;">DRG {grouping_result.drg or 'N/A'}</div>
                    <div style="font-size:16px; opacity:0.92;">Path: {grouping_result.path_type.value if grouping_result.path_type else 'N/A'} · Severity: {grouping_result.severity_tier.value if grouping_result.severity_tier else 'N/A'} · MDC: {grouping_result.mdc or 'N/A'}</div>
                    <div style="font-size:13px; margin-top:8px; opacity:0.9;">Leadership takeaway: the rule engine applied CMS tables in order and produced this DRG with full traceability above.</div>
                </div>
                """, unsafe_allow_html=True)
                
                # Compact step table for quick validation review
                st.markdown("**Step-by-step trace (compact):**")
                table_rows = []
                for idx, step in enumerate(flow_steps, 1):
                    status = step.get("status", "info")
                    badge = status_colors.get(status, ("#6c757d", status.capitalize()))
                    table_rows.append({
                        "Step": f"{idx}. {step.get('title','')}",
                        "Status": badge[1],
                        "What": step.get("what",""),
                        "Why": step.get("why",""),
                        "Source": step.get("source","")
                    })
                if table_rows:
                    st.dataframe(
                        pd.DataFrame(table_rows),
                        use_container_width=True,
                        hide_index=True
                    )
                st.caption("Statuses: Passed=ok, Info=info, Skipped=skip, Blocked=block. Blocked rows show where validation failed.")
                
                # Full step-by-step cards (no animation) with color cues
                st.markdown("**Algorithm steps (full trace, static):**")
                status_to_style = {
                    "ok":    {"border": "#28a745", "bg": "#e8f5e9", "text": "#1b5e20"},
                    "info":  {"border": "#17a2b8", "bg": "#e1f5fe", "text": "#01579b"},
                    "skip":  {"border": "#6c757d", "bg": "#f4f4f4", "text": "#424242"},
                    "block": {"border": "#dc3545", "bg": "#fdecea", "text": "#b71c1c"},
                }
                for idx, step in enumerate(flow_steps, 1):
                    status = step.get("status", "info")
                    style = status_to_style.get(status, status_to_style["info"])
                    badge_color, badge_label = status_colors.get(status, ("#6c757d", "Info"))
                    st.markdown(f"""
                    <div style="border:2px solid {style['border']}; border-radius:12px; padding:14px; margin-bottom:10px; background:{style['bg']};">
                        <div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:6px;">
                            <div style="font-size:16px; font-weight:700; color:{style['text']};">{idx}. {step.get('title','')}</div>
                            <span style="padding:6px 10px; border-radius:999px; color:white; background:{badge_color}; font-size:12px; font-weight:700;">{badge_label}</span>
                        </div>
                        <div style="margin-bottom:6px; color:{style['text']}; font-weight:600;">What happened</div>
                        <div style="margin-bottom:8px; color:#4a4a4a;">{step.get('what','')}</div>
                        <div style="margin-bottom:6px; color:{style['text']}; font-weight:600;">Why it matters</div>
                        <div style="margin-bottom:8px; color:#4a4a4a;">{step.get('why','')}</div>
                        <div style="margin-bottom:6px; color:{style['text']}; font-weight:600;">Source of truth</div>
                        <div style="color:#4a4a4a;">{step.get('source','')}</div>
                    </div>
                    """, unsafe_allow_html=True)
            else:
                st.warning("Trace steps unavailable for this run. Verify inputs and required tables.")
            
            st.markdown("---")
            
            # Rule Flow Visualization
            st.subheader("Grouping Flow")
            
            flow_steps = []
            flow_steps.append(("1", "Diagnosis", f"{claim.principal_dx}"))
            
            if grouping_result.mdc:
                mdc_name = get_mdc_name(grouping_result.mdc)
                flow_steps.append(("2", "MDC", f"{grouping_result.mdc}: {mdc_name[:25]}..."))
            
            if procedures_list:
                or_status = "Surgical" if or_result.get('is_surgical') else "Medical"
                or_count = len(or_result.get('or_procedures', []))
                flow_steps.append(("3", "OR Check", f"{or_status} ({or_count} procedures)"))
            else:
                flow_steps.append(("3", "OR Check", "Medical (no procedures)"))
            
            if grouping_result.path_type.value == "SURGICAL":
                hierarchy_found = False
                for step in grouping_result.trace:
                    if 'Hierarchy' in step.step and 'Match Found' in step.decision:
                        # Match both formats: "031-033" or "31" (with optional leading zeros)
                        match = re.search(r'Selected DRG family ([\d-]+)', step.decision)
                        if match:
                            flow_steps.append(("4", "Hierarchy", f"Family {match.group(1)}"))
                            hierarchy_found = True
                            break
                if not hierarchy_found:
                    flow_steps.append(("4", "Hierarchy", "No match"))
            
            if grouping_result.severity_tier:
                severity = grouping_result.severity_tier.value
                flow_steps.append(("5", "Severity", severity))
            
            if grouping_result.drg:
                flow_steps.append(("6", "Final DRG", f"{grouping_result.drg}"))
            
            # Display flow horizontally with professional styling
            flow_cols = st.columns(len(flow_steps))
            for idx, (num, label, value) in enumerate(flow_steps):
                with flow_cols[idx]:
                    # Professional flow box styling
                    st.markdown(f"""
                    <div style="text-align: center; padding: 15px; border: 2px solid #e0e0e0; border-radius: 8px; background: linear-gradient(135deg, #f5f7fa 0%, #c3cfe2 100%); margin-bottom: 10px;">
                        <div style="font-size: 18px; font-weight: bold; color: #2c3e50; margin-bottom: 5px;">{num}</div>
                        <div style="font-weight: 600; color: #34495e; margin-bottom: 8px;">{label}</div>
                        <div style="font-size: 11px; color: #7f8c8d; word-wrap: break-word;">{value}</div>
                    </div>
                    """, unsafe_allow_html=True)
                    
                    # Arrow between steps (except last)
                    if idx < len(flow_steps) - 1:
                        st.markdown("<div style='text-align: center; font-size: 20px; color: #95a5a6;'>→</div>", unsafe_allow_html=True)
            
            st.markdown("---")
            
            # Severity Visualization
            if secondary_dx_list:
                st.subheader("Secondary Diagnosis Severity Analysis")
                
                severity_df = analyze_severity_by_diagnosis(
                    secondary_dx_list,
                    severity_result,
                    severity_engine
                )
                
                if not severity_df.empty:
                    # Count by severity
                    severity_counts = severity_df['Severity'].value_counts()
                    
                    # Create horizontal bar chart
                    chart_data = pd.DataFrame({
                        'Severity': severity_counts.index,
                        'Count': severity_counts.values
                    })
                    
                    # Color mapping
                    color_map = {
                        'MCC': '#dc3545',  # Red
                        'CC': '#ffc107',    # Yellow/Orange
                        'Non-CC': '#6c757d' # Gray
                    }
                    
                    # Create bar chart
                    st.bar_chart(
                        chart_data.set_index('Severity'),
                        color=[color_map.get(s, '#6c757d') for s in chart_data['Severity']]
                    )
                    
                    # Show detailed table
                    with st.expander("View Detailed Severity Breakdown", expanded=False):
                        st.dataframe(severity_df, use_container_width=True, hide_index=True)
                else:
                    st.info("No secondary diagnoses to analyze")
            
            st.markdown("---")
            
            # AI Suggestions Section (Non-Authoritative, Collapsible)
            if enable_ai and ai_suggester and grouping_result.drg and grouping_result.drg != "999":
                with st.expander("**Non-Authoritative: AI Candidate Suggestions**", expanded=False):
                    st.caption("These suggestions are for reference only. The rules engine result above is authoritative.")
                    
                    try:
                        computed_context = {
                            'or_procedures': or_result.get('or_procedures', []),
                            'hierarchy_result': None
                        }
                        
                        # Extract hierarchy info
                        for step in grouping_result.trace:
                            if 'Hierarchy' in step.step and 'Match Found' in step.decision:
                                # Match format: "Selected DRG family 031-033" or "Selected DRG family 31"
                                # Extract the starting DRG number
                                match = re.search(r'Selected DRG family ([\d-]+)', step.decision)
                                if match:
                                    drg_str = match.group(1)
                                    # Extract starting number (handle both "31" and "031-033" formats)
                                    if '-' in drg_str:
                                        start_drg = int(drg_str.split('-')[0].strip())
                                    else:
                                        start_drg = int(drg_str)
                                    computed_context['hierarchy_result'] = {'selected_drg_family': start_drg}
                                    break
                        
                        ai_result = ai_suggester.suggest_top3(
                            claim=claim,
                            rules_engine_result=grouping_result,
                            computed_context=computed_context
                        )
                        
                        if ai_result.candidates:
                            st.caption(f"Analyzed {ai_result.candidate_pool_size} candidate DRGs")
                            
                            # Compact Candidate Comparison Table
                            comparison_data = []
                            for idx, candidate in enumerate(ai_result.candidates, 1):
                                comparison_data.append({
                                    "Rank": idx,
                                    "DRG": candidate.drg,
                                    "Description": candidate.label[:55] + "..." if len(candidate.label) > 55 else candidate.label,
                                    "Score": f"{candidate.acceptance_score:.2f}",
                                    "MDC": "✓" if candidate.evidence['mdc_match'] else "✗",
                                    "Path": "✓" if candidate.evidence['path_match'] else "✗",
                                    "Severity": "✓" if candidate.evidence['severity_match'] else "✗"
                                })
                            
                            comparison_df = pd.DataFrame(comparison_data)
                            st.dataframe(comparison_df, use_container_width=True, hide_index=True)
                            
                            # Detailed candidate views
                            for idx, candidate in enumerate(ai_result.candidates, 1):
                                with st.expander(f"Candidate #{idx}: DRG {candidate.drg:03d} - {candidate.label[:45]}... (Score: {candidate.acceptance_score:.2f})"):
                                    st.write(f"**Acceptance Score:** {candidate.acceptance_score:.2f}")
                                    st.write(f"**Explanation:** {candidate.explanation}")
                                    
                                    st.write("**Validation Evidence:**")
                                    evidence_cols = st.columns(2)
                                    with evidence_cols[0]:
                                        st.write(f"- MDC Match: {'✓' if candidate.evidence['mdc_match'] else '✗'}")
                                        st.write(f"- Path Match: {'✓' if candidate.evidence['path_match'] else '✗'}")
                                        st.write(f"- Severity Match: {'✓' if candidate.evidence['severity_match'] else '✗'}")
                                    with evidence_cols[1]:
                                        st.write(f"- Hierarchy Consistent: {'✓' if candidate.evidence['hierarchy_consistency'] else '✗'}")
                                        st.write(f"- Demographic OK: {'✓' if candidate.evidence['demographic_ok'] else '✗'}")
                                        st.write(f"- Secondary DX Count: {candidate.evidence['secondary_dx_count']}")
                                    
                                    if candidate.patient_story:
                                        st.write("**Patient Story:**")
                                        st.write(candidate.patient_story)
                        else:
                            st.info("No AI suggestions available for this claim")
                    
                    except Exception as e:
                        st.error(f"Error generating AI suggestions: {e}")
            
            st.markdown("---")
            
            # Decision Traces (Expandable)
            st.subheader("Detailed Decision Traces")
            
            with st.expander("Full Grouping Trace", expanded=False):
                for i, step in enumerate(grouping_result.trace, 1):
                    st.write(f"**{i}. {step.step}**")
                    st.write(f"  *Decision:* {step.decision}")
                    st.write(f"  *Reason:* {step.reason}")
                    if step.data:
                        st.json(step.data)
                    st.markdown("---")
            
            with st.expander("OR Procedure Logic Trace", expanded=False):
                if or_result.get('trace'):
                    for i, step in enumerate(or_result['trace'], 1):
                        st.write(f"**{i}. {step['step']}**")
                        st.write(f"  *Decision:* {step['decision']}")
                        st.write(f"  *Reason:* {step['reason']}")
                        if step.get('data'):
                            st.json(step['data'])
                        st.markdown("---")
                else:
                    st.info("No OR procedures evaluated")
            
            with st.expander("Severity Determination Trace", expanded=False):
                if severity_result.get('trace'):
                    for i, step in enumerate(severity_result['trace'], 1):
                        st.write(f"**{i}. {step['step']}**")
                        st.write(f"  *Decision:* {step['decision']}")
                        st.write(f"  *Reason:* {step['reason']}")
                        if step.get('data'):
                            st.json(step['data'])
                        st.markdown("---")
                else:
                    st.info("No severity determination trace available")
            
        except Exception as e:
            st.error(f"Error in MS-DRG grouping: {e}")
            import traceback
            with st.expander("Error Details"):
                st.code(traceback.format_exc())
    
    # Render last successful run so interactive controls persist across reruns
    last_run = st.session_state.get('last_run')
    if last_run:
        render_grouping_results(
            claim=last_run["claim"],
            grouping_result=last_run["grouping_result"],
            or_result=last_run["or_result"],
            severity_result=last_run["severity_result"],
            procedures_list=last_run["procedures_list"],
            enable_ai=enable_ai,
            ai_suggester=ai_suggester
        )


if __name__ == "__main__":
    main()
