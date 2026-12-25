# ERCOT day-ahead load and price forecasts, scored live

Every morning a GitHub Actions job forecasts tomorrow's hourly electricity demand on the Texas grid (ERCOT) and
day-ahead prices at four trading hubs, each with an 80% and a 90% range. It scores earlier forecasts against
what actually happened and against ERCOT's own forecast, checks for drift, and publishes a
[scorecard page](https://sanjith-t-git.github.io/ercot-forecasting/) on GitHub Pages. A saved forecast is never
changed after ERCOT's 10:00 Central deadline, and every version is in the git history, so it builds a public
track record.

**[Explore it in 3D](https://sanjith-t-git.github.io/ercot-forecasting/explore/):** replay any day since 2021 on a map of Texas, walk
through how the forecast works, and run a battery yourself.

[![The live site: a 3D map of Texas replaying the day of highest demand, with actual demand, this forecast and ERCOT's forecast](docs/website.png)](https://sanjith-t-git.github.io/ercot-forecasting/explore/)

**Why it matters.** Utilities, retailers, traders and battery operators submit bids into ERCOT's day-ahead
market by 10:00 the day before. A load forecast with honest ranges tells them how much power to buy and how
much risk to hedge. A price forecast tells a battery when to charge and when to sell.

## Results

### Load (backtest, then live)

Tested by retraining every 3 months on earlier data only and forecasting the months that follow, exactly as
the live job runs. Error is the mean absolute percentage error per hour.

| Period | This model | ERCOT's forecast | Same hour last week | 80% range held | 90% range held |
|---|---|---|---|---|---|
| Jul–Dec 2024 | 2.17% | **1.94%** | | 83.1% | 90.7% |
| 2025 | **2.28%** | 2.49% | | 77.1% | 87.9% |
| 2026 (to Dec 10) | **1.73%** | 1.78% | | 81.5% | 91.6% |
| All, Jul 2024 – Dec 2026 | **2.05%** | 2.10% | 8.2%\* | 80.0% | 89.9% |

\*Dec 2023 – Dec 2026.

What this says, plainly:

- **ERCOT's own forecast is hard to beat.** A model built on weather, calendar and recent load, with ERCOT's
  forecast only as one input among many, loses to it (2.30% vs 2.10% on the same hours). The final model starts from ERCOT's published forecast and learns its systematic errors
  (by hour, weather, season and recent days). That beats ERCOT by about 2% of its error overall and wins
  most months since 2025, but not all: ERCOT was clearly better in late 2024, when the model had only a few months
  of ERCOT forecasts to learn from, and in Nov 2026.
- **The ranges are the bigger contribution.** ERCOT publishes a single number. This model's 80% and 90%
  ranges held 80.0% and 89.9% of the time over 2.5 years of out-of-sample hours.
- **Backtests on archived weather flatter the model.** Archived "historical forecast" weather is stitched from
  the first hours of each model run, so it is more accurate than what was known a day ahead. An earlier version
  trained on it; tested with temperatures as actually forecast the day before, its 80% range held only 70% of the
  time (Dec 2023 – Nov 2026). The model now trains and calibrates on day-before temperatures wherever they exist
  (Mar 2021 on). Fed the archive temperatures instead, the same model would report 2.43% error instead of 2.93%
  (2021 on) and an 80% range holding 86% of the time instead of 79%: a backtest on archived weather overstates
  accuracy by about half a percentage point.
- **Winter Storm Uri (Feb 10–20, 2021):** 14.7% error and only 22% of hours inside the 80% range (the naive
  same-hour-last-week forecast: 24.4%). Part of that
  is the target itself: from Feb 15, ERCOT ordered rolling blackouts, so the measured load is what was served,
  not what customers wanted. No forecast built on normal weather–demand behavior gets this right, which is why
  the live job's monitoring flags accuracy and range coverage against the backtest's usual levels.

### Day-ahead prices

Same rolling backtest, Jan 2021 – Dec 2026. Baseline: yesterday's day-ahead price for the same hour, which is
public before the deadline and hard to beat in a market with strong day-to-day persistence.
Error is the mean absolute error per hour in $/MWh.

| Hub | Model, excl. Uri | Yesterday's price, excl. Uri | Model, 2025 on | Yesterday's price, 2025 on | 80% range held | 90% range held |
|---|---|---|---|---|---|---|
| Houston | **$14.45** | $16.89 | **$7.97** | $11.55 | 76.6% | 87.7% |
| North | **$14.22** | $17.63 | **$8.16** | $13.15 | 76.4% | 87.5% |
| West | **$16.23** | $22.09 | **$10.08** | $18.00 | 76.5% | 86.9% |
| Hub average | **$14.11** | $17.55 | **$8.15** | $12.86 | 76.2% | 87.7% |

- The model beats yesterday's prices at every hub once Uri is set aside. The margin grows from 2024, when ERCOT's
  wind, solar and load forecasts become available as inputs (Houston 2026: $7.52 vs $12.64). In 2022 it only
  ties (Houston $22.66 vs $21.68; the other hubs do better), a year driven by gas prices.
- **Uri breaks it.** For the days ERCOT held prices at the $9,000 cap, "same as yesterday" was right and a model
  trained on normal days was not (Houston error $3,682 vs $1,758). Including those 11 days, the model's
  average error over all years is worse than the baseline (Houston $33 vs $26). Uri is 0.5% of the hours and most of the
  total error.
- **Spike warning.** When the 95th-percentile forecast tops $150, the model flags the hour. It flagged 94% of
  hours that cleared above $500 at Houston, but only 7% of flagged hours actually spiked: a "risky day" signal for
  hedging, not a spike prediction.
- The price ranges run slightly narrow (about 77% inside the 80% range). Spikes cluster in time, which breaks the
  calibration window's assumption that errors look alike from week to week.

### Battery arbitrage

A 100 MW / 200 MWh battery (85% round-trip efficiency, $10/MWh wear cost) is scheduled each day by a linear
program, then paid at actual day-ahead prices. Revenue per year at Houston, with the share of the
perfect-foresight maximum:

| Year | Perfect foresight | Planned on the price forecast | Planned on yesterday's prices | Fixed rule (charge 3–5 am, sell 6–8 pm) |
|---|---|---|---|---|
| 2021 | $5.7M | $1.8M (31%) | $3.0M (52%) | −$0.5M |
| 2022 | $7.0M | $5.6M (80%) | $5.8M (83%) | $2.1M (30%) |
| 2023 | $11.9M | $8.3M (70%) | $10.5M (88%) | $8.9M (75%) |
| 2024 | $3.5M | $2.7M (76%) | $2.5M (72%) | $1.4M (41%) |
| 2025 | $2.1M | $1.8M (86%) | $1.4M (67%) | $0.5M (24%) |
| 2026\* | $1.4M | $0.9M (64%) | $0.6M (45%) | −$0.2M |

\*Through Dec 10.

(North, West and the hub average show the same pattern; see `results/battery_summary.json`.)

- **From 2024 the forecast is worth real money.** Planning on it captured 86–87% of the maximum at every hub in
  2025, against 65–69% for yesterday's prices: about $0.4–0.6M a year for one 100 MW battery.
- **In the scarcity years (2021–2023) yesterday's prices did better.** High prices then came in multi-day
  heat waves, which persistence follows, while a median forecast smooths the peaks. Planning on the upper
  quantiles in high-risk weeks is the obvious next step.
- **The fixed night/evening rule now loses money.** With the solar build-out, the cheapest hour at Houston moved
  from 3 am (2019–2023) to 9 am (2025–2026), and midday is now cheaper than the middle of the night ($27 vs $30
  in 2026). A schedule written for the old daily shape buys at the wrong time.
- **Battery revenue fell 82–88% from 2023 to 2026** (2026 through Dec 10) at every hub, even with perfect foresight. More batteries
  and more solar have flattened the day-ahead price curve that arbitrage depends on.
- Simplifications: day-ahead energy only (no ancillary services, a large share of real ERCOT battery revenue), one
  cycle's worth of energy per day, start and end each day empty, and the battery does not move prices.

## How it works

| Step | Code | Notes |
|---|---|---|
| Price and load history | `scripts/download_history.py` | ERCOT yearly files (2019 on), no login |
| ERCOT's forecasts, wind and solar | `scripts/download_ercot_forecasts.py` | ERCOT Public API (Dec 2023 on), posting before 10:00 the day before |
| Weather and gas | `scripts/download_weather.py` | Open-Meteo forecast archives for 7 Texas cities; Henry Hub gas from FRED |
| Feature table | `src/ercot/features.py` | Only what was known on the morning before delivery; tested in `tests/test_features.py` |
| Models | `src/ercot/models.py` | LightGBM quantile regression + conformal calibration |
| Backtests | `scripts/backtest_load.py`, `scripts/backtest_prices.py`, `scripts/battery_backtest.py` | Rolling origin, results in `results/` |
| Live job | `scripts/daily.py`, `.github/workflows/daily.yml` | Started by an outside scheduler at 6:30, 7:30 and 8:30 AM Central, or by hand (first success records the forecast; a later run replaces it only if it had inputs missing): fetch, forecast, score, monitor, render |

### Method choices

- **Hourly targets on the day before.** The forecast is made before ERCOT's 10:00 day-ahead deadline, so it
  only uses data published by then: weather forecasts for tomorrow, ERCOT's morning forecasts, actual load and
  real-time prices through the day before yesterday (ERCOT publishes a day's actual load only after it ends),
  yesterday's day-ahead prices and gas from two days earlier. A test changes everything after that
  cutoff and checks that no feature moves; a planted leak makes it fail.
- **LightGBM quantile regression.** Demand depends on temperature in a curved way that differs by hour and
  season. Gradient-boosted trees capture this without hand-built terms, run in seconds on a laptop CPU, and fit
  each quantile (5th, 10th, 50th, 90th, 95th percentile) directly.
- **Conformal calibration.** Separately fit quantile models are often over- or under-confident. Each range is
  widened or narrowed using the 8 weeks just before the forecast period so that it holds as often as it claims
  (conformalized quantile regression, Romano et al. 2019).
- **Load relative to a reference level.** Texas demand grew about 35% from 2019 to 2026, and tree models cannot
  extrapolate a trend. The load model predicts the ratio to ERCOT's forecast (or, as a fallback, to the 28-day
  average), so growth carries through.
- **Prices on an asinh scale.** Hourly prices run from below zero to $9,000. Percentiles survive any increasing
  transform exactly, and the transform stops a few spike hours from dominating training.
- **Daily retraining live, quarterly in the backtest.** The backtest refits every 3 months to keep it fast;
  the live job refits every day. That makes the backtest slightly pessimistic, not optimistic.

### Monitoring

After each run, `src/ercot/monitor.py` checks: the forecast was made before 10:00 Central; all inputs were
present (if ERCOT's forecast is missing, it falls back to the weather-only model and says so); the 14-day error
against the backtest's 90th and 99th percentiles; 28-day range coverage against its usual band; the 14-day error
against ERCOT's; and whether price forecasts beat yesterday's prices. Results go to `live/status.json` and the
scorecard.

## Limits

- The live track record starts on the date of the first run. At least 8 weeks are needed before saying it beats
  or trails ERCOT, about 13 weeks for one season, and a summer (July–August) to say anything live about heat and
  price spikes.
- ERCOT's Public API starts on Dec 11, 2023, so the ERCOT benchmark and the ERCOT-adjusted model are only tested
  from then on. Uri and summer 2023 are scored with the weather-only model.
- Weather inputs other than temperature (dew point, wind, cloud, sunlight) come from the stitched archive in the
  backtest, so backtest errors are still somewhat better than live errors will be.
- The backtest uses ERCOT's forecasts posted between 9:00 and 9:59 the day before. The live job is
  started by an outside scheduler at 6:30, 7:30 and 8:30 AM Central, or by hand, and the first run that
  succeeds records the forecast, usually from a posting a few hours older. That slightly favors the backtest.
- If an input is missing, the models are trained without it that day. A forecast made with inputs missing is
  replaced if a later run before 10:00 Central has them all; the replaced version stays in the git history.
- The forecast for Dec 17, 2026 was made just after midnight, before that day's ERCOT data was posted, and a bug
  read the missing demand figure as zero. Its 9.8% error stays on the record. The bug is now fixed.
- A run can still start late or fail. Each forecast records when it was made, and any forecast made after
  10:00 Central is flagged as late on the scorecard.

## The 3D site

The source is in `web/` (three.js and Vite) and the built site is in `docs/explore/`. After new backtests, run
`python scripts/build_web_data.py`, then `npm ci`, `npm test` and `npm run build` in `web/`. The latest forecast and
live scores load from this repo when the page opens, so they need no rebuild.

## Running it

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/download_history.py
.venv/bin/python scripts/download_weather.py
.venv/bin/python scripts/download_ercot_forecasts.py   # needs ERCOT_API_KEY, ERCOT_USERNAME, ERCOT_PASSWORD in .env
.venv/bin/python scripts/backtest_load.py
.venv/bin/python scripts/backtest_prices.py
.venv/bin/python scripts/battery_backtest.py
.venv/bin/python -m pytest -q
```

The ERCOT Public API needs a free account at apiexplorer.ercot.com. For the GitHub Actions job, the same three
values go in the repository's Actions secrets.

Data sources: ERCOT (public reports and Public API), Open-Meteo, FRED. Not investment or trading advice.

## License

The code is under the [MIT License](LICENSE). The data comes from the sources named above and is not covered by it.
