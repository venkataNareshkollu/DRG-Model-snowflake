import pytest

from engine import MSDRGGrouper
from models import Claim


def test_surgical_final_drg_failure_falls_back_to_999(monkeypatch):
    grouper = MSDRGGrouper()

    # Force final DRG resolver to raise, to verify fail-closed behavior.
    def boom(*args, **kwargs):
        raise ValueError("synthetic failure")

    monkeypatch.setattr(grouper, "final_drg_resolver", type("x", (), {"resolve_surgical_final_drg": boom})())

    claim = Claim(principal_dx="I213", secondary_dx=["J9601"], procedures=["027034Z"])
    result = grouper.group_claim(claim)

    assert result.drg == "999", "Final DRG resolution errors must fail closed to 999"


def test_medical_missing_mapping_falls_back_to_999():
    grouper = MSDRGGrouper()
    claim = Claim(principal_dx="ZZZ9999", secondary_dx=[], procedures=[])
    result = grouper.group_claim(claim)
    assert result.drg == "999", "Missing medical mapping must fail closed to 999"


