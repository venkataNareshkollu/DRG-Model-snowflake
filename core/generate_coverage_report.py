#!/usr/bin/env python3
"""
Generate Coverage Report from test results and repair logs.
"""

import json
import pandas as pd
from pathlib import Path
from typing import Dict, List, Optional
from collections import defaultdict
from datetime import datetime


def load_test_results(results_path: str) -> Dict:
    """Load test results JSON."""
    with open(results_path, 'r') as f:
        return json.load(f)


def load_classifications(classifications_path: str) -> List[Dict]:
    """Load failure classifications JSON."""
    with open(classifications_path, 'r') as f:
        return json.load(f)


def load_repair_log(repair_log_path: str) -> Optional[Dict]:
    """Load repair loop log JSON."""
    repair_log_file = Path(repair_log_path)
    if repair_log_file.exists():
        with open(repair_log_path, 'r') as f:
            return json.load(f)
    return None


def format_mdc_breakdown(results: Dict) -> str:
    """Format MDC breakdown section."""
    lines = []
    lines.append("### MDC Coverage Breakdown\n")
    lines.append("| MDC | Total | Successful | Failed | Success Rate |")
    lines.append("|-----|-------|------------|--------|--------------|")
    
    # Group results by MDC
    by_mdc = defaultdict(lambda: {"total": 0, "successful": 0, "failed": 0})
    
    for result in results.get("results", []):
        mdc = result.get("mdc", "UNKNOWN")
        by_mdc[mdc]["total"] += 1
        if result.get("success"):
            by_mdc[mdc]["successful"] += 1
        else:
            by_mdc[mdc]["failed"] += 1
    
    for mdc in sorted(by_mdc.keys()):
        stats = by_mdc[mdc]
        rate = (stats["successful"] / stats["total"] * 100) if stats["total"] > 0 else 0
        lines.append(f"| {mdc} | {stats['total']} | {stats['successful']} | {stats['failed']} | {rate:.2f}% |")
    
    return "\n".join(lines)


def format_path_breakdown(results: Dict) -> str:
    """Format path breakdown section."""
    lines = []
    lines.append("### Path Type Coverage\n")
    lines.append("| Path | Total | Successful | Failed | Success Rate |")
    lines.append("|------|-------|------------|--------|--------------|")
    
    by_path = defaultdict(lambda: {"total": 0, "successful": 0, "failed": 0})
    
    for result in results.get("results", []):
        path = result.get("path_type", "UNKNOWN")
        by_path[path]["total"] += 1
        if result.get("success"):
            by_path[path]["successful"] += 1
        else:
            by_path[path]["failed"] += 1
    
    for path in sorted(by_path.keys()):
        stats = by_path[path]
        rate = (stats["successful"] / stats["total"] * 100) if stats["total"] > 0 else 0
        lines.append(f"| {path} | {stats['total']} | {stats['successful']} | {stats['failed']} | {rate:.2f}% |")
    
    return "\n".join(lines)


def format_severity_breakdown(results: Dict) -> str:
    """Format severity breakdown section."""
    lines = []
    lines.append("### Severity Tier Coverage\n")
    lines.append("| Severity | Total | Successful | Failed | Success Rate |")
    lines.append("|----------|-------|------------|--------|--------------|")
    
    by_severity = defaultdict(lambda: {"total": 0, "successful": 0, "failed": 0})
    
    for result in results.get("results", []):
        severity = result.get("severity_tier", "UNKNOWN")
        by_severity[severity]["total"] += 1
        if result.get("success"):
            by_severity[severity]["successful"] += 1
        else:
            by_severity[severity]["failed"] += 1
    
    for severity in sorted(by_severity.keys()):
        stats = by_severity[severity]
        rate = (stats["successful"] / stats["total"] * 100) if stats["total"] > 0 else 0
        lines.append(f"| {severity} | {stats['total']} | {stats['successful']} | {stats['failed']} | {rate:.2f}% |")
    
    return "\n".join(lines)


