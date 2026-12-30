// Checkout: delivery details -> delivery method -> review and pay.
// Totals always come from the server's quote; the order is priced again
// on the server when it is placed.
import { api, ApiError } from "../lib/api.js";
import { cart } from "../lib/cart.js";
import { requireUser } from "../lib/session.js";
import { $, $$, emptyState, esc, icon, money, naira, safeUrl, setLoading, showFieldErrors, store, summaryRows, toast } from "../lib/ui.js";
import { ready } from "../app.js";

const view = $("[data-checkout]");
const demo = document.body.dataset.provider === "demo";
const DRAFT_KEY = "ts.checkout";
let user, options, quote, step = 1;
let coupon = store.get("ts.coupon", "") || "";
let draft = store.get(DRAFT_KEY, null) || {};
let method = draft.method === "express" ? "express" : "standard";
let delivery = draft.delivery || {};

const field = (name, label, attrs = "", hint = "") => `<div class="field ${/span-2/.test(attrs) ? "span-2" : ""}"><label for="f-${name}">${label}</label>
  <input class="input" id="f-${name}" name="${name}" value="${esc(delivery[name] || "")}" ${attrs.replace("span-2", "")}>
  ${hint ? `<span class="hint">${hint}</span>` : ""}<span class="error" data-error-for="${name}" hidden></span></div>`;

function render() {
  const d = delivery;
  const addressLine = [d.address_line1, d.address_line2, d.city, d.state].filter(Boolean).map(esc).join(", ");
  const chosen = quote.shipping_options.find((o) => o.id === method) || quote.shipping_options[0];
  const cls = (n) => `step ${step === n ? "is-active" : step > n ? "is-done" : ""}`;
  view.innerHTML = `<div class="split">
    <div class="steps">
      <section class="${cls(1)}" aria-labelledby="s1">
        <div class="step-head"><span class="step-num">${step > 1 ? icon("check", "icon-sm") : 1}</span><h2 id="s1">Delivery details</h2>${step > 1 ? `<button class="link small" type="button" data-goto="1">Edit</button>` : ""}</div>
        <p class="step-summary">${esc(d.recipient_name || "")} · ${esc(d.phone || "")}<br>${addressLine}</p>
        <form class="step-body" data-delivery novalidate>
          ${options.last_delivery && !draft.delivery ? `<p class="notice notice-info">${icon("info")}<span>We've filled in the address from your last order. Change anything that's different.</span></p>` : ""}
          <div class="form-grid">
            ${field("recipient_name", "Full name", 'autocomplete="name" required maxlength="120" span-2')}
            ${field("phone", "Phone number", 'type="tel" autocomplete="tel" inputmode="tel" required maxlength="20"', "For the courier, e.g. 0803 123 4567")}
            <div class="field"><label for="f-state">State</label><select class="select" id="f-state" name="state" required autocomplete="address-level1">
              <option value="">Choose a state</option>${options.states.map((s) => `<option ${s === d.state ? "selected" : ""}>${esc(s)}</option>`).join("")}</select>
              <span class="error" data-error-for="state" hidden></span></div>
            ${field("address_line1", "Address", 'autocomplete="address-line1" required maxlength="200" span-2')}
            ${field("address_line2", 'Apartment, landmark <span class="muted">(optional)</span>', 'autocomplete="address-line2" maxlength="200"')}
            ${field("city", "City or town", 'autocomplete="address-level2" required maxlength="100"')}
            ${field("notes", 'Delivery notes <span class="muted">(optional)</span>', 'maxlength="300" span-2')}
          </div>
          <div><button class="btn" type="submit">Continue to delivery method</button></div>
        </form>
      </section>

      <section class="${cls(2)}" aria-labelledby="s2">
        <div class="step-head"><span class="step-num">${step > 2 ? icon("check", "icon-sm") : 2}</span><h2 id="s2">Delivery method</h2>${step > 2 ? `<button class="link small" type="button" data-goto="2">Edit</button>` : ""}</div>
        <p class="step-summary">${esc(chosen.name)} · ${esc(chosen.estimate)} · ${chosen.fee ? naira(chosen.fee) : "Free"}</p>
        <form class="step-body" data-method>
          <fieldset class="stack"><legend class="sr-only">Delivery method</legend>
          ${quote.shipping_options.map((o) => `<label class="radio-card check"><input type="radio" name="method" value="${esc(o.id)}" ${o.id === method ? "checked" : ""}>
            <span class="grow"><strong>${esc(o.name)}</strong><span>${esc(o.estimate)} to ${esc(d.state || "your address")}</span></span>
            <span>${o.fee ? money(o.fee) : "<strong>Free</strong>"}</span></label>`).join("")}
          </fieldset>
          <div><button class="btn" type="submit">Continue to review</button></div>
        </form>
      </section>

      <section class="${cls(3)}" aria-labelledby="s3">
        <div class="step-head"><span class="step-num">3</span><h2 id="s3">Review and pay</h2></div>
        <div class="step-body">
          <p>${demo
            ? "Placing the order reserves your items and takes you to a <strong>simulated</strong> payment screen. No real payment is made."
            : "Placing the order reserves your items and takes you to Paystack to pay securely by card, bank transfer or USSD."}</p>
          <div data-place-notice hidden></div>
          <div><button class="btn btn-accent btn-lg btn-wrap" type="button" data-place>${demo ? "Place order and simulate payment" : "Place order and pay"} · ${naira(quote.total)}</button></div>
          <p class="small muted">Unpaid orders are released automatically after 30 minutes. By ordering you agree to our <a class="link" href="/terms">terms of sale</a>.</p>
        </div>
      </section>
    </div>

    <aside class="summary card card-pad" aria-label="Order summary">
      <h2>Your order</h2>
      <div class="mini-lines">${quote.lines.map((l) => `<div class="mini-line"><img class="thumb" src="${safeUrl(l.image_url, "/static/img/placeholder.svg")}" alt="" width="48" height="48">
        <div><div>${esc(l.item_name)}</div><div class="q">${l.variant_name ? esc(l.variant_name) + " · " : ""}Qty ${esc(l.quantity)}</div></div>${money(l.line_total)}</div>`).join("")}</div>
      <hr class="rule">
      ${summaryRows(quote)}
      ${quote.coupon && quote.coupon.error ? `<p class="notice notice-warn">${icon("alert")}<span>${esc(quote.coupon.error)} The code was not applied.</span></p>` : ""}
      <a class="link small" href="/cart">Edit cart or promo code</a>
    </aside></div>`;
  const focusTarget = step === 1 ? $("[data-delivery] input") : step === 2 ? $("[data-method] input:checked") : $("[data-place]");
  if (render.moved && focusTarget) focusTarget.focus({ preventScroll: false });
  render.moved = false;
}

