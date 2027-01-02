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

import datetime
from bisect import bisect_right
from typing import List

import numpy as np
import pytest

from rqalpha.data.base_data_source.adjust import PRICE_FIELDS, adjust_bars
from rqalpha.utils.datetime_func import convert_date_to_int


BAR_FIELD_NAMES = (
    "datetime",
    "open",
    "close",
    "high",
    "low",
    "prev_close",
    "limit_up",
    "limit_down",
    "volume",
    "total_turnover",
    "acc_net_value",
    "unit_net_value",
)

BAR_DTYPE = np.dtype([
    ("datetime", "<i8"),
    ("open", "<f8"),
    ("close", "<f8"),
    ("high", "<f8"),
    ("low", "<f8"),
    ("prev_close", "<f8"),
    ("limit_up", "<f8"),
    ("limit_down", "<f8"),
    ("volume", "<f8"),
    ("total_turnover", "<f8"),
    ("acc_net_value", "<f8"),
    ("unit_net_value", "<f8"),
])


def _make_bars(date_ints, dt_dtype="<i8", float_dtype="<f8"):
    dtype = np.dtype([
        (name, dt_dtype if name == "datetime" else float_dtype)
        for name in BAR_FIELD_NAMES
    ])
    n = len(date_ints)
    bars = np.zeros(n, dtype=dtype)
    bars["datetime"] = np.array(date_ints, dtype=dt_dtype)
    for i, name in enumerate(BAR_FIELD_NAMES[1:], start=1):
        bars[name] = np.arange(1, n + 1, dtype=float_dtype) * (10.0 + i)
    return bars


def _make_ex_factors(date_ints, cum_factors, dt_dtype="<i8"):
    return np.array(
        list(zip(date_ints, cum_factors)),
        dtype=[("start_date", dt_dtype), ("ex_cum_factor", "<f8")],
    )


def _reference_adjust(bars, ex_factors, target_fields, adjust_type, adjust_orig):
    if ex_factors is None or len(bars) == 0:
        return bars.copy()
    dates = ex_factors["start_date"]
    cum = ex_factors["ex_cum_factor"]
    base = cum[bisect_right(dates, np.uint64(convert_date_to_int(adjust_orig))) - 1] if adjust_type == "pre" else 1.0
    out = bars.copy()
    factors = np.array([
        cum[bisect_right(dates, d) - 1] / base for d in bars["datetime"]
    ], dtype=np.float64)
    for f in target_fields:
        if f in PRICE_FIELDS:
            out[f] = out[f] * factors
        elif f == "volume":
            out[f] = out[f] * (1.0 / factors)
    return out


def _date_ints(count, start=datetime.date(2020, 1, 2)):
    res: List[int] = []
    cur = start
    while len(res) < count:
        if cur.weekday() < 5:
            res.append(int(convert_date_to_int(cur)))
        cur += datetime.timedelta(days=1)
    return res


def test_adjust_bars_empty_and_none_ex_factors():
    bars = _make_bars(_date_ints(5))
    ex = _make_ex_factors([0, bars["datetime"][2]], [1.0, 2.0])
    orig = datetime.datetime(2020, 2, 1)

    assert adjust_bars(bars, None, "close", "pre", orig) is bars
    empty = bars[:0]
    assert adjust_bars(empty, ex, "close", "pre", orig) is empty


def test_adjust_bars_single_field_and_volume_preserve_dtype_and_isolation():
    dts = _date_ints(10)
    bars = _make_bars(dts)
    bars_snapshot = bars.copy()
    ex = _make_ex_factors([0, dts[3], dts[7]], [1.0, 1.5, 3.0])
    orig = datetime.date(2020, 1, 20)  # after all splits -> base = 3.0

    # Single price field
    res_close = adjust_bars(bars, ex, "close", "pre", orig)
    ref = _reference_adjust(bars, ex, ["close"], "pre", orig)
    assert res_close.dtype == bars.dtype
    assert np.allclose(res_close["close"], ref["close"])
    for untouched in ("datetime", "open", "high", "low", "volume", "total_turnover"):
        assert np.array_equal(res_close[untouched], bars[untouched])

    # Isolation: mutating output must not mutate input
    res_close["close"][0] = -999.0
    assert np.array_equal(bars, bars_snapshot)

    # Single volume field
    res_vol = adjust_bars(bars, ex, "volume", "pre", orig)
    ref_vol = _reference_adjust(bars, ex, ["volume"], "pre", orig)
    assert res_vol.dtype == bars.dtype
    assert np.allclose(res_vol["volume"], ref_vol["volume"])
    assert np.array_equal(res_vol["close"], bars["close"])

    # Post adjustment
    res_post = adjust_bars(bars, ex, "close", "post", orig)
    ref_post = _reference_adjust(bars, ex, ["close"], "post", orig)
    assert np.allclose(res_post["close"], ref_post["close"])


