"""Derived series against official DANE values. Fixture extracted from the real store (2026-10)."""

from atlas_finance.fixed_income.derived import ipc_variations, policy_changes

INDEX = """2023-12=137.72 2024-01=138.98 2024-02=140.49 2024-03=141.48 2024-04=142.32
2024-05=142.92 2024-06=143.38 2024-07=143.67 2024-08=143.67 2024-09=144.02 2024-10=143.83
2024-11=144.22 2024-12=144.88 2025-01=146.24 2025-02=147.9 2025-03=148.68 2025-04=149.66
2025-05=150.14 2025-06=150.3 2025-07=150.71 2025-08=150.99 2025-09=151.48 2025-10=151.76
2025-11=151.87 2025-12=152.27 2026-01=154.07 2026-02=155.73 2026-03=156.94 2026-04=158.17
2026-05=158.91 2026-06=159.53 2026-07=159.79 2026-08=160.42"""
MONTHLY = """2024-01=0.92 2024-02=1.09 2024-03=0.7 2024-04=0.59 2024-05=0.43 2024-06=0.32
2024-07=0.2 2024-08=0.0 2025-01=0.94 2025-02=1.14 2025-03=0.52 2025-04=0.66 2025-05=0.32
2025-06=0.1 2025-07=0.28 2025-08=0.19 2026-01=1.18 2026-02=1.08 2026-03=0.78 2026-04=0.78
2026-05=0.47 2026-06=0.39 2026-07=0.17 2026-08=0.39"""
ANNUAL = """2025-01=5.22 2025-02=5.28 2025-03=5.09 2025-04=5.16 2025-05=5.05 2025-06=4.82
2025-07=4.9 2025-08=5.1 2026-01=5.35 2026-02=5.29 2026-03=5.56 2026-04=5.68 2026-05=5.84
2026-06=6.14 2026-07=6.03 2026-08=6.24"""


def pairs(text):
    return {k: float(v) for k, v in (item.split("=") for item in text.split())}


def rows():
    return [
        {"series": "ipc_index", "observed_on": f"{k}-15", "value": v}
        for k, v in pairs(INDEX).items()
    ]


def test_ipc_variations_match_official_values_within_two_basis_points():
    result = ipc_variations(rows())
    for kind, official in (("monthly", MONTHLY), ("annual", ANNUAL)):
        derived = {p["date"][:7]: p for p in result[kind]}
        checked = 0
        for month, value in pairs(official).items():
            if month in derived:
                checked += 1
                assert abs(derived[month]["value"] - value) <= 0.02, (kind, month)
        assert checked >= 16
        assert all(p["derived"] is True and p["unit"] == "percent" for p in result[kind])


def test_variations_need_adjacent_months_and_ignore_other_series():
    index = [
        {"series": "ipc_index", "observed_on": "2025-01-31", "value": 100.0},
        {"series": "ipc_index", "observed_on": "2025-03-31", "value": 102.0},
        {"series": "ipc_index", "observed_on": "2026-03-31", "value": 105.06},
        {"series": "ipc_annual", "observed_on": "2026-04-30", "value": 9.0},
    ]
    result = ipc_variations(index)
    assert result["monthly"] == []
    assert [(p["date"], round(p["value"], 2)) for p in result["annual"]] == [("2026-03-31", 3.0)]


def test_policy_changes_list_only_changes_in_basis_points():
    rows = [
        {"series": "policy_rate", "observed_on": "2026-06-30", "value": 11.25},
        {"series": "policy_rate", "observed_on": "2026-07-01", "value": 12.0},
        {"series": "policy_rate", "observed_on": "2026-07-02", "value": 12.0},
        {"series": "policy_rate", "observed_on": "2026-10-01", "value": 12.25},
    ]
    assert policy_changes(rows) == [
        {"date": "2026-07-01", "from": 11.25, "to": 12.0, "bp": 75.0},
        {"date": "2026-10-01", "from": 12.0, "to": 12.25, "bp": 25.0},
    ]
    assert policy_changes(rows[:1]) == []
