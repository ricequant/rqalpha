from datetime import date
from types import SimpleNamespace

import numpy as np
import openpyxl
import pandas as pd
import pytest

from rqalpha.const import EXIT_CODE
from rqalpha.environment import Environment
from rqalpha.mod.rqalpha_mod_sys_analyser.mod import AnalyserMod
from rqalpha.mod.rqalpha_mod_sys_analyser.report.report import generate_report


TRADING_DATES = [
    date(2024, 1, 4),
    date(2024, 1, 5),
    date(2024, 1, 8),
    date(2024, 1, 9),
    date(2024, 1, 10),
    date(2024, 2, 8),
]


class FakeDataProxy:
    def get_trading_dates(self, start_date, end_date):
        return pd.DatetimeIndex([d for d in TRADING_DATES if start_date <= d <= end_date])

    def get_risk_free_rate(self, start_date, end_date):
        return 0.0

    def instrument_not_none(self, order_book_id):
        return SimpleNamespace(symbol=order_book_id)


class FakePlotStore:
    def get_plots(self):
        return {}


class FakeAccount:
    def __init__(self, account_type):
        self.type = account_type

    def get_positions(self):
        return []


def _make_env(benchmark):
    portfolio = SimpleNamespace(
        cash=100000.0,
        total_value=108000.0,
        market_value=80000.0,
        unit_net_value=1.08,
        units=100000.0,
        static_unit_net_value=1.08,
        total_returns=0.08,
        annualized_returns=0.08,
        daily_returns=0.0,
        daily_pnl=0.0,
        accounts={"STOCK": FakeAccount("STOCK")},
    )
    config = SimpleNamespace(
        base=SimpleNamespace(
            start_date=date(2024, 1, 4),
            end_date=date(2024, 2, 8),
            strategy_file="test_strategy.py",
            run_type=SimpleNamespace(value="BACKTEST"),
            accounts={"STOCK": 100000.0},
        )
    )
    return SimpleNamespace(
        config=config,
        data_proxy=FakeDataProxy(),
        portfolio=portfolio,
        trading_days_a_year=252,
    )


def _run_tear_down(benchmark):
    env = _make_env(benchmark)
    analyser = AnalyserMod()
    analyser._enabled = True
    analyser._env = env
    analyser._benchmark = [(benchmark, 1.0)] if benchmark else None
    analyser._plot_store = FakePlotStore()
    analyser._mod_config = SimpleNamespace(
        strategy_name=None,
        output_file=None,
        report_save_path=None,
        plot=False,
        plot_save_file=None,
        plot_config=SimpleNamespace(weekly_indicators=False, open_close_points=False),
    )

    # Include a pre-window date (2024-01-04) with NAV != 1.0, then drop -10% for portfolio
    # and -20% for benchmark across 2024-01-05..2024-02-08.
    p_navs = [1.20, 1.15, 1.12, 1.10, 1.09, 1.08]
    b_navs = [1.10, 1.04, 1.00, 0.96, 0.92, 0.88]
    setattr(analyser, "_benchmark_daily_returns", np.zeros(len(TRADING_DATES)))
    for d, p_nav, b_nav in zip(TRADING_DATES, p_navs, b_navs):
        analyser._portfolio_daily_returns.append(0.0)
        analyser._daily_pnl.append(0.0)
        analyser._sub_accounts["STOCK"].append({
            "date": d,
            "cash": 100000.0,
            "transaction_cost": 0.0,
            "market_value": 80000.0,
            "total_value": p_nav * 100000.0,
        })
        analyser._total_portfolios.append({
            "date": d,
            "cash": 100000.0,
            "total_value": p_nav * 100000.0,
            "market_value": 80000.0,
            "unit_net_value": p_nav,
            "units": 100000.0,
            "static_unit_net_value": p_nav,
        })
        analyser._total_benchmark_portfolios.append({
            "date": d,
            "unit_net_value": b_nav,
        })

    return analyser.tear_down(EXIT_CODE.EXIT_SUCCESS)


def test_pressure_test_uses_benchmark_portfolio_when_benchmark_configured(monkeypatch):
    monkeypatch.setattr(Environment, "_env", _make_env("000300.XSHG"))
    result = _run_tear_down("000300.XSHG")

    assert "benchmark_portfolio" in result
    assert "pressure_test" in result
    pt = result["pressure_test"]
    assert list(pt["title"]) == ["小盘踩踏危机"]

    expected_p_return = 1.08 / 1.20 - 1.0
    expected_b_return = 0.88 / 1.10 - 1.0
    expected_excess_return = (1.0 + expected_p_return) / (1.0 + expected_b_return) - 1.0

    assert pt["returns"].iloc[0] == pytest.approx(expected_p_return)
    assert pt["geometric_excess_return"].iloc[0] == pytest.approx(expected_excess_return)
    assert pt["geometric_excess_drawdown"].iloc[0] == pytest.approx(0.0, abs=1e-12)


def test_pressure_test_report_sheet_contains_benchmark_excess_metrics(monkeypatch, tmp_path):
    monkeypatch.setattr(Environment, "_env", _make_env("000300.XSHG"))
    result = _run_tear_down("000300.XSHG")

    generate_report(result, str(tmp_path))

    wb = openpyxl.load_workbook(tmp_path / "summary.xlsx")
    ws = wb["压力测试"]
    headers = [ws.cell(1, col).value for col in range(1, 11)]
    row = dict(zip(headers, [ws.cell(2, col).value for col in range(1, 11)]))

    expected_p_return = 1.08 / 1.20 - 1.0
    expected_b_return = 0.88 / 1.10 - 1.0
    expected_excess_return = (1.0 + expected_p_return) / (1.0 + expected_b_return) - 1.0

    assert row["名称（标题）"] == "小盘踩踏危机"
    assert row["收益率"] == pytest.approx(expected_p_return)
    assert row["超额收益率（几何）"] == pytest.approx(expected_excess_return)
    assert row["超额最大回撤（几何）"] == pytest.approx(0.0, abs=1e-12)


def test_pressure_test_without_benchmark_keeps_portfolio_metrics(monkeypatch):
    env = _make_env(None)
    monkeypatch.setattr(Environment, "_env", env)
    result = _run_tear_down(None)

    assert "benchmark_portfolio" not in result
    pt = result["pressure_test"]
    assert list(pt["title"]) == ["小盘踩踏危机"]
    assert pt["returns"].iloc[0] == pytest.approx(1.08 / 1.20 - 1.0)
    assert pt["max_drawdown"].iloc[0] == pytest.approx(1.0 - 1.08 / 1.20)
