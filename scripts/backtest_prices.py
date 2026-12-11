"""Rolling-origin backtest of day-ahead (DAM) hub price forecasts, Jan 2021 onward.

Prices are modeled as asinh(price / 20). Quantiles survive any increasing
transform exactly, so converting back gives the price quantiles, while the
transform keeps $5,000 hours from dominating training. Prices can be
negative, which asinh handles (a log would not).

ERCOT's wind, solar and load forecasts only exist from Dec 2023 (the Public
API's start); before that those features are missing and LightGBM learns
to route around them. Uri and summer 2023 are therefore forecast from
weather, calendar, gas and recent prices only.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ercot.features import HUBS, build_table  # noqa: E402
from ercot.models import point_score, rolling_backtest, score  # noqa: E402
from ercot.weather import CITIES  # noqa: E402

OUT = ROOT / "results"
SCALE = 20.0
COMMON = [
    "hour", "dow", "holiday", "doy_sin", "doy_cos",
    "temp_w", "dew_w", "cdd", "hdd", "temp_w_dmax", "temp_w_dmin", "temp_spread",
    *[f"wind_{c}" for c in CITIES], *[f"sw_{c}" for c in CITIES], *[f"cloud_{c}" for c in CITIES],
    "level28", "load_lag48_rel", "load_d1_early_rel", "temp28",
    "dam_d1", "rtm_d2", "rtm7", "gas",
    "ercot_load_fc", "ercot_wind_fc", "ercot_solar_fc", "ercot_net_load_fc", "ercot_renew_share_fc",
]
SPIKE = 500.0  # $/MWh


def spike_stats(y: pd.Series, p: pd.DataFrame) -> dict:
    s = y > SPIKE
    flagged = p["q95"] > 150
    return {"spike_hours": int(s.sum()),
            "spikes_flagged_pct": float((flagged & s).sum() / max(s.sum(), 1) * 100),
            "flagged_hours": int(flagged.sum()),
            "flag_precision_pct": float((flagged & s).sum() / max(flagged.sum(), 1) * 100)}


def run(table: pd.DataFrame, hub: str) -> pd.DataFrame:
    feats = COMMON + [f"dam_lag24_{hub}"]
    target = np.arcsinh(table[f"dam_{hub}"] / SCALE)

    def inverse(pred, rows):
        return SCALE * np.sinh(pred)

    bt = rolling_backtest(table, feats, target, inverse, "2021-01")
    return bt.join(table[["date", "hour", f"dam_{hub}", f"dam_lag24_{hub}"]]
                   .rename(columns={f"dam_{hub}": "price", f"dam_lag24_{hub}": "naive"}))


def main(hubs):
    OUT.mkdir(exist_ok=True)
    tpath = ROOT / "data" / "parquet" / "table.parquet"
    table = pd.read_parquet(tpath) if tpath.exists() else build_table()
    scores = {}
    for hub in hubs:
        print(f"\n== {hub}")
        bt = run(table, hub)
        bt.to_parquet(OUT / f"backtest_dam_{hub}.parquet", compression="zstd")
        periods = {
            "all (2021-01 to now)": bt.index == bt.index,
            "Winter Storm Uri (Feb 10-20, 2021)": (bt.date >= "2021-02-10") & (bt.date <= "2021-02-20"),
            "summer 2023 (Jun-Aug)": (bt.date >= "2023-06-01") & (bt.date <= "2023-08-31"),
            "2025-01 to now": bt.date >= "2025-01-01",
        }
        scores[hub] = {}
        for name, m in periods.items():
            s = bt[m]
            scores[hub][name] = {"model": score(s.price, s), "yesterday_same_hour": point_score(s.price, s.naive),
                                 "spikes": spike_stats(s.price, s)}
    (OUT / "price_scores.json").write_text(json.dumps(scores, indent=2))
    for hub, per in scores.items():
        print(f"\n### {hub}")
        for name, r in per.items():
            m, n, sp = r["model"], r["yesterday_same_hour"], r["spikes"]
            print(f"  {name:38s} model MAE ${m['mae']:7.2f}  naive MAE ${n['mae']:7.2f}  "
                  f"80% cover {m['cover80_pct']:4.1f}%  90% cover {m['cover90_pct']:4.1f}%  "
                  f"spikes {sp['spike_hours']} flagged {sp['spikes_flagged_pct']:.0f}%")


if __name__ == "__main__":
    main(sys.argv[1:] or HUBS)
