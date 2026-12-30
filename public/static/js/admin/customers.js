import { api } from "../lib/api.js";
import { badge, ORDER_STATUS, PAYMENT_STATUS, shortId } from "../lib/orders.js";
import { $, debounce, esc, formatDate, formatDateTime, icon, money } from "../lib/ui.js";
import { ctx, failure, pageTop, pager, query, table } from "./core.js";
import { nairaValue, tile } from "./dashboard.js";

async function list(root) {
  root.innerHTML = `${pageTop({ title: "Customers", text: ctx.readOnly ? "Names, emails and addresses are masked for the demo viewer." : "Everyone with an account, with what they've ordered and spent." })}
    <div class="filters-bar">
      <div class="search-field">${icon("search")}<label class="sr-only" for="q">Search customers</label><input class="input" id="q" type="search" placeholder="Name or email" value="${esc(query.get("q"))}" ${ctx.readOnly ? 'disabled title="Search is off for the demo viewer, so masked details can\'t be guessed"' : ""}></div>
      <label class="sr-only" for="sort">Sort</label><select class="select" id="sort">${[["recent", "Newest first"], ["spend", "Highest spend"], ["orders", "Most orders"]].map(([v, l]) => `<option value="${v}" ${query.get("sort", "recent") === v ? "selected" : ""}>${l}</option>`).join("")}</select>
    </div>
    <section class="panel"><div class="panel-body flush" data-list><div class="skeleton sk-block"></div></div></section>`;
  const host = $("[data-list]", root);
  async function load() {
    let d;
    try { d = await api.get("/api/admin/customers?per_page=20&" + query.string()); } catch (error) { failure(host, error, load); return; }
    host.innerHTML = table([
      { label: "Customer", cell: (c) => `<a class="row-link" href="/admin/customers/${c.id}">${esc(c.name)}</a><br><span class="small muted">${esc(c.email)}</span>` },
      { label: "Joined", cell: (c) => formatDate(c.joined_at), cls: "nowrap" },
      { label: "Email", cell: (c) => (c.email_verified ? '<span class="badge badge-ok">Confirmed</span>' : '<span class="badge">Unconfirmed</span>') },
      { label: "Orders", cell: (c) => `<span class="num">${c.orders}</span>`, cls: "right" },
      { label: "Spent", cell: (c) => money(c.total_spent), cls: "right" },
      { label: "Last order", cell: (c) => (c.last_order_at ? formatDate(c.last_order_at) : "—"), cls: "nowrap" },
    ], d.customers, { empty: "No customers match." }) + pager(d);
  }
  const change = (key, value) => { query.set({ [key]: value }); load(); };
  $("#q", root).addEventListener("input", debounce((e) => change("q", e.target.value.trim()), 250));
  $("#sort", root).addEventListener("change", (e) => change("sort", e.target.value === "recent" ? "" : e.target.value));
  host.addEventListener("click", (e) => { const b = e.target.closest("[data-goto]"); if (b) { query.set({ page: b.dataset.goto }); load(); } });
  load();
}

async function detail(root, id) {
  let c;
  try { c = await api.get(`/api/admin/customers/${id}`); } catch (error) { failure(root, error, () => detail(root, id)); return; }
  const d = c.last_delivery;
  root.innerHTML = `${pageTop({ title: c.name, back: ["Customers", "/admin/customers"], text: `${c.email} · joined ${formatDate(c.joined_at)}` })}
    <div class="tiles">
      ${tile("Total spent", nairaValue(c.total_spent))}${tile("Paid orders", String(c.orders))}
      ${tile("Average order", nairaValue(c.orders ? c.total_spent / c.orders : 0))}${tile("Reviews written", String(c.review_count))}${tile("Wishlist items", String(c.wishlist_count))}
    </div>
    <div class="editor">
      <section class="panel"><div class="panel-head"><h2>Orders</h2></div><div class="panel-body flush">${table([
        { label: "Order", cell: (o) => `<a class="row-link mono" href="/admin/orders/${esc(o.order_id)}">#${shortId(o.order_id)}</a>` },
        { label: "Placed", cell: (o) => formatDateTime(o.placed_at), cls: "nowrap" },
        { label: "Status", cell: (o) => (o.payment_status === "paid" ? badge(ORDER_STATUS, o.status) : badge(PAYMENT_STATUS, o.payment_status)) },
        { label: "Total", cell: (o) => money(o.total), cls: "right" }], c.order_history, { empty: "This customer hasn't ordered yet." })}</div></section>
      <div class="stack-lg">
        <section class="panel"><div class="panel-head"><h2>Account</h2></div><div class="panel-body"><dl class="kv"><dt>Email</dt><dd>${esc(c.email)}</dd><dt>Email status</dt><dd>${c.email_verified ? "Confirmed" : "Not confirmed"}</dd><dt>Last order</dt><dd>${c.last_order_at ? formatDate(c.last_order_at) : "—"}</dd></dl></div></section>
        <section class="panel"><div class="panel-head"><h2>Last delivery address</h2></div><div class="panel-body">${d ? `<address class="not-italic">${[d.recipient_name, d.address_line1, d.address_line2, [d.city, d.state].filter(Boolean).join(", "), d.phone].filter(Boolean).map(esc).join("<br>")}</address>` : `<p class="muted small">No deliveries yet.</p>`}</div></section>
      </div>
    </div>`;
}
export default function customers(root, { record }) { return record ? detail(root, record) : list(root); }
