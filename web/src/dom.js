/** h("button", { class: "x", onclick: fn }, "Text", child) */
export function h(tag, attributes = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attributes)) {
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k in el && typeof v !== "string") el[k] = v;
    else if (v !== null && v !== false) el.setAttribute(k, v);
  }
  el.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

const NS = "http://www.w3.org/2000/svg";
export function s(tag, attributes = {}, text) {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attributes)) el.setAttribute(k, v);
  if (text !== undefined) el.textContent = text;
  return el;
}

/** Turns **bold** in our own text into elements. */
export const rich = (text) => text.split("**").map((part, i) => (i % 2 ? h("b", {}, part) : part));

const PATHS = {
  play: "M8 5v14l11-7z", pause: "M7 5h4v14H7zM13 5h4v14h-4z", close: "M6 6l12 12M18 6L6 18",
  sun: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4",
  moon: "M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5z",
  link: "M10 14a4 4 0 0 0 6 0l3-3a4 4 0 0 0-6-6l-1 1M14 10a4 4 0 0 0-6 0l-3 3a4 4 0 0 0 6 6l1-1",
  calendar: "M5 6h14v14H5zM5 10h14M9 3v4M15 3v4",
};
export function icon(name) {
  const el = s("svg", { viewBox: "0 0 24 24", "aria-hidden": "true", class: ["play", "pause"].includes(name) ? "icon icon-fill" : "icon" });
  el.append(s("path", { d: PATHS[name] }));
  return el;
}

export const hourName = (i) => `${i % 12 || 12} ${i < 12 ? "am" : "pm"}`;
export const gw = (mw, digits = 1) => (mw / 1000).toFixed(digits);
export const pct = (n, digits = 1) => `${n.toFixed(digits)}%`;
export const dollars = (n, digits = 0) => `${n < 0 ? "−" : ""}$${Math.abs(n).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits })}`;
export const millions = (n) => `${n < 0 ? "−" : ""}$${(Math.abs(n) / 1e6).toFixed(1)}M`;
export const dateName = (iso, options = { month: "short", day: "numeric", year: "numeric" }) =>
  new Date(`${iso}T12:00:00`).toLocaleDateString("en-US", options);
