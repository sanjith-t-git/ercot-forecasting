"""Build the hourly modeling table.

One row per delivery hour. Every feature must be known at the forecast time:
the morning of the day before delivery (D-1), before ERCOT's 10:00
day-ahead market deadline. The live job runs at 13:50 UTC (07:50 Central in
winter, 08:50 in summer). What that allows:
- weather forecasts for day D (archive; see weather.py for caveats)
- load and real-time prices through D-2 (complete days), and the hourly
  load of D-1 from midnight to 06:00
- day-ahead prices for D-1 (published around 13:30 on D-2)
- ERCOT's own load / wind / solar forecasts posted before 10:00 on D-1
- Henry Hub gas price from D-2 or earlier
`tests/test_features.py` checks these rules.
"""
from __future__ import annotations

from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar

from .weather import CITIES

ROOT = Path(__file__).resolve().parents[2]
PQ = ROOT / "data" / "parquet"
TZ = "US/Central"
HUBS = ["HB_HOUSTON", "HB_NORTH", "HB_WEST", "HB_BUSAVG"]
# Rough share of ERCOT load near each city, for a single weighted temperature.
CITY_WEIGHTS = {"houston": 0.36, "dallas": 0.36, "austin": 0.10, "san_antonio": 0.12, "midland": 0.06}


def _q(sql: str) -> pd.DataFrame:
    con = duckdb.connect()
    con.execute("SET memory_limit='2GB'")
    return con.sql(sql).df()


def _hourly_index(start: str, end: pd.Timestamp) -> pd.DataFrame:
    idx = pd.date_range(start, end, freq="h", name="ts_utc")
    return pd.DataFrame(index=idx)


def _read(pattern: str, cols: str, where: str = "", keys: tuple = ("ts_utc",)) -> pd.DataFrame:
    """Read archive files plus `live_*` files written by the daily pipeline.

    Where both cover an hour, the archive (ERCOT's final settled data) wins;
    among live files (one per run day, `live_YYYY-MM-DD.parquet`) the newest wins.
    """
    d = PQ / pattern
    files = sorted(d.parent.glob(d.name))
    if not files:
        return pd.DataFrame(columns=[c.strip() for c in cols.split(",")])
    lst = ",".join(f"'{f}'" for f in files)
    df = _q(f"select {cols}, filename from read_parquet([{lst}], filename=true, union_by_name=true) {where}")
    df["live"] = df["filename"].str.contains("/live_")
    df = df.sort_values(["live", "filename"], ascending=[True, False], kind="stable")
    return df.drop_duplicates(list(keys), keep="first").drop(columns=["live", "filename"])


