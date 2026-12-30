import { api } from "../lib/api.js";
import { badge, ORDER_STATUS, PAYMENT_STATUS, shortId } from "../lib/orders.js";
import { $, esc, formatDateTime, icon, money, naira, safeUrl } from "../lib/ui.js";
import { compactNaira, failure, pageTop, query, table } from "./core.js";
import { barList, lineChart } from "./charts.js";

export function delta(change, { goodWhenUp = true, neutral = false } = {}) {
  if (change === null || change === undefined) return `<span class="delta flat">No earlier data</span>`;
  if (Math.abs(change) < 0.05) return `<span class="delta flat">No change</span>`;
  const up = change > 0, good = neutral ? null : up === goodWhenUp;
  return `<span class="delta ${good === null ? "flat" : good ? "up" : "down"}">${icon("arrow-up-right")}${up ? "+" : "−"}${Math.abs(change).toLocaleString("en-NG", { maximumFractionDigits: 1 })}%<span class="sr-only"> ${up ? "increase" : "decrease"}</span></span>`;
}
export const tile = (label, value, note = "", extra = "") => `<div class="tile ${extra}"><span class="tile-label">${esc(label)}</span><span class="tile-value">${value}</span>${note ? `<span class="tile-note">${note}</span>` : ""}</div>`;
export const nairaValue = (n) => `<span class="cur">₦</span>${Math.round(n).toLocaleString("en-NG")}`;

export default async function dashboard(root) {
  const days = [7, 30, 90].includes(Number(query.get("days"))) ? Number(query.get("days")) : 30;
  let d;
  try { d = await api.get(`/api/admin/dashboard?days=${days}`); } catch (error) { failure(root, error, () => dashboard(root)); return; }
  const c = d.current, ch = d.change, p = d.pipeline, vs = `vs previous ${days} days`;

  root.innerHTML = `${pageTop({ title: "Dashboard", text: `Paid orders, last ${days} days. Cancelled and unpaid orders are not counted as revenue.`,
      actions: `<div class="seg" role="group" aria-label="Period">${[7, 30, 90].map((n) => `<button type="button" data-days="${n}" aria-pressed="${n === days}">${n} days</button>`).join("")}</div>` })}
    <div class="tiles">
      ${tile("Revenue", nairaValue(c.revenue), `${delta(ch.revenue)} ${vs}`)}
      ${tile("Orders", c.orders.toLocaleString("en-NG"), `${delta(ch.orders)} ${vs}`)}
      ${tile("Average order value", nairaValue(c.average_order_value), `${delta(ch.average_order_value)} ${vs}`)}
      ${tile("Units sold", c.units_sold.toLocaleString("en-NG"), `${delta(ch.units_sold)} ${vs}`)}
      ${tile("New customers", c.new_customers.toLocaleString("en-NG"), `${delta(ch.new_customers)} · ${d.lifetime.customers} in total`)}
    </div>
    <div class="cols">
      <section class="panel"><div class="panel-head"><h2>Revenue per day</h2><a class="link small" href="/admin/analytics">Open analytics</a></div><div class="panel-body"><div data-chart></div></div></section>
      <section class="panel"><div class="panel-head"><h2>Needs attention</h2></div><div class="panel-body"><div class="tiles">
        <a class="tile" href="/admin/orders?status=pending&payment=paid"><span class="tile-label">Paid, to ship</span><span class="tile-value">${p.to_ship}</span></a>
        <a class="tile" href="/admin/orders?status=shipped"><span class="tile-label">In transit</span><span class="tile-value">${p.shipped}</span></a>
        <a class="tile" href="/admin/orders?payment=awaiting_payment"><span class="tile-label">Awaiting payment</span><span class="tile-value">${p.awaiting_payment}</span></a>
        <a class="tile ${p.refunds_failed ? "is-alert" : ""}" href="/admin/orders?status=cancelled"><span class="tile-label">Refunds to retry</span><span class="tile-value">${p.refunds_failed}</span></a>
        <a class="tile ${d.low_stock_count ? "" : ""}" href="/admin/inventory?state=low"><span class="tile-label">Low on stock</span><span class="tile-value">${d.low_stock_count}</span><span class="tile-note">${d.low_stock_threshold} or fewer left</span></a>
      </div></div></section>
    </div>
    <div class="cols">
      <section class="panel"><div class="panel-head"><h2>Recent orders</h2><a class="link small" href="/admin/orders">All orders</a></div><div class="panel-body flush">
        ${table([
          { label: "Order", cell: (o) => `<a class="row-link mono" href="/admin/orders/${esc(o.order_id)}">#${shortId(o.order_id)}</a>` },
          { label: "Customer", cell: (o) => esc(o.delivery?.recipient_name || o.buyer_email || "—") },
          { label: "Placed", cell: (o) => `<span class="nowrap">${formatDateTime(o.placed_at)}</span>`, cls: "nowrap" },
          { label: "Status", cell: (o) => (o.payment_status === "paid" ? badge(ORDER_STATUS, o.status) : badge(PAYMENT_STATUS, o.payment_status)) },
          { label: "Total", cell: (o) => money(o.total), cls: "right" },
        ], d.recent_orders, { empty: "No orders yet." })}</div></section>
      <div class="stack-lg">
        <section class="panel"><div class="panel-head"><h2>Top products</h2><span class="muted">by revenue</span></div><div class="panel-body"><div data-top></div></div></section>
        <section class="panel"><div class="panel-head"><h2>Low stock</h2><a class="link small" href="/admin/inventory?state=low">Manage</a></div><div class="panel-body">
          ${d.low_stock.length ? d.low_stock.slice(0, 6).map((i) => `<div class="env-row"><a class="cell-product" href="/admin/products/${esc(i.id)}"><img class="thumb" src="${safeUrl(i.image_url, "/static/img/placeholder.svg")}" alt="" width="44" height="44"><span><strong>${esc(i.name)}</strong><span>${esc(i.sku || "")}</span></span></a><span class="stock-pill ${i.stock ? "low" : "out"}">${i.stock} left</span></div>`).join("") : `<p class="muted small">Nothing is running low.</p>`}
        </div></section>
      </div>
    </div>`;

  const draw = () => lineChart($("[data-chart]", root), d.series.map((s) => ({ date: s.date, value: s.revenue })), { format: naira, axisFormat: compactNaira, label: "Revenue" });
  draw();
  barList($("[data-top]", root), d.top_products.slice(0, 6).map((t) => ({ label: t.name, value: t.revenue, sub: `${t.units} sold` })), { format: compactNaira, empty: "No sales in this period." });
  let timer; const onResize = () => { clearTimeout(timer); timer = setTimeout(() => { if ($("[data-chart]", root)) draw(); else window.removeEventListener("resize", onResize); }, 150); };
  window.addEventListener("resize", onResize);
  root.querySelectorAll("[data-days]").forEach((btn) => btn.addEventListener("click", () => { query.set({ days: btn.dataset.days === "30" ? "" : btn.dataset.days }); window.removeEventListener("resize", onResize); dashboard(root); }));
}
