from datetime import datetime

import numpy as np
import pytest

from rqalpha.const import INSTRUMENT_TYPE, MARKET
from rqalpha.data.base_data_source.data_source import BaseDataSource
from rqalpha.data.base_data_source.storage_interface import AbstractSimpleFactorStore
from rqalpha.model.instrument import Instrument


EX_FACTOR_DTYPE = np.dtype([("start_date", np.uint64), ("ex_cum_factor", np.float64)])
DAY_BAR_DTYPE = np.dtype([
    ("datetime", np.uint64),
    ("open", np.float64),
    ("close", np.float64),
    ("high", np.float64),
    ("low", np.float64),
    ("volume", np.float64),
    ("total_turnover", np.float64),
])


class FakeExFactorStore(AbstractSimpleFactorStore):
    def __init__(self, mapping):
        self._mapping = mapping

    def get_factors(self, order_book_id):
        return self._mapping.get(order_book_id)


def _make_data_source(factors_by_oid, bars_by_oid=None):
    ds = object.__new__(BaseDataSource)
    ds._market = MARKET.CN
    store = FakeExFactorStore(factors_by_oid)
    ds._ex_factor_stores = {
        (INSTRUMENT_TYPE.ETF, MARKET.CN): store,
        (INSTRUMENT_TYPE.CS, MARKET.CN): store,
    }
    bars_mapping = bars_by_oid or {}
    ds._all_day_bars_of = lambda instrument: bars_mapping[instrument.order_book_id]
    ds._filtered_day_bars = lambda instrument: bars_mapping[instrument.order_book_id]
    return ds


def _make_instrument(order_book_id, listed_date, de_listed_date="2999-12-31", ins_type="ETF"):
    return Instrument(
        {
            "order_book_id": order_book_id,
            "symbol": order_book_id,
            "type": ins_type,
            "exchange": "XSHE",
            "listed_date": listed_date,
            "de_listed_date": de_listed_date,
            "round_lot": 100,
        },
        market=MARKET.CN,
    )


def test_get_ex_cum_factor_preserves_pre_listing_etf_conversion_anchor():
    # Reproduces #1071: ETF 159907.XSHE had a pre-listing share conversion (0.908547)
    # on 2011-07-25 before listing on 2011-08-10, followed by a 1-to-2 split on 2024-04-01.
    ins = _make_instrument("159907.XSHE", "2011-08-10", ins_type="ETF")
    raw_factors = np.array(
        [
            (0, 1.0),
            (20110725000000, 0.908547),
            (20240401000000, 0.908547 * 2.0),
        ],
        dtype=EX_FACTOR_DTYPE,
    )
    raw_bars = np.array(
        [
            (20240329000000, 1.340, 1.346, 1.350, 1.330, 1000000.0, 1346000.0),
            (20240401000000, 0.680, 0.684, 0.690, 0.675, 2000000.0, 1368000.0),
        ],
        dtype=DAY_BAR_DTYPE,
    )
    ds = _make_data_source({"159907.XSHE": raw_factors}, {"159907.XSHE": raw_bars})

    factors = ds.get_ex_cum_factor(ins)
    assert factors is not None
    np.testing.assert_array_equal(
        factors["start_date"],
        np.array([0, 20240401000000], dtype=np.uint64),
    )
    np.testing.assert_allclose(factors["ex_cum_factor"], [0.908547, 1.817094])

    closes = ds.history_bars(
        ins,
        bar_count=2,
        frequency="1d",
        fields="close",
        dt=datetime(2024, 4, 1),
        adjust_type="pre",
        adjust_orig=datetime(2024, 4, 1),
    )
    assert closes is not None
    # 2024-03-29 close should be halved relative to 2024-04-01 (2-for-1 split).
    np.testing.assert_allclose(closes, [1.346 / 2.0, 0.684], rtol=1e-6)
    daily_return = closes[1] / closes[0] - 1.0
    assert daily_return == pytest.approx(0.684 / (1.346 / 2.0) - 1.0, rel=1e-6)


