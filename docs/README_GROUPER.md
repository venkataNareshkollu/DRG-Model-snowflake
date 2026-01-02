# MS-DRG Grouper Engine

A deterministic MS-DRG grouping engine that implements strict CMS rule order.

## Architecture

The engine follows CMS MS-DRG grouping logic in strict order:

1. **Pre-MDC Override** - Checks for Pre-MDC procedures/diagnoses (DRGs 001-018)
2. **MDC Assignment** - Assigns MDC based on principal diagnosis
3. **Path Determination** - Determines surgical vs medical path
4. **Surgical Hierarchy** - Resolves surgical hierarchy if surgical path
5. **Severity Logic** - Determines CC/MCC severity tier
6. **Final DRG Resolution** - Resolves final DRG based on severity

## Files

- `models.py` - Data models (Claim, DRGDefinition, GroupingResult, etc.)
- `engine.py` - Main grouping engine
- `pre_mdc.py` - Pre-MDC grouping logic
- `severity.py` - CC/MCC severity determination
- `hierarchy.py` - Surgical hierarchy resolution
- `load_data.py` - CSV data loading utilities
- `cli.py` - Command-line interface for testing

## Usage

### Command Line Interface

```bash
python3 cli.py <principal_dx> [secondary_dx1] [secondary_dx2] ... [--procedures proc1 proc2 ...]
```

**Examples:**

```bash
# Pre-MDC case (heart transplant)
python3 cli.py A000 --procedures 02YA0Z0

# Medical case (no procedures)
python3 cli.py A000 B001 B002

# Surgical case
python3 cli.py I2101 --procedures 0216070
```

### Programmatic Usage

```python
from models import Claim
from engine import MSDRGGrouper
from load_data import load_all_data

# Load data
data = load_all_data()

# Create grouper
grouper = MSDRGGrouper(
    dx_to_mdc_df=data['dx_to_mdc'],
    drg_definitions=data['drg_definitions'],
    pre_mdc_rules=data['pre_mdc_rules'],
    hierarchy_entries=data['hierarchy_entries'],
    cc_exclusions=data['cc_exclusions'],
    unrelated_or_rules_df=data['unrelated_or_rules']
)

# Create claim
claim = Claim(
    principal_dx="A000",
    secondary_dx=["B001", "B002"],
    procedures=["02YA0Z0"]
)

# Group claim
result = grouper.group(claim)

# Access results
print(f"DRG: {result.drg}")
print(f"MDC: {result.mdc}")
print(f"Severity: {result.severity_tier}")
print(f"Path: {result.path_type}")

# Access decision trace
for step in result.trace:
    print(f"{step.step}: {step.decision} - {step.reason}")
```

## Decision Trace

Every grouping result includes a complete trace of decisions:

- **Step**: Name of the grouping step
- **Decision**: What decision was made
- **Reason**: Why the decision was made
- **Data**: Additional data (optional)

This provides full transparency and auditability.

## Data Requirements

The engine requires these CSV files in `normalized_tables/`:

- `dx_to_mdc.csv` - Diagnosis to MDC mapping
- `drg_definitions.csv` - DRG definitions
- `pre_mdc_rules.csv` - Pre-MDC rules
- `surgical_hierarchy.csv` - Surgical hierarchy
- `cc_exclusion.csv` - CC exclusion rules
- `unrelated_or_rules.csv` - Unrelated OR procedure rules

## Limitations

This is a simplified implementation. Production systems would need:

1. **Complete CC/MCC Lists** - Actual CC/MCC determination requires checking against official CMS CC/MCC lists
2. **Procedure-to-DRG Mapping** - More sophisticated procedure matching logic
3. **DRG-Specific Logic** - Some DRGs have special rules that aren't captured in the hierarchy
4. **Age/Sex Logic** - Some DRGs consider patient age and sex
5. **Discharge Status** - Some DRGs consider discharge status

## Notes

- All codes are normalized (uppercase, dots removed)
- The engine is deterministic and traceable
- No hardcoded DRGs - all logic is data-driven
- Pre-MDC rules override all other logic

