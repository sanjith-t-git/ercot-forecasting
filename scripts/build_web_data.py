"""Build the 3D site's data files from the saved backtests (run after the backtest scripts).

web/public/days/<year>.bin  every backtest day, 24 local hours x 13 columns of uint16 in units of 2 MW:
                            q10, q50, q90, ERCOT's forecast, actual, then the 8 weather zones
                            (65535 = no value). Days run in order from the year's first day.
web/public/results.json     scores, battery revenue, hourly price shapes and the battery game's days
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "web" / "public"
TZ = "US/Central"
ZONES = ["COAST", "EAST", "FWEST", "NCENT", "NORTH", "SCENT", "SOUTH", "WEST"]
HUBS = ["HB_HOUSTON", "HB_NORTH", "HB_WEST", "HB_BUSAVG"]
COLS = ["q10", "q50", "q90", "ercot", "actual", *ZONES]
MISSING, UNIT = 65535, 2


def local(index):
    t = index.tz_localize("UTC").tz_convert(TZ)
    return t.tz_localize(None).normalize(), t.hour


def by_day(df):
    """One row per (date, local hour). The repeated fall hour keeps its first value."""
    df = df.copy()
    df["date"], df["hour"] = local(df.index)
    return df.drop_duplicates(["date", "hour"]).set_index(["date", "hour"])


def load_days():
    old = pd.read_parquet(ROOT / "results/backtest_load.parquet")
    new = pd.read_parquet(ROOT / "results/backtest_load_ercot_adjusted.parquet")
    d = old[["q10", "q50", "q90", "load_mw", "ercot_load_fc"]].copy()
    q = ["q10", "q50", "q90"]
    d.loc[new.index, q] = new[q]  # the model used live, wherever it could be tested
    d = d.rename(columns={"load_mw": "actual", "ercot_load_fc": "ercot"})
    z = pd.concat([pd.read_parquet(f) for f in sorted((ROOT / "data/parquet/load").glob("load_*.parquet"))])
    z = z[z.zone.isin(ZONES)].pivot(index="ts_utc", columns="zone", values="load_mw")
    d = by_day(d.join(z))[COLS]
    first_new = local(new.index)[0].min()
    index = {}
    for year, g in d.groupby(d.index.get_level_values("date").year):
        days = pd.date_range(g.index.get_level_values("date").min(), g.index.get_level_values("date").max())
        g = g.reindex(pd.MultiIndex.from_product([days, range(24)]))
        a = np.where(g.isna(), MISSING, np.round(g.to_numpy(float) / UNIT))
        a.astype("<u2").tofile(OUT / "days" / f"{year}.bin")
        index[str(year)] = {"first": f"{days[0]:%Y-%m-%d}", "days": len(days)}
    return index, f"{first_new:%Y-%m-%d}"


def price_shapes():
    p = pd.concat([pd.read_parquet(f) for f in sorted((ROOT / "data/parquet/prices").glob("dam_*.parquet"))])
    date, hour = local(pd.DatetimeIndex(p.ts_utc))
    p = p.assign(year=date.year, hour=hour)
    out = {}
    for hub in HUBS:
        t = p[p.point == hub].groupby(["year", "hour"]).dam_price.median().unstack()
        out[hub] = {str(y): [round(v, 2) for v in r] for y, r in zip(t.index, t.to_numpy())}
    return out


def game_days(n=12):
    """Days for the battery game: drawn at random from the 2025-26 Houston backtest."""
    d = pd.read_parquet(ROOT / "results/backtest_dam_HB_HOUSTON.parquet")
    d = d[d.date >= "2025-01-01"]
    full = d.groupby("date").filter(lambda g: len(g) == 24 and g[["price", "q50"]].notna().all().all())
    money = pd.read_parquet(ROOT / "results/battery_HB_HOUSTON.parquet")[["perfect", "forecast"]]
    pick = sorted(np.random.default_rng(7).choice(full.date.unique(), n, replace=False))
    return [{"date": f"{pd.Timestamp(x):%Y-%m-%d}",
             "earned": {k: round(v) for k, v in money.loc[pd.Timestamp(x)].items()},
             **{k: [round(v, 2) for v in full[full.date == x].sort_values("hour")[c]]
                for k, c in [("forecast", "q50"), ("low", "q10"), ("high", "q90"), ("price", "price")]}} for x in pick]


def main():
    (OUT / "days").mkdir(parents=True, exist_ok=True)
    years, new_from = load_days()
    load = json.loads((ROOT / "results/load_scores.json").read_text())
    price = json.loads((ROOT / "results/price_scores.json").read_text())
    battery = json.loads((ROOT / "results/battery_summary.json").read_text())
    adj = load["ERCOT-adjusted model, by year (Jul 2024 on)"]
    cover = {"Uri, Feb 2021": "Winter Storm Uri (Feb 10-20, 2021)", "Summer 2023": "summer 2023 (Jun-Aug)"}
    json.dump({
        "years": years, "ercot_adjusted_from": new_from,
        "by_year": {y: {"model": r["ercot_adjusted"]["mape_pct"], "ercot": r["ercot"]["mape_pct"],
                        "cover80": r["ercot_adjusted"]["cover80_pct"]} for y, r in adj.items()},
        "periods": {k: {"model": load[v]["model"]["mape_pct"], "cover80": load[v]["model"]["cover80_pct"],
                        "last_week": load[v]["same_hour_last_week"]["mape_pct"]} for k, v in cover.items()},
        "price": {h: {"model": price[h]["2025-01 to now"]["model"]["mae"],
                      "yesterday": price[h]["2025-01 to now"]["yesterday_same_hour"]["mae"]} for h in HUBS},
        "battery": {h: battery[h]["per_year_usd"] for h in HUBS},
        "price_shape": price_shapes(), "game": game_days(),
    }, open(OUT / "results.json", "w"), separators=(",", ":"))


if __name__ == "__main__":
    main()
