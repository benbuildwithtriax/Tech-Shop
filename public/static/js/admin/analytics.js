import { api } from "../lib/api.js";
import { $, esc, money, naira, safeUrl } from "../lib/ui.js";
import { compactNaira, downloadCsv, failure, pageTop, query, table } from "./core.js";
import { barList, lineChart } from "./charts.js";
import { delta, nairaValue, tile } from "./dashboard.js";

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const daysAgo = (n) => { const d = new Date(); d.setDate(d.getDate() - n); return iso(d); };

export default async function analytics(root) {
  const from = query.get("from") || daysAgo(29), to = query.get("to") || iso(new Date());
  let d;
  try { d = await api.get(`/api/admin/analytics?from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}`); } catch (error) { failure(root, error, () => analytics(root)); return; }
  const c = d.current, ch = d.change, prev = d.previous, n = d.range.days, vs = `vs the ${n} days before`;
  const preset = (label, days) => `<button type="button" data-preset="${days}" aria-pressed="${d.range.from === daysAgo(days - 1) && d.range.to === iso(new Date())}">${label}</button>`;

  root.innerHTML = `${pageTop({ title: "Analytics", text: `${d.range.from} to ${d.range.to} (${n} day${n === 1 ? "" : "s"}), compared with the same length of time before it.`,
      actions: `<button class="btn btn-outline btn-sm" type="button" data-export>Export CSV</button>` })}
    <form class="filters-bar" data-range>
      <div class="seg" role="group" aria-label="Quick ranges">${preset("7 days", 7)}${preset("30 days", 30)}${preset("90 days", 90)}${preset("12 months", 365)}</div>
      <label class="sr-only" for="from">From</label><input class="input" type="date" id="from" name="from" value="${esc(d.range.from)}" max="${iso(new Date())}">
      <span class="muted small">to</span>
      <label class="sr-only" for="to">To</label><input class="input" type="date" id="to" name="to" value="${esc(d.range.to)}" max="${iso(new Date())}">
      <button class="btn btn-sm" type="submit">Apply</button>
    </form>
    <div class="tiles">
      ${tile("Revenue", nairaValue(c.revenue), `${delta(ch.revenue)} ${vs} (${naira(prev.revenue)})`)}
      ${tile("Orders", c.orders.toLocaleString("en-NG"), `${delta(ch.orders)} ${vs} (${prev.orders})`)}
      ${tile("Average order value", nairaValue(c.average_order_value), `${delta(ch.average_order_value)} (${naira(prev.average_order_value)})`)}
      ${tile("Units sold", c.units_sold.toLocaleString("en-NG"), `${delta(ch.units_sold)} (${prev.units_sold})`)}
      ${tile("New customers", c.new_customers.toLocaleString("en-NG"), `${delta(ch.new_customers)} (${prev.new_customers})`)}
      ${tile("Promo discounts given", nairaValue(c.discounts_given), `${delta(ch.discounts_given, { neutral: true })} (${naira(prev.discounts_given)})`)}
      ${tile("Delivery fees collected", nairaValue(c.shipping_collected), `${delta(ch.shipping_collected, { neutral: true })} (${naira(prev.shipping_collected)})`)}
    </div>
    <div class="cols cols-even">
      <section class="panel"><div class="panel-head"><h2>Revenue per day</h2></div><div class="panel-body"><div data-revenue></div></div></section>
      <section class="panel"><div class="panel-head"><h2>Orders per day</h2></div><div class="panel-body"><div data-orders></div></div></section>
    </div>
    <div class="cols cols-even">
      <section class="panel"><div class="panel-head"><h2>Revenue by category</h2></div><div class="panel-body"><div data-category></div></div></section>
      <section class="panel"><div class="panel-head"><h2>Revenue by delivery state</h2></div><div class="panel-body"><div data-state></div></div></section>
    </div>
    <section class="panel"><div class="panel-head"><h2>Top products</h2><span class="muted">by revenue in this period</span></div><div class="panel-body flush">
      ${table([
        { label: "Product", cell: (t) => `<a class="cell-product" href="/admin/products/${esc(t.item_id)}"><img class="thumb" src="${safeUrl(t.image_url, "/static/img/placeholder.svg")}" alt="" width="44" height="44"><span><strong>${esc(t.name)}</strong></span></a>` },
        { label: "Units sold", cell: (t) => `<span class="num">${t.units}</span>`, cls: "right" },
        { label: "Revenue", cell: (t) => money(t.revenue), cls: "right" },
        { label: "In stock now", cell: (t) => `<span class="num">${t.stock}</span>`, cls: "right" },
      ], d.top_products, { empty: "No sales in this period." })}</div></section>`;

  const draw = () => {
    lineChart($("[data-revenue]", root), d.series.map((s) => ({ date: s.date, value: s.revenue })), { format: naira, axisFormat: compactNaira, label: "Revenue" });
    lineChart($("[data-orders]", root), d.series.map((s) => ({ date: s.date, value: s.orders })), { format: (v) => `${Math.round(v)} order${Math.round(v) === 1 ? "" : "s"}`, axisFormat: (v) => String(Math.round(v)), label: "Orders", integer: true });
  };
  draw();
  barList($("[data-category]", root), d.by_category.map((r) => ({ label: r.category, value: r.revenue, sub: `${r.units} units` })), { format: compactNaira });
  barList($("[data-state]", root), d.by_state.slice(0, 10).map((r) => ({ label: r.state, value: r.revenue, sub: `${r.orders} order${r.orders === 1 ? "" : "s"}` })), { format: compactNaira });
  let timer; const onResize = () => { clearTimeout(timer); timer = setTimeout(() => { if ($("[data-revenue]", root)) draw(); else window.removeEventListener("resize", onResize); }, 150); };
  window.addEventListener("resize", onResize);
  const go = (a, b) => { query.set({ from: a, to: b }); window.removeEventListener("resize", onResize); analytics(root); };

  $("[data-range]", root).addEventListener("submit", (event) => { event.preventDefault(); const f = event.target; if (f.elements.from.value && f.elements.to.value) go(f.elements.from.value, f.elements.to.value); });
  root.querySelectorAll("[data-preset]").forEach((btn) => btn.addEventListener("click", () => go(daysAgo(Number(btn.dataset.preset) - 1), iso(new Date()))));
  $("[data-export]", root).addEventListener("click", () => downloadCsv(`tech-shop-sales-${d.range.from}-to-${d.range.to}.csv`, ["Date", "Revenue (NGN)", "Orders"], d.series.map((s) => [s.date, s.revenue, s.orders])));
}
