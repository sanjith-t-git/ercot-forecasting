"""Download ERCOT's day-ahead load, wind and solar forecasts (Dec 2023 to yesterday)."""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ercot.api import ErcotAPI  # noqa: E402
from ercot.ercot_forecasts import FIRST_DAY, download  # noqa: E402

if __name__ == "__main__":
    kinds = sys.argv[1:] or ["load", "wind", "solar"]
    end = pd.Timestamp.now().normalize() - pd.Timedelta(days=1)
    api = ErcotAPI()
    for k in kinds:
        download(k, FIRST_DAY, end, ROOT / "data" / "parquet" / "ercot", api)
