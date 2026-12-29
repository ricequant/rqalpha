# -*- coding: utf-8 -*-
# 版权所有 2019 深圳米筐科技有限公司（下称“米筐科技”）
#
# 除非遵守当前许可，否则不得使用本软件。
#
#     * 非商业用途（非商业用途指个人出于非商业目的使用本软件，或者高校、研究所等非营利机构出于教育、科研等目的使用本软件）：
#         遵守 Apache License 2.0（下称“Apache 2.0 许可”），
#         您可以在以下位置获得 Apache 2.0 许可的副本：http://www.apache.org/licenses/LICENSE-2.0。
#         除非法律有要求或以书面形式达成协议，否则本软件分发时需保持当前许可“原样”不变，且不得附加任何条件。
#
#     * 商业用途（商业用途指个人出于任何商业目的使用本软件，或者法人或其他组织出于任何目的使用本软件）：
#         未经米筐科技授权，任何个人不得出于任何商业目的使用本软件（包括但不限于向第三方提供、销售、出租、出借、转让本软件、
#         本软件的衍生产品、引用或借鉴了本软件功能或源代码的产品或服务），任何法人或其他组织不得出于任何目的使用本软件，
#         否则米筐科技有权追究相应的知识产权侵权责任。
#         在此前提下，对本软件的使用同样需要遵守 Apache 2.0 许可，Apache 2.0 许可与本许可冲突之处，以本许可为准。
#         详细的授权流程，请联系 public@ricequant.com 获取。

import os
import re
from typing import Dict, Optional
import datetime

import numpy
import pandas
from collections import ChainMap, defaultdict
from pandas import Series, DataFrame

from rqrisk import Risk
from rqrisk import DAILY, WEEKLY, MONTHLY
from rqalpha.environment import Environment
from rqalpha.utils import resample_monthly
from rqalpha.utils.exception import EnvironmentNotInitialized
from rqalpha.const import DAYS_CNT

from rqalpha.mod.rqalpha_mod_sys_analyser.plot.utils import max_dd as _max_dd
from rqalpha.mod.rqalpha_mod_sys_analyser.report.excel_template import generate_xlsx_reports
from rqalpha.mod.rqalpha_mod_sys_analyser.utils import all_trades_are_equities


def _returns(unit_net_value: Series, initial_nav: float = 1.0):
    return (unit_net_value / unit_net_value.shift(1).fillna(initial_nav)).fillna(0) - 1


def _calc_trade_values(trades: DataFrame) -> Series:
    return trades["last_price"] * trades["last_quantity"]


def _yearly_indicators(
        p_nav: Series,
        p_returns: Series,
        b_nav: Optional[Series],
        b_returns: Optional[Series],
        risk_free_rates: Dict,
        market_values: Series,
        trades: DataFrame,
):
    data = defaultdict(list)
    can_calc_turnover = all_trades_are_equities(trades)
    previous_p_nav = previous_b_nav = 1.0

    for year, p_year_returns in p_returns.groupby(p_returns.index.year):  # noqa
        year_slice = p_returns.index.year == year  # noqa
        if b_nav is not None:
            b_year_returns = b_returns[year_slice]
            p_year_nav = p_nav[year_slice]
            b_year_nav = b_nav[year_slice]

            # 首周和首月从上一年末净值起算，避免计入往年的收益。
            # 周胜率
            weekly_p_returns = _returns(p_year_nav.resample("W").last().dropna(), previous_p_nav)
            weekly_b_returns = _returns(b_year_nav.resample("W").last().dropna(), previous_b_nav)
            weekly_risk = Risk(weekly_p_returns, weekly_b_returns, risk_free_rates[year], period=WEEKLY)
            weekly_excess_win_rate = weekly_risk.excess_win_rate

            # 月胜率
            monthly_p_returns = _returns(resample_monthly(p_year_nav).last().dropna(), previous_p_nav)
            monthly_b_returns = _returns(resample_monthly(b_year_nav).last().dropna(), previous_b_nav)
            monthly_risk = Risk(monthly_p_returns, monthly_b_returns, risk_free_rates[year], period=MONTHLY)
            monthly_excess_win_rate = monthly_risk.excess_win_rate
            previous_p_nav = p_year_nav.iloc[-1]
            previous_b_nav = b_year_nav.iloc[-1]
        else:
            weekly_excess_win_rate = numpy.nan
            monthly_excess_win_rate = numpy.nan
            b_year_returns = Series(index=p_year_returns.index)
        excess_nav = (p_year_returns + 1).cumprod() / (b_year_returns + 1).cumprod()
        excess_max_dd = _max_dd(excess_nav.values, excess_nav.index)
        max_dd = _max_dd(p_nav[year_slice].values, p_nav[year_slice].index)
        try:
            trading_days_a_year = Environment.get_instance().trading_days_a_year
        except EnvironmentNotInitialized:
            trading_days_a_year = DAYS_CNT.TRADING_DAYS_A_YEAR
        risk = Risk(p_year_returns, b_year_returns, risk_free_rates[year], period=DAILY, trading_days_a_year=trading_days_a_year)
        if can_calc_turnover:
            year_market_values = market_values[market_values.index.year == year].dropna()
            year_trades = trades[trades.index.year == year]
            mean_market_value = year_market_values.mean()
            if len(year_market_values) > 0 and numpy.isfinite(mean_market_value) and mean_market_value != 0:
                turnover = _calc_trade_values(year_trades).sum() / mean_market_value / 2
                annualized_twoside_turnover = turnover * 2 * trading_days_a_year / len(year_market_values)
            else:
                annualized_twoside_turnover = numpy.nan
        else:
            annualized_twoside_turnover = numpy.nan
        data["year"].append(year)
        data["returns"].append(risk.return_rate)
        data["benchmark_returns"].append(risk.benchmark_return)
        data["geometric_excess_return"].append(risk.geometric_excess_return)
        data["geometric_excess_drawdown"].append(risk.geometric_excess_drawdown)
        data["geometric_excess_drawdown_days"].append((excess_max_dd.end_date - excess_max_dd.start_date).days)
        data["sharpe_ratio"].append(risk.sharpe)
        data["excess_sharpe"].append(risk.excess_sharpe)
        data["information_ratio"].append(risk.information_ratio)
        data["annualized_twoside_turnover"].append(annualized_twoside_turnover)
        data["annual_tracking_error"].append(risk.annual_tracking_error)
        data["weekly_excess_win_rate"].append(weekly_excess_win_rate)
        data["monthly_excess_win_rate"].append(monthly_excess_win_rate)
        data["excess_annual_volatility"].append(risk.excess_annual_volatility)
        data["annual_volatility"].append(risk.annual_volatility)
        data["max_drawdown"].append(risk.max_drawdown)
        data["max_drawdown_days"].append((max_dd.end_date - max_dd.start_date).days)
        data["alpha"].append(risk.alpha)
        data["beta"].append(risk.beta)
    return data


