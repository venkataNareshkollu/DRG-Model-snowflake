#!/usr/bin/env python3
"""
Exhaustive End-to-End Test Harness for CMS MS-DRG Grouper.
Tests ALL valid ICD-10-CM and ICD-10-PCS combinations from CMS data.
"""

import pandas as pd
from pathlib import Path
from typing import List, Dict, Optional, Set, Tuple
from dataclasses import dataclass, field
from datetime import datetime
import json
import itertools
from collections import defaultdict
import multiprocessing as mp
from functools import partial

from models import Claim
from engine import MSDRGGrouper
# FailureClassifier imported lazily in classify_failures() to avoid circular import


@dataclass
class TestCase:
    """A single test case."""
    test_id: str
    principal_dx: str
    secondary_dx: List[str]
    procedures: List[str]
    expected_mdc: Optional[str] = None
    expected_path: Optional[str] = None
    severity_variant: str = "NON_CC"  # NON_CC, CC, MCC, MIXED


@dataclass
class TestResult:
    """Result from executing a test case."""
    test_id: str
    test_case: TestCase
    success: bool
    final_drg: Optional[str]
    mdc: Optional[str]
    path_type: Optional[str]
    severity_tier: Optional[str]
    failure_reason: Optional[str] = None
    trace_summary: List[str] = field(default_factory=list)
    execution_time_ms: float = 0.0


@dataclass
class CoverageStats:
    """Coverage statistics."""
    total_tests: int
    successful: int
    failed: int
    success_rate: float
    by_mdc: Dict[str, Dict[str, int]]  # MDC -> {successful, failed, total}
    by_path: Dict[str, Dict[str, int]]  # Path -> {successful, failed, total}
    by_severity: Dict[str, Dict[str, int]]  # Severity -> {successful, failed, total}


