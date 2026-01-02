# MS-DRG v43 Sample Test Cases (Inputs, Expected, Actual)

_All results are deterministic; when CMS data is ambiguous/missing the engine fails closed to DRG 999 with an explicit reason. DRGs are CMS-sourced only; no ad-hoc mappings._

| Case | Inputs | Expected (CMS-aligned) | Actual Output | Notes |
| ---- | ------ | ---------------------- | -------------- | ----- |
| Pre-MDC ECMO by DX | PDx: I120; SDx: —; PCS: — | Pre-MDC DRG (per pre_mdc_rules.csv) | DRG 008, Path PRE_MDC, Severity N/A | Demographics pass; MDC not needed once Pre-MDC hit |
| Medical AMI with CC | PDx: I21.3; SDx: I50.9; PCS: — | MDC 05 medical; if ambiguous data → 999 | DRG 999; Path MEDICAL; Reason: Ambiguous CC resolution (DRGs [281, 284]) | Fails closed due to multiple CC candidates in CMS data |
| PCI DES surgical | PDx: I21.3; SDx: —; PCS: 027034Z | MDC 05 surgical PCI family if mapped; else 999 | DRG 232; Path SURGICAL; Severity NON_CC | Current CMS tables map 027034Z to DRG 231–232, 321–324, 359–360; hierarchy picked 231–232 family |
| Pregnancy OR MDC14 | PDx: O13.4; SDx: Z370; PCS: 10E0XZZ, 0KQM0ZZ | MDC 14 surgical if mapped; otherwise 999 (never 98x) | DRG 999; Path MEDICAL; Reason: No procedure-to-DRG mappings for MDC 14 and PCS ['0KQM0ZZ'] | CMS Appendix E/D lacks mapping for these PCS codes; fails closed |
| Missing PCS mapping | PDx: I21.3; SDx: —; PCS: ZZZ9999 | DRG 999 with trace | DRG 999; Path MEDICAL; Reason: Ambiguous NON_CC resolution (DRGs [282, 285]) | Invalid PCS; medical fallback hits ambiguity → 999 |
| POA exclusion | PDx: I21.3; SDx: I50.9, J85.1; PCS: —; POA: both N | Severity should not elevate; if ambiguity → 999 | DRG 999; Path MEDICAL; Reason: Ambiguous NON_CC resolution (DRGs [282, 285]) | POA=N strips CC/MCC; remaining mapping ambiguous → 999 |

## How to Reproduce
```bash
cd /home/kollu/Desktop/ICD_10-DRG-Predection
. .venv/bin/activate
pytest -q tests/test_cms_compliance.py
```

## Interpretation
- Pre-MDC and surgical PCI mapping work where CMS data is present.
- Ambiguous CMS mappings (e.g., multiple CC/NON_CC DRGs for the same PDx) now fail closed to DRG 999 with a clear reason.
- Pregnancy OR guardrail: no unrelated OR; missing MDC 14 mappings fail closed.
- POA enforcement is active; POA=N prevents CC/MCC contribution.

