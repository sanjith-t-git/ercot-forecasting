import { columns } from "./charts.js";
import { REPO, SCORECARD } from "./content.js";
import { dateName, dollars, gw, h, hourName, millions, pct, rich } from "./dom.js";
import { batteryGame } from "./game.js";
import { skyline } from "./skyline.js";

const HUBS = { HB_HOUSTON: "Houston", HB_NORTH: "North", HB_WEST: "West", HB_BUSAVG: "Average" };

export function findingsPage(results, live, openDay) {
  const { by_year: years, periods, price, battery, price_shape: shape } = results;
  const replay = (date, text) => h("button", { type: "button", class: "button", onclick: () => openDay(date) }, text);
  const p = (text) => h("p", {}, rich(text));

  // --- Prices and battery share one hub picker ---
  let hub = "HB_HOUSTON", sky = null, theme = "light";
  const skyHost = h("div", { class: "skyline" }), skyTitle = h("h2"), skyText = h("p"), cheap = h("div", { class: "table-wrap" }), money = h("div"), moneyTitle = h("h2"), moneyText = h("div");
  const pickers = [0, 1].map((n) => h("fieldset", { class: "segments", "aria-label": "Trading hub" }, Object.entries(HUBS).map(([key, name]) =>
    h("label", {}, h("input", { type: "radio", name: `hub-${n}`, value: key, onchange: () => { hub = key; sync(); } }), name))));
  const low = (list) => list.indexOf(Math.min(...list)), top = (list) => list.indexOf(Math.max(...list));
  function sync() {
    for (const input of pickers.flatMap((el) => [...el.querySelectorAll("input")])) input.checked = input.value === hub;
    const table = shape[hub], b = battery[hub], ys = Object.keys(b), last = Object.keys(table).at(-1);
    skyTitle.textContent = `The cheapest hour moved from ${hourName(low(table["2019"]))} to ${hourName(low(table[last]))}`;
    skyText.textContent = "Solar power now floods the grid after sunrise, so morning is cheaper than the middle of the night. Each row is a year and each bar is an hour's typical price. The highlighted bar is that year's cheapest hour. Drag to turn it.";
    cheap.replaceChildren(h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Year"), Object.keys(table).map((y) => h("th", {}, y)))),
      h("tbody", {}, [["Cheapest hour", low], ["Its price", (l) => dollars(Math.min(...l)), 1], ["Priciest hour", top], ["Its price", (l) => dollars(Math.max(...l)), 1]].map(([name, f, raw]) =>
        h("tr", {}, h("th", {}, name), Object.values(table).map((l) => h("td", {}, raw ? f(l) : hourName(f(l)))))))));
    sky?.set(table);
    const share = (y, key) => pct((b[y][key] / b[y].perfect) * 100, 0);
    moneyTitle.textContent = `Better price forecasts earned a battery more, but only since 2024`;
    moneyText.replaceChildren(p(`We simulated a large battery (100 MW, 200 MWh) that charges when power is cheap and sells when it's expensive. In 2025, planning on our forecast captured **${share("2025", "forecast")}** of the most it could have earned, against **${share("2025", "yesterday")}** when planning on yesterday's prices.`),
      p(`From 2021 to 2023 it was the other way around, because extreme prices came in runs of several days and "same as yesterday" caught them. The bigger story is the shrinking total: even a perfect plan earned **${pct((1 - b["2026"].perfect / b["2023"].perfect) * 100, 0)}** less in 2026 than in 2023.`));
    money.replaceChildren(columns({ title: `Battery earnings per year, ${HUBS[hub]} prices, after wear`, groups: ys.map((y) => (y === "2026" ? "2026*" : y)), format: millions, axis: (v) => `${v < 0 ? "−" : ""}$${Math.abs(v / 1e6)}M`, height: 300,
      series: [["Perfect plan", "perfect"], ["Our price forecast", "forecast"], ["Yesterday's prices", "yesterday"], ["Same hours every day", "fixed_rule"]].map(([name, key]) => ({ name, key, values: ys.map((y) => b[y][key]) })) }),
      h("p", { class: "note" }, "*2026 runs through December 10. Day-ahead energy only; real batteries also earn from other services."));
  }

  // --- The live record ---
  const liveBox = h("section", { id: "live" });
  live.then(({ track }) => {
    const fair = track.filter((r) => r.ercot !== null), wins = fair.filter((r) => r.model < r.ercot).length, recent = track.slice(-14);
    const label = (r) => dateName(r.date, { month: "short", day: "numeric" });
    liveBox.append(h("h2", {}, `So far it has beaten ERCOT on ${wins} of ${fair.length} live days`),
      p(`Tests on the past are one thing; making forecasts before the day happens is another. The live record began on December 13, 2026. It needs at least **8 weeks** before it says much either way.`),
      columns({ title: "Average miss per hour on each live day, in gigawatts", groups: recent.map(label), format: (v) => `${gw(v, 2)} GW`, axis: (v) => gw(v, 1),
        series: [{ name: "Our forecast", key: "model", values: recent.map((r) => r.model) }, { name: "ERCOT", key: "ercot", values: recent.map((r) => r.ercot) }] }),
      ...(recent.some((r) => r.date === "2026-12-17") ? [p(`The tall bar on December 17 was **our bug**: one input arrived empty and the model treated it as zero. It now leaves out missing inputs and says so. The bad forecast stays on the record.`)] : []),
      h("p", {}, h("a", { href: SCORECARD }, "Open the live scorecard")));
  }).catch(() => liveBox.append(h("h2", {}, "The live record"), h("p", {}, "The latest scores couldn't load. They're also on the ", h("a", { href: SCORECARD }, "live scorecard"), ".")));

  const names = { 2024: "Jul–Dec 2024", 2025: "2025", 2026: "2026*" };
  const cover = [["Usual, 2024–26", years.all.cover80], ["Summer 2023", periods["Summer 2023"].cover80], ["Uri, Feb 2021", periods["Uri, Feb 2021"].cover80]];
  const el = h("main", { class: "page" },
    h("header", {}, h("h1", {}, "About as accurate as ERCOT's own forecast, plus a range that usually holds"),
      h("p", { class: "lead" }, rich(`Across July 2024 to December 2026, our demand forecast missed by **${pct(years.all.model, 2)}** on average and ERCOT's by **${pct(years.all.ercot, 2)}**. That's close to a tie. What ERCOT's number doesn't tell you is how wrong it might be, and ours does.`))),
    h("section", {}, h("h2", {}, "Demand: we lost in 2024, then edged ahead"),
      h("p", {}, "Beating ERCOT is hard, because its forecast is one of our inputs and already good. Guessing \"same as last week\" misses by about 8%."),
      columns({ title: "Average miss, percent of demand (lower is better)", groups: Object.values(names), format: (v) => pct(v, 2), axis: (v) => pct(v), labelAll: true,
        series: [["Our forecast", "model"], ["ERCOT", "ercot"]].map(([name, key]) => ({ name, key, values: Object.keys(names).map((y) => years[y][key]) })) }),
      h("p", { class: "note" }, "*Through December 10. Past weather forecasts used in testing are slightly better than real ones, so expect live results to be a little worse.")),
    h("section", {}, h("h2", {}, "The range breaks down in extreme weather"),
      p(`In the 2024 to 2026 tests, demand landed in the 80% range 80% of the time. In the long heat of summer 2023 that fell to **${pct(cover[1][1], 0)}**. In Winter Storm Uri it was **${pct(cover[2][1], 0)}**, partly because blackouts cut demand and no weather model can see that coming.`),
      columns({ title: "Hours that landed inside the 80% range", groups: cover.map((c) => c[0]), format: (v) => pct(v, 0), labelAll: true, height: 230, reference: { value: 80, name: "Goal: 80%" }, series: [{ name: "Inside the range", key: "model", values: cover.map((c) => c[1]) }] }),
      h("p", { class: "note" }, "Uri covers February 10 to 20, 2021. Uri and summer 2023 use a simpler, weather-only model, because ERCOT's past forecasts start in December 2023."),
      h("div", { class: "actions" }, replay("2021-02-15", "Replay the day the blackouts began"))),
    h("section", {}, h("div", { class: "chart-head" }, skyTitle, pickers[0]), skyText, skyHost, h("details", { class: "as-table" }, h("summary", {}, "Show the numbers"), cheap),
      h("p", { class: "note" }, "Typical means the median day-ahead price per megawatt-hour, so a few extreme days don't distort it. 2026 runs into December.")),
    h("section", {}, h("h2", {}, "Our price forecast beat \"same as yesterday\" at every hub"),
      p(`Since January 2025, our Houston forecast missed by **${dollars(price.HB_HOUSTON.model, 2)}** per megawatt-hour on average, against **${dollars(price.HB_HOUSTON.yesterday, 2)}** for yesterday's price. Sudden spikes stay hard: a warning flag caught 94% of Houston hours above $500, but only 7% of its warnings came true. During Uri, the model did far worse than yesterday's price.`),
      columns({ title: "Average price miss, dollars per megawatt-hour, 2025 on (lower is better)", groups: Object.values(HUBS), format: (v) => dollars(v, 2), axis: (v) => dollars(v), labelAll: true,
        series: [["Our forecast", "model"], ["Yesterday's price", "yesterday"]].map(([name, key]) => ({ name, key, values: Object.keys(HUBS).map((x) => price[x][key]) })) })),
    h("section", {}, h("div", { class: "chart-head" }, moneyTitle, pickers[1]), moneyText, money),
    h("section", {}, h("h2", {}, "Try it: run the battery yourself"), batteryGame(results.game)),
    liveBox,
    h("section", {}, h("h2", {}, "What this can't tell you"),
      h("ul", {}, ["The live record is only days old. Judging one season takes about 13 weeks, and judging summer heat takes a summer.",
        "Regions on the map show actual demand. The forecast is for the whole grid, not each region.",
        "The price range is a bit too narrow: it held about 77% of the time instead of 80%.",
        "The battery is simulated. It ignores other income, and assumes one battery doesn't move prices.",
        "This is not investment or trading advice."].map((t) => h("li", {}, t)))),
    h("section", {}, h("h2", {}, "Sources"),
      h("p", {}, "Demand, prices and grid forecasts: ERCOT. Weather forecasts: Open-Meteo. Natural gas prices: FRED (Henry Hub). Map: U.S. Census Bureau. Region columns sit near the middle of each ERCOT weather zone."),
      h("p", {}, "Method, code and full results are on ", h("a", { href: REPO }, "GitHub"), ".")));
  sync();
  return { el, theme(name) { theme = name; sky?.theme(name); },
    /** Called when the page is first shown: 3D needs a visible box to draw in. */
    open() {
      if (sky) return;
      try { sky = skyline(skyHost); sky.set(shape[hub]); sky.theme(theme); }
      catch (error) { console.error(error); skyHost.hidden = true; cheap.parentElement.open = true; sky = { set() {}, theme() {} }; }
    } };
}
