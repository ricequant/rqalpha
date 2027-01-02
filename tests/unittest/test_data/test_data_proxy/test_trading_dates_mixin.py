# -*- coding: utf-8 -*-
# 版权所有 2019 深圳米筐科技有限公司（下称“米筐科技”）
#
# 除非遵守当前许可，否则不得使用本软件。
#
#     * 非商业用途（非商业用途指个人出于非商业目的使用本软件，或者高校、研究所等非营利机构出于教育、科研等目的使用本软件）：
#         遵守 Apache License 2.0（下称“Apache 2.0 许可”），您可以在以下位置获得 Apache 2.0 许可的副本：http://www.apache.org/licenses/LICENSE-2.0。
#         除非法律有要求或以书面形式达成协议，否则本软件分发时需保持当前许可“原样”不变，且不得附加任何条件。
#
#     * 商业用途（商业用途指个人出于任何商业目的使用本软件，或者法人或其他组织出于任何目的使用本软件）：
#         未经米筐科技授权，任何个人不得出于任何商业目的使用本软件（包括但不限于向第三方提供、销售、出租、出借、转让本软件、本软件的衍生产品、引用或借鉴了本软件功能或源代码的产品或服务），任何法人或其他组织不得出于任何目的使用本软件，否则米筐科技有权追究相应的知识产权侵权责任。
#         在此前提下，对本软件的使用同样需要遵守 Apache 2.0 许可，Apache 2.0 许可与本许可冲突之处，以本许可为准。
#         详细的授权流程，请联系 public@ricequant.com 获取。

from datetime import date, datetime
from unittest.mock import Mock

import numpy as np
import pandas as pd
import pytest

from rqalpha.const import TRADING_CALENDAR_TYPE
from rqalpha.data.trading_dates_mixin import TradingDatesMixin
from rqalpha.interface import AbstractDataSource
from rqalpha.utils.testing import DataProxyFixture, RQAlphaTestCase


class TradingDateMixinTestCase(DataProxyFixture, RQAlphaTestCase):
    def init_fixture(self):
        super(TradingDateMixinTestCase, self).init_fixture()

    def test_count_trading_dates(self):
        assert self.data_proxy.count_trading_dates(date(2018, 11, 1), date(2018, 11, 12)) == 8
        assert self.data_proxy.count_trading_dates(date(2018, 11, 3), date(2018, 11, 12)) == 6
        assert self.data_proxy.count_trading_dates(date(2018, 11, 3), date(2018, 11, 18)) == 10


@pytest.fixture(params=["ns", "us"])
def trading_dates(request):
    """构造两种精度的交易日历，让每个用例都覆盖纳秒和微秒日期比较"""
    calendar = pd.DatetimeIndex(["2005-01-03", "2005-01-04", "2005-01-05"])
    if hasattr(calendar, "as_unit"):
        calendar = calendar.as_unit(request.param)
    elif request.param == "us":
        pytest.skip("Pandas < 2 only supports nanosecond trading calendars")

    data_source = Mock(spec=AbstractDataSource)
    data_source.get_trading_calendars.return_value = {TRADING_CALENDAR_TYPE.CN_STOCK: calendar}
    return TradingDatesMixin(data_source)


@pytest.mark.parametrize(
    "query_date",
    [
        pytest.param(20050104, id="integer"),  # Python 整数按 YYYYMMDD 解析。
        pytest.param(20050104.0, id="float"),  # 浮点日期编码与整数表示同一天。
        pytest.param(np.int64(20050104), id="numpy-integer"),  # 覆盖 np.integer 分支。
        pytest.param(np.float32(20050104), id="numpy-float"),  # float32 不属于内置 float，覆盖 np.floating 分支。
        pytest.param("2005-01-04", id="string"),  # 保持字符串日期的兼容性。
        pytest.param(date(2005, 1, 4), id="date-object"),  # 保持 date 对象的兼容性。
        pytest.param(datetime(2005, 1, 4, 12, 34, 56), id="datetime"),  # 忽略时分秒。
        pytest.param(pd.Timestamp("2005-01-04 12:34:56.123456104"), id="nanoseconds"),  # 归零时也清除纳秒。
    ],
)
def test_trading_date_queries_normalize_dates(trading_dates, query_date):
    """验证不同日期输入在区间、计数、前后交易日及回溯查询中得到一致结果。"""
    assert list(trading_dates.get_trading_dates(query_date, query_date).date) == [date(2005, 1, 4)]
    assert trading_dates.count_trading_dates(query_date, query_date) == 1
    assert trading_dates.get_previous_trading_date(query_date).date() == date(2005, 1, 3)
    assert trading_dates.get_next_trading_date(query_date).date() == date(2005, 1, 5)
    assert list(trading_dates.get_n_trading_dates_until(query_date, 2).date) == [date(2005, 1, 3), date(2005, 1, 4)]


