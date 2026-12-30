import { api } from "../lib/api.js";
import { shortId } from "../lib/orders.js";
import { $, debounce, esc, formatDateTime, icon, safeUrl, toast } from "../lib/ui.js";
import { failure, formDialog, pageTop, pager, query, table, write } from "./core.js";
import { nairaValue, tile } from "./dashboard.js";

const REASONS = { sale: "Sale", release: "Order cancelled or expired", restock: "Restock", adjustment: "Adjustment", correction: "Correction", damaged: "Damaged or lost", initial: "Opening stock" };

export default async function inventory(root) {
  const tab = query.get("view") === "history" ? "history" : "levels";
  root.innerHTML = `${pageTop({ title: "Inventory", text: "Stock levels and every change to them. Sales, cancellations and manual adjustments are all recorded." })}
    <div data-summary class="tiles"></div>
    <div class="tabs" role="tablist"><a class="tab ${tab === "levels" ? "is-active" : ""}" href="/admin/inventory" role="tab" aria-selected="${tab === "levels"}">Stock levels</a><a class="tab ${tab === "history" ? "is-active" : ""}" href="/admin/inventory?view=history" role="tab" aria-selected="${tab === "history"}">Stock history</a></div>
    ${tab === "levels" ? `<div class="filters-bar">
      <div class="search-field">${icon("search")}<label class="sr-only" for="q">Search inventory</label><input class="input" id="q" type="search" placeholder="Search by name or SKU" value="${esc(query.get("q"))}"></div>
      <div class="seg" role="group" aria-label="Stock filter">${[["", "All"], ["low", "Low"], ["out", "Out of stock"]].map(([v, l]) => `<button type="button" data-state="${v}" aria-pressed="${query.get("state") === v}">${l}</button>`).join("")}</div></div>` : ""}
    <section class="panel"><div class="panel-body flush" data-list><div class="skeleton sk-block"></div></div></section>`;
  const host = $("[data-list]", root), w = write();
  let items = [];

  async function loadLevels() {
    let d;
    try { d = await api.get("/api/admin/inventory?per_page=20&" + query.string()); } catch (error) { failure(host, error, loadLevels); return; }
    items = d.items;
    const s = d.summary;
    $("[data-summary]", root).innerHTML = tile("Products", String(s.products)) + tile("Units in stock", s.units.toLocaleString("en-NG")) + tile("Stock value at retail", nairaValue(s.stock_value)) + tile("Low stock", String(s.low), `${d.low_stock_threshold} or fewer left`) + tile("Out of stock", String(s.out), "", s.out ? "is-alert" : "");
    host.innerHTML = table([
      { label: "Product", cell: (i) => `<a class="cell-product" href="/admin/products/${i.id}"><img class="thumb" src="${safeUrl(i.image_url, "/static/img/placeholder.svg")}" alt="" width="44" height="44" loading="lazy"><span><strong>${esc(i.name)}</strong><span>${esc(i.sku || "No SKU")}</span></span></a>` },
      { label: "Options", cell: (i) => (i.variants.length ? i.variants.map((v) => `<span class="nowrap">${esc(v.name)}: <span class="stock-pill ${v.stock <= 0 ? "out" : v.stock <= d.low_stock_threshold ? "low" : ""}">${v.stock}</span></span>`).join("<br>") : '<span class="muted">—</span>') },
      { label: "In stock", cell: (i) => `<span class="stock-pill ${i.state === "ok" ? "" : i.state}">${i.stock}</span>`, cls: "right" },
      { label: "Status", cell: (i) => (i.state === "out" ? '<span class="badge badge-danger">Out of stock</span>' : i.state === "low" ? '<span class="badge badge-warn">Low</span>' : '<span class="badge badge-ok">OK</span>') },
      { label: "", cell: (i) => `<div class="actions"><button class="btn btn-outline btn-sm" type="button" data-adjust="${i.id}" ${w}>Adjust</button><a class="btn btn-ghost btn-sm" href="/admin/inventory?view=history&item_id=${i.id}">History</a></div>`, cls: "right" },
    ], d.items, { empty: "No products match." }) + pager(d);
  }

  async function loadHistory() {
    let d;
    try { d = await api.get("/api/admin/inventory/movements?per_page=30&" + query.string()); } catch (error) { failure(host, error, loadHistory); return; }
    $("[data-summary]", root).hidden = true;
    host.innerHTML = (query.get("item_id") ? `<div class="pager"><span>Showing one product's history.</span><a class="link" href="/admin/inventory?view=history">Show all products</a></div>` : "") + table([
      { label: "When", cell: (m) => formatDateTime(m.created_at), cls: "nowrap" },
      { label: "Product", cell: (m) => `<a class="row-link" href="/admin/products/${m.item_id}">${esc(m.item_name)}</a>${m.variant_name ? `<br><span class="small muted">${esc(m.variant_name)}</span>` : ""}` },
      { label: "Reason", cell: (m) => esc(REASONS[m.reason] || m.reason) + (m.order_id ? ` <a class="link mono small" href="/admin/orders/${esc(m.order_id)}">#${shortId(m.order_id)}</a>` : "") + (m.note ? `<br><span class="small muted">${esc(m.note)}</span>` : "") },
      { label: "Change", cell: (m) => `<span class="num ${m.delta < 0 ? "" : ""}">${m.delta > 0 ? "+" : "−"}${Math.abs(m.delta)}</span>`, cls: "right" },
      { label: "Stock after", cell: (m) => `<span class="num">${m.stock_after}</span>`, cls: "right" },
      { label: "By", cell: (m) => esc(m.actor || "System") },
    ], d.movements, { empty: "No stock changes recorded yet." }) + pager(d);
  }
  const load = tab === "levels" ? loadLevels : loadHistory;

  host.addEventListener("click", async (event) => {
    const page = event.target.closest("[data-goto]");
    if (page) { query.set({ page: page.dataset.goto }); load(); return; }
    const adjust = event.target.closest("[data-adjust]");
    if (!adjust) return;
    const item = items.find((i) => i.id === Number(adjust.dataset.adjust));
    const fields = [];
    if (item.variants.length) fields.push({ name: "variant_id", label: "Option", type: "select", required: true, span: true, options: item.variants.map((v) => [v.id, `${v.name} (${v.stock} in stock)`]) });
    fields.push({ name: "delta", label: "Change in units", type: "number", required: true, attrs: 'step="1" placeholder="e.g. 12 or -3"', hint: "Positive adds stock, negative removes it." },
      { name: "reason", label: "Reason", type: "select", required: true, options: [["restock", "Restock (delivery received)"], ["adjustment", "Adjustment (stock count)"], ["correction", "Correction (fixing a mistake)"], ["damaged", "Damaged or lost"]] },
      { name: "note", label: "Note", span: true, attrs: 'maxlength="200" placeholder="e.g. Supplier invoice 1042"' });
    const saved = await formDialog({ title: `Adjust stock: ${item.name}`, intro: `Currently ${item.stock} in stock. The change is recorded in the stock history with your name.`, submitLabel: "Record adjustment", fields,
      onSubmit: (data) => api.post("/api/admin/inventory/adjust", { item_id: item.id, variant_id: data.variant_id ? Number(data.variant_id) : null, delta: data.delta, reason: data.reason, note: data.note || null }) });
    if (saved) { toast(`Stock updated. ${item.name} now has ${saved.stock} in stock.`); load(); }
  });
  if (tab === "levels") {
    $("#q", root).addEventListener("input", debounce((e) => { query.set({ q: e.target.value.trim() }); load(); }, 250));
    root.querySelectorAll("[data-state]").forEach((btn) => btn.addEventListener("click", () => { query.set({ state: btn.dataset.state }); root.querySelectorAll("[data-state]").forEach((b) => b.setAttribute("aria-pressed", String(b === btn))); load(); }));
  }
  load();
}
