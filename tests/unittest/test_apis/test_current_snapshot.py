from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from rqalpha.apis.api_base import current_snapshot
from rqalpha.const import EXECUTION_PHASE, RUN_TYPE
from rqalpha.core.execution_context import ExecutionContext
from rqalpha.data.data_proxy import DataProxy
from rqalpha.environment import Environment
from rqalpha.interface import AbstractDataSource
from rqalpha.model.instrument import Instrument
from rqalpha.model.tick import TickObject


def make_proxy(monkeypatch, order_book_id, instrument_type):
    instrument = Instrument({"order_book_id": order_book_id, "type": instrument_type, "listed_date": "2000-01-01"})
    source = Mock(spec=AbstractDataSource)
    source.get_instruments.return_value = [instrument]
    proxy = DataProxy(source, Mock())
    monkeypatch.setattr(proxy, "_get_prev_close", lambda *_: 9.8)
    env = SimpleNamespace(
        config=SimpleNamespace(base=SimpleNamespace(frequency="1d", run_type=RUN_TYPE.BACKTEST)),
        calendar_dt=datetime(2024, 1, 2, 9, 25),
        data_proxy=proxy,
    )
    monkeypatch.setattr(Environment, "_env", env)
    return source, env


@pytest.mark.parametrize("order_book_id, instrument_type", [
    ("000001.XSHE", "CS"), ("IF2401", "Future"), ("IO2401-C-3600", "Option"),
])
def test_daily_snapshot_excludes_later_trades_at_open_auction(monkeypatch, order_book_id, instrument_type):
    source, _ = make_proxy(monkeypatch, order_book_id, instrument_type)
    # Two possible sessions with the same opening auction but different later trades.
    fields = ["open", "limit_up", "limit_down", "close", "high", "low", "volume", "total_turnover"]
    # The option row omits the optional open_interest column.
    if instrument_type == "Future":
        fields.extend(["open_interest", "prev_settlement"])
    dtype = [("datetime", "i8")] + [(field, "f8") for field in fields]
    for later in (1, 2):
        values = [10, 11, 9, 10 + later / 10, 10 + later / 4, 10 - later / 4, 1000 * later, 10000 * later]
        if instrument_type == "Future":
            values.extend([500 * later, 9.7])
        bar = np.array([(20240102000000, *values)], dtype=dtype)[0]
        source.get_bar.return_value = bar

        with ExecutionContext(EXECUTION_PHASE.OPEN_AUCTION):
            auction = current_snapshot(order_book_id)
        assert auction is not None
        assert auction.datetime == datetime(2024, 1, 2)
        assert auction.order_book_id == order_book_id
        assert auction.open == auction.last == auction.high == auction.low == 10
        assert (auction.limit_up, auction.limit_down, auction.prev_close) == (11, 9, 9.8)
        assert np.isnan(auction.volume) and np.isnan(auction.total_turnover)
        if instrument_type != "CS":
            assert np.isnan(auction.open_interest)
        if instrument_type == "Future":
            assert auction.prev_settlement == 9.7

        with ExecutionContext(EXECUTION_PHASE.ON_BAR):
            close = current_snapshot(order_book_id)
        assert close is not None
        assert close.last == bar["close"]
        for field in fields:
            if field != "close":
                assert getattr(close, field) == bar[field]


def test_auction_snapshot_does_not_mutate_the_provider_tick(monkeypatch):
    source, env = make_proxy(monkeypatch, "000001.XSHE", "CS")
    instrument = source.get_instruments.return_value[0]
    tick = TickObject(instrument, dict(open=10, high=11, low=9, last=10, volume=1000, total_turnover=10000))
    monkeypatch.setattr(env.data_proxy, "current_snapshot", Mock(return_value=tick))

    with ExecutionContext(EXECUTION_PHASE.OPEN_AUCTION):
        auction = current_snapshot(instrument)
    assert auction is not None and np.isnan(auction.volume)
    assert (tick.high, tick.low, tick.volume, tick.total_turnover) == (11, 9, 1000, 10000)


@pytest.mark.parametrize("frequency, run_type", [
    ("1m", RUN_TYPE.BACKTEST), ("tick", RUN_TYPE.BACKTEST),
    ("1d", RUN_TYPE.PAPER_TRADING), ("1d", RUN_TYPE.LIVE_TRADING),
])
def test_auction_snapshot_preserves_non_daily_or_live_feeds(monkeypatch, frequency, run_type):
    source, env = make_proxy(monkeypatch, "000001.XSHE", "CS")
    env.config.base.frequency = frequency
    env.config.base.run_type = run_type
    instrument = source.get_instruments.return_value[0]
    tick = TickObject(instrument, dict(open=10, volume=120, total_turnover=1200))
    monkeypatch.setattr(env.data_proxy, "current_snapshot", Mock(return_value=tick))
    with ExecutionContext(EXECUTION_PHASE.OPEN_AUCTION):
        snapshot = current_snapshot(instrument)
    assert snapshot is tick
    assert (snapshot.volume, snapshot.total_turnover) == (120, 1200)


def test_missing_daily_auction_snapshot(monkeypatch):
    source, _ = make_proxy(monkeypatch, "000001.XSHE", "CS")
    source.get_bar.return_value = None
    with ExecutionContext(EXECUTION_PHASE.OPEN_AUCTION):
        snapshot = current_snapshot("000001.XSHE")
    assert snapshot is None
