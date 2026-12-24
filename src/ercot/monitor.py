"""Monitoring checks run after each daily forecast.

Each check returns a status (ok / warning / serious) with a plain-language
message. Thresholds come from the backtest (results/reference.json), so
"worse than usual" means worse than the model's own track record, not an
arbitrary number.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from .features import ROOT

LIVE = ROOT / "live"
REF = ROOT / "results" / "reference.json"
INPUT_NAMES = {"load_lag48_rel": "latest day of actual demand", "load_lag168_rel": "demand a week earlier",
               "ercot_load_fc_rel": "ERCOT's demand forecast", "ercot_load_fc": "ERCOT's demand forecast",
               "ercot_wind_fc": "ERCOT's wind forecast", "ercot_solar_fc": "ERCOT's solar forecast"}
DERIVED = {"ercot_net_load_fc", "ercot_renew_share_fc"}  # computed from the ERCOT forecasts above
ORDER = {"ok": 0, "warning": 1, "serious": 2}


def _check(name: str, status: str, message: str) -> dict:
    return {"check": name, "status": status, "message": message}


def _missing_names(f: pd.DataFrame) -> str:
    """Plain-language list of the inputs that were missing for a forecast."""
    if "missing_names" not in f:
        return ""
    names = {n for s in f["missing_names"].dropna().unique() for n in str(s).split(";") if n}
    return ", ".join(sorted({INPUT_NAMES.get(n, n) for n in (names - DERIVED or names)}))


def run_checks(forecasts: pd.DataFrame, scores: pd.DataFrame, run_log: dict) -> dict:
    ref = json.loads(REF.read_text()) if REF.exists() else {}
    checks = []
    tomorrow = run_log.get("forecast_for")
    f = forecasts[forecasts["date"] == tomorrow] if len(forecasts) else forecasts

    # 1. was tomorrow forecast, and before ERCOT's 10:00 day-ahead deadline?
    if f.empty:
        checks.append(_check("Forecast made", "serious", f"No forecast on record for {tomorrow}."))
    elif bool(f["late"].any()):
        checks.append(_check("Forecast made", "warning",
                             f"Forecast for {tomorrow} was made after ERCOT's 10:00 Central deadline."))
    else:
        checks.append(_check("Forecast made", "ok", f"Forecast for {tomorrow} made before 10:00 Central."))

    # 2. inputs present
    if len(f):
        miss = f.groupby("target")["inputs_missing"].max()
        bad = miss[miss > 0]
        names = _missing_names(f)
        detail = f" Missing: {names}." if names else ""
        load_model = f.loc[f.target == "load", "model"].iloc[0] if (f.target == "load").any() else "?"
        if load_model != "ercot_adjusted":
            checks.append(_check("Inputs", "warning",
                                 "ERCOT's load forecast was not posted in time; the weather-only load model was used."
                                 + detail))
        elif len(bad):
            checks.append(_check("Inputs", "warning", "The forecast was made without every input." + detail))
        else:
            checks.append(_check("Inputs", "ok", "All model inputs were available."))

    # 3. accuracy drift and 4. interval coverage (load)
    s = scores[scores["target"] == "load"].sort_values("date") if len(scores) else scores
    r = ref.get("load", {})
    if len(s) >= 14 and r:
        m14 = s["mape_pct"].tail(14).mean()
        status = ("serious" if m14 > r["rolling14_mape_p99"] else
                  "warning" if m14 > r["rolling14_mape_p90"] else "ok")
        checks.append(_check("Load accuracy (14 days)", status,
                             f"Average error {m14:.2f}% vs a usual ceiling of {r['rolling14_mape_p90']:.2f}% in the backtest."))
        both = s.tail(14).dropna(subset=["ercot_mae"])  # compare on the same days only
        e14, mae14 = both["ercot_mae"].mean(), both["mae"].mean()
        if len(both):
            checks.append(_check("Load vs ERCOT (14 days)", "ok" if mae14 <= e14 else "warning",
                             f"Model error {mae14:,.0f} MW vs ERCOT {e14:,.0f} MW."))
    else:
        checks.append(_check("Load accuracy (14 days)", "ok", f"Needs 14 scored days (have {len(s)})."))
    if len(s) >= 28 and r:
        c28 = s["cover80_pct"].tail(28).mean()
        lo, hi = r["cover80_rolling28_p05"], r["cover80_rolling28_p95"]
        status = "ok" if lo <= c28 <= hi else "warning"
        checks.append(_check("80% range coverage (28 days)", status,
                             f"Actual load fell inside the 80% range {c28:.0f}% of the time "
                             f"(backtest range {lo:.0f}-{hi:.0f}%)."))

    # 5. prices: beating yesterday's prices?
    p = scores[scores["target"].str.startswith("dam_")] if len(scores) else scores
    if len(p):
        recent = p[p["date"].isin(sorted(p["date"].unique())[-14:])]
        wins = (recent["mae"] < recent["naive_mae"]).mean() * 100
        checks.append(_check("Prices vs yesterday's prices (14 days)", "ok" if wins >= 50 else "warning",
                             f"Model beat the naive forecast on {wins:.0f}% of hub-days."))

    worst = max((c["status"] for c in checks), key=ORDER.get, default="ok")
    return {"overall": worst, "checks": checks, "run": run_log}
