// Profile: name, photo, email, password, and closing the account.
import { api } from "../lib/api.js";
import { logout, requireUser, setUser } from "../lib/session.js";
import { $, confirmDialog, errorState, esc, formatDate, formNotice, icon, safeUrl, setLoading, showFieldErrors, toast } from "../lib/ui.js";

const view = $("[data-view]");
let profile;

const input = (name, label, attrs = "") => `<div class="field"><label for="${name}">${label}</label><input class="input" id="${name}" name="${name}" ${attrs}><span class="error" data-error-for="${name}" hidden></span></div>`;

function render() {
  const p = profile, name = p.display_name || p.email;
  view.innerHTML = `
    <div class="panel"><div class="panel-body row row-wrap">
      ${p.avatar_url ? `<img class="avatar avatar-lg" src="${safeUrl(p.avatar_url)}" alt="" width="72" height="72">` : `<span class="avatar avatar-lg" aria-hidden="true">${esc(name.charAt(0).toUpperCase())}</span>`}
      <div class="grow"><h2 class="h3">${esc(name)}</h2><p class="muted small">${esc(p.email)} · customer since ${formatDate(p.created_at)}</p>
        <p class="small mt"><a class="link" href="/account/orders">${esc(p.order_count)} order${p.order_count === 1 ? "" : "s"}</a> · <a class="link" href="/wishlist">${esc(p.wishlist_count)} saved</a> · ${esc(p.review_count)} review${p.review_count === 1 ? "" : "s"}</p></div>
      <div class="row row-wrap"><label class="btn btn-outline btn-sm">${icon("image", "icon-sm")}${p.avatar_url ? "Change photo" : "Add photo"}<input class="sr-only" type="file" accept="image/png,image/jpeg,image/webp" data-avatar></label>
        ${p.avatar_url ? `<button class="btn btn-ghost btn-sm" type="button" data-avatar-remove>Remove</button>` : ""}</div>
    </div></div>

    ${p.email_verified ? "" : `<div class="notice notice-warn mt">${icon("alert")}<span>Your email address isn't confirmed yet. Confirm it so receipts and order updates reach you. <button class="link" type="button" data-resend>Resend the confirmation email</button></span></div>`}

    <div class="panel mt"><div class="panel-head"><h2>Display name</h2></div>
      <form class="panel-body stack" data-form="name" novalidate><div data-form-notice hidden></div>
        ${input("display_name", "Name shown on your reviews", `value="${esc(p.display_name || "")}" maxlength="60" autocomplete="nickname" required`)}
        <div><button class="btn" type="submit">Save name</button></div></form></div>

    <div class="panel"><div class="panel-head"><h2>Email address</h2><span class="badge ${p.email_verified ? "badge-ok" : "badge-warn"}">${p.email_verified ? "Confirmed" : "Not confirmed"}</span></div>
      <form class="panel-body stack" data-form="email" novalidate><div data-form-notice hidden></div>
        <div class="form-grid">${input("new_email", "New email address", 'type="email" autocomplete="email" required')}${input("current_password", "Current password", 'type="password" autocomplete="current-password" required')}</div>
        <div><button class="btn" type="submit">Change email</button></div></form></div>

    <div class="panel"><div class="panel-head"><h2>Password</h2></div>
      <form class="panel-body stack" data-form="password" novalidate><div data-form-notice hidden></div>
        ${input("current_password", "Current password", 'type="password" autocomplete="current-password" required')}
        <div class="form-grid">${input("new_password", "New password", 'type="password" autocomplete="new-password" required minlength="8"')}${input("confirm_password", "Confirm new password", 'type="password" autocomplete="new-password" required minlength="8"')}</div>
        <div><button class="btn" type="submit">Update password</button></div></form></div>

    <div class="panel"><div class="panel-head"><h2>Close account</h2></div>
      <form class="panel-body stack" data-form="delete" novalidate><div data-form-notice hidden></div>
        <p class="muted small">Closing your account signs you out everywhere and removes your personal details. Order records are kept without your details, as required for accounting. This can't be undone.</p>
        ${input("current_password", "Current password", 'type="password" autocomplete="current-password" required')}
        <div><button class="btn btn-danger" type="submit">Close my account</button></div></form></div>`;
  // Three forms share the "current_password" name; give each field a unique id for its label.
  view.querySelectorAll("form").forEach((form) => form.querySelectorAll("input[id]").forEach((el) => {
    const id = `${form.dataset.form}-${el.name}`;
    form.querySelector(`label[for="${el.id}"]`)?.setAttribute("for", id); el.id = id;
  }));
}

async function load() {
  try { profile = await api.get("/api/profile"); render(); }
  catch (error) { view.innerHTML = errorState(error.message); }
}

const actions = {
  name: async (f) => { const r = await api.patch("/api/profile/display-name", { display_name: f.elements.display_name.value.trim() }); setUser(r.user); return r.message; },
  email: async (f) => { const r = await api.patch("/api/profile/email", { new_email: f.elements.new_email.value.trim(), current_password: f.elements.current_password.value }); if (r.user) setUser(r.user); return r.message; },
  password: async (f) => (await api.patch("/api/profile/password", { current_password: f.elements.current_password.value, new_password: f.elements.new_password.value, confirm_password: f.elements.confirm_password.value })).message,
  delete: async (f) => {
    if (!(await confirmDialog({ title: "Close your account?", body: "Your personal details will be removed and you will be signed out. This can't be undone.", confirmLabel: "Close account", danger: true }))) return null;
    await api.del("/api/profile", { current_password: f.elements.current_password.value });
    setUser(null); location.assign("/"); return null;
  },
};

view.addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.target, kind = form.dataset.form;
  if (!actions[kind]) return;
  const button = $("button[type=submit]", form);
  formNotice(form, ""); showFieldErrors(form, {});
  setLoading(button, true);
  try {
    const message = await actions[kind](form);
    if (message === null) return;
    toast(message || "Saved.");
    await load();
  } catch (error) {
    const rest = showFieldErrors(form, error.errors);
    if (rest.length || !Object.keys(error.errors).length) formNotice(form, rest[0] || error.message);
  } finally { setLoading(button, false); }
});

view.addEventListener("change", async (event) => {
  if (!event.target.matches("[data-avatar]")) return;
  const file = event.target.files[0];
  if (!file) return;
  if (file.size > 4 * 1024 * 1024) { toast("Choose an image smaller than 4 MB.", { type: "error" }); return; }
  const body = new FormData(); body.append("image", file);
  try { const r = await api.upload("/api/profile/avatar", body); toast(r.message); setUser({ ...profile, avatar_url: r.avatar_url }); await load(); }
  catch (error) { toast(error.message, { type: "error" }); }
});

view.addEventListener("click", async (event) => {
  if (event.target.closest("[data-retry]")) { load(); return; }
  if (event.target.closest("[data-avatar-remove]")) {
    try { const r = await api.del("/api/profile/avatar"); toast(r.message); setUser({ ...profile, avatar_url: null }); await load(); }
    catch (error) { toast(error.message, { type: "error" }); }
  }
  const resend = event.target.closest("[data-resend]");
  if (resend) {
    try { const r = await api.post("/api/auth/resend-verification"); toast(r.message || "Confirmation email sent."); }
    catch (error) { toast(error.message, { type: "error" }); }
  }
});

(async () => {
  const user = await requireUser();
  if (user.role === "demo") { view.innerHTML = `<div class="empty"><h2>Demo viewer</h2><p>This read-only account has no profile to edit.</p><a class="btn" href="/admin">Open the admin area</a></div>`; return; }
  load();
})();
