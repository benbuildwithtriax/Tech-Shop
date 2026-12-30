// The simulated payment screen (demonstration mode only). It records a
// pretend outcome for an order the signed-in customer owns, then hands
// over to the same confirmation page a real provider returns to.
import { api } from "../lib/api.js";
import { requireUser } from "../lib/session.js";
import { $, esc, formatDateTime, icon, money, setLoading } from "../lib/ui.js";

const view = $("[data-demo-pay]");
const reference = new URLSearchParams(location.search).get("reference") || "";
const done = () => location.assign("/checkout/complete?reference=" + encodeURIComponent(reference));

(async () => {
  await requireUser();
  let payment;
  try { payment = await api.get("/api/payments/demo/" + encodeURIComponent(reference)); }
  catch (error) {
    view.innerHTML = `<div class="empty"><span class="empty-mark">${icon("alert", "icon-lg")}</span><h2>Payment not found</h2><p>${esc(error.message)}</p><a class="btn" href="/account/orders">Go to your orders</a></div>`;
    return;
  }
  if (payment.payment_status !== "awaiting_payment") { done(); return; }
  view.innerHTML = `<div class="card card-pad stack">
    <div><p class="eyebrow">Simulated payment</p><h1 class="h2 mt">Pay ${money(payment.amount)}</h1></div>
    <dl class="dl"><dt>Order</dt><dd class="mono">${esc(payment.order_id.slice(0, 8).toUpperCase())}</dd>
      <dt>Reference</dt><dd class="mono small">${esc(payment.reference)}</dd>
      <dt>Reserved until</dt><dd>${formatDateTime(payment.expires_at)}</dd></dl>
    <p class="muted small">Choose how this pretend payment should end. A real store would show the payment provider's card or transfer form here.</p>
    <div class="outcomes">
      <button class="btn btn-accent btn-lg" type="button" data-outcome="success">Simulate a successful payment</button>
      <button class="btn btn-outline" type="button" data-outcome="failed">Simulate a declined payment</button>
    </div>
    <div data-notice hidden></div></div>`;
  view.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-outcome]");
    if (!button) return;
    setLoading(button, true);
    try { await api.post("/api/payments/demo/" + encodeURIComponent(reference), { outcome: button.dataset.outcome }); done(); }
    catch (error) {
      setLoading(button, false);
      const notice = $("[data-notice]", view); notice.hidden = false; notice.className = "notice notice-danger";
      notice.innerHTML = `${icon("alert")}<span>${esc(error.message)}</span>`;
    }
  });
})();
