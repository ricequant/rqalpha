import pandas as pd
import pytest

from rqalpha.mod.rqalpha_mod_sys_analyser.report.report import _returns, _yearly_indicators


def test_yearly_excess_win_rates_use_previous_year_end_nav():
    dates = pd.to_datetime(["2023-12-22", "2023-12-29", "2024-01-05", "2024-01-12", "2024-02-02"])
    portfolio = pd.Series([1.05, 1.50, 1.35, 1.32, 1.31], index=dates)
    benchmark = pd.Series([1.02, 1.10, 1.11, 1.13, 1.12], index=dates)

    indicators = _yearly_indicators(
        portfolio, _returns(portfolio), benchmark, _returns(benchmark),
        {2023: 0.0, 2024: 0.0}, pd.Series(dtype=float), pd.DataFrame(),
    )

    # Despite its higher NAV, the portfolio loses both January weeks and wins only in February.
    assert indicators["weekly_excess_win_rate"] == pytest.approx([1.0, 1 / 3])
    assert indicators["monthly_excess_win_rate"] == pytest.approx([1.0, 1 / 2])
