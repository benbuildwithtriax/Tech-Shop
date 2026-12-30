import { api } from "../lib/api.js";
import { $, debounce, esc, icon, money, safeUrl } from "../lib/ui.js";
import { failure, pageTop, pager, query, table } from "./core.js";

const STATES = [["active", "Active"], ["low", "Low stock"], ["out", "Out of stock"], ["sale", "On sale"], ["archived", "Archived"]];

export default async function products(root) {
  let categories = [];
  try { categories = await api.get("/api/categories"); } catch { /* the filter is optional */ }
  root.innerHTML = `${pageTop({ title: "Products", text: "Everything in the catalogue. Archived products are hidden from the shop but kept for order history.",
      actions: `<a class="btn" href="/admin/products/new">${icon("plus", "icon-sm")}New product</a>` })}
    <div class="filters-bar">
      <div class="search-field">${icon("search")}<label class="sr-only" for="q">Search products</label><input class="input" id="q" type="search" placeholder="Search by name or SKU" value="${esc(query.get("q"))}"></div>
      <label class="sr-only" for="state">Status</label><select class="select" id="state">${STATES.map(([v, l]) => `<option value="${v}" ${query.get("state", "active") === v ? "selected" : ""}>${l}</option>`).join("")}</select>
      <label class="sr-only" for="category">Category</label><select class="select" id="category"><option value="">All categories</option>${categories.map((c) => `<option value="${c.id}" ${query.get("category_id") === String(c.id) ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select>
    </div>
    <section class="panel"><div class="panel-body flush" data-list><div class="skeleton sk-block"></div></div></section>`;
  const list = $("[data-list]", root);

  async function load() {
    let d;
    try { d = await api.get("/api/admin/items?per_page=20&" + query.string()); } catch (error) { failure(list, error, load); return; }
    const low = d.low_stock_threshold;
    list.innerHTML = table([
      { label: "Product", cell: (p) => `<a class="cell-product" href="/admin/products/${p.id}"><img class="thumb" src="${safeUrl(p.image_url, "/static/img/placeholder.svg")}" alt="" width="44" height="44" loading="lazy"><span><strong>${esc(p.name)}</strong><span>${esc(p.sku || "No SKU")}${p.has_variants ? " · has options" : ""}</span></span></a>` },
      { label: "Category", cell: (p) => esc(p.category_name) },
      { label: "Brand", cell: (p) => esc(p.brand_name || "—") },
      { label: "Price", cell: (p) => money(p.price) + (p.compare_at_price ? ` <span class="badge badge-sale">−${p.discount_percent}%</span>` : ""), cls: "right nowrap" },
      { label: "Stock", cell: (p) => `<span class="stock-pill ${p.stock <= 0 ? "out" : p.stock <= low ? "low" : ""}">${p.stock}</span>`, cls: "right" },
      { label: "Status", cell: (p) => (!p.is_active ? '<span class="badge">Archived</span>' : p.is_featured ? '<span class="badge badge-info">Featured</span>' : '<span class="badge badge-ok">Live</span>') },
    ], d.items, { empty: query.get("q") ? "No products match that search." : "No products in this view." }) + pager(d);
  }
  const change = (key, value) => { query.set({ [key]: value }); load(); };
  $("#q", root).addEventListener("input", debounce((e) => change("q", e.target.value.trim()), 250));
  $("#state", root).addEventListener("change", (e) => change("state", e.target.value === "active" ? "" : e.target.value));
  $("#category", root).addEventListener("change", (e) => change("category_id", e.target.value));
  list.addEventListener("click", (e) => { const b = e.target.closest("[data-goto]"); if (b) { query.set({ page: b.dataset.goto }); load(); window.scrollTo({ top: 0 }); } });
  load();
}
