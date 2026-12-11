"""Daily job (GitHub Actions): refresh data, forecast tomorrow, score, monitor, render the scorecard.

Usage: python scripts/daily.py [--no-fetch]
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ercot import live, monitor, scorecard  # noqa: E402


def main(fetch: bool = True) -> int:
    log = live.run(fetch=fetch)
    forecasts = pd.read_csv(live.LIVE / "forecasts.csv")
    scores_path = live.LIVE / "scores.csv"
    scores = pd.read_csv(scores_path) if scores_path.exists() else pd.DataFrame(
        columns=["date", "target", "mae", "mape_pct", "cover80_pct", "cover90_pct", "naive_mae", "ercot_mae"])
    status = monitor.run_checks(forecasts, scores, log)
    (live.LIVE / "status.json").write_text(json.dumps(status, indent=2, default=str))
    scorecard.render(forecasts, scores, status)
    print(json.dumps(status, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main(fetch="--no-fetch" not in sys.argv))
