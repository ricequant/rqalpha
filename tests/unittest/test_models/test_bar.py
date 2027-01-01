from datetime import date, datetime
from types import SimpleNamespace

import numpy as np

from rqalpha.const import EXECUTION_PHASE, MARKET
from rqalpha.core.execution_context import ExecutionContext
from rqalpha.data.base_data_source.data_source import BaseDataSource
from rqalpha.environment import Environment
from rqalpha.model.bar import BarMap, BarObject, NANDict, PartialBarObject
from rqalpha.model.instrument import Instrument


DAY_BAR_DTYPE = np.dtype([
    ("datetime", np.uint64),
    ("open", np.float64),
    ("close", np.float64),
    ("high", np.float64),
    ("low", np.float64),
    ("volume", np.float64),
    ("total_turnover", np.float64),
    ("limit_up", np.float64),
    ("limit_down", np.float64),
])


def _make_instrument(order_book_id="000001.XSHE"):
    return Instrument(
        {
            "order_book_id": order_book_id,
            "symbol": "PINGAN",
            "type": "CS",
            "exchange": "XSHE",
            "listed_date": "1991-04-03",
            "round_lot": 100,
        },
        market=MARKET.CN,
    )


def _make_open_auction_ds(day_bar):
    ds = object.__new__(BaseDataSource)
    ds._all_day_bars_of = lambda instrument: day_bar
    return ds


def test_partial_bar_isnan_and_repr_for_valid_open_auction_bar(monkeypatch):
    ins = _make_instrument()
    trading_dt = datetime(2024, 1, 2, 9, 25)
    env = SimpleNamespace(
        trading_dt=trading_dt,
        calendar_dt=trading_dt,
        get_universe=lambda: {ins.order_book_id},
    )
    monkeypatch.setattr(Environment, "_env", env)

    day_bar = np.array(
        [(20240102000000, 10.5, 10.8, 11.0, 10.2, 100000.0, 1050000.0, 11.55, 9.45)],
        dtype=DAY_BAR_DTYPE,
    )
    raw_bar = _make_open_auction_ds(day_bar).get_open_auction_bar(ins, date(2024, 1, 2))
    bar = PartialBarObject(ins, raw_bar)

    assert not bar.isnan
    assert bar.open == 10.5
    assert bar.last == 10.5
    assert bar.datetime == datetime(2024, 1, 2, 0, 0)
    assert "000001.XSHE" in repr(bar)


def test_partial_bar_isnan_and_datetime_for_missing_open_auction_bar(monkeypatch):
    ins = _make_instrument()
    trading_dt = datetime(2024, 1, 2, 9, 25)
    env = SimpleNamespace(
        trading_dt=trading_dt,
        calendar_dt=trading_dt,
        get_universe=lambda: {ins.order_book_id},
    )
    monkeypatch.setattr(Environment, "_env", env)

    raw_bar = _make_open_auction_ds(np.empty(0, dtype=DAY_BAR_DTYPE)).get_open_auction_bar(
        ins, date(2024, 1, 2)
    )
    bar = PartialBarObject(ins, raw_bar)

    assert bar.isnan
    assert np.isnan(bar.open)
    assert np.isnan(bar.last)
    assert bar.datetime == datetime.min
    assert "000001.XSHE" in repr(bar)


def test_bar_map_open_auction_bar_isnan(monkeypatch):
    ins = _make_instrument()
    trading_dt = datetime(2024, 1, 2, 0, 0)
    raw_bar = _make_open_auction_ds(np.empty(0, dtype=DAY_BAR_DTYPE)).get_open_auction_bar(
        ins, date(2024, 1, 2)
    )
    data_proxy = SimpleNamespace(
        instrument=lambda key: ins if key == ins.order_book_id else None,
        get_open_auction_bar=lambda oid, dt: PartialBarObject(ins, raw_bar),
        get_bar=lambda oid, dt, freq: BarObject(ins, NANDict, dt),
    )
    env = SimpleNamespace(
        trading_dt=trading_dt,
        calendar_dt=trading_dt,
        get_universe=lambda: {ins.order_book_id},
    )
    monkeypatch.setattr(Environment, "_env", env)

    bar_map = BarMap(data_proxy, "1d")
    bar_map.update_dt(trading_dt)
    with ExecutionContext(EXECUTION_PHASE.OPEN_AUCTION):
        bar = bar_map[ins.order_book_id]
        assert isinstance(bar, PartialBarObject)
        assert bar.isnan
        assert bar.datetime == datetime.min


def test_partial_bar_isnan_fallback_without_last_key(monkeypatch):
    ins = _make_instrument()
    trading_dt = datetime(2024, 1, 2, 9, 25)
    env = SimpleNamespace(trading_dt=trading_dt, calendar_dt=trading_dt)
    monkeypatch.setattr(Environment, "_env", env)

    bar_dict = {
        "datetime": 20240102092500,
        "open": 10.2,
        "limit_up": 11.0,
        "limit_down": 9.0,
        "volume": 5000.0,
        "total_turnover": 51000.0,
    }
    bar = PartialBarObject(ins, bar_dict)
    assert not bar.isnan
    assert bar.datetime == datetime(2024, 1, 2, 9, 25, 0)


def test_bar_object_isnan_non_regression(monkeypatch):
    ins = _make_instrument()
    env = SimpleNamespace(trading_dt=datetime(2024, 1, 2, 15, 0))
    monkeypatch.setattr(Environment, "_env", env)

    raw = np.array(
        [(20240102150000, 10.0, 10.5, 11.0, 9.8, 10000.0, 102500.0, 11.0, 9.0)],
        dtype=DAY_BAR_DTYPE,
    )[0]
    valid_bar = BarObject(ins, raw)
    nan_bar = BarObject(ins, NANDict, datetime(2024, 1, 2, 15, 0))
    nan_bar_no_dt = BarObject(ins, NANDict, None)

    assert not valid_bar.isnan
    assert nan_bar.isnan
    assert nan_bar_no_dt.isnan
    assert nan_bar_no_dt.datetime == datetime.min