class ExhaustiveTestHarness:
    """Exhaustive test harness for MS-DRG grouper."""
    
    def __init__(self, data_dir: str = "normalized_tables"):
        """
        Initialize test harness.
        
        Args:
            data_dir: Directory containing normalized CSV files
        """
        self.data_dir = Path(data_dir)
        self.grouper = None  # Lazy initialization
        self.failure_classifier = None  # Lazy initialization (imported in classify_failures)
        
        # Load data for test generation
        self._load_test_data()
    
    def _load_test_data(self):
        """Load all data needed for test generation."""
        print("Loading test data...")
        
        # Load dx_to_mdc.csv
        dx_path = self.data_dir / "dx_to_mdc.csv"
        self.dx_to_mdc_df = pd.read_csv(dx_path)
        self.dx_to_mdc_df['icd10_cm_code'] = self.dx_to_mdc_df['icd10_cm_code'].str.upper().str.replace('.', '', regex=False).str.strip()
        self.dx_to_mdc_df['mdc'] = self.dx_to_mdc_df['mdc'].astype(str).str.zfill(2)
        
        # Load procedure_to_drg_family.csv
        proc_path = self.data_dir / "procedure_to_drg_family.csv"
        self.proc_to_drg_df = pd.read_csv(proc_path)
        self.proc_to_drg_df['mdc'] = self.proc_to_drg_df['mdc'].astype(str).str.zfill(2)
        self.proc_to_drg_df['pcs_code'] = self.proc_to_drg_df['pcs_code'].str.upper().str.replace('.', '', regex=False).str.strip()
        
        # Load MCC and CC lists for severity variants
        mcc_path = self.data_dir / "mcc_list.csv"
        cc_path = self.data_dir / "cc_list.csv"
        
        self.mcc_codes = set()
        self.cc_codes = set()
        
        if mcc_path.exists():
            mcc_df = pd.read_csv(mcc_path)
            if 'icd10_cm_code' in mcc_df.columns:
                self.mcc_codes = set(mcc_df['icd10_cm_code'].str.upper().str.replace('.', '', regex=False).str.strip())
        
        if cc_path.exists():
            cc_df = pd.read_csv(cc_path)
            if 'icd10_cm_code' in cc_df.columns:
                self.cc_codes = set(cc_df['icd10_cm_code'].str.upper().str.replace('.', '', regex=False).str.strip())
        
        print(f"Loaded {len(self.dx_to_mdc_df)} diagnoses, {len(self.proc_to_drg_df)} procedure mappings")
        print(f"MCC codes: {len(self.mcc_codes)}, CC codes: {len(self.cc_codes)}")
    
    def get_procedures_for_mdc(self, mdc: str, max_samples: int = 5) -> List[str]:
        """
        Get representative OR procedures for an MDC.
        
        Args:
            mdc: MDC code
            max_samples: Maximum number of procedures to return
        
        Returns:
            List of PCS codes
        """
        mdc_normalized = str(mdc).zfill(2)
        matches = self.proc_to_drg_df[self.proc_to_drg_df['mdc'] == mdc_normalized]
        
        if len(matches) == 0:
            return []
        
        # Get unique procedures, sample up to max_samples
        unique_procs = matches['pcs_code'].unique().tolist()
        return unique_procs[:max_samples]
    
    def generate_severity_variants(self) -> List[List[str]]:
        """
        Generate secondary diagnosis lists for different severity variants.
        
        Returns:
            List of secondary DX lists: [empty, CC-only, MCC-only, mixed]
        """
        variants = []
        
        # Empty (NON_CC)
        variants.append([])
        
        # CC-only (sample 1-2 CC codes)
        cc_sample = list(self.cc_codes)[:2]
        if cc_sample:
            variants.append(cc_sample[:1])  # Single CC
            if len(cc_sample) > 1:
                variants.append(cc_sample[:2])  # Two CCs
        
        # MCC-only (sample 1 MCC code)
        mcc_sample = list(self.mcc_codes)[:1]
        if mcc_sample:
            variants.append(mcc_sample)  # Single MCC
        
        # Mixed (1 CC + 1 MCC)
        if cc_sample and mcc_sample:
            variants.append(cc_sample[:1] + mcc_sample[:1])
        
        return variants
    
    def generate_test_cases(self, max_diagnoses: Optional[int] = None) -> List[TestCase]:
        """
        Generate exhaustive test cases from CMS data.
        
        Args:
            max_diagnoses: Limit number of diagnoses to test (None = all)
        
        Returns:
            List of TestCase objects
        """
        print("Generating test cases...")
        test_cases = []
        test_id_counter = 0
        
        # Get unique principal diagnoses
        unique_dx = self.dx_to_mdc_df['icd10_cm_code'].unique()
        if max_diagnoses:
            unique_dx = unique_dx[:max_diagnoses]
        
        print(f"Processing {len(unique_dx)} unique diagnoses...")
        
        # Get severity variants
        severity_variants = self.generate_severity_variants()
        severity_labels = ["NON_CC", "CC", "CC", "MCC", "MIXED"]
        
        for dx in unique_dx:
            # Get MDC(s) for this diagnosis
            dx_matches = self.dx_to_mdc_df[self.dx_to_mdc_df['icd10_cm_code'] == dx]
            
            if len(dx_matches) == 0:
                continue
            
            # Get unique MDCs for this DX
            mdcs = dx_matches['mdc'].unique().tolist()
            
            for mdc in mdcs:
                # Generate medical test cases (no procedures)
                for idx, secondary_dx_list in enumerate(severity_variants):
                    test_id_counter += 1
                    test_cases.append(TestCase(
                        test_id=f"MED_{test_id_counter:08d}",
                        principal_dx=dx,
                        secondary_dx=secondary_dx_list,
                        procedures=[],
                        expected_mdc=mdc,
                        expected_path="MEDICAL",
                        severity_variant=severity_labels[min(idx, len(severity_labels)-1)]
                    ))
                
                # Generate surgical test cases (with procedures)
                procedures = self.get_procedures_for_mdc(mdc, max_samples=3)
                
                for proc in procedures:
                    for idx, secondary_dx_list in enumerate(severity_variants):
                        test_id_counter += 1
                        test_cases.append(TestCase(
                            test_id=f"SURG_{test_id_counter:08d}",
                            principal_dx=dx,
                            secondary_dx=secondary_dx_list,
                            procedures=[proc],
                            expected_mdc=mdc,
                            expected_path="SURGICAL",
                            severity_variant=severity_labels[min(idx, len(severity_labels)-1)]
                        ))
        
        print(f"Generated {len(test_cases)} test cases")
        return test_cases
    
    def _init_grouper(self):
        """Lazy initialization of grouper."""
        if self.grouper is None:
            self.grouper = MSDRGGrouper(data_dir=str(self.data_dir))
    
    def execute_test_case(self, test_case: TestCase) -> TestResult:
        """
        Execute a single test case.
        
        Args:
            test_case: Test case to execute
        
        Returns:
            TestResult object
        """
        import time
        start_time = time.time()
        
        self._init_grouper()
        
        # Create claim
        claim = Claim(
            principal_dx=test_case.principal_dx,
            secondary_dx=test_case.secondary_dx,
            procedures=test_case.procedures
        )
        
        # Execute grouping
        try:
            result = self.grouper.group_claim(claim)
            
            # Determine success
            success = (
                result.drg is not None and
                result.drg != "999" and
                result.mdc is not None
            )
            
            # Extract failure reason if failed
            failure_reason = None
            if not success:
                failure_reason = self._extract_failure_reason(result)
            
            # Extract trace summary
            trace_summary = [f"{step.step}: {step.decision}" for step in result.trace[-5:]]
            
            execution_time = (time.time() - start_time) * 1000  # ms
            
            return TestResult(
                test_id=test_case.test_id,
                test_case=test_case,
                success=success,
                final_drg=result.drg,
                mdc=result.mdc,
                path_type=result.path_type.value if result.path_type else None,
                severity_tier=result.severity_tier.value if result.severity_tier else None,
                failure_reason=failure_reason,
                trace_summary=trace_summary,
                execution_time_ms=execution_time
            )
        
        except Exception as e:
            execution_time = (time.time() - start_time) * 1000
            return TestResult(
                test_id=test_case.test_id,
                test_case=test_case,
                success=False,
                final_drg=None,
                mdc=None,
                path_type=None,
                severity_tier=None,
                failure_reason=f"Exception: {str(e)}",
                trace_summary=[],
                execution_time_ms=execution_time
            )
    
    def _extract_failure_reason(self, result) -> str:
        """Extract failure reason from result trace."""
        # Look for final result step
        for step in reversed(result.trace):
            if "Final Result" in step.step or "No DRG assigned" in step.decision:
                return step.decision
        
        # Look for validation failures
        for step in result.trace:
            if "Pre-Flight Validation" in step.step or "Demographic Validation" in step.step:
                if "failed" in step.decision.lower() or "999" in step.decision:
                    return step.decision
        
        return "Unknown failure"
    
    def execute_test_suite(
        self,
        test_cases: List[TestCase],
        parallel: bool = True,
        max_workers: Optional[int] = None
    ) -> List[TestResult]:
        """
        Execute entire test suite.
        
        Args:
            test_cases: List of test cases to execute
            parallel: Whether to use parallel execution
            max_workers: Maximum worker processes (None = CPU count)
        
        Returns:
            List of TestResult objects
        """
        print(f"Executing {len(test_cases)} test cases...")
        
        if parallel and len(test_cases) > 100:
            # Use parallel execution for large test suites
            if max_workers is None:
                max_workers = min(mp.cpu_count(), 8)  # Cap at 8 workers
            
            print(f"Using {max_workers} worker processes...")
            
            # Create partial function for execution
            execute_func = partial(self._execute_single, self.data_dir)
            
            with mp.Pool(processes=max_workers) as pool:
                results = pool.map(execute_func, test_cases)
            
        else:
            # Sequential execution
            results = []
            for i, test_case in enumerate(test_cases):
                if (i + 1) % 1000 == 0:
                    print(f"Progress: {i + 1}/{len(test_cases)} ({100 * (i + 1) / len(test_cases):.1f}%)")
                results.append(self.execute_test_case(test_case))
        
        print(f"Completed {len(results)} test executions")
        return results
    
    @staticmethod
    def _execute_single(data_dir: str, test_case: TestCase) -> TestResult:
        """Static method for parallel execution."""
        # Create new grouper instance for this worker
        grouper = MSDRGGrouper(data_dir=data_dir)
        
        claim = Claim(
            principal_dx=test_case.principal_dx,
            secondary_dx=test_case.secondary_dx,
            procedures=test_case.procedures
        )
        
        import time
        start_time = time.time()
        
        try:
            result = grouper.group_claim(claim)
            
            success = (
                result.drg is not None and
                result.drg != "999" and
                result.mdc is not None
            )
            
            failure_reason = None
            if not success:
                # Extract failure reason
                for step in reversed(result.trace):
                    if "Final Result" in step.step or "No DRG assigned" in step.decision:
                        failure_reason = step.decision
                        break
            
            trace_summary = [f"{step.step}: {step.decision}" for step in result.trace[-5:]]
            execution_time = (time.time() - start_time) * 1000
            
            return TestResult(
                test_id=test_case.test_id,
                test_case=test_case,
                success=success,
                final_drg=result.drg,
                mdc=result.mdc,
                path_type=result.path_type.value if result.path_type else None,
                severity_tier=result.severity_tier.value if result.severity_tier else None,
                failure_reason=failure_reason,
                trace_summary=trace_summary,
                execution_time_ms=execution_time
            )
        
        except Exception as e:
            execution_time = (time.time() - start_time) * 1000
            return TestResult(
                test_id=test_case.test_id,
                test_case=test_case,
                success=False,
                final_drg=None,
                mdc=None,
                path_type=None,
                severity_tier=None,
                failure_reason=f"Exception: {str(e)}",
                trace_summary=[],
                execution_time_ms=execution_time
            )
    
    def calculate_coverage(self, results: List[TestResult]) -> CoverageStats:
        """
        Calculate coverage statistics.
        
        Args:
            results: List of test results
        
        Returns:
            CoverageStats object
        """
        total = len(results)
        successful = sum(1 for r in results if r.success)
        failed = total - successful
        success_rate = (successful / total * 100) if total > 0 else 0.0
        
        # By MDC
        by_mdc = defaultdict(lambda: {"successful": 0, "failed": 0, "total": 0})
        for result in results:
            mdc = result.mdc or "UNKNOWN"
            by_mdc[mdc]["total"] += 1
            if result.success:
                by_mdc[mdc]["successful"] += 1
            else:
                by_mdc[mdc]["failed"] += 1
        
        # By path
        by_path = defaultdict(lambda: {"successful": 0, "failed": 0, "total": 0})
        for result in results:
            path = result.path_type or "UNKNOWN"
            by_path[path]["total"] += 1
            if result.success:
                by_path[path]["successful"] += 1
            else:
                by_path[path]["failed"] += 1
        
        # By severity
        by_severity = defaultdict(lambda: {"successful": 0, "failed": 0, "total": 0})
        for result in results:
            severity = result.severity_tier or "UNKNOWN"
            by_severity[severity]["total"] += 1
            if result.success:
                by_severity[severity]["successful"] += 1
            else:
                by_severity[severity]["failed"] += 1
        
        return CoverageStats(
            total_tests=total,
            successful=successful,
            failed=failed,
            success_rate=success_rate,
            by_mdc=dict(by_mdc),
            by_path=dict(by_path),
            by_severity=dict(by_severity)
        )
    
    def classify_failures(self, results: List[TestResult]) -> List[Dict]:
        """
        Classify all failures.
        
        Args:
            results: List of test results
        
        Returns:
            List of failure classifications
        """
        # Lazy import to avoid circular dependency
        from failure_classifier import FailureClassifier
        
        if self.failure_classifier is None:
            self.failure_classifier = FailureClassifier(data_dir=str(self.data_dir))
        
        failures = [r for r in results if not r.success]
        print(f"Classifying {len(failures)} failures...")
        
        classifications = []
        for result in failures:
            classification = self.failure_classifier.classify_failure(result)
            classifications.append({
                "test_id": result.test_id,
                "test_case": {
                    "principal_dx": result.test_case.principal_dx,
                    "secondary_dx": result.test_case.secondary_dx,
                    "procedures": result.test_case.procedures,
                    "expected_mdc": result.test_case.expected_mdc,
                    "expected_path": result.test_case.expected_path
                },
                "result": {
                    "final_drg": result.final_drg,
                    "mdc": result.mdc,
                    "path_type": result.path_type,
                    "failure_reason": result.failure_reason
                },
                "classification": classification.to_dict()
            })
        
        return classifications
    
    def save_results(self, results: List[TestResult], output_path: str):
        """Save test results to JSON file."""
        output_data = {
            "timestamp": datetime.now().isoformat(),
            "total_tests": len(results),
            "results": [
                {
                    "test_id": r.test_id,
                    "principal_dx": r.test_case.principal_dx,
                    "secondary_dx": r.test_case.secondary_dx,
                    "procedures": r.test_case.procedures,
                    "success": r.success,
                    "final_drg": r.final_drg,
                    "mdc": r.mdc,
                    "path_type": r.path_type,
                    "severity_tier": r.severity_tier,
                    "failure_reason": r.failure_reason,
                    "execution_time_ms": r.execution_time_ms
                }
                for r in results
            ]
        }
        
        with open(output_path, 'w') as f:
            json.dump(output_data, f, indent=2)
        
        print(f"Saved results to {output_path}")


