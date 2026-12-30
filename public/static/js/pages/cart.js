// Cart page: lines, promo code, delivery estimate and totals.
import { cart } from "../lib/cart.js";
import { productsByIds, recent } from "../lib/lists.js";
import { $, emptyState, esc, icon, money, productCard, setLoading, store, summaryRows, toast } from "../lib/ui.js";
import { bindLineControls, lineHtml, ready, shipMeter, syncMarks } from "../app.js";

const view = $("[data-cart-page]");
const COUPON_KEY = "ts.coupon";
let coupon = store.get(COUPON_KEY, "") || "";
let quote = null;

function render() {
  if (!quote.lines.length) {
    view.innerHTML = emptyState({ mark: "bag", title: "Your cart is empty", text: "Browse the shop and add something you like. It will be waiting here.", actionHref: "/shop", actionLabel: "Start shopping" });
    return;
  }
  const blocked = quote.lines.some((l) => l.quantity > l.available_stock);
  const applied = quote.coupon && !quote.coupon.error;
  view.innerHTML = `<div class="split">
    <div>${shipMeter(quote)}<div data-lines>${quote.lines.map((l) => lineHtml(l, { large: true })).join("")}</div></div>
    <aside class="summary card card-pad" aria-label="Order summary">
      <h2>Order summary</h2>
      ${applied
        ? `<div class="coupon-applied"><span>${icon("tag", "icon-sm")} <strong class="mono">${esc(quote.coupon.code)}</strong> ${esc(quote.coupon.description || "applied")}</span><button class="link small" type="button" data-coupon-remove>Remove</button></div>`
        : `<form class="field" data-coupon-form novalidate><label for="coupon">Promo code</label>
            <div class="coupon-form"><input class="input" id="coupon" name="code" maxlength="40" autocomplete="off" placeholder="Enter code" value="${esc(coupon)}" ${quote.coupon && quote.coupon.error ? 'aria-invalid="true"' : ""}><button class="btn btn-outline" type="submit">Apply</button></div>
            ${quote.coupon && quote.coupon.error ? `<span class="error">${icon("alert", "icon-sm")}${esc(quote.coupon.error)}</span>` : ""}</form>`}
      ${summaryRows(quote)}
      <p class="small muted">Standard delivery shown. Choose express at checkout.</p>
      ${blocked ? `<div class="notice notice-warn">${icon("alert")}<span>Some items aren't available in the quantity you chose. Update them to continue.</span></div>` : ""}
      <a class="btn btn-accent btn-lg btn-block" href="/checkout" ${blocked ? 'aria-disabled="true" tabindex="-1"' : ""}>Checkout</a>
      <a class="btn btn-ghost btn-block" href="/shop">Continue shopping</a>
      <p class="pay-note">${icon("lock", "icon-sm")}${document.body.dataset.provider === "demo" ? "Demo store: payment is simulated" : "Secure payment by Paystack"}</p>
    </aside></div>`;
}

async function load() {
  try { quote = await cart.price({ coupon_code: coupon || undefined }); }
  catch (error) {
    view.innerHTML = `<div class="empty"><span class="empty-mark">${icon("alert", "icon-lg")}</span><h2>Your cart didn't load</h2><p>${esc(error.message)}</p><button class="btn btn-outline" type="button" data-retry>Try again</button></div>`;
    return;
  }
  if (quote.coupon && quote.coupon.error && !quote.lines.length) { coupon = ""; store.remove(COUPON_KEY); }
  render();
}

bindLineControls(view);
// Quantity changes go through the shared cart store; re-price with the promo code when it changes.
let pricing = false;
cart.onChange(async (state) => {
  if (!quote || pricing) return;
  if (state.coupon === undefined || (coupon && !state.coupon)) { pricing = true; try { await load(); } finally { pricing = false; } }
  else { quote = state; render(); }
});

view.addEventListener("submit", async (event) => {
  const form = event.target.closest("[data-coupon-form]");
  if (!form) return;
  event.preventDefault();
  coupon = form.elements.code.value.trim().toUpperCase();
  if (!coupon) { form.elements.code.focus(); return; }
  setLoading(form.querySelector("button"), true);
  pricing = true;
  try { await load(); } finally { pricing = false; }
  if (quote.coupon && !quote.coupon.error) { store.set(COUPON_KEY, coupon); toast(`Promo code ${coupon} applied.`); }
  else { store.remove(COUPON_KEY); document.getElementById("coupon")?.focus(); }
});
view.addEventListener("click", async (event) => {
  if (event.target.closest("[data-retry]")) { load(); return; }
  if (event.target.closest("[data-coupon-remove]")) { coupon = ""; store.remove(COUPON_KEY); pricing = true; try { await load(); } finally { pricing = false; } }
  const disabled = event.target.closest('a[aria-disabled="true"]');
  if (disabled) event.preventDefault();
});

(async () => {
  await ready;
  await load();
  const ids = recent.ids().filter((id) => !quote || !quote.lines.some((l) => l.item_id === id)).slice(0, 8);
  if (!ids.length) return;
  try {
    const items = await productsByIds(ids);
    if (!items.length) return;
    const section = $("[data-recent]");
    $("[data-recent-list]", section).innerHTML = items.map(productCard).join("");
    section.hidden = false; syncMarks(section);
  } catch { /* optional */ }
})();
