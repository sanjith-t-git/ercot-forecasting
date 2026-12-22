// Words and hand-picked days. Numbers that come from the data are filled in by the pages.
export const REPO = "https://github.com/sanjith-t-git/ercot-forecasting";
export const RAW = "https://raw.githubusercontent.com/sanjith-t-git/ercot-forecasting/main/live";
export const SCORECARD = "../";

export const DAYS = [
  { date: "2026-07-12", name: "An ordinary day" },
  { date: "2026-07-22", name: "Highest demand", note: "Demand peaked at 91.1 GW, the highest hour in this data (2019 to 2026)." },
  { date: "2025-05-26", name: "Biggest win over ERCOT", note: "Memorial Day 2025. Both forecasts missed badly, but ERCOT's missed by more." },
  { date: "2024-12-29", name: "Biggest loss to ERCOT", note: "The Sunday between Christmas and New Year's. The model misread the holiday week." },
  { date: "2021-02-15", name: "Winter Storm Uri", note: "Demand began the day far above the forecast. Then rolling blackouts cut it, so the line shows what the grid could deliver, not what people needed." },
];

export const STEPS = [
  { title: "How much power will Texas use tomorrow?", view: "texas", hour: 17, play: true, layers: { forecast: false, ercot: false, band: false },
    text: ["Most of Texas runs on its own power grid, called ERCOT. Each column here is a region, and the tall one is the whole grid.",
      "Power for tomorrow is traded by **10 am today**. So someone has to predict every hour of tomorrow first. That's what this project does."] },
  { title: "First, collect what's known this morning", view: "weather", hour: 17, layers: { actual: false, forecast: false, ercot: false, band: false, regions: false, weather: true },
    text: ["Heat and cold drive demand, so the program gets tomorrow's weather forecast for **seven Texas cities**.",
      "It adds recent demand, yesterday's power prices, the price of natural gas, and ERCOT's own forecasts for demand, wind and solar."] },
  { title: "Start from ERCOT's own forecast", view: "total", hour: 17, layers: { actual: false, forecast: false, band: false, regions: false },
    text: ["ERCOT publishes a good forecast every hour. The **orange ring** is what it expects at 5 pm.",
      "The model doesn't start from zero. It learns how ERCOT's forecast tends to miss, and corrects it."] },
  { title: "Make a forecast, and say how sure it is", view: "total", hour: 17, layers: { actual: false, regions: false },
    text: ["The **blue ring** is the model's forecast. The blue band is its **80% range**: actual demand should land inside it 8 times out of 10.",
      "The range is checked against the last 8 weeks and made wider or narrower until it holds that often."] },
  { title: "Then check it against what happened", view: "total", hour: 17, layers: { regions: false },
    text: ["The column is what Texas really used. Every forecast gets a score, and saved forecasts aren't changed to look better.",
      "In tests from July 2024 to December 2026, demand landed inside the 80% range **80% of the time**."] },
  { title: "Replay the past without cheating", view: "texas", hour: 17, play: true, layers: {},
    text: ["Before trusting it, we replayed **2021 to 2026**. For each day, the model saw only what was known that morning.",
      "One test plants future information on purpose, to prove that the check would catch it."] },
  { title: "Do it again every morning", view: "texas", hour: 17, play: true, layers: {}, last: true,
    text: ["Since December 2026 this runs by itself each morning: it collects the data, forecasts tomorrow, scores finished days and updates a public scorecard.",
      "The same method also forecasts **prices**, and a simulated battery tests whether those forecasts are worth money."] },
];
