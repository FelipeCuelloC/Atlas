import math

import pytest

from atlas_finance.economic_brain import cumulative_hazards, exposure_expectation, scenario_risk


def test_first_occurrence_horizons_are_cumulative_and_unsupported_is_null():
    result = cumulative_hazards([0.01] * 24, [6, 12, 24, 48])
    assert result[6] == pytest.approx(1 - 0.99**6)
    assert result[6] < result[12] < result[24]
    assert result[48] is None


@pytest.mark.parametrize("hazards", [[math.nan], [-0.1], [1.1]])
def test_bad_hazard_is_rejected(hazards):
    with pytest.raises(ValueError):
        cumulative_hazards(hazards, [6])


def test_missing_weight_stays_visible_and_does_not_become_global_probability():
    result = exposure_expectation({"US": 0.4, "CN": 0.6}, {"US": 0.2})
    assert result["coverage"] == 0.4
    assert result["expected_exposed_weight"] == pytest.approx(0.08)
    assert result["global_event_probability"] is None


def test_joint_scenarios_distinguish_terminal_loss_from_path_loss_and_scale_dollars():
    paths = [[1, 0.7, 1.1], [1, 1.05, 0.95]]
    result = scenario_risk([0.25, 0.75], paths, capital_usd=500, cost_bps=0)
    assert result["terminal_loss_probability"] == 0.75
    assert result["initial_loss_20_probability"] == 0.25
    assert result["expected_terminal_usd"] == pytest.approx(493.75)
    assert scenario_risk([0.25, 0.75], paths, capital_usd=1000, cost_bps=0)[
        "expected_terminal_usd"
    ] == pytest.approx(987.5)


def test_overlapping_or_incomplete_scenario_mixture_is_rejected():
    with pytest.raises(ValueError):
        scenario_risk([0.7, 0.7], [[1, 0.8], [1, 1.1]], capital_usd=500, cost_bps=5)
