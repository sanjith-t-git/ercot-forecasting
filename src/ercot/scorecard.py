"""Render the public scorecard (docs/index.html) for GitHub Pages.

A single static page: data is embedded as JSON and drawn as SVG by a small
script, so the page needs no server and no external libraries.
"""
from __future__ import annotations

import html
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .features import ROOT

DOCS = ROOT / "docs"
RESULTS = ROOT / "results"


def _window(scores: pd.DataFrame, days: int | None) -> pd.DataFrame:
    if days is None or scores.empty:
        return scores
    keep = sorted(scores["date"].unique())[-days:]
    return scores[scores["date"].isin(keep)]


def summary_table(scores: pd.DataFrame) -> list[dict]:
    rows = []
    for label, days in [("Last 7 days", 7), ("Last 28 days", 28), ("All live days", None)]:
        w = _window(scores, days)
        ld = w[w["target"] == "load"]
        pr = w[w["target"] == "dam_HB_HOUSTON"]
        if ld.empty:
            continue
        both = ld[ld["ercot_mae"].notna()]  # days ERCOT's own forecast was on hand to compare with
        rows.append({
            "window": label, "days": int(ld["date"].nunique()),
            "load_mape": ld["mape_pct"].mean(), "ercot_mae": both["ercot_mae"].mean(),
            "shared_days": int(both["date"].nunique()), "load_mae_shared": both["mae"].mean(),
            "load_mae": ld["mae"].mean(), "naive_mae": ld["naive_mae"].mean(),
            "cover80": ld["cover80_pct"].mean(), "cover90": ld["cover90_pct"].mean(),
            "price_mae": pr["mae"].mean() if len(pr) else None,
            "price_naive_mae": pr["naive_mae"].mean() if len(pr) else None,
        })
    return rows


def _fmt(v, kind="num"):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "–"
    if kind == "pct":
        return f"{v:.1f}%"
    if kind == "mw":
        return f"{v:,.0f} MW"
    if kind == "usd":
        return f"${v:,.2f}"
    return f"{v:,.2f}"