def test_is_trading_date_and_boundary_behavior(trading_dates):
    assert trading_dates.is_trading_date(date(2005, 1, 4)) is True
    assert trading_dates.is_trading_date(date(2005, 1, 2)) is False
    assert trading_dates.is_trading_date(date(2004, 12, 31)) is False
    assert trading_dates.is_trading_date(date(2005, 1, 10)) is False
    # is_trading_date strictly matches datetime.date (datetime/Timestamp return False)
    assert trading_dates.is_trading_date(datetime(2005, 1, 4, 10, 0)) is False
    assert trading_dates.is_trading_date(pd.Timestamp("2005-01-04")) is False

    # Out-of-bounds clamping and multi-step jumps across holidays
    cal = pd.DatetimeIndex(["2005-01-03", "2005-01-04", "2005-01-10", "2005-01-11"])
    data_source = Mock(spec=AbstractDataSource)
    data_source.get_trading_calendars.return_value = {TRADING_CALENDAR_TYPE.CN_STOCK: cal}
    td = TradingDatesMixin(data_source)

    # Previous / next across weekend gap (2005-01-08 is Saturday)
    assert td.get_previous_trading_date(date(2005, 1, 8)) == pd.Timestamp("2005-01-04")
    assert td.get_previous_trading_date(date(2005, 1, 8), n=2) == pd.Timestamp("2005-01-03")
    assert td.get_previous_trading_date(date(2005, 1, 8), n=10) == pd.Timestamp("2005-01-03")
    assert td.get_previous_trading_date(date(2004, 1, 1)) == pd.Timestamp("2005-01-03")

    assert td.get_next_trading_date(date(2005, 1, 8)) == pd.Timestamp("2005-01-10")
    assert td.get_next_trading_date(date(2005, 1, 4), n=2) == pd.Timestamp("2005-01-11")
    assert td.get_next_trading_date(date(2005, 1, 4), n=10) == pd.Timestamp("2005-01-11")
    assert td.get_next_trading_date(date(2006, 1, 1)) == pd.Timestamp("2005-01-11")

    # Empty / reversed ranges
    assert len(td.get_trading_dates(date(2005, 1, 6), date(2005, 1, 9))) == 0
    assert len(td.get_trading_dates(date(2005, 1, 10), date(2005, 1, 4))) == 0
    assert td.count_trading_dates(date(2005, 1, 6), date(2005, 1, 9)) == 0
    assert td.count_trading_dates(date(2005, 1, 5), date(2005, 1, 3)) == -1
    assert len(td.get_n_trading_dates_until(date(2005, 1, 4), 5)) == 2
    assert len(td.get_n_trading_dates_until(date(2005, 1, 2), 3)) == 0


def test_multiple_calendars_and_non_iso_strings():
    cn_cal = pd.DatetimeIndex(["2005-01-03", "2005-01-04", "2005-01-05"])
    hk_cal = pd.DatetimeIndex(["2005-01-03", "2005-01-06"])
    data_source = Mock(spec=AbstractDataSource)
    data_source.get_trading_calendars.return_value = {
        TRADING_CALENDAR_TYPE.CN_STOCK: cn_cal,
        TRADING_CALENDAR_TYPE.HK_STOCK: hk_cal,
    }
    td = TradingDatesMixin(data_source)

    assert td.is_trading_date(date(2005, 1, 4)) is True
    assert td.is_trading_date(date(2005, 1, 4), TRADING_CALENDAR_TYPE.HK_STOCK) is False
    assert td.is_trading_date(date(2005, 1, 6), TRADING_CALENDAR_TYPE.HK_STOCK) is True
    assert td.count_trading_dates(date(2005, 1, 3), date(2005, 1, 6), TRADING_CALENDAR_TYPE.HK_STOCK) == 2

    # Non-YYYY-MM-DD string formats fall back cleanly to pandas parsing
    for s in ("2005-1-4", "20050104", "2005-01-04 15:30:00"):
        assert td.count_trading_dates(s, s) == 1
        assert td.get_previous_trading_date(s) == pd.Timestamp("2005-01-03")  # type: ignore[arg-type]
        assert td.get_next_trading_date(s) == pd.Timestamp("2005-01-05")


