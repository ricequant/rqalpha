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

import datetime
from bisect import bisect_left as _bisect_left, bisect_right as _bisect_right
from typing import AbstractSet, Dict, List, Optional, Tuple, Union

import pandas as pd
import numpy as np

from rqalpha.utils.datetime_func import convert_int_to_date
from rqalpha.const import TRADING_CALENDAR_TYPE, MARKET
from rqalpha.utils.typing import DateLike
from rqalpha.interface import AbstractDataSource


_EPOCH_ORDINAL = datetime.date(1970, 1, 1).toordinal()
_FOUR_HOURS = datetime.timedelta(hours=4)
_DATE_TYPE = datetime.date
_DATETIME_TYPE = datetime.datetime
_TIMESTAMP_TYPE = pd.Timestamp


def _to_timestamp(d: Union[datetime.date, str, int, float]) -> pd.Timestamp:
    if isinstance(d, (int, np.integer, float, np.floating)):
        d = convert_int_to_date(d)
    return pd.Timestamp(d).normalize()


def _to_ordinal(d) -> int:
    t = type(d)
    if t is _DATE_TYPE:
        return d.toordinal()
    if t is _DATETIME_TYPE or t is _TIMESTAMP_TYPE:
        if d.tzinfo is None:
            return d.toordinal()
        return int(_to_timestamp(d).toordinal())
    if isinstance(d, (int, np.integer, float, np.floating)):
        return convert_int_to_date(d).toordinal()
    if isinstance(d, str) and len(d) == 10 and d[4] == '-' and d[7] == '-':
        try:
            return datetime.date.fromisoformat(d).toordinal()
        except ValueError:
            pass
    return int(_to_timestamp(d).toordinal())


class _CalendarOrdinalIndex(object):
    __slots__ = ("calendar", "ordinals", "ordinal_set", "_timestamps")

    def __init__(
        self,
        calendar: pd.DatetimeIndex,
        ordinals: List[int],
        ordinal_set: Optional[AbstractSet[int]],
        timestamps: List[Optional[pd.Timestamp]],
    ):
        self.calendar = calendar
        self.ordinals = ordinals
        self.ordinal_set = ordinal_set
        self._timestamps = timestamps

    @classmethod
    def build(cls, calendar: pd.DatetimeIndex) -> Optional["_CalendarOrdinalIndex"]:
        if not isinstance(calendar, pd.DatetimeIndex) or calendar.tz is not None:
            return None
        n = len(calendar)
        if n == 0:
            empty_set: AbstractSet[int] = frozenset()
            return cls(calendar, [], empty_set, [])
        if not calendar.is_monotonic_increasing or calendar.isna().any():
            return None
        if not bool((calendar == calendar.normalize()).all()):
            return None

        days = calendar.to_numpy(dtype="datetime64[D]").astype(np.int64) + _EPOCH_ORDINAL
        ordinals: List[int] = days.tolist()
        unique_ordinals = frozenset(ordinals)
        ordinal_set: Optional[AbstractSet[int]] = unique_ordinals if len(unique_ordinals) == n else None
        timestamps: List[Optional[pd.Timestamp]] = [None] * n
        return cls(calendar, ordinals, ordinal_set, timestamps)

    def get_timestamp(self, idx: int) -> pd.Timestamp:
        ts = self._timestamps[idx]
        if ts is None:
            ts = self.calendar[idx]
            self._timestamps[idx] = ts
        return ts


