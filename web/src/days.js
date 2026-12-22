// Reads the backtest files made by scripts/build_web_data.py. No browser code here, so it can be tested.
export const ZONES = ["COAST", "EAST", "FWEST", "NCENT", "NORTH", "SCENT", "SOUTH", "WEST"];
const COLUMNS = ["low", "forecast", "high", "ercot", "actual", ...ZONES];
const MISSING = 65535, UNIT = 2;
const DAY = 86400000;
const utc = (iso) => Date.parse(`${iso}T00:00:00Z`);
export const addDays = (iso, n) => new Date(utc(iso) + n * DAY).toISOString().slice(0, 10);

/** One day as { date, low: [24 values in MW or null], forecast, ..., zones: { COAST: [...] } }. */
export function readDay(buffer, first, date) {
  const view = new DataView(buffer), start = Math.round((utc(date) - utc(first)) / DAY) * 24 * COLUMNS.length;
  const day = { date, zones: {} };
  COLUMNS.forEach((name, c) => {
    const values = Array.from({ length: 24 }, (_, hour) => {
      const raw = view.getUint16((start + hour * COLUMNS.length + c) * 2, true);
      return raw === MISSING ? null : raw * UNIT;
    });
    if (ZONES.includes(name)) day.zones[name] = values; else day[name] = values;
  });
  return day;
}

/** Average percent error, and hours that landed inside the 80% range. */
export function score(day) {
  const miss = (series) => {
    const errors = day.actual.map((a, i) => (a && series[i] ? (Math.abs(a - series[i]) / a) * 100 : null)).filter((v) => v !== null);
    return errors.length ? errors.reduce((x, y) => x + y) / errors.length : null;
  };
  const known = day.actual.map((a, i) => (a && day.low[i] ? a >= day.low[i] && a <= day.high[i] : null)).filter((v) => v !== null);
  return { model: miss(day.forecast), ercot: miss(day.ercot), held: known.filter(Boolean).length, hours: known.length };
}

/** Value at a fractional hour. */
export function at(values, hour) {
  const a = Math.floor(hour), b = Math.min(a + 1, 23), x = values[a], y = values[b];
  return x === null ? null : y === null ? x : x + (y - x) * (hour - a);
}

/** The live files, straight from the project's repository, so they are never older than the last run. */
export function readLive(forecasts, scores) {
  const parse = (text) => {
    const [head, ...rows] = text.trim().split("\n").map((r) => r.trim().split(","));
    return rows.map((r) => Object.fromEntries(head.map((k, i) => [k, r[i]])));
  };
  const number = (v) => (v === undefined || v === "" ? null : Number(v));
  const load = parse(forecasts).filter((r) => r.target === "load");
  const date = load.map((r) => r.date).sort().at(-1);
  const blank = () => Array(24).fill(null);
  const next = { date, live: true, zones: null, low: blank(), forecast: blank(), high: blank(), ercot: blank(), actual: blank() };
  for (const r of load.filter((r) => r.date === date)) {
    const i = Number(r.hour);
    [next.low[i], next.forecast[i], next.high[i], next.ercot[i]] = [r.q10, r.q50, r.q90, r.ercot].map(number);
  }
  const track = parse(scores).filter((r) => r.target === "load")
    .map((r) => ({ date: r.date, model: number(r.mae), ercot: number(r.ercot_mae), held: number(r.cover80_pct) }));
  return { next, track };
}

/**
 * A simplified day for a 100 MW battery that stores 200 MWh and loses 15% per round trip. Wear costs $10 per MWh
 * each way. Hours run in order, so energy can only be sold after it is stored.
 */
export function runBattery(prices, charge, sell) {
  const leg = Math.sqrt(0.85);
  let stored = 0, money = 0;
  for (let i = 0; i < 24; i++) {
    if (charge.includes(i)) { stored += 100 * leg; money -= 100 * (prices[i] + 10); }
    if (sell.includes(i)) {
      const out = Math.min(100, stored * leg);
      stored -= out / leg;
      money += out * (prices[i] - 10);
    }
  }
  return money;
}
