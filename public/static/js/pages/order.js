import { api, ApiError } from "../lib/api.js";
import { badge, ORDER_STATUS, PAYMENT_STATUS, REFUND_STATUS, shortId } from "../lib/orders.js";
import { requireUser } from "../lib/session.js";
import { $, emptyState, errorState, esc, formatDate, formatDateTime, icon, money, safeUrl, setLoading, toast } from "../lib/ui.js";

const view = $("[data-view]");
const orderId = view.dataset.orderId;

function tracker(o) {
  if (o.payment_status !== "paid") return "";
  if (o.status === "cancelled") return `<div class="notice notice-danger">${icon("info")}<span>This order was cancelled.${o.refund_status ? ` ${esc(REFUND_STATUS[o.refund_status] || "")}${o.refund_amount ? ` (${money(o.refund_amount)})` : ""}.` : ""}</span></div>`;
  const reached = { pending: 1, shipped: 2, fulfilled: 3 }[o.status] || 1;
  const steps = [["Processing", o.paid_at], ["Shipped", o.shipped_at], ["Delivered", o.delivered_at]];
  return `<ol class="track" aria-label="Order progress">${steps.map(([label, when], i) => `<li class="track-step ${i + 1 < reached || o.status === "fulfilled" ? "is-done" : i + 1 === reached ? "is-done is-current" : ""}" ${i + 1 === reached ? 'aria-current="step"' : ""}><span>${label}<small>${when && i + 1 <= reached ? formatDate(when) : i + 1 > reached ? "Not yet" : ""}</small></span></li>`).join("")}</ol>`;
}

function render(o) {
  const d = o.delivery || {};
  const demo = o.payment_provider === "demo";
  view.innerHTML = `
    <div class="panel"><div class="panel-head"><h2>Order <span class="mono">#${shortId(o.order_id)}</span></h2><div class="row">${badge(PAYMENT_STATUS, o.payment_status)}${o.payment_status === "paid" ? badge(ORDER_STATUS, o.status) : ""}</div></div>
      <div class="panel-body stack">
        <p class="muted small">Placed ${formatDateTime(o.placed_at)}${o.paid_at ? ` · Paid ${formatDateTime(o.paid_at)}${demo ? " (simulated payment)" : o.payment_channel ? ` by ${esc(o.payment_channel)}` : ""}` : ""}</p>
        ${tracker(o)}
        ${o.payment_status === "awaiting_payment" ? `<div class="notice notice-warn">${icon("info")}<span>This order is reserved until ${formatDateTime(o.expires_at)} and hasn't been paid yet. <button class="link" type="button" data-pay>${demo ? "Simulate payment now" : "Pay now"}</button></span></div>` : ""}
        ${o.payment_status === "expired" ? `<div class="notice">${icon("info")}<span>This order wasn't paid in time, so its items were released. Nothing was charged.</span></div>` : ""}
        ${o.status === "shipped" || o.status === "fulfilled" ? `<dl class="dl"><dt>Carrier</dt><dd>${esc(o.carrier || "—")}</dd><dt>Tracking number</dt><dd class="mono">${esc(o.tracking_number || "—")}</dd></dl>` : ""}
        ${o.payment_status === "paid" && o.status === "pending" ? `<p class="small muted">Estimated delivery: ${esc(o.delivery_estimate)} after dispatch.</p>` : ""}
      </div></div>
    <div class="panel"><div class="panel-head"><h2>Items</h2></div><div class="panel-body">
      ${o.lines.map((l) => `<div class="line"><a href="${safeUrl(l.item_url)}" tabindex="-1" aria-hidden="true"><img class="thumb thumb-lg" src="${safeUrl(l.image_url, "/static/img/placeholder.svg")}" alt="" width="72" height="72"></a>
        <div><a class="line-name" href="${safeUrl(l.item_url)}">${esc(l.item_name)}</a><p class="line-meta">${l.variant_name ? esc(l.variant_name) + " · " : ""}Qty ${esc(l.quantity)} · ${money(l.price_at_purchase)} each</p>
        ${o.payment_status === "paid" && o.status === "fulfilled" ? `<p class="line-meta"><a class="link" href="${safeUrl(l.item_url)}#reviews">Write a review</a></p>` : ""}</div>
        <div class="line-total">${money(l.line_total)}</div></div>`).join("")}
      <hr class="rule"><dl class="dl mt"><dt>Subtotal</dt><dd>${money(o.subtotal)}</dd>
        ${o.discount ? `<dt>Promo ${esc(o.coupon_code || "")}</dt><dd class="price-sale">−${money(o.discount)}</dd>` : ""}
        <dt>${o.shipping_method === "express" ? "Express" : "Standard"} delivery</dt><dd>${o.shipping ? money(o.shipping) : "Free"}</dd>
        <dt class="total">Total</dt><dd class="total">${money(o.amount)}</dd></dl></div></div>
    <div class="panel"><div class="panel-head"><h2>Delivery address</h2></div><div class="panel-body"><address class="not-italic">${[d.recipient_name, d.address_line1, d.address_line2, [d.city, d.state].filter(Boolean).join(", "), d.phone].filter(Boolean).map(esc).join("<br>")}</address>${d.notes ? `<p class="small muted mt">Notes: ${esc(d.notes)}</p>` : ""}</div></div>
    <p class="small muted mt">Need help with this order? <a class="link" href="/help">Delivery, returns and contact details</a></p>`;
}

async function load() {
  try { render(await api.get(`/api/purchases/order/${encodeURIComponent(orderId)}`)); }
  catch (error) {
    view.innerHTML = error instanceof ApiError && error.status === 404
      ? emptyState({ mark: "receipt", title: "Order not found", text: "This order doesn't exist or belongs to a different account.", actionHref: "/account/orders", actionLabel: "Your orders" })
      : errorState(error.message);
  }
}
view.addEventListener("click", async (event) => {
  if (event.target.closest("[data-retry]")) { load(); return; }
  const pay = event.target.closest("[data-pay]");
  if (!pay) return;
  setLoading(pay, true);
  try { const r = await api.post(`/api/payments/orders/${encodeURIComponent(orderId)}/pay`); location.assign(r.authorization_url); }
  catch (error) { setLoading(pay, false); toast(error.message, { type: "error" }); load(); }
});
(async () => { await requireUser(); load(); })();
