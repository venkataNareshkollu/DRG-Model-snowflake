import sys
import csv
from pathlib import Path

def main():
    path = Path('normalized_tables/dx_to_mdc.csv')
    if not path.exists():
        print('dx_to_mdc.csv not found', file=sys.stderr)
        sys.exit(1)
    bad = []
    with path.open() as f:
        reader = csv.DictReader(f)
        for row in reader:
            code = row['icd10_cm_code']
            mdc = row['mdc']
            drg_ranges = row['drg_ranges']
            # Audit B003 specifically
            if code == 'B003' and mdc == '25':
                if any(tok in drg_ranges for tok in ['023-024', '075-076', '791', '793']):
                    bad.append(row)
    if bad:
        print('FAIL: Found invalid merged MDC rows for B003:')
        for r in bad:
            print(r)
        sys.exit(1)
    print('PASS: Appendix B audit')

if __name__ == '__main__':
    main()
