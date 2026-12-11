"""Henry Hub daily natural gas spot price (FRED series DHHNGSP, no key needed).

Gas plants set the ERCOT price in most hours, so the gas price sets the
general price level.
"""
from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
import requests

URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DHHNGSP&cosd=2018-11-01"


def download(out: Path) -> pd.DataFrame:
    for attempt in range(4):
        try:
            # FRED stalls requests with a custom User-Agent; the library default works.
            r = requests.get(URL, timeout=120)
            r.raise_for_status()
            break
        except requests.RequestException:
            if attempt == 3:
                raise
    df = pd.read_csv(io.StringIO(r.text), parse_dates=["observation_date"], na_values=".")
    df = df.rename(columns={"observation_date": "date", "DHHNGSP": "gas"}).dropna()
    df.to_parquet(out, compression="zstd", index=False)
    return df