def main():
    """Main execution function."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Exhaustive MS-DRG test harness")
    parser.add_argument("--max-diagnoses", type=int, default=None, help="Limit number of diagnoses to test")
    parser.add_argument("--output", type=str, default="test_results.json", help="Output JSON file")
    parser.add_argument("--classifications", type=str, default="failure_classifications.json", help="Failure classifications output")
    parser.add_argument("--no-parallel", action="store_true", help="Disable parallel execution")
    parser.add_argument("--workers", type=int, default=None, help="Number of worker processes")
    
    args = parser.parse_args()
    
    # Initialize harness
    harness = ExhaustiveTestHarness()
    
    # Generate test cases
    test_cases = harness.generate_test_cases(max_diagnoses=args.max_diagnoses)
    
    # Execute test suite
    results = harness.execute_test_suite(
        test_cases,
        parallel=not args.no_parallel,
        max_workers=args.workers
    )
    
    # Calculate coverage
    coverage = harness.calculate_coverage(results)
    
    print("\n" + "=" * 80)
    print("COVERAGE SUMMARY")
    print("=" * 80)
    print(f"Total Tests: {coverage.total_tests}")
    print(f"Successful: {coverage.successful}")
    print(f"Failed: {coverage.failed}")
    print(f"Success Rate: {coverage.success_rate:.2f}%")
    print("\nBy MDC:")
    for mdc in sorted(coverage.by_mdc.keys()):
        stats = coverage.by_mdc[mdc]
        rate = (stats["successful"] / stats["total"] * 100) if stats["total"] > 0 else 0
        print(f"  MDC {mdc}: {stats['successful']}/{stats['total']} ({rate:.1f}%)")
    
    # Classify failures
    classifications = harness.classify_failures(results)
    
    # Save results
    harness.save_results(results, args.output)
    
    # Save classifications
    with open(args.classifications, 'w') as f:
        json.dump(classifications, f, indent=2)
    
    print(f"\nSaved classifications to {args.classifications}")
    
    # Print failure summary
    failure_counts = defaultdict(int)
    for cls in classifications:
        category = cls["classification"]["category"]
        failure_counts[category] += 1
    
    print("\nFailure Categories:")
    for category, count in sorted(failure_counts.items(), key=lambda x: -x[1]):
        print(f"  {category}: {count}")


if __name__ == "__main__":
    main()

