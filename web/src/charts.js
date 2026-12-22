// Small SVG charts. Colors come from CSS classes, so they follow the light or dark theme.
import { gw, h, hourName, s } from "./dom.js";

function ticks(low, high, count) {
  const raw = (high - low) / count, power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((v) => v >= raw);
  const out = [];
  for (let v = Math.ceil(low / step) * step; v <= high + 1e-9; v += step) out.push(v);
  return out;
}

/** The day in the dock: range, forecasts, and actual demand drawn strongly up to the current hour. */
export function dayChart(host, read) {
  let move = () => {};
  function draw() {
    const width = host.clientWidth, height = host.clientHeight, day = read().day;
    if (!width || !day) return;
    const pad = { l: 46, r: 14, t: 8, b: 20 };
    const all = [day.low, day.high, day.forecast, day.ercot, day.actual].flat().filter((v) => v !== null);
    const room = (Math.max(...all) - Math.min(...all)) * 0.06, low = Math.min(...all) - room, high = Math.max(...all) + room;
    const X = (i) => pad.l + (i / 23) * (width - pad.l - pad.r);
    const Y = (v) => pad.t + (1 - (v - low) / (high - low)) * (height - pad.t - pad.b);
    const path = (values) => {
      let d = "", pen = "M";
      values.forEach((v, i) => { if (v === null) { pen = "M"; return; } d += `${pen}${X(i).toFixed(1)},${Y(v).toFixed(1)}`; pen = "L"; });
      return d;
    };
    const root = s("svg", { width, height, role: "img", "aria-label": "Demand by hour: forecast, 80% range, ERCOT's forecast and what happened" });
    for (const t of ticks(low, high, 3)) {
      root.append(s("line", { x1: pad.l, x2: width - pad.r, y1: Y(t), y2: Y(t), class: "grid" }),
        s("text", { x: pad.l - 7, y: Y(t) + 4, class: "tick", "text-anchor": "end" }, `${gw(t, 0)} GW`));
    }
    for (const i of width < 420 ? [0, 6, 12, 18, 23] : [0, 3, 6, 9, 12, 15, 18, 21, 23]) {
      root.append(s("text", { x: X(i), y: height - 4, class: "tick", "text-anchor": i === 23 ? "end" : "middle" }, hourName(i)));
    }
    const known = day.low.map((v, i) => (v === null ? null : i)).filter((v) => v !== null);
    root.append(s("path", { class: "band", d: `${known.map((i, n) => `${n ? "L" : "M"}${X(i)},${Y(day.high[i])}`).join("")}${known.reverse().map((i) => `L${X(i)},${Y(day.low[i])}`).join("")}Z` }));
    const clip = s("rect", { x: 0, y: 0, height, width: 0 }), clipPath = s("clipPath", { id: "until-now" });
    clipPath.append(clip);
    root.append(clipPath, s("path", { d: path(day.ercot), class: "line ercot" }), s("path", { d: path(day.forecast), class: "line model" }),
      s("path", { d: path(day.actual), class: "line actual later" }), s("path", { d: path(day.actual), class: "line actual", "clip-path": "url(#until-now)" }));
    const now = s("line", { y1: 2, y2: height - pad.b, class: "now" });
    root.append(now);
    host.replaceChildren(root);
    host.style.setProperty("--left", `${pad.l}px`);
    host.style.setProperty("--right", `${pad.r}px`);
    move = (hour) => { now.setAttribute("x1", X(hour)); now.setAttribute("x2", X(hour)); clip.setAttribute("width", X(hour)); };
    move(read().hour);
  }
  new ResizeObserver(draw).observe(host);
  return { draw, cursor: (hour) => move(hour) };
}

/**
 * Columns side by side. groups: names along the bottom. series: [{ name, key, values }].
 * reference: { value, name } draws a dashed target line. Comes with a tooltip and the same numbers as a table.
 */