def load_raw() -> pd.DataFrame:
    load = _read("load/*.parquet", "ts_utc, load_mw", "where zone='ERCOT'")
    dam = _read("prices/*dam_*.parquet", "ts_utc, point, dam_price", keys=("ts_utc", "point"))
    rtm = _read("prices/*rtm_*.parquet", "ts_utc, point, rtm_price", keys=("ts_utc", "point"))
    dam = dam[dam.point.isin(HUBS)].pivot(index="ts_utc", columns="point", values="dam_price")
    rtm = rtm[rtm.point.isin(HUBS)].pivot(index="ts_utc", columns="point", values="rtm_price")
    dam.columns = [f"dam_{c}" for c in dam.columns]
    rtm.columns = [f"rtm_{c}" for c in rtm.columns]
    w = _read("weather/*.parquet", "*", "where temperature_2m is not null", keys=("ts_utc", "city"))
    # the table runs until the end of the weather forecast, so tomorrow's rows exist
    end = max(load.ts_utc.max(), dam.index.max(), rtm.index.max(), w.ts_utc.max())
    df = _hourly_index("2019-01-01 06:00", end)
    df = df.join(load.set_index("ts_utc")).join(dam).join(rtm)

    for var, short in [("temperature_2m", "temp"), ("dew_point_2m", "dew"), ("wind_speed_10m", "wind"),
                       ("cloud_cover", "cloud"), ("shortwave_radiation", "sw")]:
        p = w.pivot(index="ts_utc", columns="city", values=var)
        p.columns = [f"{short}_{c}" for c in p.columns]
        df = df.join(p)
    w1 = _read("weather/prev1_*.parquet", "*", keys=("ts_utc", "city"))
    p = w1.pivot(index="ts_utc", columns="city", values="temperature_2m_previous_day1")
    p.columns = [f"temp1_{c}" for c in p.columns]
    df = df.join(p)

    for kind, cols in [("load", {"systemTotal": "ercot_load_fc"}),
                       ("wind", {"STWPFSystemWide": "ercot_wind_fc", "genSystemWide": "wind_gen"}),
                       ("solar", {"STPPFSystemWide": "ercot_solar_fc", "genSystemWide": "solar_gen"})]:
        files = list((PQ / "ercot" / kind).glob("*.parquet"))
        if not files:
            continue
        e = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
        e["ts_utc"] = pd.to_datetime(e["ts_utc"])
        e["posted_day"] = pd.to_datetime(e["posted_day"])
        local_day = e.ts_utc.dt.tz_localize("UTC").dt.tz_convert(TZ).dt.tz_localize(None).dt.normalize()
        fc_cols = [c for c in cols if c != "genSystemWide"]
        # forecast made on D-1 for day D
        fc = e[local_day == e.posted_day + pd.Timedelta(days=1)].drop_duplicates("ts_utc", keep="last")
        df = df.join(fc.set_index("ts_utc")[fc_cols].rename(columns=cols).astype(float))
        if "genSystemWide" in cols:
            # actual output: take it from the latest posting that covers the hour
            act = e.dropna(subset=["genSystemWide"]).sort_values("posted_day").drop_duplicates("ts_utc", keep="last")
            df = df.join(act.set_index("ts_utc")[["genSystemWide"]].rename(columns=cols).astype(float))

    for c in ["ercot_load_fc", "ercot_wind_fc", "ercot_solar_fc", "wind_gen", "solar_gen"]:
        if c not in df:
            df[c] = np.nan  # report not downloaded (yet): keep the column, empty
    gas_file = PQ / "gas.parquet"
    if gas_file.exists():
        df.attrs["gas"] = pd.read_parquet(gas_file)
    return df


def _holidays(start, end) -> set:
    cal = USFederalHolidayCalendar().holidays(start, end)
    extra = [d + pd.Timedelta(days=1) for d in cal if d.month == 11 and d.day >= 22]  # day after Thanksgiving
    extra += [pd.Timestamp(y, 12, 24) for y in range(start.year, end.year + 1)]
    return set(cal) | set(extra)