@pytest.mark.parametrize(
    "fields,expected_adjusted",
    [
        (["open", "close"], {"open", "close"}),
        (("high", "volume", "total_turnover"), {"high", "volume"}),
        (["close", "close"], {"close"}),
        ((f for f in ["low", "acc_net_value", "unit_net_value"]), {"low", "acc_net_value", "unit_net_value"}),
    ],
)
def test_adjust_bars_field_subset_only_adjusts_requested_fields(fields, expected_adjusted):
    dts = _date_ints(12)
    bars = _make_bars(dts)
    bars_snapshot = bars.copy()
    ex = _make_ex_factors([0, dts[2], dts[6], dts[10]], [1.0, 1.25, 2.0, 2.5])
    orig = datetime.date(2020, 2, 1)

    res = adjust_bars(bars, ex, fields, "pre", orig)
    ref = _reference_adjust(bars, ex, expected_adjusted, "pre", orig)
    assert res.dtype == bars.dtype
    for name in bars.dtype.names:
        assert np.allclose(res[name], ref[name], equal_nan=True), f"mismatch on {name}"
    for name in set(bars.dtype.names) - expected_adjusted:
        assert np.array_equal(res[name], bars[name])
    assert np.array_equal(bars, bars_snapshot)


def test_adjust_bars_all_fields_none():
    dts = _date_ints(10)
    bars = _make_bars(dts)
    ex = _make_ex_factors([0, dts[4]], [1.0, 2.0])
    orig = datetime.date(2020, 2, 1)

    res = adjust_bars(bars, ex, None, "pre", orig)
    all_adj = set(bars.dtype.names) - {"datetime", "prev_close", "total_turnover"}
    ref = _reference_adjust(bars, ex, all_adj, "pre", orig)
    assert res.dtype == bars.dtype
    for name in bars.dtype.names:
        assert np.allclose(res[name], ref[name], equal_nan=True)


def test_adjust_bars_single_split_and_boundary_dates():
    dts = _date_ints(10)
    bars = _make_bars(dts)
    ex = _make_ex_factors([0, dts[5]], [1.0, 2.0])

    # Slice strictly after split with adjust_orig also after split -> zero-copy fast path returns input slice
    suffix = bars[5:]
    no_change = adjust_bars(suffix, ex, "close", "pre", datetime.date(2020, 2, 1))
    assert no_change is suffix

    # Slice strictly before split with adjust_orig after split -> pre-adjusted by scalar 1.0 / 2.0
    prefix = bars[:4]
    res_prefix = adjust_bars(prefix, ex, "close", "pre", datetime.date(2020, 2, 1))
    assert res_prefix is not prefix
    assert np.allclose(res_prefix["close"], prefix["close"] * 0.5)

    # Split exactly at bar[5]: bars[0:5] get factor 1.0/2.0, bars[5:10] get factor 2.0/2.0
    res = adjust_bars(bars, ex, ["open", "close"], "pre", datetime.date(2020, 2, 1))
    assert np.allclose(res["close"][:5], bars["close"][:5] * 0.5)
    assert np.allclose(res["close"][5:], bars["close"][5:])

    # Split date strictly between two bars (Sunday 2020-01-12 lies between dts[6]=2020-01-10 and dts[7]=2020-01-13)
    mid_ex = convert_date_to_int(datetime.date(2020, 1, 12))
    ex_mid = _make_ex_factors([0, mid_ex], [1.0, 2.0])
    res_mid = adjust_bars(bars, ex_mid, "close", "post", datetime.date(2020, 2, 1))
    assert np.allclose(res_mid["close"][:7], bars["close"][:7])
    assert np.allclose(res_mid["close"][7:], bars["close"][7:] * 2.0)


