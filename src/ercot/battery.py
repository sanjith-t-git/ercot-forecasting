"""Battery arbitrage in the day-ahead market.

Each day the battery's 24-hour charge/discharge schedule is chosen by a
linear program that maximizes revenue against a *price signal* (a forecast,
yesterday's prices, or the actual prices for the perfect-foresight bound).
Whatever the signal, the schedule is paid at the *actual* day-ahead prices.

Simplifications (stated in the README): one market (DAM energy only, no
ancillary services or real-time deviations), the battery starts and ends
each day empty, prices are not moved by the battery, and a flat wear cost
per MWh of throughput stands in for degradation.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.optimize import linprog


@dataclass(frozen=True)
class Battery:
    power_mw: float = 100.0
    energy_mwh: float = 200.0
    round_trip_eff: float = 0.85
    wear_cost: float = 10.0  # $ per MWh charged or discharged

    @property
    def leg_eff(self) -> float:
        return float(np.sqrt(self.round_trip_eff))


def schedule(signal: np.ndarray, b: Battery = Battery()) -> tuple[np.ndarray, np.ndarray]:
    """Optimal charge and discharge MW for each hour given a price signal."""
    n = len(signal)
    if np.isnan(signal).any():
        return np.zeros(n), np.zeros(n)
    # variables: charge c[0..n), discharge d[0..n)
    cost = np.concatenate([signal + b.wear_cost, -signal + b.wear_cost])
    # state of charge after hour t: sum_{k<=t} (eff*c_k - d_k/eff) within [0, E]
    L = np.tril(np.ones((n, n)))
    A_soc = np.hstack([b.leg_eff * L, -L / b.leg_eff])
    A_ub = np.vstack([A_soc, -A_soc])
    b_ub = np.concatenate([np.full(n, b.energy_mwh), np.zeros(n)])
    # end the day empty
    A_eq = np.concatenate([np.full(n, b.leg_eff), np.full(n, -1 / b.leg_eff)])[None, :]
    res = linprog(cost, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=[0.0],
                  bounds=[(0, b.power_mw)] * (2 * n), method="highs")
    if not res.success:
        return np.zeros(n), np.zeros(n)
    return res.x[:n], res.x[n:]


def fixed_rule(hours: np.ndarray, b: Battery = Battery(),
               charge_hours=(3, 4), discharge_hours=(18, 19)) -> tuple[np.ndarray, np.ndarray]:
    """Naive rule: charge in two night hours, discharge in two evening hours."""
    c = np.where(np.isin(hours, charge_hours), b.power_mw, 0.0)
    energy_in = c.sum() * b.leg_eff
    d = np.where(np.isin(hours, discharge_hours), b.power_mw, 0.0)
    if d.sum() > 0:
        d *= min(1.0, energy_in * b.leg_eff / d.sum())
    return c, d


def settle(price: np.ndarray, c: np.ndarray, d: np.ndarray, b: Battery = Battery()) -> float:
    """Revenue at actual prices, minus wear."""
    return float(np.nansum(price * (d - c)) - b.wear_cost * (c.sum() + d.sum()))


def run_days(df: pd.DataFrame, b: Battery = Battery()) -> pd.DataFrame:
    """df: one row per hour with columns date, hour, price (actual), forecast, naive."""
    out = []
    for day, g in df.groupby("date"):
        g = g.sort_values("hour")
        price = g["price"].to_numpy()
        if np.isnan(price).any():
            continue
        row = {"date": day}
        for name, sig in [("perfect", price), ("forecast", g["forecast"].to_numpy()),
                          ("yesterday", g["naive"].to_numpy())]:
            c, d = schedule(sig, b)
            row[name] = settle(price, c, d, b)
        c, d = fixed_rule(g["hour"].to_numpy(), b)
        row["fixed_rule"] = settle(price, c, d, b)
        out.append(row)
    return pd.DataFrame(out).set_index("date")
