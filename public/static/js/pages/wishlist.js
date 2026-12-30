import { api } from "../lib/api.js";
import { requireUser } from "../lib/session.js";
import { $, emptyState, errorState, esc, icon, money, safeUrl, toast } from "../lib/ui.js";
import { addToCart } from "../app.js";

const view = $("[data-view]");

async function load() {
  let rows;
  try { rows = await api.get("/api/wishlist"); }
  catch (error) { view.innerHTML = errorState(error.message); return; }
  if (!rows.length) {
    view.innerHTML = emptyState({ mark: "heart", title: "Your wishlist is empty", text: "Tap the heart on any product to keep it here for later.", actionHref: "/shop", actionLabel: "Find something you like" });
    return;
  }
  view.innerHTML = `<div class="grid grid-3">${rows.map((w) => `<article class="pcard" data-item="${esc(w.item_id)}">
    <a class="pcard-media" href="${safeUrl(w.item_url)}" tabindex="-1" aria-hidden="true"><img src="${safeUrl(w.image_url, "/static/img/placeholder.svg")}" alt="" width="600" height="600" loading="lazy"></a>
    <div class="pcard-badges">${w.in_stock ? "" : '<span class="badge badge-ink">Sold out</span>'}</div>
    <div class="pcard-actions"><button class="pcard-action" type="button" data-unwish aria-label="Remove ${esc(w.item_name)} from wishlist">${icon("close")}</button></div>
    <div class="pcard-body"><h2 class="pcard-name"><a href="${safeUrl(w.item_url)}">${esc(w.item_name)}</a></h2>
      <div class="pcard-foot"><p class="pcard-price">${money(w.price, w.compare_at_price ? "price-sale" : "")}${w.compare_at_price ? ` ${money(w.compare_at_price, "price-was")}` : ""}</p>
      ${!w.in_stock ? `<a class="btn btn-outline btn-sm" href="${safeUrl(w.item_url)}">View</a>`
        : w.has_variants ? `<a class="btn btn-outline btn-sm" href="${safeUrl(w.item_url)}">Options</a>`
        : `<button class="btn btn-sm" type="button" data-move>${icon("plus", "icon-sm")}Add to cart</button>`}</div></div></article>`).join("")}</div>`;
}

view.addEventListener("click", async (event) => {
  if (event.target.closest("[data-retry]")) { load(); return; }
  const card = event.target.closest("[data-item]");
  if (!card) return;
  const id = card.dataset.item;
  if (event.target.closest("[data-unwish]")) {
    try { await api.del(`/api/wishlist/${id}`); toast("Removed from your wishlist."); load(); }
    catch (error) { toast(error.message, { type: "error" }); }
  }
  const move = event.target.closest("[data-move]");
  if (move) addToCart(id, null, 1, move);
});

(async () => { await requireUser(); load(); })();
