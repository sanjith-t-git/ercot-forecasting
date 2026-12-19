"""Daily live pipeline: refresh data, forecast tomorrow, score past forecasts.

Run once a day in the morning (Central time) by GitHub Actions. Each run:
1. fetches the last few days of actual load and prices, today's ERCOT
   forecasts and a fresh weather forecast, and saves them as small
   `live_<run date>.parquet` files next to the archive;
2. retrains the load and price models on everything known and forecasts
   every hour of tomorrow, appending to live/forecasts.csv together with
   ERCOT's forecast and the naive baselines as they stood at forecast time;
3. scores every past forecast day whose actuals are now in, into
   live/scores.csv.
There is one forecast per day on record. It is replaced only if it was made
with inputs missing and a later run, still before the 10:00 Central deadline,
has all of them. The replaced version stays in the git history.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd

from . import ercot_forecasts, gas, weather
from .api import ErcotAPI
from .features import HUBS, LOAD_FEATURES, PQ, PRICE_FEATURES, ROOT, build_table
from .models import QuantileModel, pinball, qcol
from .timeutil import hour_ending_to_utc

LIVE = ROOT / "live"
TZ = "US/Central"
CALIB_DAYS = 56
PRICE_SCALE = 20.0


def today_central(now: pd.Timestamp | None = None) -> pd.Timestamp:
    now = now or pd.Timestamp.now(tz="UTC")
    return now.tz_convert(TZ).tz_localize(None).normalize()


def _save(df: pd.DataFrame, sub: str, name: str) -> None:
    if len(df):
        (PQ / sub).mkdir(parents=True, exist_ok=True)
        df.to_parquet(PQ / sub / name, compression="zstd", index=False)


def _ts(dates: pd.Series, he: pd.Series, dst: pd.Series) -> pd.Series:
    d = pd.to_datetime(dates).dt.strftime("%m/%d/%Y")
    h = he.astype(str).str.split(":").str[0].astype(int).map(lambda x: f"{x:02d}:00")
    return pd.Series(hour_ending_to_utc(d, h, dst.map({True: "Y", False: "N"})).dt.tz_localize(None).values)


def refresh(api: ErcotAPI, today: pd.Timestamp, back_days: int = 10) -> dict:
    """Fetch recent actuals and the latest forecasts. Returns counts for the run log."""
    tag = f"live_{today:%Y-%m-%d}.parquet"
    start, stop = today - pd.Timedelta(days=back_days), today + pd.Timedelta(days=1)
    log = {}

    js = api.get("np6-345-cd/act_sys_load_by_wzn", size=10000,
                 operatingDayFrom=f"{start:%Y-%m-%d}", operatingDayTo=f"{today:%Y-%m-%d}")
    a = pd.DataFrame(js.get("data", []), columns=[f["name"] for f in js["fields"]])
    load = pd.DataFrame({"ts_utc": _ts(a.operatingDay, a.hourEnding, a.DSTFlag),
                         "zone": "ERCOT", "load_mw": a.total.astype(float)}).dropna()
    _save(load, "load", tag)
    log["actual_load_hours"] = len(load)

    dam, rtm = [], []
    for hub in HUBS:
        js = api.get("np4-190-cd/dam_stlmnt_pnt_prices", size=10000, settlementPoint=hub,
                     deliveryDateFrom=f"{start:%Y-%m-%d}", deliveryDateTo=f"{stop:%Y-%m-%d}")
        d = pd.DataFrame(js.get("data", []), columns=[f["name"] for f in js["fields"]])
        dam.append(pd.DataFrame({"ts_utc": _ts(d.deliveryDate, d.hourEnding, d.DSTFlag), "point": hub,
                                 "dam_price": d.settlementPointPrice.astype(float)}))
        js = api.get("np6-905-cd/spp_node_zone_hub", size=10000, settlementPoint=hub,
                     deliveryDateFrom=f"{start:%Y-%m-%d}", deliveryDateTo=f"{today:%Y-%m-%d}")
        r = pd.DataFrame(js.get("data", []), columns=[f["name"] for f in js["fields"]])
        r = r.groupby(["deliveryDate", "deliveryHour", "DSTFlag"], as_index=False)["settlementPointPrice"].mean()
        rtm.append(pd.DataFrame({"ts_utc": _ts(r.deliveryDate, r.deliveryHour.astype(str), r.DSTFlag),
                                 "point": hub, "rtm_price": r.settlementPointPrice.astype(float)}))
    _save(pd.concat(dam).dropna(), "prices", f"live_dam_{today:%Y-%m-%d}.parquet")
    _save(pd.concat(rtm).dropna(), "prices", f"live_rtm_{today:%Y-%m-%d}.parquet")
    log["dam_rows"], log["rtm_rows"] = sum(map(len, dam)), sum(map(len, rtm))

    # ERCOT's own forecasts: the latest posting so far today (the run is before 10:00 Central)
    now_c = pd.Timestamp.now(tz=TZ)
    until = "23:59:59" if now_c.normalize().tz_localize(None) > today else f"{now_c:%H:%M:%S}"
    for kind in ["load", "wind", "solar"]:
        f = ercot_forecasts._fetch_posting(api, kind, today, window=("00:00:00", until))
        _save(f, f"ercot/{kind}", tag)
        log[f"ercot_{kind}_posted"] = str(f.postedDatetime.iloc[0]) if len(f) else None

    w = pd.concat([_live_weather(c) for c in weather.CITIES])
    _save(w, "weather", tag)
    log["weather_rows"] = len(w)
    try:
        gas.download(PQ / "gas.parquet")
    except Exception as e:  # gas moves slowly; yesterday's file is fine
        log["gas_error"] = str(e)[:100]
    return log


def _live_weather(city: str) -> pd.DataFrame:
    lat, lon = weather.CITIES[city]
    js = weather._call(weather.LIVE_URL, {
        "latitude": lat, "longitude": lon, "hourly": ",".join(weather.VARS), "timezone": "GMT",
        "past_days": 7, "forecast_days": 3, "temperature_unit": "fahrenheit", "wind_speed_unit": "mph"})
    return weather._frame(js, city)


# ---------- forecasting ----------

def _targets(table: pd.DataFrame, rows: pd.DataFrame) -> dict:
    """target name -> (features, target series, inverse, actual column, naive column).

    Load: if ERCOT's forecast for the day is in, learn the correction to it
    (target log(actual / ERCOT), trained on Dec 2023+); the backtest shows this
    beats ERCOT's own forecast by ~5% MAPE from 2025. Otherwise fall back to
    the weather model (target log(actual / 28-day level)).
    """
    if rows["ercot_load_fc"].notna().all():
        load = (LOAD_FEATURES, np.log(table["load_mw"] / table["ercot_load_fc"]),
                lambda p, r: np.exp(p).mul(r["ercot_load_fc"], axis=0), "load_mw", "load_lag168")
    else:
        load = (LOAD_FEATURES, np.log(table["load_mw"] / table["level28"]),
                lambda p, r: np.exp(p).mul(r["level28"], axis=0), "load_mw", "load_lag168")
    out = {"load": load}
    for hub in HUBS:
        out[f"dam_{hub}"] = (PRICE_FEATURES + [f"dam_lag24_{hub}"],
                             np.arcsinh(table[f"dam_{hub}"] / PRICE_SCALE),
                             lambda p, r: PRICE_SCALE * np.sinh(p), f"dam_{hub}", f"dam_lag24_{hub}")
    return out




def forecast(table: pd.DataFrame, day: pd.Timestamp, run_time: pd.Timestamp) -> pd.DataFrame:
    """Forecast every hour of `day` for load and each hub's day-ahead price."""
    rows = table[table["date"] == day]
    if rows.empty:
        raise RuntimeError(f"no feature rows for {day:%Y-%m-%d}")
    cal_start = day - pd.Timedelta(days=1 + CALIB_DAYS)
    out = []
    for name, (feats, target, inverse, actual_col, naive_col) in _targets(table, rows).items():
        # Leave out inputs that are missing for this day. A tree model that never saw an
        # input missing in training reads the gap as zero, which can wreck the forecast.
        missing = [c for c in feats if rows[c].isna().any()]
        feats = [c for c in feats if c not in missing]
        known = target.notna() & (table["date"] <= day - pd.Timedelta(days=2))
        tr = known & (table["date"] < cal_start)
        ca = known & (table["date"] >= cal_start)
        model = QuantileModel(feats).fit(table[tr], target[tr]).calibrate(table[ca], target[ca])
        p = inverse(model.predict(rows), rows)
        p.insert(0, "target", name)
        p["naive"] = rows[naive_col]
        p["ercot"] = rows["ercot_load_fc"] if name == "load" else np.nan
        p["inputs_missing"] = len(missing)
        p["missing_names"] = ";".join(missing)
        p["model"] = ("ercot_adjusted" if name == "load" and rows["ercot_load_fc"].notna().all()
                      else "weather" if name == "load" else "price")
        out.append(p)
    f = pd.concat(out).reset_index()
    f.insert(0, "run_time_utc", run_time.tz_convert("UTC").strftime("%Y-%m-%d %H:%M"))
    f.insert(1, "date", day.strftime("%Y-%m-%d"))
    f["hour"] = f["ts_utc"].dt.tz_localize("UTC").dt.tz_convert(TZ).dt.hour
    f["late"] = run_time.tz_convert(TZ).hour >= 10  # after ERCOT's day-ahead deadline
    return f


