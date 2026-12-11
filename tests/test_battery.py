import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ercot.battery import Battery, schedule, settle  # noqa: E402


def test_buys_low_sells_high_and_respects_limits():
    b = Battery()
    price = np.full(24, 30.0)
    price[3] = price[4] = 5.0
    price[18] = price[19] = 200.0
    c, d = schedule(price, b)
    assert c[[3, 4]].sum() > 150 and d[[18, 19]].sum() > 150
    assert (c <= b.power_mw + 1e-6).all() and (d <= b.power_mw + 1e-6).all()
    soc = np.cumsum(b.leg_eff * c - d / b.leg_eff)
    assert soc.min() > -1e-6 and soc.max() < b.energy_mwh + 1e-6 and abs(soc[-1]) < 1e-6
    assert settle(price, c, d, b) > 0


def test_flat_prices_mean_no_trading():
    c, d = schedule(np.full(24, 40.0))
    assert c.sum() < 1e-6 and d.sum() < 1e-6


def test_perfect_foresight_is_an_upper_bound():
    rng = np.random.default_rng(1)
    for _ in range(20):
        price = rng.gamma(2, 25, 24)
        noisy = price + rng.normal(0, 20, 24)
        best = settle(price, *schedule(price))
        assert best >= settle(price, *schedule(noisy)) - 1e-6
