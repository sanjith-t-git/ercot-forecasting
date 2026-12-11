"""Download ERCOT price and load history (2019 to now) into data/parquet/."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ercot.historical import download_load, download_prices  # noqa: E402

if __name__ == "__main__":
    years = list(range(2019, 2027))
    out = ROOT / "data" / "parquet"
    print("prices")
    download_prices(years, out / "prices")
    print("load")
    download_load(years, out / "load")
