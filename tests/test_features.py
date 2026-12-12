"""No-leakage test: changing anything observed from the start of D-1 on (ERCOT
publishes actual load and prices for a day only after it ends) must not change
any feature row for day D. D-1's day-ahead prices are the exception: they were
published on D-2."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ercot.features import HUBS, build_table  # noqa: E402
from ercot.weather import CITIES  # noqa: E402

FORECAST_INPUTS = ("temp", "dew", "wind", "cloud", "sw", "ercot_")  # forecasts for D: allowed


def _synthetic_raw(days=60, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2024-01-01 06:00", periods=24 * days, freq="h", name="ts_utc")
    df = pd.DataFrame(index=idx)
    df["load_mw"] = 50000 + rng.normal(0, 3000, len(idx))
    for h in HUBS:
        df[f"dam_{h}"] = rng.gamma(2, 20, len(idx))
        df[f"rtm_{h}"] = rng.gamma(2, 20, len(idx))
    for c in CITIES:
        for v in ["temp", "dew", "wind", "cloud", "sw", "temp1"]:
            df[f"{v}_{c}"] = rng.normal(60, 10, len(idx))
    for c in ["ercot_load_fc", "ercot_wind_fc", "ercot_solar_fc", "wind_gen", "solar_gen"]:
        df[c] = rng.normal(20000, 2000, len(idx))
    gas = pd.DataFrame({"date": pd.date_range("2023-12-01", "2024-04-01"),
                        "gas": rng.normal(3, 0.3, 123)})
    df.attrs["gas"] = gas
    return df


def test_features_for_day_d_ignore_anything_after_cutoff():
    raw = _synthetic_raw()
    D = pd.Timestamp("2024-02-15")
    cutoff_local = D - pd.Timedelta(days=1)  # nothing observed on D-1 is published by the morning run
    cutoff_utc = cutoff_local.tz_localize("US/Central").tz_convert("UTC").tz_localize(None)

    base = build_table(raw.copy())
    poked = raw.copy()
    after = poked.index >= cutoff_utc
    observed = [c for c in poked.columns if not c.startswith(FORECAST_INPUTS)]
    poked.loc[after, observed] = poked.loc[after, observed] * 3 + 999
    # the day-ahead prices for D are published at 13:30 on D-1, so they are unknown too;
    # D-1's day-ahead prices were already public, so restore those
    d1 = (poked.index.tz_localize("UTC").tz_convert("US/Central").tz_localize(None).normalize()
          == D - pd.Timedelta(days=1))
    dam_cols = [c for c in poked.columns if c.startswith("dam_")]
    poked.loc[d1, dam_cols] = raw.loc[d1, dam_cols]
    gas = raw.attrs["gas"].copy()
    gas.loc[gas.date >= D - pd.Timedelta(days=1), "gas"] += 50
    poked.attrs["gas"] = gas
    test = build_table(poked)

    targets = {"load_mw", *dam_cols, *[c for c in raw.columns if c.startswith("rtm_")], "wind_gen", "solar_gen"}
    feats = [c for c in base.columns if c not in targets]
    rows = base["date"] == D
    pd.testing.assert_frame_equal(base.loc[rows, feats], test.loc[rows, feats])
