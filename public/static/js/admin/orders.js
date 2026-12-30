import { api } from "../lib/api.js";
import { badge, ORDER_STATUS, PAYMENT_STATUS, REFUND_STATUS, shortId } from "../lib/orders.js";
import { $, confirmDialog, debounce, esc, formatDateTime, icon, money, toast } from "../lib/ui.js";
import { failure, formDialog, pageTop, pager, query, reportError, table, write } from "./core.js";

const statusCell = (o) => (o.payment_status === "paid" ? badge(ORDER_STATUS, o.status) : badge(PAYMENT_STATUS, o.payment_status)) + (o.refund_status ? ` <span class="badge ${o.refund_status === "failed" ? "badge-danger" : ""}">${esc(REFUND_STATUS[o.refund_status] || o.refund_status)}</span>` : "");

async function list(root) {
  const sel = (id, label, options, current) => `<label class="sr-only" for="${id}">${label}</label><select class="select" id="${id}">${options.map(([v, l]) => `<option value="${v}" ${current === v ? "selected" : ""}>${l}</option>`).join("")}</select>`;
  root.innerHTML = `${pageTop({ title: "Orders", text: "Newest first. Open an order to ship, deliver, cancel or refund it." })}
    <div class="filters-bar">
      <div class="search-field">${icon("search")}<label class="sr-only" for="q">Search orders</label><input class="input" id="q" type="search" placeholder="Order number, name or email" value="${esc(query.get("q"))}"></div>
      ${sel("status", "Fulfilment", [["", "Any fulfilment"], ["pending", "Processing"], ["shipped", "Shipped"], ["fulfilled", "Delivered"], ["cancelled", "Cancelled"]], query.get("status"))}
      ${sel("payment", "Payment", [["", "Any payment"], ["paid", "Paid"], ["awaiting_payment", "Awaiting payment"], ["expired", "Expired unpaid"]], query.get("payment"))}
    </div>
    <section class="panel"><div class="panel-body flush" data-list><div class="skeleton sk-block"></div></div></section>`;
  const host = $("[data-list]", root);
  async function load() {
    let d;
    try { d = await api.get("/api/admin/orders?per_page=20&" + query.string()); } catch (error) { failure(host, error, load); return; }
    host.innerHTML = table([
      { label: "Order", cell: (o) => `<a class="row-link mono" href="/admin/orders/${esc(o.order_id)}">#${shortId(o.order_id)}</a>` },
      { label: "Placed", cell: (o) => formatDateTime(o.placed_at), cls: "nowrap" },
      { label: "Customer", cell: (o) => `${esc(o.delivery?.recipient_name || "—")}<br><span class="small muted">${esc(o.buyer_email || "")}</span>` },
      { label: "Items", cell: (o) => `<span class="num">${o.lines.reduce((n, l) => n + l.quantity, 0)}</span>`, cls: "right" },
      { label: "Status", cell: statusCell },
      { label: "Total", cell: (o) => money(o.total), cls: "right" },
    ], d.orders, { empty: "No orders match these filters." }) + pager(d);
  }
  const change = (key, value) => { query.set({ [key]: value }); load(); };
  $("#q", root).addEventListener("input", debounce((e) => change("q", e.target.value.trim()), 250));
  $("#status", root).addEventListener("change", (e) => change("status", e.target.value));
  $("#payment", root).addEventListener("change", (e) => change("payment", e.target.value));
  host.addEventListener("click", (e) => { const b = e.target.closest("[data-goto]"); if (b) { query.set({ page: b.dataset.goto }); load(); window.scrollTo({ top: 0 }); } });
  load();
}

