"""Hourly weather forecasts for the five Texas cities that drive ERCOT load.

Two archives from Open-Meteo (free, no key):
- historical-forecast API (2019+): stitched short-range forecasts for
  temperature, dew point, wind, cloud and solar radiation. Slightly better
  than a true day-ahead forecast; used for training.
- previous-runs API, `*_previous_day1` (temperature only, ~Mar 2021+): the
  forecast as issued a day earlier. Used to measure how optimistic the
  stitched archive makes backtest scores.
The live pipeline uses the regular forecast API at run time, which is a real
day-ahead forecast.
"""
from __future__ import annotations

import time
from pathlib import Path

import pandas as pd
import requests

CITIES = {  # weight hint: the ERCOT weather zone each city sits in
    "houston": (29.76, -95.37),      # COAST
    "dallas": (32.78, -96.80),       # NCENT
    "austin": (30.27, -97.74),       # SCENT
    "san_antonio": (29.42, -98.49),  # SCENT
    "midland": (31.99, -102.08),     # FWEST
    "amarillo": (35.22, -101.83),    # Panhandle wind (outside ERCOT load, inside its wind fleet)
    "corpus_christi": (27.80, -97.40),  # coastal wind
}
VARS = ["temperature_2m", "dew_point_2m", "wind_speed_10m", "cloud_cover", "shortwave_radiation"]
HIST_URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"
PREV_URL = "https://previous-runs-api.open-meteo.com/v1/forecast"
LIVE_URL = "https://api.open-meteo.com/v1/forecast"


# No answer at all (timeout, dropped connection), as opposed to an error reply.
NO_ANSWER = (requests.Timeout, requests.ConnectionError, requests.exceptions.ChunkedEncodingError)


def _call(url: str, params: dict) -> dict:
    for attempt in range(6):
        try:
            r = requests.get(url, params=params, timeout=60)
        except NO_ANSWER:
            if attempt == 5:
                raise
            time.sleep(10 * (attempt + 1))
            continue
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(10 * (attempt + 1))
            continue
        r.raise_for_status()
        return r.json()
    r.raise_for_status()
    return {}


def _frame(js: dict, city: str) -> pd.DataFrame:
    h = js["hourly"]
    df = pd.DataFrame(h)
    df["ts_utc"] = pd.to_datetime(df.pop("time"))
    df.insert(0, "city", city)
    return df


def fetch(url: str, variables: list[str], start: str, end: str, city: str) -> pd.DataFrame:
    lat, lon = CITIES[city]
    js = _call(url, {"latitude": lat, "longitude": lon, "start_date": start, "end_date": end,
                     "hourly": ",".join(variables), "timezone": "GMT",
                     "temperature_unit": "fahrenheit", "wind_speed_unit": "mph"})
    return _frame(js, city)


def download_history(out_dir: Path, first_year: int = 2019) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    today = pd.Timestamp.now().normalize()
    for year in range(first_year, today.year + 1):
        for name, url, variables, y0 in [
            ("hist", HIST_URL, VARS, first_year),
            ("prev1", PREV_URL, ["temperature_2m_previous_day1"], 2021),
        ]:
            if year < y0:
                continue
            target = out_dir / f"{name}_{year}.parquet"
            if target.exists() and year < today.year:
                continue
            end = min(pd.Timestamp(f"{year}-12-31"), today - pd.Timedelta(days=1))
            parts = [fetch(url, variables, f"{year}-01-01", f"{end:%Y-%m-%d}", c) for c in CITIES]
            df = pd.concat(parts, ignore_index=True)
            df.to_parquet(target, compression="zstd", index=False)
            print(f"  weather {name} {year}: {len(df)} rows")
