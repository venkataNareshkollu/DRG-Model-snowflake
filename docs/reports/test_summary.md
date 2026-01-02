# MS-DRG v43 Compliance Tests (Shareable Summary)

- **Run command:** `. .venv/bin/activate && pytest -q tests/test_cms_compliance.py`
- **Result:** 6 passed, 0 failed, 0 skipped
- **Runtime:** ~129 seconds (last run)
- **Date/Host:** 2025-12-17 / naresh-lappy

## Test Cases
1) `test_circulatory_medical_with_cc`
   - PDx: I21.3
   - SDx: I50.9
   - Path: Medical (MDC 05)
   - Expectation: No 98x/999; stays in MDC 05 medical.

2) `test_pci_or_case_hierarchy_or_fail_closed`
   - PDx: I21.3
   - PCS: 027034Z
   - Path: Surgical
   - Expectation: Valid PCI DRG if CMS mapping/hierarchy present; otherwise DRG 999 (fail-closed); never 981–989.

3) `test_missing_procedure_mapping_returns_999`
   - PDx: I21.3
   - PCS: ZZZ9999 (invalid)
   - Expectation: DRG 999 with trace reason.

4) `test_mdc14_pregnancy_guardrail`
   - PDx: O13.4
   - SDx: Z370
   - PCS: 10E0XZZ, 0KQM0ZZ
   - Path: Surgical (MDC 14)
   - Expectation: Never 981–989; if mapping/hierarchy missing, DRG 999 (fail-closed).

5) `test_poa_excludes_cc`
   - PDx: I21.3
   - SDx: I50.9, J85.1 with POA=N for both
   - Expectation: POA=N excludes CC/MCC; severity NON_CC.

6) `test_pre_mdc_terminates_early`
   - PDx: I120
   - Pre-MDC DX rule
   - Expectation: Pre-MDC DRG, skip MDC/hierarchy; not 981–989; not 999.

## How to Re-run
```bash
cd /home/kollu/Desktop/ICD_10-DRG-Predection
. .venv/bin/activate
pytest -q tests/test_cms_compliance.py
```

## Notes
- All mappings/hierarchy are CMS-sourced; missing data fails closed to DRG 999.
- Unrelated OR routing is disabled to avoid non-CMS behavior.
- Discharge disposition logic is logged only (no DRG impact yet).