def format_failure_analysis(classifications: List[Dict]) -> str:
    """Format failure analysis section."""
    lines = []
    lines.append("### Failure Analysis\n")
    
    # Count by category
    by_category = defaultdict(int)
    repairable_count = 0
    legitimate_count = 0
    
    for cls in classifications:
        category = cls["classification"]["category"]
        by_category[category] += 1
        if cls["classification"].get("repairable", True):
            repairable_count += 1
        else:
            legitimate_count += 1
    
    lines.append(f"**Total Failures:** {len(classifications)}")
    lines.append(f"**Repairable:** {repairable_count}")
    lines.append(f"**Legitimate (DRG 999):** {legitimate_count}\n")
    
    lines.append("#### Failure Categories\n")
    lines.append("| Category | Count | Repairable |")
    lines.append("|----------|-------|------------|")
    
    for category, count in sorted(by_category.items(), key=lambda x: -x[1]):
        # Check if category is repairable
        sample = next((c for c in classifications if c["classification"]["category"] == category), None)
        repairable = "Yes" if sample and sample["classification"].get("repairable", True) else "No"
        lines.append(f"| {category} | {count} | {repairable} |")
    
    # Top 10 failure patterns
    lines.append("\n#### Top 10 Failure Patterns\n")
    lines.append("| Pattern | Count | Example |")
    lines.append("|---------|-------|---------|")
    
    failure_patterns = defaultdict(lambda: {"count": 0, "example": None})
    for cls in classifications:
        pattern = f"{cls['classification']['category']}"
        if cls['classification'].get('subcategory'):
            pattern += f" - {cls['classification']['subcategory']}"
        
        failure_patterns[pattern]["count"] += 1
        if failure_patterns[pattern]["example"] is None:
            failure_patterns[pattern]["example"] = cls["test_case"]["principal_dx"]
    
    for pattern, info in sorted(failure_patterns.items(), key=lambda x: -x[1]["count"])[:10]:
        lines.append(f"| {pattern} | {info['count']} | {info['example']} |")
    
    return "\n".join(lines)


def format_repairs_applied(repair_log: Optional[Dict]) -> str:
    """Format repairs applied section."""
    lines = []
    lines.append("### Repairs Applied\n")
    
    if not repair_log:
        lines.append("No repair loop was executed.")
        return "\n".join(lines)
    
    iterations = repair_log.get("iterations", [])
    if not iterations:
        lines.append("No repairs were applied.")
        return "\n".join(lines)
    
    lines.append(f"**Total Iterations:** {len(iterations)}")
    lines.append(f"**Target Coverage:** {repair_log.get('target_coverage', 99.9)}%")
    lines.append(f"**Final Coverage:** {repair_log.get('final_coverage', 0):.2f}%")
    lines.append(f"**Target Met:** {'Yes' if repair_log.get('target_met', False) else 'No'}\n")
    
    lines.append("#### Iteration Summary\n")
    lines.append("| Iteration | Coverage Before | Successful | Failed | Repairs Applied | Rows Added |")
    lines.append("|-----------|-----------------|------------|--------|-----------------|------------|")
    
    for iter_data in iterations:
        lines.append(
            f"| {iter_data['iteration']} | {iter_data['coverage_before']:.2f}% | "
            f"{iter_data['successful']} | {iter_data['failed']} | "
            f"{iter_data['repairs_applied']} | {iter_data['rows_added']} |"
        )
    
    # Files modified
    if iterations:
        all_files = set()
        for iter_data in iterations:
            all_files.update(iter_data.get('files_modified', []))
        
        if all_files:
            lines.append("\n#### Files Modified\n")
            for file_path in sorted(all_files):
                lines.append(f"- `{file_path}`")
    
    return "\n".join(lines)


def format_remaining_gaps(classifications: List[Dict]) -> str:
    """Format remaining gaps section."""
    lines = []
    lines.append("### Remaining Gaps\n")
    
    # Legitimate failures (non-repairable)
    legitimate = [c for c in classifications if not c["classification"].get("repairable", True)]
    
    if not legitimate:
        lines.append("✓ **No remaining gaps** - All failures are repairable or have been fixed.")
        return "\n".join(lines)
    
    lines.append(f"**Unrepairable Failures:** {len(legitimate)}\n")
    lines.append("These failures represent legitimate CMS ungroupable cases (DRG 999) or data issues that cannot be automatically repaired.\n")
    
    # Group by category
    by_category = defaultdict(list)
    for cls in legitimate:
        category = cls["classification"]["category"]
        by_category[category].append(cls)
    
    for category, failures in sorted(by_category.items()):
        lines.append(f"#### {category} ({len(failures)} cases)\n")
        lines.append("| Test ID | Principal DX | Reason | CMS Source |")
        lines.append("|---------|---------------|--------|------------|")
        
        for failure in failures[:20]:  # Limit to top 20
            test_id = failure["test_id"]
            dx = failure["test_case"]["principal_dx"]
            reason = failure["classification"].get("reason", "N/A")[:50]
            source = failure["classification"].get("cms_source", "N/A")
            lines.append(f"| {test_id} | {dx} | {reason} | {source} |")
        
        if len(failures) > 20:
            lines.append(f"\n*... and {len(failures) - 20} more cases*\n")
    
    return "\n".join(lines)


