import pytest

from engine import MSDRGGrouper
from models import Claim, SeverityTier, PathType


def _grouper():
    return MSDRGGrouper()


def test_golden_pci_des_with_cc():
    """Golden case: PCI with DES, CC secondary should group to 322."""
    grouper = _grouper()
    claim = Claim(
        principal_dx="I21.3",
        secondary_dx=["I50.9"],
        procedures=["027034Z"]
    )
    result = grouper.group_claim(claim)
    assert result.drg == "322"
    assert result.path_type == PathType.SURGICAL
    assert result.severity_tier == SeverityTier.CC


def test_mdc_missing_returns_999():
    grouper = _grouper()
    claim = Claim(principal_dx="ZZZ9999", secondary_dx=[], procedures=[])
    result = grouper.group_claim(claim)
    assert result.drg == "999"


def test_unrelated_or_routes_to_989():
    """OR procedure mapped to different MDC should route to unrelated OR DRG."""
    grouper = _grouper()
    claim = Claim(
        principal_dx="I21.3",  # MDC 05
        secondary_dx=[],
        procedures=["0B9830Z"]  # OR code mapped to MDC 04 only
    )
    result = grouper.group_claim(claim)
    assert result.drg == "989"
    assert result.path_type == PathType.SURGICAL


def test_poa_n_mcc_ignored():
    """MCC with POA='N' should not elevate severity."""
    grouper = _grouper()
    claim = Claim(
        principal_dx="I21.3",
        secondary_dx=["J9851", "I50.9"],  # J9851=MCC, I50.9=CC
        procedures=["027034Z"],
        poa_map={"J9851": "N", "I50.9": "Y"}
    )
    result = grouper.group_claim(claim)
    assert result.severity_tier == SeverityTier.CC  # MCC ignored, CC remains
    assert result.drg == "322"


def test_cc_exclusion_applied():
    """CC exclusion list should prevent MCC elevation for excluded pair."""
    grouper = _grouper()
    claim = Claim(
        principal_dx="I21.3",
        secondary_dx=["I2101"],  # MCC but excluded with PDx I21.3
        procedures=["027034Z"]
    )
    result = grouper.group_claim(claim)
    assert result.severity_tier == SeverityTier.NON_CC
    assert result.drg == "322"


def test_ob_drg_invalid_for_male():
    """Male patient assigned OB DRG should be forced to DRG 999."""
    grouper = _grouper()
    claim = Claim(
        principal_dx="O80",
        secondary_dx=[],
        procedures=[]
    )
    result = grouper.group_claim(claim, gender="M")
    assert result.drg == "999"