def render(forecasts: pd.DataFrame, scores: pd.DataFrame, status: dict) -> Path:
    DOCS.mkdir(exist_ok=True)
    tomorrow = status["run"].get("forecast_for")
    f = forecasts[forecasts["date"] == tomorrow]
    load = f[f["target"] == "load"].sort_values("hour")
    price = f[f["target"] == "dam_HB_HOUSTON"].sort_values("hour")
    ld = scores[scores["target"] == "load"].sort_values("date") if len(scores) else scores
    first_day = forecasts["date"].min() if len(forecasts) else tomorrow

    data = {
        "load": load[["hour", "q05", "q10", "q50", "q90", "q95", "ercot"]].round(0).to_dict(orient="list"),
        "price": price[["hour", "q05", "q10", "q50", "q90", "q95"]].round(2).to_dict(orient="list"),
        "track": {"date": ld["date"].tolist() if len(ld) else [],
                  "model": ld["mape_pct"].round(2).tolist() if len(ld) else [],
                  "ercot": (ld["ercot_mae"] / (ld["mae"] / ld["mape_pct"])).round(2).tolist() if len(ld) else []},
    }
    summ = summary_table(scores) if len(scores) else []
    bt = json.loads((RESULTS / "load_scores.json").read_text()) if (RESULTS / "load_scores.json").exists() else {}
    bat = json.loads((RESULTS / "battery_summary.json").read_text()) if (RESULTS / "battery_summary.json").exists() else {}

    icon = {"ok": "✓", "warning": "!", "serious": "✕"}
    label = {"ok": "OK", "warning": "Warning", "serious": "Serious"}
    checks_html = "".join(
        f'<li class="chk {c["status"]}"><span class="badge" aria-hidden="true">{icon[c["status"]]}</span>'
        f'<span class="sr">{label[c["status"]]}: </span><b>{html.escape(c["check"])}</b> '
        f'<span class="muted">{html.escape(c["message"])}</span></li>' for c in status["checks"])

    if summ:
        summ_html = "".join(
            f"<tr><td>{r['window']}</td><td>{r['days']}</td><td>{_fmt(r['load_mae'], 'mw')}</td>"
            f"<td>{_fmt(r['load_mae_shared'], 'mw')} vs {_fmt(r['ercot_mae'], 'mw')}"
            f"{'' if r['shared_days'] == r['days'] else ' (%d days)' % r['shared_days']}</td>"
            f"<td>{_fmt(r['naive_mae'], 'mw')}</td>"
            f"<td>{_fmt(r['cover80'], 'pct')}</td><td>{_fmt(r['cover90'], 'pct')}</td>"
            f"<td>{_fmt(r['price_mae'], 'usd')}</td><td>{_fmt(r['price_naive_mae'], 'usd')}</td></tr>"
            for r in summ)
    else:
        summ_html = (f'<tr><td colspan="9" class="muted">The live record starts with the forecast for '
                     f'{first_day}. Days are scored once their actual load is published.</td></tr>')

    bt_html = ""
    adj = bt.get("ERCOT-adjusted model, by year (Jul 2024 on)", {})
    for yr, d in adj.items():
        bt_html += (f"<tr><td>{yr}</td><td>{d['ercot_adjusted']['mape_pct']:.2f}%</td>"
                    f"<td>{d['ercot']['mape_pct']:.2f}%</td><td>{d['weather_model_same_hours']['mape_pct']:.2f}%</td>"
                    f"<td>{d['ercot_adjusted']['cover80_pct']:.1f}%</td><td>{d['ercot_adjusted']['cover90_pct']:.1f}%</td></tr>")
    bat_html = ""
    for hub, d in bat.items():
        t = d["total_usd"]
        p = t["perfect"] or 1
        bat_html += (f"<tr><td>{hub}</td><td>{d['days']}</td><td>${t['perfect']/1e6:,.1f}M</td>"
                     f"<td>${t['forecast']/1e6:,.1f}M ({t['forecast']/p*100:.0f}%)</td>"
                     f"<td>${t['yesterday']/1e6:,.1f}M ({t['yesterday']/p*100:.0f}%)</td>"
                     f"<td>${t['fixed_rule']/1e6:,.1f}M ({t['fixed_rule']/p*100:.0f}%)</td></tr>")

    page = TEMPLATE.replace("{{DATA}}", json.dumps(data)) \
        .replace("{{TOMORROW}}", html.escape(str(tomorrow))) \
        .replace("{{UPDATED}}", html.escape(status["run"].get("run_time_utc", "") + " UTC")) \
        .replace("{{OVERALL}}", status["overall"]).replace("{{OVERALL_LABEL}}", label[status["overall"]]) \
        .replace("{{CHECKS}}", checks_html).replace("{{SUMMARY}}", summ_html) \
        .replace("{{BACKTEST}}", bt_html or '<tr><td colspan="6" class="muted">Run scripts/backtest_load.py</td></tr>') \
        .replace("{{BATTERY}}", bat_html or '<tr><td colspan="6" class="muted">Run scripts/battery_backtest.py</td></tr>') \
        .replace("{{LOAD_MODEL}}", "ERCOT-adjusted" if len(load) and load.get("model", pd.Series(["ercot_adjusted"])).iloc[0] == "ercot_adjusted" else "weather-only")
    out = DOCS / "index.html"
    out.write_text(page)
    return out


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ERCOT day-ahead forecasts: live scorecard</title>
<style>
.viz-root{color-scheme:light;--surface-1:#ffffff;--surface-2:#f6f6f4;--text-primary:#191919;--text-secondary:#666666;
 --grid:#e6e6e3;--series-1:#257de0;--series-2:#f47230;--actual:#191919;--band:#257de0;
 --ok:#008a17;--warning:#b37400;--serious:#d03b3c}
@media (prefers-color-scheme: dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--surface-1:#191919;
 --surface-2:#222221;--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#333331;--series-1:#338ced;--series-2:#e76624;
 --actual:#efefef;--band:#338ced;--ok:#0aac23;--warning:#d28e05;--serious:#eb6263}}
*{box-sizing:border-box}
body{margin:0;background:var(--surface-2);color:var(--text-primary);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
.wrap{max-width:1040px;margin:0 auto;padding:28px 20px 60px}
h1{font-size:26px;margin:0 0 4px;letter-spacing:-.01em} h2{font-size:17px;margin:0 0 4px}
.muted{color:var(--text-secondary)} .lede{max-width:720px;margin:6px 0 22px}
.card{background:var(--surface-1);border-radius:12px;padding:18px 20px;margin:16px 0;box-shadow:0 1px 2px rgba(0,0,0,.06)}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px} @media (max-width:820px){.grid2{grid-template-columns:1fr}}
.grid2 .card{margin:0}
.status{display:inline-flex;align-items:center;gap:8px;font-weight:600;padding:3px 12px;border-radius:999px;border:1.5px solid currentColor}
.status.ok,.chk.ok .badge{color:var(--ok)} .status.warning,.chk.warning .badge{color:var(--warning)} .status.serious,.chk.serious .badge{color:var(--serious)}
ul.checks{list-style:none;padding:0;margin:8px 0 0} .chk{padding:6px 0;border-top:1px solid var(--grid)} .chk:first-child{border-top:0}
.badge{display:inline-grid;place-items:center;width:20px;height:20px;border-radius:50%;border:1.5px solid currentColor;font-size:12px;font-weight:700;margin-right:8px}
.sr{position:absolute;left:-9999px}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;font-size:14px}
th{text-align:right;font-weight:600;color:var(--text-secondary);padding:6px 8px;border-bottom:1px solid var(--grid)}
td{text-align:right;padding:6px 8px;border-bottom:1px solid var(--grid)} th:first-child,td:first-child{text-align:left}
.legend{display:flex;gap:16px;flex-wrap:wrap;font-size:13px;color:var(--text-secondary);margin:6px 0 2px}
.key{display:inline-block;width:18px;height:10px;border-radius:2px;margin-right:6px;vertical-align:middle}
svg text{fill:var(--text-secondary);font-size:11px} .tip{position:fixed;pointer-events:none;background:var(--surface-1);
 color:var(--text-primary);border:1px solid var(--grid);border-radius:8px;padding:8px 10px;font-size:12px;box-shadow:0 4px 14px rgba(0,0,0,.12);display:none;z-index:9}
.chart{position:relative} .scroll{overflow-x:auto} details{margin-top:8px} summary{cursor:pointer;color:var(--text-secondary);font-size:13px}
a{color:var(--series-1)}
</style></head>
<body class="viz-root"><div class="wrap">
<h1>ERCOT day-ahead forecasts</h1>
<div class="muted">Live scorecard · updated {{UPDATED}} · <span class="status {{OVERALL}}">{{OVERALL_LABEL}}</span></div>
<p class="lede">Every morning before ERCOT's 10:00 day-ahead deadline, a scheduled GitHub Actions job forecasts
tomorrow's Texas grid demand and day-ahead hub prices, each hour with an 80% and a 90% range. It then scores past
forecasts against what actually happened and against ERCOT's own forecast. Forecasts are appended to the record and
never edited afterward. <a href="explore/">Explore the project in 3D</a>: replay any day since 2021 and see how it works.</p>

<div class="grid2">
 <div class="card"><h2>Tomorrow's demand ({{TOMORROW}})</h2>
  <div class="muted" style="font-size:13px">ERCOT system load, MW, by hour (Central). Model: {{LOAD_MODEL}}.</div>
  <div class="legend"><span><i class="key" style="background:var(--series-1)"></i>Forecast (median)</span>
   <span><i class="key" style="background:var(--band);opacity:.32"></i>80% range</span>
   <span><i class="key" style="background:var(--band);opacity:.14"></i>90% range</span>
   <span><i class="key" style="background:var(--series-2);height:3px"></i>ERCOT forecast</span></div>
  <div class="chart" id="c-load"></div></div>
 <div class="card"><h2>Tomorrow's Houston hub price</h2>
  <div class="muted" style="font-size:13px">Day-ahead price at HB_HOUSTON, $/MWh, by hour (Central).</div>
  <div class="legend"><span><i class="key" style="background:var(--series-1)"></i>Forecast (median)</span>
   <span><i class="key" style="background:var(--band);opacity:.32"></i>80% range</span>
   <span><i class="key" style="background:var(--band);opacity:.14"></i>90% range</span></div>
  <div class="chart" id="c-price"></div></div>
</div>

<div class="card"><h2>Monitoring</h2><ul class="checks">{{CHECKS}}</ul></div>

<div class="card"><h2>Live track record</h2>
 <div class="muted" style="font-size:13px">Average absolute error per hour. The ranges should hold 80% and 90% of the time.
 On some days ERCOT's forecast was not available when ours was made; those days count in our own error but not in the comparison.</div>
 <div class="scroll"><table><thead><tr><th>Window</th><th>Days</th><th>Load error, every day</th><th>Load error vs ERCOT's, same days</th><th>Same hour last week</th>
 <th>80% range held</th><th>90% range held</th><th>Houston price error</th><th>Yesterday's price</th></tr></thead>
 <tbody>{{SUMMARY}}</tbody></table></div>
 <div class="legend" id="track-legend" style="margin-top:14px"><span><i class="key" style="background:var(--series-1)"></i>Model</span>
  <span><i class="key" style="background:var(--series-2)"></i>ERCOT</span></div>
 <div class="chart" id="c-track"></div>
</div>

<div class="card"><h2>Backtest: load, ERCOT-adjusted model</h2>
 <div class="muted" style="font-size:13px">Retrained every 3 months on earlier data only, with temperature forecasts as issued the day before.
 Mean absolute percentage error per hour.</div>
 <table><thead><tr><th>Year</th><th>Model</th><th>ERCOT</th><th>Weather-only model</th><th>80% range held</th><th>90% range held</th></tr></thead>
 <tbody>{{BACKTEST}}</tbody></table></div>

<div class="card"><h2>Backtest: 100 MW / 200 MWh battery in the day-ahead market</h2>
 <div class="muted" style="font-size:13px">Revenue after wear cost, with each day's schedule planned on the signal shown and paid at actual prices.
 Percent of the perfect-foresight revenue in brackets.</div>
 <table><thead><tr><th>Hub</th><th>Days</th><th>Perfect foresight</th><th>Price forecast</th><th>Yesterday's prices</th><th>Fixed night/evening rule</th></tr></thead>
 <tbody>{{BATTERY}}</tbody></table></div>

<p class="muted" style="font-size:13px">Data: ERCOT Public API and public reports, Open-Meteo weather forecasts, FRED Henry Hub gas prices.
Not investment or trading advice.</p>
<div class="tip" id="tip"></div>
</div>
<script>
const D = {{DATA}};
const css = n => getComputedStyle(document.querySelector('.viz-root')).getPropertyValue(n).trim();
const tip = document.getElementById('tip');
function chart(el, xs, series, opts){
  const W = el.clientWidth || 480, H = opts.h || 240, m = {l:52, r:12, t:10, b:26};
  const ys = series.flatMap(s => (s.lo ? s.lo.concat(s.hi) : s.y)).filter(v => v != null && !isNaN(v));
  if (!xs.length || !ys.length){ el.innerHTML = '<p class="muted">'+(opts.empty||'No data yet.')+'</p>'; return; }
  const lo = Math.min(...ys); let y0 = lo, y1 = Math.max(...ys); const pad = (y1 - y0) * .08 || 1; y0 -= pad; y1 += pad;
  if (opts.zero && lo >= 0) y0 = 0;  // non-negative data: start the axis at exactly zero
  const X = i => m.l + (W - m.l - m.r) * (xs.length > 1 ? i / (xs.length - 1) : .5);
  const Y = v => m.t + (H - m.t - m.b) * (1 - (v - y0) / (y1 - y0));
  const ns = 'http://www.w3.org/2000/svg'; const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`); svg.setAttribute('width', '100%'); svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', opts.label);
  const add = (tag, at) => { const e = document.createElementNS(ns, tag); for (const k in at) e.setAttribute(k, at[k]); svg.appendChild(e); return e; };
  for (let k = 0; k <= 4; k++){ const v = y0 + (y1 - y0) * k / 4, y = Y(v);
    add('line', {x1:m.l, x2:W-m.r, y1:y, y2:y, stroke:css('--grid'), 'stroke-width':1});
    const t = add('text', {x:m.l-6, y:y+4, 'text-anchor':'end'}); t.textContent = opts.fmt(v); }
  const step = Math.max(1, Math.ceil(xs.length / 8));
  xs.forEach((x, i) => { if (i % step) return; const t = add('text', {x:X(i), y:H-8, 'text-anchor':'middle'}); t.textContent = opts.xfmt(x); });
  for (const s of series){
    if (s.lo){ const pts = s.lo.map((v,i)=>`${X(i)},${Y(v)}`).concat(s.hi.map((v,i)=>[i,v]).reverse().map(([i,v])=>`${X(i)},${Y(v)}`));
      add('polygon', {points:pts.join(' '), fill:css('--band'), 'fill-opacity':s.op}); continue; }
    const d = s.y.map((v,i)=> v==null||isNaN(v) ? '' : `${X(i)},${Y(v)}`).filter(Boolean).join(' L');
    if (d) add('path', {d:'M'+d, fill:'none', stroke:css(s.color), 'stroke-width':2, 'stroke-linejoin':'round',
      'stroke-dasharray': s.dash||''});
  }
  const cross = add('line', {y1:m.t, y2:H-m.b, stroke:css('--text-secondary'), 'stroke-width':1, visibility:'hidden'});
  const hit = add('rect', {x:m.l, y:0, width:W-m.l-m.r, height:H, fill:'transparent'});
  hit.addEventListener('mousemove', ev => { const r = svg.getBoundingClientRect(); const px = (ev.clientX - r.left) * W / r.width;
    const i = Math.max(0, Math.min(xs.length-1, Math.round((px - m.l) / ((W-m.l-m.r) / Math.max(1, xs.length-1)))));
    cross.setAttribute('x1', X(i)); cross.setAttribute('x2', X(i)); cross.setAttribute('visibility','visible');
    tip.innerHTML = opts.tip(i); tip.style.display = 'block'; tip.style.left = (ev.clientX + 14) + 'px'; tip.style.top = (ev.clientY + 14) + 'px'; });
  hit.addEventListener('mouseleave', () => { tip.style.display = 'none'; cross.setAttribute('visibility','hidden'); });
  el.innerHTML = ''; el.appendChild(svg);
}
const hr = h => (h%12||12) + (h<12?'am':'pm');
function draw(){
  const L = D.load, P = D.price, T = D.track;
  chart(document.getElementById('c-load'), L.hour || [], [
    {lo:L.q05, hi:L.q95, op:.14}, {lo:L.q10, hi:L.q90, op:.32},
    {y:L.ercot, color:'--series-2', dash:'5 3'}, {y:L.q50, color:'--series-1'}],
    {label:"Tomorrow's load forecast", fmt:v=>(v/1000).toFixed(0)+' GW', xfmt:hr,
     tip:i=>`<b>${hr(L.hour[i])}</b><br>Forecast ${Math.round(L.q50[i]).toLocaleString()} MW<br>80% range ${Math.round(L.q10[i]).toLocaleString()}–${Math.round(L.q90[i]).toLocaleString()}<br>ERCOT ${L.ercot[i]==null?'–':Math.round(L.ercot[i]).toLocaleString()} MW`});
  chart(document.getElementById('c-price'), P.hour || [], [
    {lo:P.q05, hi:P.q95, op:.14}, {lo:P.q10, hi:P.q90, op:.32}, {y:P.q50, color:'--series-1'}],
    {label:"Tomorrow's Houston price forecast", fmt:v=>(v<0?'−$':'$')+Math.abs(v).toFixed(0), xfmt:hr, zero:true,
     tip:i=>`<b>${hr(P.hour[i])}</b><br>Forecast $${P.q50[i].toFixed(2)}<br>80% range $${P.q10[i].toFixed(2)}–$${P.q90[i].toFixed(2)}<br>90% range $${P.q05[i].toFixed(2)}–$${P.q95[i].toFixed(2)}`});
  chart(document.getElementById('c-track'), T.date, [{y:T.ercot, color:'--series-2'}, {y:T.model, color:'--series-1'}],
    {label:'Daily load error, model vs ERCOT', fmt:v=>Math.abs(v).toFixed(1)+'%', xfmt:d=>d.slice(5), zero:true, h:200,
     empty:'The daily error chart appears once days are scored.',
     tip:i=>`<b>${T.date[i]}</b><br>Model ${T.model[i].toFixed(2)}%<br>ERCOT ${T.ercot[i].toFixed(2)}%`});
}
draw(); addEventListener('resize', draw);
</script></body></html>
"""
