# EMPOWER Healthcare MS-DRG v43 Grouper

Production-grade, fail-closed MS-DRG v43 grouper with a Streamlit UI for clinical and executive review. Centralized paths, deterministic logic, and CMS-normalized tables under `data/normalized_tables`.

## Project Map
- Entry points: `app/app_test.py` (Streamlit), `cli.py` (CLI), `core/engine.py` (library).
- Core engine: `core/` (pre-MDC, OR logic, hierarchy, severity, final DRG, demographics, validators).
- Config: `config/paths.py` (ROOT_DIR, DATA_DIR, NORMALIZED_TABLES_DIR, ensure_required_files()).
- Data: `data/normalized_tables/` (normalized CMS v43 tables), `data/raw_cms_txt/` (source TXT).
- Docs: `docs/` (compliance readme, explanations, reports).
- Tests: `tests/` (+ legacy regression cases).

## Requirements
- Python 3.10+ and recent Streamlit (supports `st.rerun`).
- Install deps: `pip install -r requirements.txt` (or your env manager).
- Run from repo root so paths resolve via `config.paths`.

## Quick Start (UI)
```bash
cd /home/kollu/Desktop/ICD_10-DRG-Predection
pip install -r requirements.txt
streamlit run app/app_test.py  # run from repo root
```

## Quick Start (Engine / CLI)
```bash
cd /home/kollu/Desktop/ICD_10-DRG-Predection
python - <<'PY'
from core.engine import MSDRGGrouper
from core.models import Claim
g = MSDRGGrouper()
r = g.group_claim(Claim(principal_dx="I2101", procedures=["0210093"]))
print("DRG:", r.drg, "MDC:", r.mdc, "Path:", r.path_type)
PY

python cli.py I2101 --procedures 0210093
```

## Required Data Files (under `data/normalized_tables/`)
- `dx_to_mdc.csv`, `drg_definitions.csv`, `pre_mdc_rules.csv`, `surgical_hierarchy.csv`
- `procedure_to_drg_family.csv`, `or_procedure_codes.csv`
- `cc_exclusion.csv`, `mcc_list.csv`, `cc_list.csv`
- `medical_dx_to_drg_family.csv`

The app/engine fail fast via `ensure_required_files()` if any are missing.

## Deployment Notes
- Working dir: repo root. Entry: `streamlit run app/app_test.py`.
- If containerizing: set `WORKDIR` to repo root, copy `data/normalized_tables`, `EXPOSE 8501`, entrypoint `streamlit run app/app_test.py --server.address=0.0.0.0`.
- Theme/port overrides: `.streamlit/config.toml` (optional).

### Streamlit Community Cloud
- App entry: `app/app_test.py`; working directory = repo root.
- Add `requirements.txt` (included) and ensure `data/normalized_tables/` is in the repo.
- Deploy via Streamlit Cloud dashboard (connect to your Git repo). Push to main triggers redeploy.

## Behavior Highlights
- Deterministic, fail-closed: missing/ambiguous CMS data yields DRG 999 with trace.
- CABG gate: DRGs 231–236 require bypass (02*); removed if absent → DRG 999.
- PCI mappings depend on provided CMS Appendix E data; current source maps 0270xxxx to CABG ranges, so PCI-only may fail-closed.
- Severity uses official CC/MCC lists; POA defaults to Y unless provided.
- MDC and codes normalized (uppercase, dotless; MDC as int for logic).

## Smoke Checks Before Deploy
```bash
python - <<'PY'
from config.paths import ensure_required_files; ensure_required_files(); print("data OK")
from core.engine import MSDRGGrouper; MSDRGGrouper(); print("engine init OK")
PY
```

## Tests
```bash
cd /home/kollu/Desktop/ICD_10-DRG-Predection
pytest -q tests
```

## Known Data Caveat
The provided Appendix E text maps PCI (0270xxxx) to CABG-related DRGs (e.g., 228–232) rather than PCI DRGs 245–247. The engine will fail-closed (DRG 999) for PCI-only without valid CMS PCI mappings. Replace `procedure_to_drg_family.csv` with CMS-consistent PCI rows if available.


