import os
import sys
import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
CORE = os.path.join(ROOT, "core")
if CORE not in sys.path:
    sys.path.insert(0, CORE)

from core.engine import MSDRGGrouper  # noqa: E402
from core.models import Claim, SeverityTier, PathType  # noqa: E402


def make_grouper():
    return MSDRGGrouper()


def test_circulatory_medical_with_cc():
    """Medical AMI with CC should stay in MDC 05 medical path, not 98x/999."""
    g = make_grouper()
    claim = Claim(
        principal_dx="I21.3",
        secondary_dx=["I50.9"],
        procedures=[]
    )
    result = g.group_claim(claim)
    assert result.path_type == PathType.MEDICAL
    assert result.drg not in {"988", "989"}
    # If data is insufficient, fail-closed to 999; otherwise should stay in MDC 05 medical
    if result.drg != "999":
        assert result.mdc == "05"


def test_pci_or_case_hierarchy_or_fail_closed():
    """PCI with PCS 027034Z: valid DRG if hierarchy resolves; else DRG 999, never 981-989."""
    g = make_grouper()
    claim = Claim(
        principal_dx="I21.3",
        secondary_dx=[],
        procedures=["027034Z"]
    )
    result = g.group_claim(claim)
    assert result.path_type == PathType.SURGICAL
    assert result.drg not in {"981", "982", "983", "987", "988", "989"}
    if result.drg == "999":
        # Missing CMS mapping/hierarchy is acceptable but must fail closed
        return
    # If mapped, must be an MDC 05 surgical DRG (not unrelated OR)
    assert result.mdc == "05"


def test_missing_procedure_mapping_returns_999():
    g = make_grouper()
    claim = Claim(
        principal_dx="I21.3",
        secondary_dx=[],
        procedures=["ZZZ9999"]  # not a valid PCS
    )
    result = g.group_claim(claim)
    assert result.drg == "999"


def test_mdc14_pregnancy_guardrail():
    """Pregnancy cases must not route to unrelated OR; missing mapping -> 999."""
    g = make_grouper()
    claim = Claim(
        principal_dx="O13.4",
        secondary_dx=["Z370"],
        procedures=["10E0XZZ", "0KQM0ZZ"]  # pregnancy-related OR codes
    )
    result = g.group_claim(claim)
    assert result.drg not in {"981", "982", "983", "987", "988", "989"}
    if result.drg == "999":
        return
    assert result.mdc == "14"
    assert result.path_type == PathType.SURGICAL
    assert result.drg not in {"981", "982", "983", "987", "988", "989"}
    if result.drg == "999":
        # Acceptable if mapping/hierarchy missing; must fail closed
        return


def test_poa_excludes_cc():
    """CC with POA=N must not elevate severity."""
    g = make_grouper()
    claim = Claim(
        principal_dx="I21.3",
        secondary_dx=["I50.9", "J85.1"],  # J851 MCC, I509 CC
        procedures=[]
    )
    result = g.group_claim(claim, poa_map={"I50.9": "N", "J85.1": "N"})
    if result.drg == "999":
        return
    assert result.severity_tier == SeverityTier.NON_CC


def test_pre_mdc_terminates_early():
    """ECMO/trach/transplant should assign Pre-MDC DRG and skip MDC routing."""
    g = make_grouper()
    claim = Claim(
        principal_dx="I120",  # present in pre_mdc_rules.csv
        secondary_dx=[],
        procedures=[]
    )
    result = g.group_claim(claim)
    assert result.path_type == PathType.PRE_MDC
    assert result.drg not in {"981", "982", "983", "987", "988", "989"}
    assert result.drg != "999"

