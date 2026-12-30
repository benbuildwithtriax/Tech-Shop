import { api } from "../lib/api.js";
import { orderBadge, REFUND_STATUS, shortId } from "../lib/orders.js";
import { requireUser } from "../lib/session.js";
import { $, emptyState, errorState, esc, formatDate, money, plural, safeUrl } from "../lib/ui.js";

const view = $("[data-view]");

async function load() {
  let lines;
  try { lines = await api.get("/api/purchases/history"); }
  catch (error) { view.innerHTML = errorState(error.message); return; }
  if (!lines.length) {
    view.innerHTML = emptyState({ mark: "receipt", title: "No orders yet", text: "When you place an order it will appear here with its status and tracking.", actionHref: "/shop", actionLabel: "Start shopping" });
    return;
  }
  // The history is one row per product line; group rows into orders (newest first, as returned).
  const orders = new Map();
  lines.forEach((l) => { if (!orders.has(l.order_id)) orders.set(l.order_id, []); orders.get(l.order_id).push(l); });
  view.innerHTML = [...orders.entries()].map(([id, rows]) => {
    const first = rows[0];
    const units = rows.reduce((n, r) => n + r.quantity, 0);
    return `<a class="order-card" href="/account/orders/${encodeURIComponent(id)}" aria-label="Order ${shortId(id)}, placed ${formatDate(first.purchased_at)}">
      <div class="order-card-head"><div><strong class="mono">#${shortId(id)}</strong> <span class="muted small">· ${formatDate(first.purchased_at)}</span></div>
        <div class="row">${first.refund_status ? `<span class="badge">${esc(REFUND_STATUS[first.refund_status] || first.refund_status)}</span>` : ""}${orderBadge(first)}</div></div>
      <div class="row between row-wrap"><div class="order-thumbs">${rows.slice(0, 5).map((r) => `<img class="thumb" src="${safeUrl(r.image_url, "/static/img/placeholder.svg")}" alt="${esc(r.item_name)}" width="44" height="44" loading="lazy">`).join("")}${rows.length > 5 ? `<span class="more">+${rows.length - 5}</span>` : ""}</div>
        <div class="line-total"><span>${money(first.order_total)}</span><span class="small muted">${plural(units, "item")}</span></div></div></a>`;
  }).join("");
}
view.addEventListener("click", (event) => { if (event.target.closest("[data-retry]")) load(); });
(async () => { await requireUser(); load(); })();
