Team — MS-DRG v43 Grouper Status (CMS-only, deterministic, fail-closed)

1) Current State
- CMS v43 core flow implemented end-to-end, CMS-only data, deterministic, fail-closed, fully traced.
- Implemented in CMS order:
  • Input validation (Dx, PCS, POA, age, sex)
  • Pre-MDC (ECMO/trach/transplant → DRG 001–008)
  • PDx → MDC (Appendix B)
  • OR vs Medical (CMS OR flags from Appendix E)
  • Surgical DRG family mapping (Appendix E) + hierarchy (Appendix D)
  • CC/MCC with POA + exclusion rules (Appendix C)
  • Demographic validation (age/sex)
  • DRG 999 on any missing/ambiguous CMS data
- Intentional: Unrelated OR (981–989) disabled to avoid non-CMS reroute (esp. MDC 14 / OB).
- UI now captures POA map, age, sex, discharge disposition (logged only).

2) Data (CMS-only, auditable)
- Raw CMS txt → normalize_all.py → versioned CSVs:
  • Appendix A: drg_definitions.csv
  • Appendix B: dx_to_mdc.csv
  • Appendix C: cc_exclusion.csv
  • Appendix D: surgical_hierarchy.csv
  • Appendix E: procedure_to_drg_family.csv + or_procedure_codes.csv
  • Appendix F: unrelated_or_rules.csv (metadata)
  • Pre-MDC: pre_mdc_rules.csv
- No ad-hoc mappings; every row is CMS-sourced.

3) Execution Order (engine)
- Pre-MDC → MDC → OR check → surgical mapping → hierarchy → severity (POA, CC/MCC) → demographics → final DRG (else 999).
- Medical path: severity → medical mapping → demographics → DRG (else 999).
- Disposition: captured, not applied (no DRG impact yet).

4) Architecture (text flow)
- Input: PDx, SDx, POA, PCS, age/sex, disposition
- Reference data: CMS Appendices A–F, Pre-MDC
- Core engine: Pre-MDC → MDC → OR → hierarchy → severity → demographics → DRG/999
- Output: DRG/MDC/path/severity + trace; 999 if unresolved

5) Out of Scope (by design)
- Discharge disposition refinements
- DRG weights/GMLOS/payment
- Non-CMS/vendor logic or AI/ML in grouping

6) What we need to prioritize next
- Disposition rules (if required)
- Weights/GMLOS if reporting/payment is needed later
- Coverage gaps where CMS source is sparse (e.g., PCI 246–249 if missing in supplied Appendix A/E)
- Any MDC/clinical domains you want hardened first

