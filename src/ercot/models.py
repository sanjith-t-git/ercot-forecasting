"""Quantile models, conformal calibration and the rolling-origin backtest.

Why these choices:
- LightGBM quantile regression: fast on a CPU, handles the nonlinear
  temperature-load curve and interactions (hour x temperature) without
  hand-built terms, and gives each quantile directly.
- Conformalized quantile regression (CQR, Romano et al. 2019): raw quantile
  models are often over- or under-confident. A held-out calibration window
  widens or narrows each interval by the amount needed for the stated
  coverage, with a finite-sample guarantee when errors are exchangeable.
- Rolling origin: retrain each month on data before that month only, then
  forecast the month. This is how the live pipeline runs, so backtest and
  live numbers are comparable.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import lightgbm as lgb
import numpy as np
import pandas as pd

QUANTILES = [0.05, 0.1, 0.5, 0.9, 0.95]
PAIRS = [(0.1, 0.9), (0.05, 0.95)]  # 80% and 90% intervals
N_TREES = 300
PARAMS = dict(learning_rate=0.06, num_leaves=31, min_data_in_leaf=40, max_bin=127,
              bagging_fraction=0.8, bagging_freq=1, feature_fraction=0.8, lambda_l2=1.0,
              num_threads=8, verbose=-1, seed=7)


def qcol(q: float) -> str:
    return f"q{int(round(q * 100)):02d}"


@dataclass
class QuantileModel:
    features: list[str]
    quantiles: list[float] = field(default_factory=lambda: list(QUANTILES))
    params: dict = field(default_factory=lambda: dict(PARAMS))
    models: dict = field(default_factory=dict)
    widen: dict = field(default_factory=dict)  # conformal adjustment per interval

    def fit(self, X: pd.DataFrame, y: pd.Series) -> "QuantileModel":
        # one binned dataset shared by all quantiles: binning is a large share of the cost
        ds = lgb.Dataset(X[self.features], label=y, params={"max_bin": self.params["max_bin"]},
                         free_raw_data=False)
        for q in self.quantiles:
            self.models[q] = lgb.train(dict(self.params, objective="quantile", alpha=q), ds,
                                       num_boost_round=N_TREES)
        return self

    def predict_raw(self, X: pd.DataFrame) -> pd.DataFrame:
        out = pd.DataFrame({qcol(q): m.predict(X[self.features]) for q, m in self.models.items()},
                           index=X.index)
        # quantile models are fit separately and can cross; sorting fixes that
        out[:] = np.sort(out.to_numpy(), axis=1)
        return out

    def calibrate(self, X: pd.DataFrame, y: pd.Series) -> "QuantileModel":
        raw = self.predict_raw(X)
        for lo, hi in PAIRS:
            alpha = 1 - (hi - lo)
            score = np.maximum(raw[qcol(lo)] - y, y - raw[qcol(hi)]).to_numpy()
            n = len(score)
            level = min(1.0, np.ceil((n + 1) * (1 - alpha)) / n)
            self.widen[(lo, hi)] = float(np.quantile(score, level, method="higher"))
        return self

    def predict(self, X: pd.DataFrame) -> pd.DataFrame:
        out = self.predict_raw(X)
        for (lo, hi), w in self.widen.items():
            mid = out[qcol(0.5)]
            out[qcol(lo)] = np.minimum(out[qcol(lo)] - w, mid)
            out[qcol(hi)] = np.maximum(out[qcol(hi)] + w, mid)
        out[:] = np.sort(out.to_numpy(), axis=1)
        return out


def rolling_backtest(table: pd.DataFrame, features: list[str], target: pd.Series,
                     inverse: Callable[[pd.DataFrame, pd.DataFrame], pd.DataFrame],
                     first_test: str, last_test: str | None = None, calib_days: int = 56,
                     train_start: str = "2019-02-01", min_train_days: int = 365,
                     log: Callable[[str], None] = print,
                     alt: pd.DataFrame | None = None, retrain_months: int = 3) -> pd.DataFrame:
    """Retrain each month on everything before it; return calibrated quantiles in original units.

    `inverse(pred_on_target_scale, table_rows)` maps predictions back to MW or $/MWh.
    `alt`: an optional copy of the table with different inputs (e.g. true day-ahead
    temperatures); the same monthly models also predict on it, prefixed "alt_".
    """
    ok = target.notna() & table[features].notna().any(axis=1)
    data = table[ok & (table["date"] >= train_start)]
    y_all = target[data.index]
    last = pd.Timestamp(last_test) if last_test else data["date"].max()
    months = pd.period_range(first_test, last, freq="M")
    outs = []
    # Models are refit every `retrain_months` months (each fit sees only data before its
    # first test month) and serve the months up to the next refit.
    for b0 in range(0, len(months), retrain_months):
        block = months[b0:b0 + retrain_months]
        start, end = block[0].start_time, block[-1].end_time.normalize()
        cal_start = start - pd.Timedelta(days=calib_days)
        tr = data["date"] < cal_start
        if tr.sum() < min_train_days * 24:
            continue
        ca = (data["date"] >= cal_start) & (data["date"] < start)
        te = (data["date"] >= start) & (data["date"] <= end)
        if te.sum() == 0:
            continue
        model = QuantileModel(features).fit(data[tr], y_all[tr]).calibrate(data[ca], y_all[ca])
        m = block[0] if len(block) == 1 else f"{block[0]}..{block[-1]}"
        pred = inverse(model.predict(data[te]), data[te])
        if alt is not None:
            rows = alt.loc[data[te].index]
            a = inverse(model.predict(rows), rows)
            pred = pred.join(a.add_prefix("alt_"))
        pred["month"] = pred.index.tz_localize("UTC").tz_convert("US/Central").strftime("%Y-%m")
        pred["model_block"] = str(m)
        outs.append(pred)
        log(f"  {m}: trained on {tr.sum():,} h, tested on {te.sum():,} h")
    return pd.concat(outs)


# ---------- scoring ----------

def pinball(y: pd.Series, preds: pd.DataFrame, quantiles=QUANTILES) -> float:
    tot = 0.0
    for q in quantiles:
        d = y - preds[qcol(q)]
        tot += np.mean(np.maximum(q * d, (q - 1) * d))
    return tot / len(quantiles)


def score(y: pd.Series, preds: pd.DataFrame) -> dict:
    ok = y.notna() & preds[qcol(0.5)].notna()
    y, p = y[ok], preds[ok]
    med = p[qcol(0.5)]
    return {
        "hours": int(ok.sum()),
        "mae": float(np.mean(np.abs(y - med))),
        "mape_pct": float(np.mean(np.abs(y - med) / np.abs(y).clip(lower=1)) * 100),
        "pinball": pinball(y, p),
        "cover80_pct": float(np.mean((y >= p["q10"]) & (y <= p["q90"])) * 100),
        "cover90_pct": float(np.mean((y >= p["q05"]) & (y <= p["q95"])) * 100),
        "width80": float(np.mean(p["q90"] - p["q10"])),
    }


def point_score(y: pd.Series, f: pd.Series) -> dict:
    ok = y.notna() & f.notna()
    e = (y - f)[ok]
    return {"hours": int(ok.sum()), "mae": float(e.abs().mean()),
            "mape_pct": float((e.abs() / y[ok].abs().clip(lower=1)).mean() * 100)}