export function columns({ title, groups, series, format, axis = format, reference, height = 260, labelAll = false }) {
  const host = h("div", { class: "chart", style: `height:${height}px` });
  const tip = h("div", { class: "chart-tip", hidden: true });
  function draw() {
    const width = host.clientWidth;
    if (!width) return;
    const pad = { l: 48, r: 8, t: 22, b: 26 }, all = series.flatMap((x) => x.values).filter((v) => v !== null);
    if (reference) all.push(reference.value);
    const top = Math.max(...all) * 1.04, low = Math.min(0, ...all) * 1.1;
    const Y = (v) => pad.t + (1 - (v - low) / (top - low)) * (height - pad.t - pad.b);
    const slot = (width - pad.l - pad.r) / groups.length, wide = Math.min(24, (slot * 0.76) / series.length - 2);
    const root = s("svg", { width, height, role: "img", "aria-label": title });
    for (const t of ticks(low, top, 4)) {
      root.append(s("line", { x1: pad.l, x2: width - pad.r, y1: Y(t), y2: Y(t), class: Math.abs(t) < 1e-9 ? "axis" : "grid" }),
        s("text", { x: pad.l - 8, y: Y(t) + 4, class: "tick", "text-anchor": "end" }, axis(t)));
    }
    const every = Math.ceil(groups.length / Math.max(1, Math.floor((width - pad.l) / 62)));
    groups.forEach((name, g) => {
      const middle = pad.l + slot * (g + 0.5), start = middle - ((wide + 2) * series.length - 2) / 2;
      if (g % every === 0) root.append(s("text", { x: middle, y: height - 6, class: "tick", "text-anchor": "middle" }, name));
      series.forEach((one, n) => {
        const v = one.values[g];
        if (v === null) return;
        const x = start + n * (wide + 2), y0 = Y(0), y1 = Y(v), r = Math.min(4, Math.abs(y1 - y0), wide / 2), up = v >= 0 ? 1 : -1;
        root.append(s("path", { class: `bar ${one.key}`, d: `M${x},${y0}V${y1 + r * up}Q${x},${y1} ${x + r},${y1}H${x + wide - r}Q${x + wide},${y1} ${x + wide},${y1 + r * up}V${y0}Z` }));
        if (labelAll && slot > 74) root.append(s("text", { x: x + wide / 2, y: y1 - 6, class: "value", "text-anchor": n === 0 && series.length > 1 ? "end" : series.length > 1 ? "start" : "middle", dx: series.length > 1 ? (n ? -8 : 8) : 0 }, format(v)));
      });
      const hit = s("rect", { x: pad.l + slot * g, y: 0, width: slot, height, fill: "transparent" });
      hit.addEventListener("pointermove", () => {
        tip.replaceChildren(h("strong", {}, name), ...series.map((one) => h("div", {}, h("i", { class: `key ${one.key}` }), one.name, h("b", {}, one.values[g] === null ? "none" : format(one.values[g])))));
        tip.hidden = false;
        tip.style.left = `${Math.max(0, Math.min(middle - tip.offsetWidth / 2, width - tip.offsetWidth))}px`;
      });
      root.append(hit);
    });
    if (reference) root.append(s("line", { x1: pad.l, x2: width - pad.r, y1: Y(reference.value), y2: Y(reference.value), class: "reference" }),
      s("text", { x: width - pad.r, y: Y(reference.value) - 6, class: "tick", "text-anchor": "end" }, reference.name));
    host.replaceChildren(root, tip);
  }
  host.addEventListener("pointerleave", () => { tip.hidden = true; });
  new ResizeObserver(draw).observe(host);
  const legend = series.length > 1 && h("div", { class: "legend" }, series.map((one) => h("span", {}, h("i", { class: `key ${one.key}` }), one.name)));
  const table = h("details", { class: "as-table" }, h("summary", {}, "Show the numbers"), h("div", { class: "table-wrap" }, h("table", {},
    h("thead", {}, h("tr", {}, h("th", {}, ""), series.map((one) => h("th", {}, one.name)))),
    h("tbody", {}, groups.map((name, g) => h("tr", {}, h("th", {}, name), series.map((one) => h("td", {}, one.values[g] === null ? "none" : format(one.values[g])))))))));
  return h("figure", {}, h("figcaption", {}, title), legend, host, table);
}