async function reprice() {
  quote = await cart.price({ coupon_code: coupon || undefined, shipping_method: method, state: delivery.state || undefined });
}
function saveDraft() { store.set(DRAFT_KEY, { delivery, method }); draft = { delivery, method }; }
function goto(n) { step = n; render.moved = true; render(); }

function readDelivery(form) {
  const data = {};
  for (const name of ["recipient_name", "phone", "state", "address_line1", "address_line2", "city", "notes"]) {
    const value = form.elements[name].value.trim();
    if (value) data[name] = value;
  }
  return data;
}

view.addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.target;
  if (form.matches("[data-delivery]")) {
    delivery = readDelivery(form);
    const missing = {};
    for (const [name, label] of [["recipient_name", "Enter the recipient's name."], ["phone", "Enter a phone number."], ["state", "Choose a state."], ["address_line1", "Enter the delivery address."], ["city", "Enter the city or town."]]) if (!delivery[name]) missing[name] = [label];
    if (Object.keys(missing).length) { showFieldErrors(form, missing); return; }
    setLoading($("button[type=submit]", form), true);
    try { await reprice(); saveDraft(); goto(2); }
    catch (error) { toast(error.message, { type: "error" }); setLoading($("button[type=submit]", form), false); }
  } else if (form.matches("[data-method]")) {
    saveDraft(); goto(3);
  }
});

view.addEventListener("change", async (event) => {
  if (!event.target.matches('input[name="method"]')) return;
  method = event.target.value;
  try { await reprice(); saveDraft(); render(); $(`input[name="method"][value="${method}"]`)?.focus(); }
  catch (error) { toast(error.message, { type: "error" }); }
});

view.addEventListener("click", async (event) => {
  const edit = event.target.closest("[data-goto]");
  if (edit) { goto(Number(edit.dataset.goto)); return; }
  if (event.target.closest("[data-resend]")) {
    try { const r = await api.post("/api/auth/resend-verification"); toast(r.message || "Verification email sent."); }
    catch (error) { toast(error.message, { type: "error" }); }
    return;
  }
  const place = event.target.closest("[data-place]");
  if (!place) return;
  const notice = $("[data-place-notice]");
  setLoading(place, true);
  try {
    const order = await api.post("/api/cart/checkout", { delivery, shipping_method: method, coupon_code: quote.coupon && !quote.coupon.error ? quote.coupon.code : undefined });
    store.remove(DRAFT_KEY); store.remove("ts.coupon");
    store.set("ts.lastOrder", order.order_id);
    location.assign(order.authorization_url);   // the payment provider (or the simulated payment page)
  } catch (error) {
    setLoading(place, false);
    if (error instanceof ApiError && error.status === 400 && Object.keys(error.errors).length) {
      goto(1); const rest = showFieldErrors($("[data-delivery]"), error.errors); if (rest.length) toast(rest[0], { type: "error" }); return;
    }
    notice.hidden = false; notice.className = "notice notice-danger";
    notice.innerHTML = `${icon("alert")}<span>${esc(error.message)}${error.code === "email_unverified" ? ` <button class="link" type="button" data-resend>Resend the confirmation email</button>` : ""}${error.body.order_id ? ` <a class="link" href="/account/orders/${esc(error.body.order_id)}">View the order</a>` : ""}</span>`;
    try { await reprice(); } catch { /* keep the old figures */ }
  }
});

(async () => {
  await ready;
  user = await requireUser();
  if (user.role === "demo") { view.innerHTML = emptyState({ mark: "lock", title: "The demo viewer can't place orders", text: "Sign out and create a customer account to try the checkout.", actionHref: "/shop", actionLabel: "Back to the shop" }); return; }
  try {
    options = await api.get("/api/purchases/delivery-options");
    if (!draft.delivery && options.last_delivery) delivery = { ...options.last_delivery };
    if (!delivery.recipient_name && user.display_name) delivery.recipient_name = "";
    await reprice();
  } catch (error) {
    view.innerHTML = `<div class="empty"><span class="empty-mark">${icon("alert", "icon-lg")}</span><h2>Checkout didn't load</h2><p>${esc(error.message)}</p><a class="btn btn-outline" href="/checkout">Try again</a></div>`;
    return;
  }
  if (!quote.lines.length) { view.innerHTML = emptyState({ mark: "bag", title: "There's nothing to check out", text: "Your cart is empty.", actionHref: "/shop", actionLabel: "Browse the shop" }); return; }
  if (quote.lines.some((l) => l.quantity > l.available_stock)) { location.replace("/cart"); return; }
  render();
})();
