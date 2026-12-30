// Where the customer lands after paying. The page never trusts the
// address bar: it asks the server to verify the payment reference with
// the provider and shows whatever the server confirms.
import { api, ApiError } from "../lib/api.js";
import { cart } from "../lib/cart.js";
import { requireUser } from "../lib/session.js";
import { $, esc, icon, money, setLoading, toast } from "../lib/ui.js";

const view = $("[data-complete]");
const params = new URLSearchParams(location.search);
const reference = params.get("reference") || params.get("trxref") || "";
const simulated = (p) => p.payment_provider === "demo";

function show({ mark, tone = "", title, text, actions }) {
  view.innerHTML = `<div class="status-hero"><span class="status-mark pop ${tone}">${icon(mark)}</span><h1 class="h1">${esc(title)}</h1><p class="lead">${text}</p><div class="hero-cta">${actions}</div></div>`;
}

function render(p) {
  const orderLink = `/account/orders/${encodeURIComponent(p.order_id)}`;
  const number = esc(p.order_id.slice(0, 8).toUpperCase());
  if (p.payment_status === "paid") {
    show({ mark: "check", title: simulated(p) ? "Order placed (simulated payment)" : "Payment received — thank you",
      text: `Order <strong class="mono">${number}</strong> is confirmed for ${money(p.amount)}.${simulated(p) ? " This was a demonstration: no money was taken." : " A receipt is on its way to your email."}`,
      actions: `<a class="btn" href="${orderLink}">View order</a><a class="btn btn-outline" href="/shop">Continue shopping</a>` });
    cart.refresh().catch(() => {});
  } else if (p.payment_status === "awaiting_payment") {
    show({ mark: "info", tone: "is-wait", title: "Payment not completed",
      text: `Order <strong class="mono">${number}</strong> is reserved but hasn't been paid${simulated(p) ? " (the simulated payment was declined or abandoned)" : ""}. You can try again until the reservation runs out.`,
      actions: `<button class="btn" type="button" data-retry-pay="${esc(p.order_id)}">Try payment again</button><a class="btn btn-outline" href="${orderLink}">View order</a>` });
  } else {
    show({ mark: "alert", tone: "is-fail", title: p.payment_status === "expired" ? "This order expired" : "This order was not paid",
      text: `Order <strong class="mono">${number}</strong> is no longer active and its items have been released. ${p.refund_status ? "Any payment received is being refunded." : "Nothing was charged."}`,
      actions: `<a class="btn" href="/cart">Back to cart</a><a class="btn btn-outline" href="${orderLink}">View order</a>` });
  }
}

view.addEventListener("click", async (event) => {
  const again = event.target.closest("[data-retry-pay]");
  if (again) {
    setLoading(again, true);
    try { const r = await api.post(`/api/payments/orders/${encodeURIComponent(again.dataset.retryPay)}/pay`); location.assign(r.authorization_url); }
    catch (error) { setLoading(again, false); toast(error.message, { type: "error" }); }
  }
  if (event.target.closest("[data-recheck]")) location.reload();
});

(async () => {
  await requireUser();
  if (!reference) { show({ mark: "info", tone: "is-wait", title: "No payment to confirm", text: "Open your orders to see the status of anything you've bought.", actions: `<a class="btn" href="/account/orders">Your orders</a>` }); return; }
  try { render(await api.post("/api/payments/verify", { reference })); }
  catch (error) {
    if (error instanceof ApiError && error.body.payment_status) { render({ ...error.body, amount: error.body.amount || 0 }); return; }
    show({ mark: "alert", tone: "is-fail", title: "We couldn't confirm this payment", text: `${esc(error.message)} If you were charged, the order will update by itself within a few minutes.`,
      actions: `<button class="btn" type="button" data-recheck>Check again</button><a class="btn btn-outline" href="/account/orders">Your orders</a>` });
  }
})();
