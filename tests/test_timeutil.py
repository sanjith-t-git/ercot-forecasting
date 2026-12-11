import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ercot.timeutil import hour_ending_to_utc  # noqa: E402


def test_hour_ending_24_is_last_hour_of_day():
    ts = hour_ending_to_utc(pd.Series(["01/15/2021"]), pd.Series(["24:00"]))
    # 23:00 CST on Jan 15 = 05:00 UTC Jan 16
    assert ts.iloc[0] == pd.Timestamp("2021-01-16 05:00", tz="UTC")


def test_fall_back_repeated_hour_is_two_distinct_utc_hours():
    d = pd.Series(["11/07/2021", "11/07/2021"])
    he = pd.Series(["02:00", "02:00"])
    rep = pd.Series(["N", "Y"])
    ts = hour_ending_to_utc(d, he, rep)
    assert ts.iloc[0] == pd.Timestamp("2021-11-07 06:00", tz="UTC")  # 01:00 CDT
    assert ts.iloc[1] == pd.Timestamp("2021-11-07 07:00", tz="UTC")  # 01:00 CST


def test_spring_forward_day_has_23_unique_hours():
    days = pd.Series(["03/14/2021"] * 23)
    hes = pd.Series([f"{h:02d}:00" for h in [1, 2] + list(range(4, 25))])
    ts = hour_ending_to_utc(days, hes)
    assert ts.notna().all() and ts.is_unique
    assert (ts.diff().dropna() == pd.Timedelta("1h")).all()