async function detail(root, id) {
  let o;
  try { o = await api.get(`/api/admin/orders/${encodeURIComponent(id)}`); } catch (error) { failure(root, error, () => detail(root, id)); return; }
  const d = o.delivery || {}, w = write(), paid = o.payment_status === "paid", demo = o.payment_provider === "demo";
  const actions = [];
  if (paid && o.status === "pending") actions.push(`<button class="btn btn-sm" type="button" data-ship ${w}>${icon("truck", "icon-sm")}Mark as shipped</button>`);
  if (paid && o.status === "shipped") actions.push(`<button class="btn btn-sm" type="button" data-deliver ${w}>${icon("check", "icon-sm")}Mark as delivered</button>`);
  if (o.status === "pending" && (paid || o.payment_status === "awaiting_payment")) actions.push(`<button class="btn btn-danger btn-sm" type="button" data-cancel-order ${w}>Cancel order${paid ? " and refund" : ""}</button>`);
  if (o.refund_status === "failed") actions.push(`<button class="btn btn-sm" type="button" data-refund ${w}>Retry refund</button>`);

  root.innerHTML = `${pageTop({ title: `Order #${shortId(o.order_id)}`, back: ["Orders", "/admin/orders"], text: `Placed ${formatDateTime(o.placed_at)}`, actions: actions.join("") })}
    <div class="row row-wrap">${badge(PAYMENT_STATUS, o.payment_status)}${paid ? badge(ORDER_STATUS, o.status) : ""}${o.refund_status ? `<span class="badge ${o.refund_status === "failed" ? "badge-danger" : ""}">${esc(REFUND_STATUS[o.refund_status] || o.refund_status)}</span>` : ""}${demo ? '<span class="badge badge-new">Simulated payment</span>' : ""}</div>
    ${o.refund_status === "failed" ? `<div class="notice notice-danger">${icon("alert")}<span>The automatic refund for this cancelled order didn't go through. Retry it here, or refund it from your payment provider's dashboard.</span></div>` : ""}
    <div class="editor">
      <div class="stack-lg">
        <section class="panel"><div class="panel-head"><h2>Items</h2></div><div class="panel-body flush">${table([
          { label: "Product", cell: (l) => `<a class="row-link" href="/admin/products/${esc(l.item_id)}">${esc(l.item_name)}</a>${l.variant_name ? `<br><span class="small muted">${esc(l.variant_name)}</span>` : ""}` },
          { label: "Unit price", cell: (l) => money(l.unit_price), cls: "right" },
          { label: "Qty", cell: (l) => `<span class="num">${l.quantity}</span>`, cls: "right" },
          { label: "Total", cell: (l) => money(l.line_total), cls: "right" }], o.lines)}</div>
          <div class="panel-body"><dl class="dl"><dt>Subtotal</dt><dd>${money(o.subtotal)}</dd>${o.discount ? `<dt>Promo ${esc(o.coupon_code || "")}</dt><dd>−${money(o.discount)}</dd>` : ""}<dt>${o.shipping_method === "express" ? "Express" : "Standard"} delivery</dt><dd>${o.shipping ? money(o.shipping) : "Free"}</dd><dt class="total">Total</dt><dd class="total">${money(o.total)}</dd></dl></div></section>
        <section class="panel"><div class="panel-head"><h2>Timeline</h2></div><div class="panel-body"><dl class="kv">
          <dt>Placed</dt><dd>${formatDateTime(o.placed_at)}</dd>
          <dt>Paid</dt><dd>${o.paid_at ? formatDateTime(o.paid_at) : "Not paid"}</dd>
          <dt>Shipped</dt><dd>${o.shipped_at ? formatDateTime(o.shipped_at) : "—"}</dd>
          <dt>Delivered</dt><dd>${o.delivered_at ? formatDateTime(o.delivered_at) : "—"}</dd></dl></div></section>
      </div>
      <div class="stack-lg">
        <section class="panel"><div class="panel-head"><h2>Customer</h2>${o.buyer_id ? `<a class="link small" href="/admin/customers/${esc(o.buyer_id)}">Profile</a>` : ""}</div><div class="panel-body"><address class="not-italic">${[d.recipient_name, o.buyer_email, d.phone].filter(Boolean).map(esc).join("<br>")}</address></div></section>
        <section class="panel"><div class="panel-head"><h2>Delivery</h2></div><div class="panel-body stack"><address class="not-italic">${[d.address_line1, d.address_line2, [d.city, d.state].filter(Boolean).join(", ")].filter(Boolean).map(esc).join("<br>")}</address>${d.notes ? `<p class="small muted">Notes: ${esc(d.notes)}</p>` : ""}
          <dl class="kv"><dt>Method</dt><dd>${o.shipping_method === "express" ? "Express" : "Standard"}</dd><dt>Carrier</dt><dd>${esc(o.carrier || "—")}</dd><dt>Tracking</dt><dd class="mono">${esc(o.tracking_number || "—")}</dd></dl></div></section>
        <section class="panel"><div class="panel-head"><h2>Payment</h2></div><div class="panel-body"><dl class="kv"><dt>Provider</dt><dd>${demo ? "Simulated (demo)" : esc(o.payment_provider || "—")}</dd><dt>Channel</dt><dd>${esc(o.payment_channel || "—")}</dd><dt>Amount</dt><dd>${money(o.total)}</dd></dl></div></section>
      </div>
    </div>`;

  const setStatus = async (body, done) => { const r = await api.patch(`/api/admin/orders/${encodeURIComponent(id)}/status`, body); toast(r.message || done); detail(root, id); };
  root.onclick = async (event) => {
    const t = event.target;
    try {
      if (t.closest("[data-ship]")) {
        await formDialog({ title: "Mark as shipped", submitLabel: "Mark as shipped", intro: "The customer is emailed and sees the tracking details on their order page.",
          fields: [{ name: "carrier", label: "Carrier", attrs: 'maxlength="60" placeholder="e.g. GIG Logistics"' }, { name: "tracking_number", label: "Tracking number", attrs: 'maxlength="80"' }],
          onSubmit: (data) => setStatus({ status: "shipped", carrier: data.carrier || null, tracking_number: data.tracking_number || null }, "Order marked as shipped.") });
      } else if (t.closest("[data-deliver]")) {
        if (await confirmDialog({ title: "Mark this order as delivered?", confirmLabel: "Mark as delivered" })) await setStatus({ status: "fulfilled" }, "Order marked as delivered.");
      } else if (t.closest("[data-cancel-order]")) {
        if (await confirmDialog({ title: "Cancel this order?", body: paid ? `The items go back into stock and ${demo ? "the simulated payment is marked refunded" : "a full refund is sent to the customer"}. This can't be undone.` : "The reserved items go back into stock. This can't be undone.", confirmLabel: "Cancel order", cancelLabel: "Keep order", danger: true })) await setStatus({ status: "cancelled" }, "Order cancelled.");
      } else if (t.closest("[data-refund]")) {
        const r = await api.post(`/api/admin/orders/${encodeURIComponent(id)}/refund`); toast(r.message); detail(root, id);
      }
    } catch (error) { reportError(error); detail(root, id); }
  };
}

export default function orders(root, { record }) { return record ? detail(root, record) : list(root); }