def test_get_ex_cum_factor_uses_active_factor_on_listed_date_when_event_falls_on_listed_date():
    ins = _make_instrument("159908.XSHE", "2020-05-10", ins_type="ETF")
    raw_factors = np.array(
        [
            (0, 1.0),
            (20200501000000, 0.9),
            (20200510000000, 1.0),
            (20210510000000, 1.2),
        ],
        dtype=EX_FACTOR_DTYPE,
    )
    ds = _make_data_source({"159908.XSHE": raw_factors})

    factors = ds.get_ex_cum_factor(ins)
    assert factors is not None
    np.testing.assert_array_equal(
        factors["start_date"],
        np.array([0, 20200510000000, 20210510000000], dtype=np.uint64),
    )
    np.testing.assert_allclose(factors["ex_cum_factor"], [1.0, 1.0, 1.2])


def test_get_ex_cum_factor_code_reuse_isolation_and_reset_on_relisting():
    raw_factors = np.array(
        [
            (0, 1.0),
            (19950601000000, 1.5),
            (20050101000000, 1.0),
            (20100601000000, 1.2),
        ],
        dtype=EX_FACTOR_DTYPE,
    )
    old_ins = _make_instrument("000999.XSHE", "1991-01-01", "2000-01-01", ins_type="CS")
    new_ins = _make_instrument("000999.XSHE", "2005-01-01", "2999-12-31", ins_type="CS")
    ds = _make_data_source({"000999.XSHE": raw_factors})

    old_factors = ds.get_ex_cum_factor(old_ins)
    assert old_factors is not None
    np.testing.assert_array_equal(
        old_factors["start_date"],
        np.array([0, 19950601000000], dtype=np.uint64),
    )
    np.testing.assert_allclose(old_factors["ex_cum_factor"], [1.0, 1.5])

    new_factors = ds.get_ex_cum_factor(new_ins)
    assert new_factors is not None
    np.testing.assert_array_equal(
        new_factors["start_date"],
        np.array([0, 20050101000000, 20100601000000], dtype=np.uint64),
    )
    np.testing.assert_allclose(new_factors["ex_cum_factor"], [1.0, 1.0, 1.2])


def test_get_ex_cum_factor_multiple_pre_listing_events_and_standard_stock():
    etf_ins = _make_instrument("159911.XSHE", "2015-06-01", ins_type="ETF")
    stock_ins = _make_instrument("000001.XSHE", "1991-04-03", ins_type="CS")
    ds = _make_data_source(
        {
            "159911.XSHE": np.array(
                [
                    (0, 1.0),
                    (20150401000000, 0.95),
                    (20150515000000, 0.90),
                    (20160601000000, 1.80),
                ],
                dtype=EX_FACTOR_DTYPE,
            ),
            "000001.XSHE": np.array(
                [
                    (0, 1.0),
                    (20150401000000, 1.25),
                ],
                dtype=EX_FACTOR_DTYPE,
            ),
        }
    )

    etf_factors = ds.get_ex_cum_factor(etf_ins)
    assert etf_factors is not None
    np.testing.assert_array_equal(
        etf_factors["start_date"],
        np.array([0, 20160601000000], dtype=np.uint64),
    )
    np.testing.assert_allclose(etf_factors["ex_cum_factor"], [0.90, 1.80])

    stock_factors = ds.get_ex_cum_factor(stock_ins)
    assert stock_factors is not None
    np.testing.assert_array_equal(
        stock_factors["start_date"],
        np.array([0, 20150401000000], dtype=np.uint64),
    )
    np.testing.assert_allclose(stock_factors["ex_cum_factor"], [1.0, 1.25])


def test_get_ex_cum_factor_returns_none_when_no_in_range_events_or_empty():
    ins_pre_only = _make_instrument("159909.XSHE", "2011-08-10", ins_type="ETF")
    ins_empty = _make_instrument("159910.XSHE", "2011-08-10", ins_type="ETF")
    ds = _make_data_source(
        {
            "159909.XSHE": np.array([(0, 1.0), (20110725000000, 0.908547)], dtype=EX_FACTOR_DTYPE),
            "159910.XSHE": np.array([], dtype=EX_FACTOR_DTYPE),
        }
    )

    assert ds.get_ex_cum_factor(ins_pre_only) is None
    assert ds.get_ex_cum_factor(ins_empty) is None