def generate_coverage_report(
    results_path: str,
    classifications_path: str,
    repair_log_path: Optional[str] = None,
    output_path: str = "coverage_report.md"
) -> str:
    """
    Generate comprehensive coverage report.
    
    Args:
        results_path: Path to test results JSON
        classifications_path: Path to failure classifications JSON
        repair_log_path: Optional path to repair loop log JSON
        output_path: Output markdown file path
    
    Returns:
        Path to generated report
    """
    print("Generating coverage report...")
    
    # Load data
    results = load_test_results(results_path)
    classifications = load_classifications(classifications_path)
    repair_log = load_repair_log(repair_log_path) if repair_log_path else None
    
    # Calculate overall stats
    total_tests = results.get("total_tests", len(results.get("results", [])))
    successful = sum(1 for r in results.get("results", []) if r.get("success"))
    failed = total_tests - successful
    success_rate = (successful / total_tests * 100) if total_tests > 0 else 0
    
    # Generate report
    report_lines = []
    
    # Header
    report_lines.append("# MS-DRG Grouper Coverage Report")
    report_lines.append("")
    report_lines.append(f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    report_lines.append(f"**CMS MS-DRG Version:** 43.0")
    report_lines.append("")
    report_lines.append("---")
    report_lines.append("")
    
    # Executive Summary
    report_lines.append("## Executive Summary")
    report_lines.append("")
    report_lines.append(f"- **Total Test Cases:** {total_tests:,}")
    report_lines.append(f"- **Successful:** {successful:,}")
    report_lines.append(f"- **Failed:** {failed:,}")
    report_lines.append(f"- **Success Rate:** {success_rate:.2f}%")
    report_lines.append("")
    
    if repair_log:
        initial_coverage = repair_log.get("iterations", [{}])[0].get("coverage_before", success_rate) if repair_log.get("iterations") else success_rate
        improvement = success_rate - initial_coverage
        report_lines.append(f"- **Initial Coverage:** {initial_coverage:.2f}%")
        report_lines.append(f"- **Final Coverage:** {success_rate:.2f}%")
        report_lines.append(f"- **Improvement:** {improvement:+.2f}%")
        report_lines.append("")
    
    report_lines.append("---")
    report_lines.append("")
    
    # MDC Breakdown
    report_lines.append("## Coverage Breakdown")
    report_lines.append("")
    report_lines.append(format_mdc_breakdown(results))
    report_lines.append("")
    report_lines.append(format_path_breakdown(results))
    report_lines.append("")
    report_lines.append(format_severity_breakdown(results))
    report_lines.append("")
    report_lines.append("---")
    report_lines.append("")
    
    # Failure Analysis
    report_lines.append("## Failure Analysis")
    report_lines.append("")
    report_lines.append(format_failure_analysis(classifications))
    report_lines.append("")
    report_lines.append("---")
    report_lines.append("")
    
    # Repairs Applied
    report_lines.append("## Repairs Applied")
    report_lines.append("")
    report_lines.append(format_repairs_applied(repair_log))
    report_lines.append("")
    report_lines.append("---")
    report_lines.append("")
    
    # Remaining Gaps
    report_lines.append("## Remaining Gaps")
    report_lines.append("")
    report_lines.append(format_remaining_gaps(classifications))
    report_lines.append("")
    report_lines.append("---")
    report_lines.append("")
    
    # Recommendations
    report_lines.append("## Recommendations")
    report_lines.append("")
    
    if success_rate >= 99.9:
        report_lines.append("✓ **Coverage target achieved.** The system successfully resolves ≥99.9% of valid CMS combinations.")
    elif success_rate >= 95.0:
        report_lines.append("⚠ **Coverage is good but below target.** Consider:")
        report_lines.append("- Reviewing remaining failures for additional repair opportunities")
        report_lines.append("- Validating that remaining failures are legitimate CMS ungroupables")
    else:
        report_lines.append("⚠ **Coverage needs improvement.** Recommendations:")
        report_lines.append("- Run additional repair iterations")
        report_lines.append("- Verify CMS source files are complete")
        report_lines.append("- Check for data normalization issues")
    
    report_lines.append("")
    
    # Write report
    report_content = "\n".join(report_lines)
    with open(output_path, 'w') as f:
        f.write(report_content)
    
    print(f"Coverage report generated: {output_path}")
    return output_path


def main():
    """Main execution function."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Generate coverage report")
    parser.add_argument("--results", type=str, default="test_results.json", help="Test results JSON file")
    parser.add_argument("--classifications", type=str, default="failure_classifications.json", help="Failure classifications JSON file")
    parser.add_argument("--repair-log", type=str, default=None, help="Repair loop log JSON file (optional)")
    parser.add_argument("--output", type=str, default="coverage_report.md", help="Output markdown file")
    
    args = parser.parse_args()
    
    generate_coverage_report(
        results_path=args.results,
        classifications_path=args.classifications,
        repair_log_path=args.repair_log,
        output_path=args.output
    )


if __name__ == "__main__":
    main()

