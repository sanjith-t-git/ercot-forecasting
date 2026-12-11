"""Rolling-origin backtest of the day-ahead ERCOT load model (Jan 2021 onward)."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ercot.features import CITY_WEIGHTS, LOAD_FEATURES, build_table  # noqa: E402
from ercot.models import point_score, rolling_backtest, score  # noqa: E402
from ercot.weather import CITIES  # noqa: E402

OUT = ROOT / "results"


def with_true_dayahead_temps(t: pd.DataFrame) -> pd.DataFrame:
    """Swap archived temperatures for the forecast issued the day before, then redo derived columns."""
    a = t.copy()
    for c in CITIES:
        a[f"temp_{c}"] = a[f"temp1_{c}"]
    CITIES_W = list(CITY_WEIGHTS)
    a["temp_w"] = sum(a[f"temp_{c}"] * w for c, w in CITY_WEIGHTS.items())
    a["cdd"] = (a["temp_w"] - 65).clip(lower=0)
    a["hdd"] = (65 - a["temp_w"]).clip(lower=0)
    g = a.groupby("date")["temp_w"]
    a["temp_w_dmax"], a["temp_w_dmin"] = g.transform("max"), g.transform("min")
    tc = [f"temp_{c}" for c in CITIES_W]
    a["temp_spread"] = a[tc].max(axis=1) - a[tc].min(axis=1)
    return a


def main():
    OUT.mkdir(exist_ok=True)
    table = build_table()
    table.to_parquet(ROOT / "data" / "parquet" / "table.parquet", compression="zstd")
    target = np.log(table["load_mw"] / table["level28"])

    def inverse(pred, rows):
        return np.exp(pred).mul(rows["level28"], axis=0)

    bt = rolling_backtest(table, LOAD_FEATURES, target, inverse, "2021-01",
                          alt=with_true_dayahead_temps(table))
    bt = bt.join(table[["date", "hour", "load_mw", "load_lag168", "ercot_load_fc"]])
    bt.to_parquet(OUT / "backtest_load.parquet", compression="zstd")

    periods = {
        "all (2021-01 to now)": bt.index == bt.index,
        "Winter Storm Uri (Feb 10-20, 2021)": (bt.date >= "2021-02-10") & (bt.date <= "2021-02-20"),
        "2021 excluding Uri": (bt.date.dt.year == 2021) & ~((bt.date >= "2021-02-10") & (bt.date <= "2021-02-20")),
        "summer 2023 (Jun-Aug)": (bt.date >= "2023-06-01") & (bt.date <= "2023-08-31"),
        "Dec 2023 to now (ERCOT benchmark available)": bt.ercot_load_fc.notna(),
    }
    rows = {}
    for name, m in periods.items():
        s = bt[m]
        r = {"model": score(s.load_mw, s), "same_hour_last_week": point_score(s.load_mw, s.load_lag168)}
        if s.ercot_load_fc.notna().any():
            r["ercot"] = point_score(s.load_mw, s.ercot_load_fc)
            same = s.ercot_load_fc.notna()
            r["model_same_hours"] = point_score(s.load_mw[same], s.q50[same])
        alt_ok = s.alt_q50.notna()
        if alt_ok.any():
            r["model_archive_temps_same_hours"] = point_score(s.load_mw[alt_ok], s.q50[alt_ok])
            r["model_true_dayahead_temps"] = score(s.load_mw[alt_ok], s.loc[alt_ok, [c for c in s if c.startswith("alt_q")]]
                                                   .rename(columns=lambda c: c[4:]))
        rows[name] = r
    (OUT / "load_scores.json").write_text(json.dumps(rows, indent=2))
    for name, r in rows.items():
        print(f"\n{name}")
        for k, v in r.items():
            print(f"  {k:32s} " + "  ".join(f"{a}={b:,.2f}" if isinstance(b, float) else f"{a}={b:,}" for a, b in v.items()))


if __name__ == "__main__":
    main()
