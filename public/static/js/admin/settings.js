import { api } from "../lib/api.js";
import { $, $$, esc, formatDate, icon, setLoading, showFieldErrors, toast } from "../lib/ui.js";
import { ctx, downloadCsv, failure, pageTop, write } from "./core.js";

export default async function settings(root) {
  let d, subs;
  try { [d, subs] = await Promise.all([api.get("/api/admin/settings"), api.get("/api/admin/subscribers?per_page=100")]); }
  catch (error) { failure(root, error, () => settings(root)); return; }
  const s = d.settings, env = d.environment, w = write();
  const num = (name, label, hint) => `<div class="field"><label for="${name}">${label}</label><input class="input mono" id="${name}" name="${name}" type="number" min="0" step="1" required value="${esc(s[name])}"><span class="hint">${hint}</span><span class="error" data-error-for="${name}" hidden></span></div>`;
  const envRow = (label, value, tone, note) => `<div class="env-row"><span>${label}${note ? `<br><span class="small muted">${note}</span>` : ""}</span><span class="badge ${tone}">${esc(value)}</span></div>`;

  root.innerHTML = `${pageTop({ title: "Settings", text: "Delivery pricing, the announcement bar and contact details. Changes apply to the shop straight away." })}
    <div class="editor">
      <form class="panel" data-settings novalidate><div class="panel-head"><h2>Store</h2></div><div class="panel-body stack">
        <div data-form-notice hidden></div>
        <div class="field"><label for="announcement">Announcement bar <span class="muted">(leave empty to hide it)</span></label><input class="input" id="announcement" name="announcement" maxlength="160" value="${esc(s.announcement || "")}"><span class="error" data-error-for="announcement" hidden></span></div>
        <div class="form-grid">
          ${num("shipping_standard_fee", "Standard delivery fee (₦)", "Charged below the free-delivery threshold.")}
          ${num("shipping_express_fee", "Express delivery fee (₦)", "Always charged.")}
          ${num("free_shipping_threshold", "Free standard delivery from (₦)", "Order subtotal after discounts. 0 switches free delivery off.")}
          ${num("low_stock_threshold", "Low-stock alert at", "Products with this many units or fewer are flagged.")}
          <div class="field"><label for="support_email">Support email</label><input class="input" id="support_email" name="support_email" type="email" maxlength="120" value="${esc(s.support_email || "")}"><span class="error" data-error-for="support_email" hidden></span></div>
          <div class="field"><label for="support_phone">Support phone</label><input class="input" id="support_phone" name="support_phone" maxlength="40" value="${esc(s.support_phone || "")}"><span class="error" data-error-for="support_phone" hidden></span></div>
        </div>
        <div><button class="btn" type="submit" ${w}>Save settings</button></div>
      </div></form>
      <div class="stack-lg">
        <section class="panel"><div class="panel-head"><h2>This deployment</h2></div><div class="panel-body">
          ${envRow("Payments", env.payment_provider === "demo" ? "Simulated" : "Paystack", env.payment_provider === "demo" ? "badge-new" : "badge-ok", env.payment_provider === "demo" ? "No money moves. Set PAYSTACK_SECRET_KEY to take real payments." : "Live card, transfer and USSD payments.")}
          ${envRow("Email", env.mail_backend === "smtp" ? "SMTP" : "Not sending", env.mail_backend === "smtp" ? "badge-ok" : "badge-warn", env.mail_backend === "smtp" ? "Receipts and account emails are delivered." : "Emails are written to the server log only.")}
          ${envRow("Picture uploads", env.uploads_available ? (env.storage_backend === "blob" ? "Blob storage" : "Local disk") : "Unavailable", env.uploads_available ? "badge-ok" : "badge-warn", env.uploads_available ? "" : "Add pictures by web address, or configure storage.")}
          ${envRow("Email confirmation", env.email_verification_required ? "Required" : "Optional", "", "Before a customer can check out.")}
          ${envRow("Demonstration mode", env.demo_mode ? "On" : "Off", env.demo_mode ? "badge-new" : "", env.demo_mode ? "Shows the demo banner and allows the read-only admin viewer." : "")}
          <p class="small muted mt">These are set by environment variables when the site is deployed, and can't be changed here.</p>
        </div></section>
        <section class="panel"><div class="panel-head"><h2>Newsletter</h2><span class="muted">${subs.total} subscriber${subs.total === 1 ? "" : "s"}</span></div><div class="panel-body stack">
          ${subs.subscribers.length ? `<div class="rows">${subs.subscribers.slice(0, 6).map((r) => `<div class="env-row"><span>${esc(r.email)}</span><span class="small muted">${formatDate(r.created_at)}</span></div>`).join("")}</div>` : `<p class="muted small">No one has subscribed yet.</p>`}
          ${subs.subscribers.length && !ctx.readOnly ? `<div><button class="btn btn-outline btn-sm" type="button" data-export>Export ${subs.total > 100 ? "first 100" : "all"} as CSV</button></div>` : ""}
          <p class="small muted">Sign-ups are collected here. Sending the newsletter itself is done from your email tool.</p>
        </div></section>
      </div>
    </div>`;
  if (ctx.readOnly) $$("[data-settings] input", root).forEach((el) => { el.disabled = true; });

  $("[data-settings]", root).addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.target, f = form.elements, body = { announcement: f.announcement.value.trim(), support_email: f.support_email.value.trim(), support_phone: f.support_phone.value.trim() };
    for (const key of ["shipping_standard_fee", "shipping_express_fee", "free_shipping_threshold", "low_stock_threshold"]) body[key] = f[key].value.trim() === "" ? null : Number(f[key].value);
    const button = $("button[type=submit]", form); setLoading(button, true);
    try { await api.put("/api/admin/settings", body); showFieldErrors(form, {}); $("[data-form-notice]", form).hidden = true; toast("Settings saved."); }
    catch (error) {
      const rest = showFieldErrors(form, error.errors || {}); const notice = $("[data-form-notice]", form);
      const message = error.code === "demo_read_only" ? "The read-only demo viewer can't change anything." : rest[0] || (Object.keys(error.errors || {}).length ? "Check the highlighted fields." : error.message);
      notice.hidden = false; notice.className = "notice notice-danger"; notice.innerHTML = `${icon("alert")}<span>${esc(message)}</span>`;
    } finally { setLoading(button, false); }
  });
  $("[data-export]", root)?.addEventListener("click", () => downloadCsv("tech-shop-newsletter-subscribers.csv", ["Email", "Subscribed"], subs.subscribers.map((r) => [r.email, r.created_at])));
}
