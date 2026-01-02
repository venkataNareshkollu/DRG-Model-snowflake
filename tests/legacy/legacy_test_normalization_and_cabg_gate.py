import pytest

from engine import MSDRGGrouper
from models import Claim, PathType


def test_j9600_normalizes_and_maps_mdc():
    g = MSDRGGrouper()
    claim = Claim(principal_dx="J96.00", secondary_dx=[], procedures=[])
    res = g.group_claim(claim)
    assert res.mdc is not None, "J96.00 should map to an MDC after code normalization"
    assert res.drg != "999", "J96.00 should not fail closed purely due to formatting"


def test_cabg_candidate_not_blocked_with_bypass():
    g = MSDRGGrouper()
    # CABG code 0210093 should satisfy bypass check
    claim = Claim(principal_dx="I25.10", secondary_dx=[], procedures=["0210093"])
    res = g.group_claim(claim)
    assert res.path_type == PathType.SURGICAL
    assert res.drg != "999", "CABG with bypass should proceed through hierarchy"


def test_pre_mdc_pcs_hits_pre_mdc():
    g = MSDRGGrouper()
    # ECMO PCS commonly listed in Pre-MDC (DRG 003)
    claim = Claim(principal_dx="J96.00", secondary_dx=[], procedures=["5A1955Z"])
    res = g.group_claim(claim)
    assert res.path_type == PathType.PRE_MDC
    assert res.drg != "999", "Pre-MDC PCS should route to Pre-MDC DRG"


def test_pci_without_bypass_not_allowed_into_cabg():
    g = MSDRGGrouper()
    claim = Claim(principal_dx="I21.3", secondary_dx=["J96.01"], procedures=["027034Z"])
    res = g.group_claim(claim)
    assert res.drg not in {"231", "232", "233", "234", "235", "236"}, "PCI without bypass must not land in CABG DRGs"
    # It may fail closed (999) if no valid PCI mapping is present