def test_calendar_replacement_and_custom_subclass_invalidation():
    cal1 = pd.DatetimeIndex(["2005-01-03", "2005-01-04", "2005-01-05"])
    cal2 = pd.DatetimeIndex(["2005-01-04", "2005-01-06", "2005-01-07"])
    data_source = Mock(spec=AbstractDataSource)
    data_source.get_trading_calendars.return_value = {TRADING_CALENDAR_TYPE.CN_STOCK: cal1}
    td = TradingDatesMixin(data_source)

    assert td.is_trading_date(date(2005, 1, 3)) is True
    assert td.get_next_trading_date(date(2005, 1, 4)) == pd.Timestamp("2005-01-05")
    assert td.get_previous_trading_date(date(2005, 1, 5)) == pd.Timestamp("2005-01-04")

    # Replace _trading_calendars externally -> all methods must reflect cal2 immediately
    td._trading_calendars = {TRADING_CALENDAR_TYPE.CN_STOCK: cal2}
    assert td.is_trading_date(date(2005, 1, 3)) is False
    assert td.is_trading_date(date(2005, 1, 6)) is True
    assert td.count_trading_dates(date(2005, 1, 3), date(2005, 1, 7)) == 3
    assert td.get_next_trading_date(date(2005, 1, 4)) == pd.Timestamp("2005-01-06")
    assert td.get_previous_trading_date(date(2005, 1, 6)) == pd.Timestamp("2005-01-04")

    # Subclass overriding get_trading_calendar with non-midnight / tz-aware fallback
    tz_cal = pd.DatetimeIndex(["2005-01-03 09:30:00", "2005-01-04 09:30:00", "2005-01-05 09:30:00"]).tz_localize("UTC")

    class CustomCalendarMixin(TradingDatesMixin):
        def get_trading_calendar(self, trading_calendar_type=None):
            return tz_cal

    custom = CustomCalendarMixin(data_source)
    # Normalized start/end are 2005-01-03 00:00Z and 2005-01-05 00:00Z -> 2005-01-03 09:30Z & 2005-01-04 09:30Z
    assert custom.count_trading_dates(
        pd.Timestamp("2005-01-03 09:30:00", tz="UTC"),
        pd.Timestamp("2005-01-05 09:30:00", tz="UTC"),
    ) == 2


def test_future_trading_date_and_batch_get_trading_date():
    cal = pd.DatetimeIndex(["2005-01-03", "2005-01-04", "2005-01-05"])
    data_source = Mock(spec=AbstractDataSource)
    data_source.get_trading_calendars.return_value = {TRADING_CALENDAR_TYPE.CN_STOCK: cal}
    td = TradingDatesMixin(data_source)

    # Day session
    assert td.get_future_trading_date(datetime(2005, 1, 4, 10, 30)) == pd.Timestamp("2005-01-04")
    # Early night session (after 20:00 rolls to next trading date)
    assert td.get_future_trading_date(datetime(2005, 1, 4, 21, 0)) == pd.Timestamp("2005-01-05")
    # Early morning (01:00 - 4h = 21:00 prev day -> wait: 2005-01-04 05:00 - 4h = 2005-01-04 01:00)
    assert td.get_future_trading_date(datetime(2005, 1, 4, 5, 0)) == pd.Timestamp("2005-01-04")
    assert td.get_trading_dt(datetime(2005, 1, 4, 21, 15)) == datetime(2005, 1, 5, 21, 15)

    with pytest.raises(RuntimeError):
        td.get_future_trading_date(datetime(2005, 1, 2, 10, 0))

    # batch_get_trading_date
    dt_index = pd.DatetimeIndex(["2005-01-04 09:31:00", "2005-01-04 21:00:00"])
    assert list(td.batch_get_trading_date(dt_index)) == [pd.Timestamp("2005-01-04"), pd.Timestamp("2005-01-05")]


def test_duplicate_and_empty_calendars():
    dup_cal = pd.DatetimeIndex(["2005-01-03", "2005-01-03", "2005-01-05"])
    data_source = Mock(spec=AbstractDataSource)
    data_source.get_trading_calendars.return_value = {TRADING_CALENDAR_TYPE.CN_STOCK: dup_cal}
    td_dup = TradingDatesMixin(data_source)
    assert td_dup.is_trading_date(date(2005, 1, 3)) is True
    assert td_dup.is_trading_date(date(2005, 1, 4)) is False

    empty_cal = pd.DatetimeIndex([])
    data_source.get_trading_calendars.return_value = {TRADING_CALENDAR_TYPE.CN_STOCK: empty_cal}
    td_empty = TradingDatesMixin(data_source)
    assert td_empty.is_trading_date(date(2005, 1, 3)) is False
    assert td_empty.count_trading_dates(date(2005, 1, 3), date(2005, 1, 5)) == 0
    assert len(td_empty.get_trading_dates(date(2005, 1, 3), date(2005, 1, 5))) == 0