class TradingDatesMixin(object):
    def __init__(self, data_source: AbstractDataSource, market: MARKET = MARKET.CN):
        self._data_source = data_source
        self._trading_calendars: Optional[Dict[TRADING_CALENDAR_TYPE, pd.DatetimeIndex]] = None
        self._calendar_index_cache: Dict[TRADING_CALENDAR_TYPE, Tuple[pd.DatetimeIndex, Optional[_CalendarOrdinalIndex]]] = {}
        if market == MARKET.CN:
            self._default_trading_calendar_type = TRADING_CALENDAR_TYPE.CN_STOCK
        elif market == MARKET.HK:
            self._default_trading_calendar_type = TRADING_CALENDAR_TYPE.HK_STOCK
        else:
            raise ValueError(f"Invalid exchange market: {market}")

    def get_trading_calendar(self, trading_calendar_type: Optional[TRADING_CALENDAR_TYPE] = None) -> pd.DatetimeIndex:
        if self._trading_calendars is None:
            self._trading_calendars = self._data_source.get_trading_calendars()
        trading_calendar_type = trading_calendar_type or self._default_trading_calendar_type
        return self._trading_calendars[trading_calendar_type]

    def _get_calendar_index(
        self, trading_calendar_type: TRADING_CALENDAR_TYPE
    ) -> Tuple[pd.DatetimeIndex, Optional[_CalendarOrdinalIndex]]:
        calendar = self.get_trading_calendar(trading_calendar_type)
        entry = self._calendar_index_cache.get(trading_calendar_type)
        if entry is not None and entry[0] is calendar:
            return calendar, entry[1]
        index = _CalendarOrdinalIndex.build(calendar)
        self._calendar_index_cache[trading_calendar_type] = (calendar, index)
        return calendar, index

    def get_trading_dates(self, start_date, end_date, trading_calendar_type: Optional[TRADING_CALENDAR_TYPE] = None):
        # 只需要date部分
        key = self._default_trading_calendar_type if trading_calendar_type is None else trading_calendar_type
        trading_dates, index = self._get_calendar_index(key)
        if index is not None:
            ordinals = index.ordinals
            left_idx = _bisect_left(ordinals, _to_ordinal(start_date))
            right_idx = _bisect_right(ordinals, _to_ordinal(end_date))
            return trading_dates[left_idx:right_idx]
        start_ts = _to_timestamp(start_date)
        end_ts = _to_timestamp(end_date)
        left = int(trading_dates.searchsorted(start_ts))
        right = int(trading_dates.searchsorted(end_ts, side='right'))
        return trading_dates[left:right]

    def get_previous_trading_date(self, date: DateLike, n=1, trading_calendar_type: Optional[TRADING_CALENDAR_TYPE] = None) -> pd.Timestamp:
        key = self._default_trading_calendar_type if trading_calendar_type is None else trading_calendar_type
        trading_dates, index = self._get_calendar_index(key)
        if index is not None:
            pos = _bisect_left(index.ordinals, _to_ordinal(date))
            idx = pos - n
            return index.get_timestamp(idx if idx >= 0 else 0)
        ts_pos = int(trading_dates.searchsorted(_to_timestamp(date)))
        if ts_pos >= n:
            return trading_dates[ts_pos - n]
        else:
            return trading_dates[0]

    def get_next_trading_date(self, date, n=1, trading_calendar_type: Optional[TRADING_CALENDAR_TYPE] = None) -> pd.Timestamp:
        key = self._default_trading_calendar_type if trading_calendar_type is None else trading_calendar_type
        trading_dates, index = self._get_calendar_index(key)
        if index is not None:
            pos = _bisect_right(index.ordinals, _to_ordinal(date))
            idx = pos + n - 1
            return index.get_timestamp(idx if idx < len(index.ordinals) else -1)
        ts_pos = int(trading_dates.searchsorted(_to_timestamp(date), side='right'))
        if ts_pos + n > len(trading_dates):
            return trading_dates[-1]
        else:
            return trading_dates[ts_pos + n - 1]

    def is_trading_date(self, date: datetime.date, trading_calendar_type: Optional[TRADING_CALENDAR_TYPE] = None) -> bool:
        if type(date) is _DATE_TYPE:
            key = self._default_trading_calendar_type if trading_calendar_type is None else trading_calendar_type
            trading_dates, index = self._get_calendar_index(key)
            if index is not None:
                ord_val = date.toordinal()
                ordinal_set = index.ordinal_set
                if ordinal_set is not None:
                    return ord_val in ordinal_set
                ordinals = index.ordinals
                pos = _bisect_left(ordinals, ord_val)
                return pos < len(ordinals) and ordinals[pos] == ord_val
            ts_pos = int(trading_dates.searchsorted(pd.Timestamp(date)))
            return ts_pos < len(trading_dates) and bool(trading_dates[ts_pos].date() == date)

        trading_dates = self.get_trading_calendar(trading_calendar_type)
        ts_pos = int(trading_dates.searchsorted(pd.Timestamp(date)))
        return ts_pos < len(trading_dates) and bool(trading_dates[ts_pos].date() == date)

    def get_trading_dt(self, calendar_dt):
        trading_date = self.get_future_trading_date(calendar_dt)
        return datetime.datetime.combine(trading_date, calendar_dt.time())

    def get_future_trading_date(self, dt: datetime.datetime) -> pd.Timestamp:
        return self._get_future_trading_date(dt.replace(minute=0, second=0, microsecond=0))

    def get_n_trading_dates_until(self, dt, n, trading_calendar_type: Optional[TRADING_CALENDAR_TYPE] = None):
        key = self._default_trading_calendar_type if trading_calendar_type is None else trading_calendar_type
        trading_dates, index = self._get_calendar_index(key)
        if index is not None:
            pos = _bisect_right(index.ordinals, _to_ordinal(dt))
            start = pos - n
            return trading_dates[start:pos] if start > 0 else trading_dates[:pos]
        ts_pos = int(trading_dates.searchsorted(_to_timestamp(dt), side='right'))
        if ts_pos >= n:
            return trading_dates[ts_pos - n:ts_pos]

        return trading_dates[:ts_pos]

    def count_trading_dates(self, start_date, end_date, trading_calendar_type: Optional[TRADING_CALENDAR_TYPE] = None) -> int:
        key = self._default_trading_calendar_type if trading_calendar_type is None else trading_calendar_type
        trading_dates, index = self._get_calendar_index(key)
        if index is not None:
            ordinals = index.ordinals
            return _bisect_right(ordinals, _to_ordinal(end_date)) - _bisect_left(ordinals, _to_ordinal(start_date))
        start_ts = _to_timestamp(start_date)
        end_ts = _to_timestamp(end_date)
        return int(trading_dates.searchsorted(end_ts, side='right') - trading_dates.searchsorted(start_ts))

    def _get_future_trading_date(self, dt):
        # 获取指定时间所在的期货交易日
        # 认为晚八点后为第二个交易日，认为晚八点至次日凌晨四点为夜盘
        # 非交易日抛出 RuntimeError
        dt1 = dt - _FOUR_HOURS
        trading_dates, index = self._get_calendar_index(TRADING_CALENDAR_TYPE.CN_STOCK)
        if index is not None:
            ordinals = index.ordinals
            ord_val = dt1.date().toordinal()
            pos = _bisect_left(ordinals, ord_val)
            if pos >= len(ordinals) or ordinals[pos] != ord_val:
                raise RuntimeError('invalid future calendar datetime: {}'.format(dt))
            if dt1.hour >= 16:
                return index.get_timestamp(pos + 1)
            return index.get_timestamp(pos)

        td = pd.Timestamp(dt1.date())
        ts_pos = int(trading_dates.searchsorted(td))
        if trading_dates[ts_pos] != td:
            raise RuntimeError('invalid future calendar datetime: {}'.format(dt))
        if dt1.hour >= 16:
            return trading_dates[ts_pos + 1]

        return td

    def batch_get_trading_date(self, dt_index: pd.DatetimeIndex):
        # 获取 numpy.array 中所有时间所在的交易日
        # 认为晚八点后为第二个交易日，认为晚八点至次日凌晨四点为夜盘
        dt = dt_index - _FOUR_HOURS
        trading_dates = self.get_trading_calendar(TRADING_CALENDAR_TYPE.CN_STOCK)
        pos = trading_dates.searchsorted(dt.normalize()) + np.where(dt.hour >= 16, 1, 0)
        return trading_dates[pos]
