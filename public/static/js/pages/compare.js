// Side-by-side comparison of up to four products chosen on product cards.
import { api } from "../lib/api.js";
import { compare, onLists } from "../lib/lists.js";
import { $, emptyState, esc, icon, money, ratingHtml, safeUrl } from "../lib/ui.js";

const view = $("[data-compare-page]");

async function load() {
  const ids = compare.ids();
  if (!ids.length) {
    view.innerHTML = emptyState({ mark: "scale", title: "Nothing to compare yet", text: "Use the compare button on any product to add it here.", actionHref: "/shop", actionLabel: "Browse products" });
    return;
  }
  let items;
  try { items = (await Promise.all(ids.map((id) => api.get(`/api/items/${id}`).catch(() => null)))).filter(Boolean); }
  catch { items = []; }
  if (!items.length) { compare.clear(); return; }

  // Every spec label that appears on any of the products, in first-seen order.
  const labels = [];
  items.forEach((p) => (p.specs || []).forEach((row) => { if (!labels.includes(row.label)) labels.push(row.label); }));
  const spec = (p, label) => (p.specs || []).find((row) => row.label === label)?.value || "—";
  const row = (label, cells, plain) => {
    const differs = new Set(plain || cells).size > 1 && items.length > 1;
    return `<tr class="${differs ? "diff" : ""}"><th scope="row">${esc(label)}</th>${cells.map((c) => `<td>${c}</td>`).join("")}</tr>`;
  };
  view.innerHTML = `<div class="table-scroll"><table class="compare-table">
    <thead><tr><td></td>${items.map((p) => `<td><div class="compare-product">
      <a href="${safeUrl(p.url)}"><img src="${safeUrl(p.image_url, "/static/img/placeholder.svg")}" alt="" width="300" height="300"></a>
      <a class="line-name" href="${safeUrl(p.url)}">${esc(p.name)}</a>
      <div class="row row-wrap">${p.stock > 0 ? `<a class="btn btn-sm" href="${safeUrl(p.url)}">View product</a>` : '<span class="badge badge-ink">Sold out</span>'}
        <button class="btn btn-ghost btn-sm" type="button" data-remove="${esc(p.id)}" aria-label="Remove ${esc(p.name)} from comparison">${icon("close", "icon-sm")}Remove</button></div></div></td>`).join("")}</tr></thead>
    <tbody>
      ${row("Price", items.map((p) => money(p.price, p.compare_at_price ? "price-sale" : "") + (p.compare_at_price ? ` ${money(p.compare_at_price, "price-was")}` : "")), items.map((p) => p.price))}
      ${row("Brand", items.map((p) => esc(p.brand_name || "—")))}
      ${row("Category", items.map((p) => esc(p.category_name)))}
      ${row("Rating", items.map(ratingHtml), items.map((p) => p.rating_avg))}
      ${row("Availability", items.map((p) => (p.stock > 0 ? "In stock" : "Sold out")))}
      ${row("Options", items.map((p) => esc((p.variants || []).map((v) => v.name).join(", ") || "—")))}
      ${labels.map((label) => row(label, items.map((p) => esc(spec(p, label))))).join("")}
    </tbody></table></div>
    <p class="mt"><button class="btn btn-outline btn-sm" type="button" data-clear>Clear comparison</button></p>`;
}

view.addEventListener("click", (event) => {
  const remove = event.target.closest("[data-remove]");
  if (remove) compare.toggle(remove.dataset.remove);
  if (event.target.closest("[data-clear]")) compare.clear();
});
onLists("compare", load);
load();
