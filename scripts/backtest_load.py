"""Rolling-origin backtest of the day-ahead ERCOT load model (Jan 2021 onward)."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ercot.features import LOAD_FEATURES, build_table, load_raw  # noqa: E402
from ercot.models import point_score, rolling_backtest, score  # noqa: E402

OUT = ROOT / "results"


def main():
    OUT.mkdir(exist_ok=True)
    raw = load_raw()
    table = build_table(raw, temps="dayahead")
    archive = build_table(raw, temps="archive")
    table.to_parquet(ROOT / "data" / "parquet" / "table.parquet", compression="zstd")
    target = np.log(table["load_mw"] / table["level28"])

    def inverse(pred, rows):
        return np.exp(pred).mul(rows["level28"], axis=0)

    bt = rolling_backtest(table, LOAD_FEATURES, target, inverse, "2021-01",
                          alt=archive)
    bt = bt.join(table[["date", "hour", "load_mw", "load_lag168", "ercot_load_fc"]])
    bt.to_parquet(OUT / "backtest_load.parquet", compression="zstd")

    # Second design: start from ERCOT's own forecast and learn only its correction
    # (target = log(actual / ERCOT forecast)). Only possible from Dec 2023, so the
    # first test is mid-2024 once there are ~6 months to learn from.
    has = table["ercot_load_fc"].notna()
    tadj = table[has]
    adj = rolling_backtest(tadj, LOAD_FEATURES, np.log(tadj["load_mw"] / tadj["ercot_load_fc"]),
                           lambda p, r: np.exp(p).mul(r["ercot_load_fc"], axis=0), "2024-07",
                           train_start="2023-12-01", min_train_days=120)
    adj = adj.join(table[["date", "hour", "load_mw", "load_lag168", "ercot_load_fc"]])
    adj.to_parquet(OUT / "backtest_load_ercot_adjusted.parquet", compression="zstd")
    both = bt.join(adj[["q50"]].rename(columns={"q50": "adj_q50"}), how="inner")
    adj_rows = {}
    for year, s_ in adj.groupby(adj.date.dt.year):
        w = both[both.date.dt.year == year]
        adj_rows[str(year)] = {"ercot_adjusted": score(s_.load_mw, s_),
                               "weather_model_same_hours": point_score(w.load_mw, w.q50),
                               "ercot": point_score(s_.load_mw, s_.ercot_load_fc)}
    adj_rows["all"] = {"ercot_adjusted": score(adj.load_mw, adj),
                       "weather_model_same_hours": point_score(both.load_mw, both.q50),
                       "ercot": point_score(adj.load_mw, adj.ercot_load_fc)}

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
        # same models, fed the optimistic stitched-archive temperatures instead
        r["model_with_archive_temps"] = score(s.load_mw, s[[c for c in s if c.startswith("alt_q")]]
                                              .rename(columns=lambda c: c[4:]))
        rows[name] = r
    rows["ERCOT-adjusted model, by year (Jul 2024 on)"] = adj_rows
    # reference bands for live monitoring: daily MAPE and its 14-day rolling mean
    daily = adj.groupby("date").apply(lambda g: (g.load_mw - g.q50).abs().div(g.load_mw).mean() * 100)
    roll = daily.rolling(14).mean().dropna()
    cov = adj.groupby("date").apply(lambda g: ((g.load_mw >= g.q10) & (g.load_mw <= g.q90)).mean() * 100)
    ref = json.loads((OUT / "reference.json").read_text()) if (OUT / "reference.json").exists() else {}
    ref["load"] = {"daily_mape_median": float(daily.median()),
                   "rolling14_mape_p90": float(roll.quantile(0.9)),
                   "rolling14_mape_p99": float(roll.quantile(0.99)),
                   "cover80_rolling28_p05": float(cov.rolling(28).mean().dropna().quantile(0.05)),
                   "cover80_rolling28_p95": float(cov.rolling(28).mean().dropna().quantile(0.95))}
    (OUT / "reference.json").write_text(json.dumps(ref, indent=2))
    (OUT / "load_scores.json").write_text(json.dumps(rows, indent=2))
    for name, r in rows.items():
        print(f"\n{name}")
        if "by year" in name:
            for yr, d in r.items():
                print(f"  {yr}: " + "  ".join(f"{k} MAPE {v['mape_pct']:.2f}%" for k, v in d.items())
                      + f"  cover80 {d['ercot_adjusted']['cover80_pct']:.1f}%  cover90 {d['ercot_adjusted']['cover90_pct']:.1f}%")
            continue
        for k, v in r.items():
            print(f"  {k:32s} " + "  ".join(f"{a}={b:,.2f}" if isinstance(b, float) else f"{a}={b:,}" for a, b in v.items()))


if __name__ == "__main__":
    main()
