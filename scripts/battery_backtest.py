"""Battery arbitrage backtest on the day-ahead price forecasts (run backtest_prices.py first)."""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ercot.battery import Battery, run_days  # noqa: E402
from ercot.features import HUBS  # noqa: E402

OUT = ROOT / "results"


def main(hubs):
    b = Battery()
    summary = {}
    for hub in hubs:
        f = OUT / f"backtest_dam_{hub}.parquet"
        if not f.exists():
            print(f"skip {hub}: no price backtest")
            continue
        bt = pd.read_parquet(f).rename(columns={"q50": "forecast"})
        days = run_days(bt[["date", "hour", "price", "forecast", "naive"]], b)
        days.to_parquet(OUT / f"battery_{hub}.parquet")
        per_year = days.groupby(days.index.year).sum()
        cols = ["perfect", "forecast", "yesterday", "fixed_rule"]
        summary[hub] = {
            "per_year_usd": per_year[cols].round(0).to_dict(orient="index"),
            "capture_vs_perfect_pct": (per_year[cols].div(per_year["perfect"], axis=0) * 100)
                                       .round(1).to_dict(orient="index"),
            "total_usd": days[cols].sum().round(0).to_dict(),
            "days": len(days),
        }
        print(f"\n### {hub}  ({len(days)} days, $ per year for a {b.power_mw:.0f} MW / {b.energy_mwh:.0f} MWh battery)")
        print((per_year[cols] / 1e6).round(2).rename(columns=lambda c: c + " $M").to_string())
        print("share of perfect-foresight revenue, %:")
        print((per_year[cols].div(per_year["perfect"], axis=0) * 100).round(0).to_string())
    (OUT / "battery_summary.json").write_text(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main(sys.argv[1:] or HUBS)