def append_forecasts(f: pd.DataFrame) -> None:
    """Save the day's forecast. One already on record is kept, unless it was made with
    inputs missing and this one has them all and is on time."""
    LIVE.mkdir(exist_ok=True)
    path = LIVE / "forecasts.csv"
    if path.exists():
        old = pd.read_csv(path)
        same = old["date"] == f["date"].iloc[0]
        if same.any():
            incomplete = (old.loc[same, "inputs_missing"] > 0).any()
            better = (f["inputs_missing"] == 0).all() and not f["late"].any()
            if not (incomplete and better):
                return
            old = old[~same]
        f = pd.concat([old, f.astype({"ts_utc": str})], ignore_index=True)
    f.to_csv(path, index=False, float_format="%.2f")


# ---------- scoring ----------

def score_past(table: pd.DataFrame) -> pd.DataFrame:
    """Score each (date, target) whose actuals are complete; rewrite live/scores.csv."""
    path = LIVE / "forecasts.csv"
    if not path.exists():
        return pd.DataFrame()
    f = pd.read_csv(path, parse_dates=["ts_utc"])
    actual_cols = {"load": "load_mw", **{f"dam_{h}": f"dam_{h}" for h in HUBS}}
    rows = []
    for (date, target), g in f.groupby(["date", "target"]):
        y = table[actual_cols[target]].reindex(g["ts_utc"]).to_numpy()
        if np.isnan(y).any():
            continue  # not all actuals in yet
        y = pd.Series(y, index=g.index)
        q = g[[qcol(x) for x in (0.05, 0.1, 0.5, 0.9, 0.95)]]
        med = g["q50"]
        r = {"date": date, "target": target, "hours": len(g),
             "mae": float((y - med).abs().mean()),
             "mape_pct": float(((y - med).abs() / y.abs().clip(lower=1)).mean() * 100),
             "pinball": pinball(y, q),
             "cover80_pct": float(((y >= g.q10) & (y <= g.q90)).mean() * 100),
             "cover90_pct": float(((y >= g.q05) & (y <= g.q95)).mean() * 100),
             "naive_mae": float((y - g["naive"]).abs().mean()),
             "ercot_mae": float((y - g["ercot"]).abs().mean()) if g["ercot"].notna().all() else np.nan,
             "late": bool(g["late"].any())}
        rows.append(r)
    s = pd.DataFrame(rows)
    if len(s):
        s.to_csv(LIVE / "scores.csv", index=False, float_format="%.3f")
    return s


def run(now: pd.Timestamp | None = None, fetch: bool = True) -> dict:
    now = now or pd.Timestamp.now(tz="UTC")
    today = today_central(now)
    log = {"run_time_utc": now.strftime("%Y-%m-%d %H:%M"), "forecast_for": f"{today + pd.Timedelta(days=1):%Y-%m-%d}"}
    if fetch:
        log["fetch"] = refresh(ErcotAPI(), today)
    table = build_table()
    f = forecast(table, today + pd.Timedelta(days=1), now)
    append_forecasts(f)
    s = score_past(table)
    log["scored_days"] = int(s["date"].nunique()) if len(s) else 0
    return log


if __name__ == "__main__":  # pragma: no cover
    print(run())
    print(dt.datetime.now())
