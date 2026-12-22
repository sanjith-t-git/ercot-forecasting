// Checks that the site's compact files give the same scores as the Python backtest.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { DAYS } from "../src/content.js";
import { addDays, readDay, readLive, runBattery, score } from "../src/days.js";

const results = JSON.parse(readFileSync(new URL("../public/results.json", import.meta.url)));
const days = Object.entries(results.years).flatMap(([year, { first, days: count }]) => {
  const raw = readFileSync(new URL(`../public/days/${year}.bin`, import.meta.url));
  const buffer = raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.byteLength);
  return Array.from({ length: count }, (_, i) => readDay(buffer, first, addDays(first, i)));
});
const on = (date) => days.find((d) => d.date === date);

test("yearly error and coverage match the backtest", () => {
  for (const year of ["2024", "2025", "2026"]) {
    const list = days.filter((d) => d.date.startsWith(year) && d.date >= results.ercot_adjusted_from).map(score).filter((s) => s.model !== null);
    const mean = (key) => list.reduce((t, s) => t + s[key], 0) / list.length;
    assert.ok(Math.abs(mean("model") - results.by_year[year].model) < 0.01, `${year} model ${mean("model")}`);
    assert.ok(Math.abs(mean("ercot") - results.by_year[year].ercot) < 0.02, `${year} ERCOT ${mean("ercot")}`);
    const held = (list.reduce((t, s) => t + s.held, 0) / list.reduce((t, s) => t + s.hours, 0)) * 100;
    assert.ok(Math.abs(held - results.by_year[year].cover80) < 0.2, `${year} held ${held}`);
  }
});

test("regions add up to about the grid total", () => {
  const total = (d) => Object.values(d.zones).reduce((t, z) => t + z[17], 0);
  for (const { date } of DAYS) assert.ok(Math.abs(total(on(date)) / on(date).actual[17] - 1) < 0.01, date);
});

test("the claims about the picked days are true", () => {
  const peak = Math.max(...days.flatMap((d) => d.actual));
  assert.ok(on("2026-07-22").actual.includes(peak));
  assert.equal((peak / 1000).toFixed(1), "91.1");
  const fair = days.filter((d) => d.date >= results.ercot_adjusted_from).map((d) => ({ date: d.date, ...score(d) })).filter((s) => s.model !== null && s.ercot !== null);
  fair.sort((a, b) => a.ercot - a.model - (b.ercot - b.model));
  assert.equal(fair[0].date, "2024-12-29");
  assert.equal(fair.at(-1).date, "2025-05-26");
});

test("the battery can't sell what it hasn't stored", () => {
  const flat = Array(24).fill(100);
  assert.equal(runBattery(flat, [], [5, 6]), 0);
  assert.ok(Math.abs(runBattery(flat, [2, 3], [18, 19]) - (-200 * 110 + 170 * 90)) < 1e-6);
});

test("live files are read by column name", () => {
  const head = "date,target,q10,q50,q90,ercot,hour", { next, track } = readLive(`${head}\n2026-01-01,load,1,2,3,,5\n2026-01-02,load,4,5,6,7,0`, "date,target,mae,ercot_mae,cover80_pct\n2026-01-01,load,600,,80");
  assert.equal(next.date, "2026-01-02");
  assert.equal(next.forecast[0], 5);
  assert.equal(next.forecast[1], null);
  assert.deepEqual(track, [{ date: "2026-01-01", model: 600, ercot: null, held: 80 }]);
});
