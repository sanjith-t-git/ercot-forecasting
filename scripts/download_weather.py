"""Download archived hourly weather forecasts for five Texas cities (2019 to yesterday)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ercot.gas import download as download_gas  # noqa: E402
from ercot.weather import download_history  # noqa: E402

if __name__ == "__main__":
    download_history(ROOT / "data" / "parquet" / "weather")
    print("gas:", len(download_gas(ROOT / "data" / "parquet" / "gas.parquet")), "days")
