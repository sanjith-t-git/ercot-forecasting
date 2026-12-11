"""ERCOT time handling.

ERCOT publishes in Central Prevailing Time with "hour ending" labels
(01:00 ... 24:00). On the autumn DST change it repeats hour 02:00 and
marks the second copy with a repeated-hour flag ("Y"). Everything in this
project is stored as a UTC timestamp for the *start* of the hour, which
is unambiguous and makes joins between sources safe. Parquet files store
it as a naive timestamp that is always UTC (column name `ts_utc`).
"""
from __future__ import annotations

import pandas as pd

TZ = "US/Central"


def hour_ending_to_utc(dates: pd.Series, hour_ending: pd.Series,
                       repeated: pd.Series | None = None) -> pd.Series:
    """Turn (date, 'HH:MM' hour-ending, repeated flag) into UTC hour-start."""
    d = pd.to_datetime(dates.astype(str), format="%m/%d/%Y")
    he = hour_ending.astype(str).str.slice(0, 2).astype(int)
    local = d + pd.to_timedelta(he - 1, unit="h")
    if repeated is None:
        rep = pd.Series(False, index=dates.index)
    else:
        rep = repeated.astype(str).str.upper().eq("Y")
    # For the repeated hour the first copy is CDT (dst=True), the second CST.
    ambiguous = (~rep).to_numpy()
    out = local.dt.tz_localize(TZ, ambiguous=ambiguous, nonexistent="NaT")
    return out.dt.tz_convert("UTC")


def utc_to_local(ts: pd.Series | pd.DatetimeIndex):
    return ts.tz_convert(TZ)