def build_table(raw: pd.DataFrame | None = None, temps: str = "dayahead") -> pd.DataFrame:
    """temps="dayahead": use the temperature forecast issued the day before wherever
    the archive has it (Mar 2021 on), so training and calibration see realistic
    forecast errors. temps="archive": the stitched short-range archive throughout
    (optimistic; kept to measure the difference)."""
    raw = load_raw() if raw is None else raw
    df = raw.copy()
    if temps == "dayahead":
        for c in CITIES:
            if f"temp1_{c}" in df:
                df[f"temp_{c}"] = df[f"temp1_{c}"].fillna(df[f"temp_{c}"])
    local = df.index.tz_localize("UTC").tz_convert(TZ)
    df["date"] = local.tz_localize(None).normalize()
    df["hour"] = local.hour
    df["dow"] = local.day_of_week
    hol = _holidays(df.date.min(), df.date.max())
    df["holiday"] = df["date"].isin(hol).astype(int)
    doy = local.day_of_year.to_numpy()
    df["doy_sin"] = np.sin(2 * np.pi * doy / 365.25)
    df["doy_cos"] = np.cos(2 * np.pi * doy / 365.25)

    # weather, day-D forecast
    tcols = [f"temp_{c}" for c in CITY_WEIGHTS]
    df["temp_w"] = sum(df[f"temp_{c}"] * w for c, w in CITY_WEIGHTS.items())
    df["temp1_w"] = sum(df[f"temp1_{c}"] * w for c, w in CITY_WEIGHTS.items())
    df["dew_w"] = sum(df[f"dew_{c}"] * w for c, w in CITY_WEIGHTS.items())
    df["cdd"] = (df["temp_w"] - 65).clip(lower=0)
    df["hdd"] = (65 - df["temp_w"]).clip(lower=0)
    day = df.groupby("date")
    df["temp_w_dmax"] = day["temp_w"].transform("max")
    df["temp_w_dmin"] = day["temp_w"].transform("min")
    df["temp_spread"] = df[tcols].max(axis=1) - df[tcols].min(axis=1)

    # load history (positional lags on the complete UTC hourly index)
    df["load_lag48"] = df["load_mw"].shift(48)
    df["load_lag168"] = df["load_mw"].shift(168)
    daily = df.groupby("date").agg(load_d=("load_mw", "mean"), temp_d=("temp_w", "mean"),
                                   rtm_d=("rtm_HB_BUSAVG", "mean"), dam_d=("dam_HB_BUSAVG", "mean"))
    # 28-day level ending D-2: complete days only
    daily["level28"] = daily["load_d"].shift(2).rolling(28, min_periods=20).mean()
    daily["temp28"] = daily["temp_d"].shift(2).rolling(28, min_periods=20).mean()
    daily["load_d2"] = daily["load_d"].shift(2)
    daily["rtm_d2"] = daily["rtm_d"].shift(2)
    daily["rtm7"] = daily["rtm_d"].shift(2).rolling(7, min_periods=5).mean()
    daily["dam_d1"] = daily["dam_d"].shift(1)  # D-1 day-ahead prices are public by D-2 13:30
    # D-1 actual load from local hours 0-5: published well before the daily run
    # (07:50 Central in winter, 08:50 in summer)
    early = df[df["hour"] < 6].groupby("date")["load_mw"].mean()
    daily["load_d1_early"] = early.shift(1)
    early_lvl = early.shift(8)  # same window one week back
    daily["load_d1_early_vs_wk"] = daily["load_d1_early"] / early_lvl.reindex(daily.index)
    df = df.join(daily.drop(columns=["load_d", "temp_d", "rtm_d", "dam_d"]), on="date")
    df["load_lag48_rel"] = df["load_lag48"] / df["level28"]
    df["load_lag168_rel"] = df["load_lag168"] / df["level28"]
    df["load_d1_early_rel"] = df["load_d1_early"] / df["level28"]

    # prices: D-1 same-hour day-ahead price
    for h in HUBS:
        df[f"dam_lag24_{h}"] = df[f"dam_{h}"].shift(24)

    # gas: last value dated D-2 or earlier
    gas = raw.attrs.get("gas")
    if gas is not None:
        g = gas.set_index("date")["gas"].asfreq("D").ffill()
        g = g.reindex(pd.date_range(g.index.min(), df["date"].max(), freq="D")).ffill()
        df["gas"] = df["date"].map(g.shift(2))

    if "ercot_load_fc" in df:
        df["ercot_load_fc_rel"] = df["ercot_load_fc"] / df["level28"]
        df["ercot_net_load_fc"] = df["ercot_load_fc"] - df.get("ercot_wind_fc", 0) - df.get("ercot_solar_fc", 0)
        df["ercot_renew_share_fc"] = (df.get("ercot_wind_fc", 0) + df.get("ercot_solar_fc", 0)) / df["ercot_load_fc"]
    df.index.name = "ts_utc"
    return df


LOAD_FEATURES = [
    "hour", "dow", "holiday", "doy_sin", "doy_cos",
    *[f"temp_{c}" for c in CITY_WEIGHTS], *[f"dew_{c}" for c in CITY_WEIGHTS],
    "temp_w", "dew_w", "cdd", "hdd", "temp_w_dmax", "temp_w_dmin", "temp_spread",
    "sw_houston", "sw_dallas", "cloud_houston", "cloud_dallas", "wind_houston", "wind_dallas",
    "load_lag48_rel", "load_lag168_rel", "temp28", "load_d1_early_vs_wk", "load_d1_early_rel",
    "ercot_load_fc_rel",  # ERCOT's own forecast, public before the 10:00 deadline (Dec 2023 on)
]

PRICE_FEATURES = [
    "hour", "dow", "holiday", "doy_sin", "doy_cos",
    "temp_w", "dew_w", "cdd", "hdd", "temp_w_dmax", "temp_w_dmin", "temp_spread",
    *[f"wind_{c}" for c in CITIES], *[f"sw_{c}" for c in CITIES], *[f"cloud_{c}" for c in CITIES],
    "level28", "load_lag48_rel", "load_d1_early_rel", "temp28",
    "dam_d1", "rtm_d2", "rtm7", "gas",
    "ercot_load_fc", "ercot_wind_fc", "ercot_solar_fc", "ercot_net_load_fc", "ercot_renew_share_fc",
]  # plus f"dam_lag24_{hub}" for the hub being forecast
