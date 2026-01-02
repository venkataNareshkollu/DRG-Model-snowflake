# MS-DRG v43 Batch Compliance Tests (50 cases)

This package validates the deterministic, fail-closed MS-DRG v43 grouper against CMS rules. It covers Pre-MDC, OR vs medical routing, surgical mappings (Appendix E), hierarchy (Appendix D), severity/POA (Appendix C), demographics, and intentional DRG 999 fallbacks where CMS data is missing or ambiguous.

## Files
- `test_inputs.json` — 50 test cases with PDx, SDx, POA, PCS, age, sex, disposition.
- `expected_outputs.json` — Expected MDC/path/severity/DRG or `EXPECTED_999` with rationale.
- `tests/test_cms_compliance.py` — Core compliance tests (already passing 6/6).
- `reports/test_cases_detailed.md` — Human-readable sample outputs.

## How to Run (App)
```bash
cd /home/kollu/Desktop/ICD_10-DRG-Predection
. .venv/bin/activate
streamlit run app/app_test.py   # run from repo root so data paths resolve
```

Required data files (under `data/normalized_tables/`):
- dx_to_mdc.csv
- drg_definitions.csv
- pre_mdc_rules.csv
- surgical_hierarchy.csv
- procedure_to_drg_family.csv
- or_procedure_codes.csv
- cc_exclusion.csv
- mcc_list.csv
- cc_list.csv
- medical_dx_to_drg_family.csv

## How to Run (Tests)
```bash
cd /home/kollu/Desktop/ICD_10-DRG-Predection
. .venv/bin/activate
pytest -q tests
```

## Interpreting Results
- **PASS**: Actual DRG matches expected DRG, or expected DRG is generic (VALID_SURGICAL_DRG/VALID_MEDICAL_DRG) and path/MDC/severity align.
- **EXPECTED_999**: DRG 999 is correct because CMS data is missing/ambiguous or demographics invalidate the case.
- **FAIL**: Any deviation from expected values or 999 when OK was expected.

## Why DRG 999 is Acceptable in Some Cases
- The grouper is fail-closed by design. Missing CMS mappings (Appendix A/D/E) or ambiguous CMS rows lead to DRG 999 with a traceable reason (e.g., no procedure mapping, hierarchy miss, ambiguous severity).
- Demographic conflicts (e.g., male OB, neonatal age mismatch) also route to 999.

## Leadership Readout
- Use the PASS/FAIL/EXPECTED_999 counts to assess coverage and data completeness.
- EXPECTED_999 highlights CMS data gaps (e.g., missing PCI/OB mappings) rather than engine defects.
- No payment/weights/GMLOS are included; this is logic-only validation.

