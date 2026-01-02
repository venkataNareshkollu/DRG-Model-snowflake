# MS-DRG Coverage Test Harness and Auto-Repair System

## Overview

This comprehensive test harness validates 100% coverage of valid CMS ICD-10-CM and ICD-10-PCS combinations, automatically identifies failure cases, classifies root causes, and applies deterministic fixes to normalized tables.

## Components

### 1. `test_exhaustive_e2e.py`
Main test harness that:
- Generates exhaustive test cases from `dx_to_mdc.csv` and `procedure_to_drg_family.csv`
- Executes end-to-end grouping for each test case
- Calculates coverage statistics by MDC, path type, and severity
- Supports parallel execution for large test suites
- Includes iterative repair loop functionality

### 2. `failure_classifier.py`
Failure classification engine that:
- Analyzes failures and categorizes into 8 root cause types:
  - `MISSING_MDC`: Principal DX not in dx_to_mdc.csv
  - `MISSING_PROCEDURE_MAPPING`: OR procedure not mapped for MDC
  - `MISSING_HIERARCHY`: No hierarchy entry for candidate DRG set
  - `MISSING_MEDICAL_MAPPING`: MDC not in medical_dx_to_drg_family.csv and fallback fails
  - `MISSING_FALLBACK`: DX not in dx_to_mdc.csv drg_ranges
  - `VALIDATION_FAILURE`: Pre-flight or demographic validation (legitimate DRG 999)
  - `RESOLUTION_FAILURE`: Final DRG resolver cannot match severity tier
  - `DATA_NORMALIZATION`: Code format mismatch

### 3. `auto_repair.py`
Auto-repair engine that:
- Creates timestamped backups before modifications
- Extracts missing data from CMS source files:
  - Appendix B for MDC mappings
  - Appendix D for hierarchy entries
  - Appendix E for procedure mappings
  - MDC-specific files for medical mappings
- Updates normalized CSV files with extracted data
- Tracks all repairs applied

### 4. `generate_coverage_report.py`
Coverage report generator that:
- Generates comprehensive markdown reports
- Includes MDC breakdown, path type coverage, severity tier coverage
- Analyzes failure patterns
- Documents repairs applied
- Lists remaining gaps

## Usage

### Basic Test Run

```bash
# Run tests on all diagnoses (may take hours)
python3 test_exhaustive_e2e.py

# Limit to first 1000 diagnoses for quick test
python3 test_exhaustive_e2e.py --max-diagnoses 1000

# Disable parallel execution
python3 test_exhaustive_e2e.py --no-parallel
```

### Iterative Repair Loop

```bash
# Run repair loop until coverage >= 99.9%
python3 test_exhaustive_e2e.py --repair-loop --max-iterations 10 --target-coverage 99.9

# With limited diagnoses for testing
python3 test_exhaustive_e2e.py --repair-loop --max-diagnoses 5000 --max-iterations 5
```

### Manual Repair

```bash
# First, run tests and generate classifications
python3 test_exhaustive_e2e.py --output test_results.json --classifications failures.json

# Then apply repairs
python3 auto_repair.py --classifications failures.json --output repair_log.json
```

### Generate Coverage Report

```bash
# Generate report from test results
python3 generate_coverage_report.py \
    --results test_results.json \
    --classifications failure_classifications.json \
    --repair-log repair_loop_log.json \
    --output coverage_report.md
```

## Output Files

- `test_results.json`: Test execution results
- `failure_classifications.json`: Classified failures
- `repair_loop_log.json`: Repair loop iteration history
- `coverage_report.md`: Comprehensive coverage report
- `backups/normalized_tables_YYYYMMDD_HHMMSS/`: Timestamped backups

## Failure Categories

### Repairable Failures
- **MISSING_MDC**: Can be extracted from Appendix B
- **MISSING_PROCEDURE_MAPPING**: Can be extracted from Appendix E
- **MISSING_HIERARCHY**: Can be extracted from Appendix D
- **MISSING_MEDICAL_MAPPING**: Can be extracted from MDC-specific files
- **MISSING_FALLBACK**: Can be updated from Appendix B

### Legitimate Failures (DRG 999)
- **VALIDATION_FAILURE**: Pre-flight or demographic validation failures
  - Invalid ICD-10-CM format
  - Male patient + OB DRG
  - Age mismatch for neonatal/pediatric DRGs

## Success Criteria

- ≥ 99.9% of valid CMS combinations resolve to DRG
- All remaining failures are legitimate CMS ungroupables (documented)
- Zero silent failures (all failures classified)
- Full traceability (every repair cites CMS source)
- Normalized tables remain valid CSV format

## Notes

- Test execution may take hours for full coverage (100K+ cases)
- Parallel execution uses multiprocessing (default: CPU count, max 8 workers)
- All repairs create backups before modification
- Repairs are reversible via backup restoration
- CMS source files must be present in `raw_cms_txt/` directory

## Example Workflow

```bash
# 1. Run initial test suite
python3 test_exhaustive_e2e.py --max-diagnoses 10000 \
    --output initial_results.json \
    --classifications initial_failures.json

# 2. Review failures
cat initial_failures.json | jq '.[] | select(.classification.repairable == true) | .classification.category' | sort | uniq -c

# 3. Run repair loop
python3 test_exhaustive_e2e.py --repair-loop \
    --max-diagnoses 10000 \
    --max-iterations 10 \
    --target-coverage 99.9

# 4. Generate final report
python3 generate_coverage_report.py \
    --results test_results.json \
    --classifications failure_classifications.json \
    --repair-log repair_loop_log.json \
    --output final_coverage_report.md
```

## Troubleshooting

### Import Errors
- Ensure all dependencies are installed: `pandas`, `pathlib`
- Check that normalized tables exist in `normalized_tables/`
- Verify raw CMS files exist in `raw_cms_txt/`

### Memory Issues
- Reduce `--max-diagnoses` for large test suites
- Use `--no-parallel` to reduce memory usage
- Process in batches

### Repair Failures
- Check that CMS source files are present and readable
- Verify backup was created before repairs
- Review repair log for specific errors

## Architecture

```
Test Case Generation → Execution → Classification → Repair → Re-test
     ↓                    ↓            ↓            ↓         ↓
  dx_to_mdc.csv    MSDRGGrouper   FailureClassifier  CMS Extract  Coverage Report
  procedure_to_drg  group_claim()   classify()        Update CSV   Markdown
```






