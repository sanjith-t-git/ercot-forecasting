// The battery game: plan a day on the forecast, then see the real prices.
import { dateName, dollars, h, hourName, rich, s } from "./dom.js";
import { runBattery } from "./days.js";

export function batteryGame(days) {
  let index = 1, charge = [], sell = [], mode = "charge", result = null;
  const total = { you: 0, forecast: 0, perfect: 0, days: 0 };
  const chart = h("div", { class: "game-chart" }), head = h("h3"), outcome = h("div", { class: "game-result", "aria-live": "polite" }), actions = h("div", { class: "game-actions" });
  const modes = h("fieldset", { class: "segments" }, [["charge", "Charge"], ["sell", "Sell"]].map(([key, name]) =>
    h("label", {}, h("input", { type: "radio", name: "battery-mode", value: key, onchange: () => { mode = key; } }), name)));
  const day = () => days[index % days.length];

  function pick(i) {
    if (result) return;
    if (charge.includes(i)) charge = charge.filter((v) => v !== i);
    else if (sell.includes(i)) sell = sell.filter((v) => v !== i);
    else {
      if (mode === "charge") charge = [...charge, i].slice(-2); else sell = [...sell, i].slice(-2);
      if (mode === "charge" && charge.length === 2 && sell.length < 2) mode = "sell";
    }
    draw();
  }
  function reveal(sitOut) {
    if (sitOut) charge = sell = [];
    const you = runBattery(day().price, charge, sell), { forecast, perfect } = day().earned;
    result = { you, forecast, perfect, sitOut };
    total.you += you; total.forecast += forecast; total.perfect += perfect; total.days += 1;
    draw();
  }
  function next() { index += 1; charge = []; sell = []; mode = "charge"; result = null; draw(); }

  function draw() {
    const d = day(), width = chart.clientWidth;
    head.textContent = dateName(d.date, { weekday: "long", month: "long", day: "numeric", year: "numeric" });
    for (const input of modes.querySelectorAll("input")) { input.checked = input.value === mode; input.disabled = Boolean(result); }
    if (width) {
      const height = 230, pad = { l: 40, r: 4, t: 12, b: 24 }, top = Math.max(...d.high, ...d.price) * 1.05, low = Math.min(0, ...d.low, ...d.price);
      const slot = (width - pad.l - pad.r) / 24, Y = (v) => pad.t + (1 - (v - low) / (top - low)) * (height - pad.t - pad.b), X = (i) => pad.l + slot * (i + 0.5);
      const root = s("svg", { width, height, "aria-hidden": "true" });
      for (const f of [0, 0.5, 1]) {
        const v = Math.round((top * f) / 10) * 10;
        root.append(s("line", { x1: pad.l, x2: width - pad.r, y1: Y(v), y2: Y(v), class: "grid" }), s("text", { x: pad.l - 7, y: Y(v) + 4, class: "tick", "text-anchor": "end" }, `$${v}`));
      }
      d.forecast.forEach((v, i) => {
        const chosen = charge.includes(i) ? "is-charge" : sell.includes(i) ? "is-sell" : "";
        if (chosen) root.append(s("rect", { x: pad.l + slot * i + 1, y: pad.t - 8, width: slot - 2, height: height - pad.t - pad.b + 8, rx: 4, class: `chosen ${chosen}` }));
        root.append(s("line", { x1: X(i), x2: X(i), y1: Y(d.low[i]), y2: Y(d.high[i]), class: "whisker", "stroke-width": Math.min(slot * 0.5, 12) }));
        root.append(s("circle", { cx: X(i), cy: Y(v), r: Math.min(4.5, slot * 0.3), class: "dot model" }));
        if (i % (width < 500 ? 6 : 3) === 0) root.append(s("text", { x: X(i), y: height - 6, class: "tick", "text-anchor": "middle" }, hourName(i)));
      });
      if (result) root.append(s("path", { d: d.price.map((v, i) => `${i ? "L" : "M"}${X(i)},${Y(v)}`).join(""), class: "line actual" }));
      const buttons = h("div", { class: "game-hours", style: `left:${pad.l}px;right:${pad.r}px` }, d.forecast.map((v, i) => h("button", { type: "button", disabled: Boolean(result), "aria-pressed": String(charge.includes(i) || sell.includes(i)),
        "aria-label": `${hourName(i)}, forecast ${dollars(v)}${charge.includes(i) ? ", charging" : sell.includes(i) ? ", selling" : ""}`, title: `${hourName(i)}: forecast ${dollars(v)}, range ${dollars(d.low[i])} to ${dollars(d.high[i])}`, onclick: () => pick(i) })));
      const focus = [...chart.querySelectorAll("button")].indexOf(document.activeElement);
      chart.replaceChildren(root, buttons);
      if (focus >= 0) buttons.children[focus].focus();
    }
    const ready = charge.length === 2 && sell.length === 2, backwards = ready && Math.min(...sell) < Math.min(...charge);
    if (!result) {
      outcome.replaceChildren(h("p", {}, backwards ? "The battery starts empty, so charge before you sell." : ready ? "Your plan is set." : rich(`Pick **two hours to charge** and **two hours to sell**. The dots are the forecast and the bars its 80% range.`)));
      actions.replaceChildren(h("button", { type: "button", class: "button button-main", disabled: !ready || backwards, onclick: () => reveal(false) }, "See the real prices"),
        h("button", { type: "button", class: "button", onclick: () => reveal(true) }, "Do nothing today"));
    } else {
      const { you, forecast, perfect, sitOut } = result;
      const line = (name, v) => h("div", {}, h("dt", {}, name), h("dd", {}, dollars(v)));
      outcome.replaceChildren(h("p", {}, sitOut ? "You sat this one out." : you >= perfect ? "You matched the best possible plan." : you > forecast ? "You beat the forecast's plan." : you === forecast ? "You tied the forecast's plan." : you < 0 ? "You lost money. Small price swings don't cover the wear on the battery." : "The forecast's plan did better."),
        h("dl", { class: "stats" }, line("You", you), line("Forecast's plan", forecast), line("Best possible", perfect)),
        ...(total.days > 1 ? [h("p", { class: "note" }, `After ${total.days} days: you ${dollars(total.you)}, forecast's plan ${dollars(total.forecast)}, best possible ${dollars(total.perfect)}.`)] : []));
      actions.replaceChildren(h("button", { type: "button", class: "button button-main", onclick: next }, "Next day"));
    }
  }
  new ResizeObserver(draw).observe(chart);
  return h("div", { class: "game" }, h("div", { class: "chart-head" }, head, modes), chart, outcome, actions,
    h("p", { class: "note" }, "Twelve days drawn at random from 2025 and 2026, Houston prices per megawatt-hour. The battery holds 200 megawatt-hours, loses 15% of what it stores, and wears $10 for each one moved. The two computer plans can use part of an hour or more than two, so they can edge out a perfect human plan."));
}
