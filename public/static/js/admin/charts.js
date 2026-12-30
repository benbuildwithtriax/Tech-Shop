// Charts, drawn as plain SVG and HTML. One series each, so one colour
// (--chart); values are also available in a table under every chart.
import { esc } from "../lib/ui.js";

const NS = "http://www.w3.org/2000/svg";
const el = (name, attrs = {}) => { const node = document.createElementNS(NS, name); for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v); return node; };
const tip = () => document.querySelector("[data-chart-tip]");

function niceMax(value) {
  if (value <= 0) return 1;
  const power = 10 ** Math.floor(Math.log10(value));
  for (const step of [1, 2, 2.5, 5, 10]) if (value <= step * power) return step * power;
  return 10 * power;
}
const DAY = new Intl.DateTimeFormat("en-NG", { day: "numeric", month: "short" });
const FULL = new Intl.DateTimeFormat("en-NG", { weekday: "short", day: "numeric", month: "short", year: "numeric" });
const asDate = (iso) => new Date(iso + "T00:00:00");

/** points: [{date: "YYYY-MM-DD", value}] */
export function lineChart(host, points, { format = String, axisFormat = format, label = "Value", integer = false } = {}) {
  host.classList.add("chart");
  const total = points.reduce((sum, p) => sum + p.value, 0);
  if (!points.length || total === 0) { host.innerHTML = `<div class="chart-empty">No ${esc(label.toLowerCase())} in this period.</div>`; return; }

  const W = Math.max(host.clientWidth || 640, 320), H = 260, pad = { top: 12, right: 12, bottom: 28, left: 54 };
  const iw = W - pad.left - pad.right, ih = H - pad.top - pad.bottom;
  let max = niceMax(Math.max(...points.map((p) => p.value)));
  if (integer) max = Math.max(4, Math.ceil(max / 4) * 4);
  const x = (i) => pad.left + (points.length === 1 ? iw / 2 : (i / (points.length - 1)) * iw);
  const y = (v) => pad.top + ih - (v / max) * ih;

  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `${label} per day. Total ${format(total)}. The data table below lists every value.` });
  for (let t = 0; t <= 4; t++) {
    const value = (max / 4) * t, gy = y(value);
    svg.append(el("line", { class: "grid-line", x1: pad.left, x2: W - pad.right, y1: gy, y2: gy }));
    const text = el("text", { class: "axis-text", x: pad.left - 8, y: gy + 4, "text-anchor": "end" }); text.textContent = axisFormat(value); svg.append(text);
  }
  const every = Math.max(1, Math.ceil(points.length / Math.max(2, Math.floor(iw / 84))));
  points.forEach((p, i) => {
    if (i % every !== 0 && i !== points.length - 1) return;
    if (i === points.length - 1 && i % every !== 0 && i % every < every / 2) return;   // avoid a label collision at the right edge
    const text = el("text", { class: "axis-text", x: x(i), y: H - 8, "text-anchor": i === 0 ? "start" : i === points.length - 1 ? "end" : "middle" });
    text.textContent = DAY.format(asDate(p.date)); svg.append(text);
  });
  const path = points.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join(" ");
  svg.append(el("path", { class: "area", d: `${path} L${x(points.length - 1).toFixed(1)},${pad.top + ih} L${x(0).toFixed(1)},${pad.top + ih} Z` }));
  svg.append(el("path", { class: "line", d: path }));

  const cross = el("line", { class: "crosshair", y1: pad.top, y2: pad.top + ih, visibility: "hidden" });
  const dot = el("circle", { class: "dot", r: 5, visibility: "hidden" });
  const hit = el("rect", { class: "hit", x: pad.left, y: pad.top, width: iw, height: ih, tabindex: 0, "aria-label": `${label}: use the left and right arrow keys to read each day` });
  svg.append(cross, dot, hit);

  let index = -1;
  const show = (i) => {
    index = Math.max(0, Math.min(points.length - 1, i));
    const p = points[index], box = svg.getBoundingClientRect(), scale = box.width / W;
    cross.setAttribute("x1", x(index)); cross.setAttribute("x2", x(index)); cross.setAttribute("visibility", "visible");
    dot.setAttribute("cx", x(index)); dot.setAttribute("cy", y(p.value)); dot.setAttribute("visibility", "visible");
    const t = tip(); t.hidden = false; t.replaceChildren();
    const strong = document.createElement("strong"); strong.textContent = format(p.value);
    const span = document.createElement("span"); span.textContent = `${label} · ${FULL.format(asDate(p.date))}`;
    t.append(strong, span);
    const left = box.left + x(index) * scale, top = box.top + y(p.value) * scale;
    const tw = t.offsetWidth;
    t.style.left = Math.max(8, Math.min(left - tw / 2, window.innerWidth - tw - 8)) + "px";
    t.style.top = Math.max(8, top - t.offsetHeight - 14) + "px";
  };
  const hide = () => { cross.setAttribute("visibility", "hidden"); dot.setAttribute("visibility", "hidden"); tip().hidden = true; index = -1; };
  hit.addEventListener("pointermove", (event) => {
    const box = svg.getBoundingClientRect();
    const px = ((event.clientX - box.left) / box.width) * W - pad.left;
    show(Math.round((px / iw) * (points.length - 1)));
  });
  hit.addEventListener("pointerleave", hide);
  hit.addEventListener("blur", hide);
  hit.addEventListener("focus", () => show(points.length - 1));
  hit.addEventListener("keydown", (event) => {
    if (event.key === "ArrowLeft") { event.preventDefault(); show(index - 1); }
    else if (event.key === "ArrowRight") { event.preventDefault(); show(index + 1); }
    else if (event.key === "Escape") hide();
  });

  host.replaceChildren(svg);
  const details = document.createElement("details"); details.className = "chart-table";
  details.innerHTML = `<summary>Show as a table</summary><div class="table-wrap"><table class="table"><thead><tr><th scope="col">Date</th><th scope="col" class="right">${esc(label)}</th></tr></thead><tbody>${
    points.map((p) => `<tr><td>${esc(FULL.format(asDate(p.date)))}</td><td class="right num">${esc(format(p.value))}</td></tr>`).join("")}</tbody></table></div>`;
  host.append(details);
}

/** rows: [{label, value, sub}] -> horizontal bars, each labelled with its value. */
export function barList(host, rows, { format = String, empty = "No data in this period." } = {}) {
  const max = Math.max(...rows.map((r) => r.value), 0);
  if (!rows.length || max <= 0) { host.innerHTML = `<div class="chart-empty">${esc(empty)}</div>`; return; }
  host.className = "bars";
  host.replaceChildren(...rows.map((r) => {
    const row = document.createElement("div"); row.className = "bar-row";
    const label = document.createElement("span"); label.className = "bar-label"; label.textContent = r.label; label.title = r.label;
    const track = document.createElement("span"); track.className = "bar-track";
    const fill = document.createElement("span"); fill.className = "bar-fill"; fill.style.width = "0%"; track.append(fill);
    const value = document.createElement("span"); value.className = "bar-value"; value.textContent = format(r.value);
    if (r.sub) { const sub = document.createElement("span"); sub.className = "bar-sub"; sub.textContent = " · " + r.sub; value.append(sub); }
    row.append(label, track, value);
    requestAnimationFrame(() => { fill.style.width = Math.max((r.value / max) * 100, 0.5) + "%"; });
    return row;
  }));
}