def test_adjust_bars_more_ex_dates_than_bars():
    dts = _date_ints(4)
    bars = _make_bars(dts)
    # 6 ex_factors spanning all 4 bars (k >= n)
    ex_dates = [0, dts[0] - 1000000, dts[0], dts[1] + 1000000, dts[2], dts[3]]
    ex = _make_ex_factors(ex_dates, [1.0, 1.1, 1.3, 1.7, 2.2, 3.0])
    orig = datetime.date(2021, 1, 1)

    res = adjust_bars(bars, ex, ["open", "volume"], "pre", orig)
    ref = _reference_adjust(bars, ex, {"open", "volume"}, "pre", orig)
    assert np.allclose(res["open"], ref["open"])
    assert np.allclose(res["volume"], ref["volume"])


def test_adjust_bars_unsorted_and_non_contiguous_slices():
    dts = _date_ints(12)
    bars = _make_bars(dts)
    ex = _make_ex_factors([0, dts[3], dts[6], dts[9]], [1.0, 1.5, 2.0, 4.0])
    orig = datetime.date(2020, 3, 1)

    # Non-contiguous strided slice
    strided = bars[::2]
    res_strided = adjust_bars(strided, ex, ["open", "close"], "pre", orig)
    ref_strided = _reference_adjust(strided, ex, {"open", "close"}, "pre", orig)
    assert np.allclose(res_strided["open"], ref_strided["open"])
    assert np.allclose(res_strided["close"], ref_strided["close"])

    # Reversed / unsorted bars
    unsorted_idx = [7, 1, 10, 0, 5, 3, 9, 2]
    unsorted_bars = bars[unsorted_idx]
    unsorted_snapshot = unsorted_bars.copy()
    res_unsorted = adjust_bars(unsorted_bars, ex, ["open", "close", "volume"], "pre", orig)
    ref_unsorted = _reference_adjust(unsorted_bars, ex, {"open", "close", "volume"}, "pre", orig)
    assert np.allclose(res_unsorted["open"], ref_unsorted["open"])
    assert np.allclose(res_unsorted["close"], ref_unsorted["close"])
    assert np.allclose(res_unsorted["volume"], ref_unsorted["volume"])
    assert np.array_equal(unsorted_bars, unsorted_snapshot)


def test_adjust_bars_nan_and_mixed_dtypes_and_non_adjusted_fields():
    dts = _date_ints(8)
    bars = _make_bars(dts, dt_dtype="<i8", float_dtype="<f4")
    bars["close"][2] = np.nan
    bars["volume"][4] = np.nan
    ex = _make_ex_factors([0, dts[3], dts[6]], [1.0, 2.0, 4.0], dt_dtype="<u8")
    orig = datetime.date(2020, 2, 1)

    res = adjust_bars(bars, ex, ["close", "volume"], "pre", orig)
    ref = _reference_adjust(bars, ex, {"close", "volume"}, "pre", orig)
    assert res["close"].dtype == np.float32
    assert res["volume"].dtype == np.float32
    assert np.isnan(res["close"][2])
    assert np.isnan(res["volume"][4])
    assert np.allclose(res["close"], ref["close"], equal_nan=True)
    assert np.allclose(res["volume"], ref["volume"], equal_nan=True)

    # NaN inside ex_cum_factor must not trigger early return
    ex_nan = _make_ex_factors([0, dts[4]], [1.0, np.nan])
    res_nan = adjust_bars(bars, ex_nan, "close", "post", orig)
    assert np.allclose(res_nan["close"][:4], bars["close"][:4], equal_nan=True)
    assert np.all(np.isnan(res_nan["close"][4:]))

    # Non-adjusted field returns bars directly without copying
    assert adjust_bars(bars, ex, "total_turnover", "pre", orig) is bars
    assert adjust_bars(bars, ex, ["datetime", "total_turnover"], "pre", orig) is bars
    assert adjust_bars(bars, ex, [], "pre", orig) is bars


def test_adjust_bars_single_bar_and_duplicate_timestamps():
    dts = _date_ints(6)
    # Duplicate split timestamp
    dup_dts = [dts[0], dts[1], dts[2], dts[2], dts[3], dts[4]]
    bars = _make_bars(dup_dts)
    ex = _make_ex_factors([0, dts[2]], [1.0, 2.0])
    orig = datetime.date(2020, 2, 1)

    res = adjust_bars(bars, ex, "close", "pre", orig)
    assert np.allclose(res["close"][:2], bars["close"][:2] * 0.5)
    assert np.allclose(res["close"][2:], bars["close"][2:])

    # Single bar matching a non-base factor
    single = bars[2:3]
    res_single = adjust_bars(single, ex, "close", "pre", datetime.date(2019, 1, 1))
    assert np.allclose(res_single["close"], single["close"] * 2.0)