def _monthly_returns(p_returns: Series):
    data = DataFrame(index=p_returns.index.year.unique(), columns=list(range(1, 13)), dtype=float)
    for year, p_year_returns in p_returns.groupby(p_returns.index.year):
        for month, p_month_returns in p_year_returns.groupby(p_year_returns.index.month):
            data.loc[year, month] = (p_month_returns + 1).prod() - 1
    data["cum"] = ((data.fillna(0) + 1).cumprod(axis=1) - 1)[12]
    return ChainMap({str(c): data[c] for c in data.columns}, {"year": data.index})


def _monthly_geometric_excess_returns(p_returns: Series, b_returns: Optional[Series]):
    if b_returns is None:
        return {}
    data = DataFrame(index=p_returns.index.year.unique(), columns=list(range(1, 13)))
    for year, p_year_returns in p_returns.groupby(p_returns.index.year):
        for month, p_month_returns in p_year_returns.groupby(p_year_returns.index.month):
            b_month_returns = b_returns.loc[p_month_returns.index]
            data.loc[year, month] = (p_month_returns + 1).prod() / (b_month_returns + 1).prod() - 1
        b_year_returns = b_returns.loc[p_year_returns.index]
        data.loc[year, "cum"] = (p_year_returns + 1).prod() / (b_year_returns + 1).prod() - 1
    return ChainMap({str(c): data[c] for c in data.columns}, {"year": data.index})


def _gen_positions_weight(df):
    rename = {"{}%".format(i): "percent_{}".format(i) for i in [25, 50, 75]}
    return df.reset_index().rename(columns=rename).to_dict(orient="list")


def generate_report(result_dict, output_path):

    try:
        os.mkdir(output_path)
    except:
        pass

    summary = result_dict["summary"]
    portfolio = result_dict["portfolio"]
    p_nav = portfolio.unit_net_value
    p_returns = _returns(p_nav)
    market_values = portfolio.market_value if "market_value" in portfolio else Series(index=portfolio.index, dtype=float)
    trades = result_dict.get("trades", DataFrame())
    if "benchmark_portfolio" in result_dict:
        benchmark_portfolio = result_dict["benchmark_portfolio"]
        b_nav = benchmark_portfolio.unit_net_value
        b_returns = _returns(b_nav)
    else:
        b_nav = b_returns = None

    generate_dict = {
        "概览": summary,
        "年度指标": _yearly_indicators(
            p_nav, p_returns, b_nav, b_returns, result_dict["yearly_risk_free_rates"], market_values, trades
        ),
        "月度收益": _monthly_returns(p_returns),
        "月度超额收益（几何）": _monthly_geometric_excess_returns(p_returns, b_returns),
        "个股权重": _gen_positions_weight(result_dict["positions_weight"]),
    }
    if result_dict.get("pressure_test") is not None:
        generate_dict["压力测试"] = result_dict["pressure_test"].to_dict("list")
    generate_xlsx_reports(generate_dict, output_path)

    for name in ["portfolio", "stock_account", "future_account",
                 "stock_positions", "future_positions", "trades", "positions_weight"]:
        try:
            df = result_dict[name]
        except KeyError:
            continue

        # replace all date in dataframe as string
        if df.index.name == "date":
            df = df.reset_index()
            df["date"] = df["date"].apply(lambda x: x.strftime("%Y-%m-%d"))
            df = df.set_index("date")

        if pandas.__version__ >= '1.5.0':
            df.to_csv("{}/{}.csv".format(output_path, name), encoding='utf-8-sig', lineterminator='\n')
        else:
            # pandas 1.5.0 以下是 line_terminator
            df.to_csv("{}/{}.csv".format(output_path, name), encoding='utf-8-sig', line_terminator='\n')

if __name__ == "__main__":
    import pickle
    result = pickle.load(open("result.pkl", "rb"))
    generate_report(result, "..")
