"""Missing inputs: leave them out of the model, and replace an incomplete forecast
only with a complete, on-time one."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ercot import live, monitor, scorecard  # noqa: E402


class RecordingModel:
    """Stands in for QuantileModel; records which features each model was given."""
    used = []

    def __init__(self, features):
        self.features = features
        RecordingModel.used.append(features)

    def fit(self, X, y):
        assert X[self.features].shape[1] == len(self.features)
        return self

    calibrate = fit

    def predict(self, X):
        assert X[self.features].notna().all().all()
        return pd.DataFrame(0.0, index=X.index, columns=["q05", "q10", "q50", "q90", "q95"])


@pytest.fixture
def table(monkeypatch):
    idx = pd.date_range("2024-01-01 06:00", periods=24 * 80, freq="h", name="ts_utc")
    cols = set(live.LOAD_FEATURES) | set(live.PRICE_FEATURES) | {"load_mw", "level28", "load_lag168"}
    cols |= {f"{p}_{h}" for p in ("dam", "dam_lag24") for h in live.HUBS}
    t = pd.DataFrame(np.random.default_rng(0).uniform(1, 2, (len(idx), len(cols))), index=idx, columns=sorted(cols))
    t["date"] = idx.tz_localize("UTC").tz_convert(live.TZ).tz_localize(None).normalize()
    monkeypatch.setattr(live, "QuantileModel", RecordingModel)
    RecordingModel.used = []
    return t


DAY = pd.Timestamp("2024-03-15")
NOW = pd.Timestamp("2024-03-14 12:30", tz="UTC")


@pytest.mark.parametrize("hours", [24, 1])  # missing all day, or for a single hour
def test_missing_inputs_are_left_out(table, hours):
    rows = table.index[table["date"] == DAY][:hours]
    table.loc[rows, ["load_lag48_rel", "ercot_load_fc_rel"]] = np.nan
    f = live.forecast(table, DAY, NOW)
    assert all("load_lag48_rel" not in u for u in RecordingModel.used)
    assert (f.loc[f.target == "load", "inputs_missing"] == 2).all()
    assert (f.loc[f.target == "dam_HB_HOUSTON", "inputs_missing"] == 1).all()
    assert "latest day of actual demand" in monitor._missing_names(f)


def test_complete_inputs_all_used(table):
    f = live.forecast(table, DAY, NOW)
    assert RecordingModel.used[0] == live.LOAD_FEATURES
    assert (f["inputs_missing"] == 0).all()


def _fc(missing, late=False, value=1.0):
    return pd.DataFrame({"date": "2024-03-15", "ts_utc": pd.date_range("2024-03-15 05:00", periods=2, freq="h"),
                         "target": "load", "q50": value, "inputs_missing": missing, "late": late})


@pytest.mark.parametrize("first, second, replaced", [
    (_fc(2), _fc(0, value=2.0), True),               # incomplete, then complete and on time
    (_fc(0), _fc(0, value=2.0), False),              # a complete forecast is never replaced
    (_fc(2), _fc(1, value=2.0), False),              # still incomplete
    (_fc(2), _fc(0, late=True, value=2.0), False),   # complete, but after the deadline
])
def test_replacement_rule(tmp_path, monkeypatch, first, second, replaced):
    monkeypatch.setattr(live, "LIVE", tmp_path)
    other = first.assign(date="2024-03-14", q50=9.0)
    live.append_forecasts(other)
    live.append_forecasts(first)
    live.append_forecasts(second)
    out = pd.read_csv(tmp_path / "forecasts.csv")
    assert len(out) == 4
    assert (out.loc[out.date == "2024-03-14", "q50"] == 9.0).all()
    assert (out.loc[out.date == "2024-03-15", "q50"] == (2.0 if replaced else 1.0)).all()


def test_ercot_comparison_uses_the_same_days():
    """A day without ERCOT's forecast counts in our error, never in the comparison."""
    scores = pd.DataFrame({
        "date": ["2026-01-01", "2026-01-02", "2026-01-03"], "target": "load",
        "mae": [500.0, 600.0, 5200.0], "mape_pct": [1.0, 1.2, 9.8], "ercot_mae": [450.0, 550.0, np.nan],
        "naive_mae": 3000.0, "cover80_pct": 80.0, "cover90_pct": 90.0,
    })
    row = scorecard.summary_table(scores)[-1]
    assert (row["days"], row["shared_days"]) == (3, 2)
    assert row["load_mae"] == pytest.approx(2100)
    assert row["load_mae_shared"] == pytest.approx(550)
    assert row["ercot_mae"] == pytest.approx(500)
