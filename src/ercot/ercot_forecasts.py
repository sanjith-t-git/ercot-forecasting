"""ERCOT's own day-ahead forecasts (the benchmark) and wind/solar output.

For each posting day P we take the last report posted between 09:00 and
09:59 Central, i.e. what was public before the 10:00 day-ahead market
deadline, and keep:
- load:  ERCOT's in-use load forecast for delivery day P+1 (NP3-565-CD)
- wind:  STWPF forecast and COP HSL for P+1, plus actual output for the
         past 48 h (NP4-732-CD)
- solar: STPPF forecast for P+1, plus actual output (NP4-737-CD)
The Public API only has data from 2023-12-11.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .api import ErcotAPI
from .timeutil import hour_ending_to_utc

REPORTS = {
    "load": ("np3-565-cd/lf_by_model_weather_zone", {"inUseFlag": "true"}),
    "wind": ("np4-732-cd/wpp_hrly_avrg_actl_fcast", {}),
    "solar": ("np4-737-cd/spp_hrly_avrg_actl_fcast", {}),
}
FIRST_DAY = pd.Timestamp("2023-12-11")


def _fetch_posting(api: ErcotAPI, kind: str, day: pd.Timestamp,
                   window: tuple[str, str] = ("09:00:00", "09:59:59")) -> pd.DataFrame:
    """Latest posting on `day` inside the (Central time) window."""
    path, extra = REPORTS[kind]
    params = dict(extra, size=5000,
                  postedDatetimeFrom=f"{day:%Y-%m-%d}T{window[0]}",
                  postedDatetimeTo=f"{day:%Y-%m-%d}T{window[1]}")
    if kind == "load":
        nxt = day + pd.Timedelta(days=1)
        params.update(deliveryDateFrom=f"{nxt:%Y-%m-%d}", deliveryDateTo=f"{nxt:%Y-%m-%d}")
    js = api.get(path, **params)
    rows = js.get("data", [])
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows, columns=[f["name"] for f in js["fields"]])
    df = df[df["postedDatetime"] == df["postedDatetime"].max()]  # latest posting before 10:00
    he = df["hourEnding"].astype(str).str.split(":").str[0].astype(int).map(lambda h: f"{h:02d}:00")
    dates = pd.to_datetime(df["deliveryDate"]).dt.strftime("%m/%d/%Y")
    df.insert(0, "ts_utc", hour_ending_to_utc(dates, he, df["DSTFlag"].map({True: "Y", False: "N"})).values)
    df.insert(1, "posted_day", day)
    return df.dropna(subset=["ts_utc"])


def download(kind: str, start: pd.Timestamp, end: pd.Timestamp, out_dir: Path,
             api: ErcotAPI | None = None) -> None:
    """One Parquet file per posting month; finished months are skipped."""
    api = api or ErcotAPI()
    out_dir = out_dir / kind
    out_dir.mkdir(parents=True, exist_ok=True)
    this_month = pd.Timestamp.now().to_period("M")
    for month in pd.period_range(max(start, FIRST_DAY), end, freq="M"):
        target = out_dir / f"{kind}_{month}.parquet"
        if target.exists() and month < this_month:
            continue
        days = pd.date_range(max(month.start_time, start, FIRST_DAY),
                             min(month.end_time.normalize(), end), freq="D")
        parts, failed = [], 0
        for d in days:
            try:
                parts.append(_fetch_posting(api, kind, d))
            except Exception as e:
                failed += 1
                print(f"    {kind} {d:%Y-%m-%d} failed: {str(e)[:120]}")
        parts = [p for p in parts if len(p)]
        # A month is only saved when every request worked, so a rerun retries it.
        # Days ERCOT simply has no posting for are fine (they return empty).
        if parts and not failed:
            pd.concat(parts, ignore_index=True).to_parquet(target, compression="zstd", index=False)
        print(f"  {kind} {month}: {sum(map(len, parts))} rows from {len(parts)}/{len(days)} days"
              + (f", {failed} failed: not saved, rerun to retry" if failed else ""))
