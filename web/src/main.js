import "@fontsource-variable/archivo/wdth.css";
import "./style.css";
import { dayChart } from "./charts.js";
import { DAYS, RAW, SCORECARD, STEPS } from "./content.js";
import { addDays, at, readDay, readLive, score, ZONES } from "./days.js";
import { dateName, gw, h, hourName, icon, pct, rich } from "./dom.js";
import { findingsPage } from "./findings.js";
import { createScene } from "./scene.js";

const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
const app = document.getElementById("app");
const get = async (url, kind = "json") => {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${url}: ${response.status}`);
  return response[kind]();
};

start().catch((error) => {
  console.error(error);
  app.replaceChildren(h("p", { class: "fatal" }, "The site couldn't load. Check your connection and reload the page."));
});

async function start() {
  const [results, map] = await Promise.all([get("./results.json"), get("./texas.json")]);
  const live = Promise.all([get(`${RAW}/forecasts.csv`, "text"), get(`${RAW}/scores.csv`, "text")]).then(([a, b]) => readLive(a, b));
  let latest = null;
  const files = {};
  const years = results.years, firstDate = Object.values(years)[0].first, lastYear = Object.values(years).at(-1), lastDate = addDays(lastYear.first, lastYear.days - 1);
  const loadDay = async (date) => {
    if (date === "latest") { await live.catch(() => {}); return latest; }
    const year = date.slice(0, 4);
    const buffer = await (files[year] ??= get(`./days/${year}.bin`, "arrayBuffer").catch((error) => { delete files[year]; throw error; }));
    return readDay(buffer, years[year].first, date);
  };
  const valid = (date) => date === "latest" || (/^\d{4}-\d\d-\d\d$/.test(date ?? "") && !Number.isNaN(Date.parse(date)) && date >= firstDate && date <= lastDate);

  const state = { view: "day", date: DAYS[0].date, hour: 17, playing: false, step: 0 };
  let day = null, scene = null;

  // --- Top bar ---
  const VIEWS = { day: "Replay a day", how: "How it works", findings: "What we found" };
  const nav = Object.entries(VIEWS).map(([view, name]) => h("button", { type: "button", onclick: () => go({ view }) }, name));
  const iconButton = (name, label, onclick) => h("button", { type: "button", class: "icon-button", "aria-label": label, title: label, onclick }, icon(name));
  const toast = h("div", { class: "toast", role: "status" });
  const share = iconButton("link", "Copy a link to this view", async () => {
    try { await navigator.clipboard.writeText(location.href); toast.textContent = "Link copied"; } catch { toast.textContent = "Copy the address from your browser's address bar"; }
    toast.classList.add("is-on");
    setTimeout(() => toast.classList.remove("is-on"), 2200);
  });
  const themeButton = iconButton("moon", "Switch to dark mode", () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark", true));
  const topbar = h("header", { class: "topbar" }, h("b", { class: "brand" }, "Forecasting the Texas grid"), h("nav", { "aria-label": "Pages" }, nav),
    h("div", { class: "tools" }, h("a", { class: "button", href: SCORECARD }, "Live scorecard"), share, themeButton));

  // --- Map page, shared by the replay and the walkthrough ---
  const canvas = h("canvas", { role: "img", "aria-label": "3D map of Texas with a column of electricity demand for each region and one for the whole grid" });
  const labels = h("div", { class: "labels", "aria-hidden": "true" });
  const title = h("h1"), text = h("div", { class: "answer-text" }), stepBar = h("div", { class: "steps" });
  const answer = h("div", { class: "answer", "aria-live": "polite" }, title, text, stepBar);

  const picks = h("fieldset", { class: "picks" }, h("legend", {}, "Pick a day"));
  const dateInput = h("input", { type: "date", min: firstDate, max: lastDate, "aria-label": "Any day", onchange: () => { if (valid(dateInput.value)) choose(dateInput.value); } });
  const addPick = (date, name, detail, first) => {
    const el = h("label", { class: "pick" }, h("input", { type: "radio", name: "day", value: date, onchange: () => choose(date) }), h("span", {}, name), h("small", {}, detail));
    if (first) picks.firstChild.after(el); else picks.append(el);
  };
  for (const d of DAYS) addPick(d.date, d.name, dateName(d.date));
  const surprise = h("button", { type: "button", class: "button", onclick: () => {
    const total = Math.round((Date.parse(lastDate) - Date.parse(firstDate)) / 86400000) + 1;
    choose(addDays(firstDate, Math.floor(Math.random() * total)));
  } }, "Surprise me");
  const panel = h("aside", { class: "panel", "aria-label": "Pick a day" }, picks, h("div", { class: "any-day" }, dateInput, surprise));

  const play = h("button", { type: "button", class: "play", onclick: () => { state.playing = !state.playing; if (state.playing && state.hour >= 23) state.hour = 0; syncPlay(); if (!state.playing) remember(); } });
  const clock = h("output", { class: "clock" }), dayName = h("span", { class: "day-name" }), stats = h("dl", { class: "stats" });
  const chartHost = h("div", { class: "day-chart" });
  const chart = dayChart(chartHost, () => ({ day, hour: state.hour }));
  const scrub = h("input", { type: "range", min: "0", max: "23", step: "1", "aria-label": "Hour of the day", oninput: () => { state.playing = false; state.hour = Number(scrub.value); syncPlay(); syncHour(); remember(); } });
  const legend = h("div", { class: "legend" }, [["actual", "Actual"], ["model", "Our forecast"], ["band", "80% range"], ["ercot", "ERCOT's forecast"]].map(([key, name]) => h("span", { class: `for-${key}` }, h("i", { class: `key ${key}` }), name)));
  const dock = h("section", { class: "dock", "aria-label": "Hours of the day" }, play, h("div", {}, dayName, clock, stats), h("div", { class: "timeline" }, legend, h("div", { class: "scrub" }, chartHost, scrub)));
  const views = h("div", { class: "views" }, h("button", { type: "button", onclick: () => scene?.view("texas") }, "All of Texas"), h("button", { type: "button", onclick: () => scene?.view("state") }, "Grid total"));
  const mapPage = h("main", { class: "map-page" }, h("div", { class: "stage" }, canvas), labels, answer, panel, views, dock);

  const findings = findingsPage(results, live, (date) => go({ view: "day", date, hour: 0, playing: !reducedMotion }));
  app.replaceChildren(topbar, mapPage, findings.el, toast);

  try {
    scene = createScene({ canvas, labels, map, reducedMotion, obstacles: () => {
      const base = labels.getBoundingClientRect();
      return [answer, panel, views, dock].filter((el) => el.offsetParent).map((el) => { const b = el.getBoundingClientRect(); return [b.left - base.left, b.top - base.top, b.right - base.left, b.bottom - base.top]; });
    } });
    scene.onFrame(tick);
    scene.view("texas", false, true);
  } catch (error) {
    console.error(error);
    labels.replaceChildren(h("p", { class: "no-3d" }, "The 3D map needs WebGL, which this browser has turned off. The chart below still works."));
    let before = performance.now();
    setInterval(() => { const t = performance.now(); tick((t - before) / 1000); before = t; }, 50);
  }

  // --- Keeping everything in step ---
  function tick(seconds) {
    if (!state.playing || !day || state.view === "findings") return;
    state.hour = Math.min(state.hour + seconds * 2, 23);
    if (state.hour === 23) {
      if (state.view === "how") state.hour = 0; else { state.playing = false; syncPlay(); remember(); }
    }
    syncHour();
  }
  function syncHour() {
    if (!day) return;
    const v = (key) => at(day[key], state.hour), i = Math.min(Math.floor(state.hour + 0.001), 23);
    scene?.set({ actual: v("actual"), forecast: v("forecast"), low: v("low"), high: v("high"), ercot: v("ercot"), zones: day.zones && Object.fromEntries(ZONES.map((z) => [z, at(day.zones[z], state.hour)])) });
    chart.cursor(state.hour);
    if (clock.textContent !== hourName(i) || syncHour.day !== day) {
      syncHour.day = day;
      clock.textContent = hourName(i);
      scrub.value = i;
      const show = (x) => (x === null ? "none" : gw(x));
      const items = [["Actual", day.live ? "none" : show(day.actual[i])], ["Forecast", show(day.forecast[i])], ["ERCOT", show(day.ercot[i])]].filter((x) => x[1] !== "none");
      stats.replaceChildren(...items.map(([a, b]) => h("div", {}, h("dt", {}, a), h("dd", {}, b))));
      scrub.setAttribute("aria-valuetext", `${hourName(i)}: ${items.map((x) => x.join(" ")).join(", ")} gigawatts`);
    }
  }
  function syncPlay() {
    play.replaceChildren(icon(state.playing ? "pause" : "play"));
    play.setAttribute("aria-label", state.playing ? "Pause" : "Play the day");
  }
  function syncText() {
    if (state.view === "how") {
      const step = STEPS[state.step];
      title.textContent = step.title;
      text.replaceChildren(...step.text.map((t) => h("p", {}, rich(t))));
      const move = (n) => go({ view: "how", step: state.step + n });
      stepBar.replaceChildren(h("span", { class: "step-count" }, `Step ${state.step + 1} of ${STEPS.length}`), h("button", { type: "button", class: "button", disabled: state.step === 0, onclick: () => move(-1) }, "Back"),
        step.last ? h("button", { type: "button", class: "button button-main", onclick: () => go({ view: "findings" }) }, "See what we found") : h("button", { type: "button", class: "button button-main", onclick: () => move(1) }, "Next"));
      return;
    }
    stepBar.replaceChildren();
    if (!day) return;
    const name = dateName(day.date, { weekday: "long", month: "long", day: "numeric", year: "numeric" });
    dayName.textContent = name;
    if (day.live) {
      const peak = Math.max(...day.forecast.filter((v) => v !== null)), hour = day.forecast.indexOf(peak);
      title.textContent = `The latest forecast peaks at ${gw(peak)} GW`;
      text.replaceChildren(h("p", {}, rich(`For ${name}, with the highest demand around **${hourName(hour)}**. The 80% range for that hour is ${gw(day.low[hour])} to ${gw(day.high[hour])} GW.`)), h("p", {}, "Demand by region isn't forecast, so the map shows only the grid total."));
      return;
    }
    const r = score(day), pick = DAYS.find((d) => d.date === day.date);
    title.textContent = r.model === null ? "No forecast was tested for this day" : `The forecast missed by ${pct(r.model)}`;
    text.replaceChildren(...[
      r.model !== null && h("p", {}, r.ercot !== null ? `That's the average for the day. ERCOT's own forecast missed by ${pct(r.ercot)}. ` : "That's the average for the day. ERCOT's past forecasts aren't available this far back. ", rich(`**${r.held} of ${r.hours} hours** landed inside our 80% range.`)),
      pick?.note && h("p", {}, pick.note)].filter(Boolean));
  }
  function syncPicks() { for (const input of picks.querySelectorAll("input")) input.checked = input.value === state.date; }
  function syncDay() {
    syncPicks();
    dateInput.value = state.date === "latest" ? "" : state.date;
    const has = (key) => day[key].some((v) => v !== null);
    legend.querySelector(".for-ercot").hidden = !has("ercot");
    legend.querySelector(".for-actual").hidden = !has("actual");
    chart.draw();
    syncHour();
    syncText();
  }
  let request = 0;
  async function openDay(date) {
    const mine = ++request;
    let next = null;
    try { next = await loadDay(date); } catch (error) { console.error(error); }
    if (mine !== request) return;
    if (!next) { title.textContent = "That day couldn't load"; text.replaceChildren(h("p", {}, "Check your connection and pick a day again.")); return; }
    day = next;
    syncDay();
  }
  const choose = (date) => go({ view: "day", date, hour: 0, playing: !reducedMotion });

  function address() {
    if (state.view === "how") return `#how/${state.step + 1}`;
    if (state.view === "findings") return "#findings";
    return `#day/${state.date}/${Math.floor(state.hour)}`;
  }
  const remember = () => history.replaceState(null, "", address());
  function go(patch, push = true) {
    const before = state.view;
    Object.assign(state, patch);
    const how = state.view === "how";
    if (how) {
      const step = STEPS[state.step];
      state.hour = step.play && !reducedMotion ? 6 : step.hour;
      state.playing = Boolean(step.play) && !reducedMotion;
    } else if (before === "how" && !patch.date) { state.hour = 17; state.playing = false; }
    document.body.dataset.view = state.view;
    Object.keys(VIEWS).forEach((v, i) => (v === state.view ? nav[i].setAttribute("aria-current", "page") : nav[i].removeAttribute("aria-current")));
    const reading = state.view === "findings";
    mapPage.hidden = reading;
    findings.el.hidden = !reading;
    if (before !== state.view) scrollTo(0, 0);
    if (reading) { state.playing = false; scene?.stop(); findings.open(); } else {
      scene?.start();
      scene?.layers(how ? STEPS[state.step].layers : {});
      if (how) scene?.view(STEPS[state.step].view, true, !day); else if (before === "how") scene?.view("texas");
      syncText();
      openDay(how ? DAYS[0].date : state.date);
    }
    syncPlay();
    if (push && location.hash !== address()) history.pushState(null, "", address());
  }
  function fromAddress() {
    const [view, a, b] = location.hash.slice(1).split("/");
    if (view === "how") return { view, step: Math.min(Math.max((parseInt(a, 10) || 1) - 1, 0), STEPS.length - 1) };
    if (view === "findings") return { view };
    const hour = parseInt(b, 10);
    return { view: "day", date: valid(a) ? a : DAYS[0].date, hour: hour >= 0 && hour <= 23 ? hour : 17, playing: false };
  }
  addEventListener("popstate", () => go(fromAddress(), false));
  addEventListener("keydown", (e) => {
    if (state.view === "how" && e.key === "ArrowRight" && state.step < STEPS.length - 1) go({ step: state.step + 1 });
    if (state.view === "how" && e.key === "ArrowLeft" && state.step > 0) go({ step: state.step - 1 });
    if (state.view === "day" && e.key === " " && !e.target.closest?.("input, button, a")) { e.preventDefault(); play.click(); }
  });

  function setTheme(name, save) {
    document.documentElement.dataset.theme = name;
    if (save) try { localStorage.setItem("theme", name); } catch { /* private browsing */ }
    themeButton.replaceChildren(icon(name === "dark" ? "sun" : "moon"));
    themeButton.setAttribute("aria-label", `Switch to ${name === "dark" ? "light" : "dark"} mode`);
    themeButton.title = themeButton.getAttribute("aria-label");
    scene?.theme(name);
    findings.theme(name);
  }
  let saved = null;
  try { saved = localStorage.getItem("theme"); } catch { /* private browsing */ }
  setTheme(["light", "dark"].includes(saved) ? saved : "light");

  live.then(({ next }) => {
    latest = next;
    addPick("latest", "Latest forecast", dateName(next.date), true);
    syncPicks();
  }).catch((error) => { console.warn("Live files unavailable", error); if (state.date === "latest") go({ date: DAYS[0].date }); });
  go(fromAddress(), false);
}
